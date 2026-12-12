#!/usr/bin/env python3
"""session_audit_hook.py - integracion de /session-audit con la compactacion (PreCompact y SessionStart).

PreCompact (documentado: exit 2 bloquea; stderr es el motivo; stdout = instrucciones del resumen;
los hooks NO pueden pedir interaccion al usuario):
  manual + sesion auditada sin cambios posteriores  -> permite
  manual + custom_instructions con la palabra "directo" -> permite (opcion "compactar directamente")
  manual + sin auditoria vigente                    -> BLOQUEA con las 3 rutas (auditar, directo, cancelar)
  auto                                              -> nunca bloquea; respaldo preventivo barato (sin LLM)
Cualquier error propio => permite (exit 0). Solo se usa exit 0 o 2.

SessionStart: si el proyecto tiene HANDOFF.md con requerimientos abiertos, inyecta un puntero de una linea;
  si hay un encargo de larga duracion ligado a la carpeta (sa_ledger.py encargo), lo anuncia.
Stop: control de cierre. Bloquea una vez (decision block) cuando el mensaje final declara el trabajo listo y
  (a) hay un encargo activo con requerimientos abiertos, o (b) se edito codigo y no se ejecuto nada despues.
  Nunca actua con stop_hook_active, en subagentes, ni mas de 3 veces por sesion.
"""
import json
import os
import re
import sys
import time

# Instalado como plugin, el hook corre desde la carpeta de la skill y usa los scripts vecinos.
_JUNTO = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "scripts")
SKILL = _JUNTO if os.path.isfile(os.path.join(_JUNTO, "sa_common.py")) else os.path.join(
    os.path.expanduser("~"), ".claude", "skills", "session-audit", "scripts")
sys.path.insert(0, SKILL)

DIRECTO_RE = re.compile(r"(?i)\bdirecto\b")
LOCK_TTL = 20  # s: evita ejecuciones duplicadas/recursivas del respaldo


def _emit_ctx(evento, texto):
    print(json.dumps({"hookSpecificOutput": {"hookEventName": evento, "additionalContext": texto}}, ensure_ascii=False))


RESTR_RE = re.compile(
    r"(?i)(\bno\s+(?:lo\s+|la\s+|los\s+|las\s+|me\s+|se\s+)?(?:vayas\s+a\s+|debes\s+|puedes\s+)?"
    r"(?:perd\w+|pierd\w+|borr\w+|cambi\w+|toqu\w+|modifi\w+|sobre?escrib\w+|elimin\w+|uses|ejecut\w+|hagas|instal\w+|env[ií]\w+)"
    r"|\bnunca\b|\bhice\s+(?:varios\s+)?cambios(?:\s+manuales)?|\bmodifiqu[eé]\s+a\s+mano|\bsin\s+mi\s+autorizaci[oó]n"
    r"|\bsolo\s+lectura\b|\bnada\s+debe\s+cambiar|\bninguno\s+se\s+puede\s+perder|\bantes\s+de\s+ejecutar)")
PEGADO_RE = re.compile(r"<pasted_content[^>]*>.*?</pasted_content[^>]*>", re.S)


def _restricciones(dg, maximo=8):
    """Frases del usuario que fijan una restriccion (que no tocar, que conservar). Sin LLM; lo mas reciente primero."""
    out, vistos = [], set()
    for x in reversed([p for p in dg if p.get("k") == "prompt"]):
        txt = PEGADO_RE.sub(" ", x.get("text", ""))
        if len(txt) > 3000:
            continue  # los encargos largos tienen su propio registro (ledger); aqui solo instrucciones breves
        for m in RESTR_RE.finditer(txt):
            ini = max(txt.rfind(".", 0, m.start()), txt.rfind("\n", 0, m.start()), txt.rfind("?", 0, m.start())) + 1
            fin = min([i for i in (txt.find(".", m.end()), txt.find("\n", m.end())) if i != -1] or [len(txt)])
            frase = " ".join(txt[ini:fin].split())[:220]
            clave = frase.lower()[:60]
            if len(frase) < 12 or clave in vistos:
                continue
            vistos.add(clave)
            out.append("P%d: %s" % (x.get("n", 0), frase))
            if len(out) >= maximo:
                return out
    return out


def _respaldo(C, X, root, sid, tr):
    """Extraccion incremental + AUTOBACKUP.md. Sin LLM, ~1 s. Idempotente."""
    sd = C.state_dir(root)
    lock = os.path.join(sd, ".hook.lock")
    try:
        if time.time() - os.path.getmtime(lock) < LOCK_TTL:
            return "omitido (lock reciente)"
    except OSError:
        pass
    open(lock, "w").write(str(os.getpid()))
    import argparse
    X.cmd_run(argparse.Namespace(cwd=None, session=tr, quiet=True))
    dg = [json.loads(l) for l in open(os.path.join(sd, "digest", sid + ".jsonl"), encoding="utf-8") if l.strip()]
    pr = [x for x in dg if x["k"] == "prompt"][-8:]
    lg = C.load_ledger(root)
    t = C.load_json(os.path.join(sd, "digest", "touched-%s.json" % sid), {})
    abiertos = [r for r in C.activos(lg) if r["estado"] != "demostrado"]
    L = ["# AUTOBACKUP previo a compactacion (sin auditar; generado por hook)", "",
         "Sesion %s - %s" % (sid, C.now_iso()), "Transcripcion original: %s" % C.norm(tr),
         "Auditoria completa pendiente: ejecutar /session-audit.", "", "## Ultimos prompts"]
    L += ["- P%d: %s" % (x["n"], x["text"][:200].replace("\n", " ")) for x in pr] or ["- ninguno"]
    restr = _restricciones(dg)
    L += ["", "## Restricciones del usuario en esta sesion (literales)"]
    L += ["- " + r for r in restr] or ["- ninguna detectada"]
    L += ["", "## Requerimientos abiertos en el ledger"]
    L += ["- %s [%s] %s" % (r["id"], r["estado"], r["texto"][:120].replace("\n", " ")) for r in abiertos[:30]] or ["- ninguno registrado"]
    L += ["", "## Archivos tocados (ultimos 20)"]
    fs = sorted(t.get("files", {}).items(), key=lambda kv: kv[1].get("last_ts", ""), reverse=True)[:20]
    L += ["- %s" % p for p, _ in fs] or ["- ninguno"]
    C.atomic_write(os.path.join(sd, "AUTOBACKUP.md"), C.sanear("\n".join(L) + "\n"))
    ses = lg["sessions"].setdefault(sid, {})
    ses["autobackup"] = C.now_iso()
    C.save_ledger(root, lg)
    return restr


def pre_compact(d):
    import sa_common as C
    import sa_extract as X
    trigger = d.get("trigger", "manual")
    ci = d.get("custom_instructions") or ""
    tr = d.get("transcript_path")
    cwd = d.get("cwd") or os.getcwd()
    if not tr or not os.path.isfile(tr):
        return 0
    root = C.project_root(cwd)
    sid = os.path.splitext(os.path.basename(tr))[0]
    lg = C.load_ledger(root)
    ses = lg["sessions"].get(sid, {})
    stamp = ses.get("audit_stamp")
    vigente = False
    if stamp and stamp.get("safe"):
        try:
            vigente = X.fingerprint(tr) == stamp.get("fp")
        except Exception:
            vigente = False
    directo = bool(DIRECTO_RE.search(ci))
    if trigger == "manual" and not vigente and not directo:
        print("[session-audit] Compactación manual detenida: la sesión no tiene una auditoría vigente "
              "(o hubo cambios desde la última). La sesión queda intacta. Elige UNA opción:\n"
              "  1) Auditar y compactar: escribe /session-audit; cuando informe 'SEGURO /compact y /clear: SI', escribe /compact.\n"
              "  2) Compactar sin auditoría: escribe exactamente  /compact directo  (la palabra 'directo' es obligatoria; "
              "'/compact si' u otra palabra vuelve a bloquear).\n"
              "  3) Cancelar: no hagas nada.", file=sys.stderr)
        return 2
    estado = _respaldo(C, X, root, sid, tr)
    if directo and trigger == "manual" and not vigente:
        ses = lg["sessions"].setdefault(sid, {})
        ses["compactacion_directa"] = C.now_iso()
        C.save_ledger(root, lg)
    restr = estado if isinstance(estado, list) else []
    if os.path.isfile(os.path.join(C.state_dir(root), "HANDOFF.md")) or trigger == "auto" or restr:
        print("Al resumir, conserva: requerimientos pendientes, decisiones, rutas de archivos modificados y la ruta "
              "%s/.claude/session-audit/ (HANDOFF.md y AUTOBACKUP.md)." % C.norm(root))
        if restr:
            print("Conserva literalmente estas restricciones del usuario, siguen vigentes: " + " | ".join(restr))
    return 0


def session_start(d):
    import sa_common as C
    cwd = d.get("cwd") or os.getcwd()
    root = C.project_root(cwd)
    hp = os.path.join(root, C.STATE_SUBDIR, "HANDOFF.md")
    ab = os.path.join(root, C.STATE_SUBDIR, "AUTOBACKUP.md")
    src = d.get("source", "")
    partes = []
    if os.path.isfile(hp) and time.time() - os.path.getmtime(hp) < 30 * 86400:
        lg = C.load_ledger(root)
        n = sum(1 for r in C.activos(lg) if r["estado"] != "demostrado")
        if n or src == "compact":
            partes.append("HANDOFF de /session-audit con %d %s sin demostrar: leer %s antes de continuar." % (n, "requerimiento" if n == 1 else "requerimientos", C.norm(hp)))
    if src == "compact" and os.path.isfile(ab) and time.time() - os.path.getmtime(ab) < 600:
        partes.append("Respaldo previo a la compactación: %s." % C.norm(ab))
        try:
            m = re.search(r"## Restricciones del usuario en esta sesion \(literales\)\n(.*?)(?:\n## |\Z)", open(ab, encoding="utf-8").read(), re.S)
            rs = [l[2:] for l in (m.group(1).split("\n") if m else []) if l.startswith("- ") and "ninguna detectada" not in l]
            if rs:
                partes.append("Restricciones del usuario que siguen vigentes tras compactar (literales): " + " | ".join(rs[:8]))
        except OSError:
            pass
    # encargos de larga duracion ligados a esta carpeta: sobreviven a sesiones y compactaciones
    for eroot, e in _encargos_de(C, cwd):
        try:
            abiertos, ejec, tot = _abiertos_ejecutables(C, eroot)
        except Exception:
            continue
        if abiertos:
            est = os.path.join(eroot, "ESTADO.md")
            partes.append("ENCARGO ACTIVO '%s': %d de %d requerimientos sin demostrar. Solo si esta sesion es para continuarlo: "
                          "leer %s y retomar con el siguiente ejecutable, sin repetir lo ya validado. Si el pedido es otro, ignorar este aviso." % (
                              e.get("titulo", "")[:70], len(abiertos), tot,
                              C.norm(est if os.path.isfile(est) else os.path.join(eroot, C.STATE_SUBDIR, "HANDOFF.md"))))
    if partes:
        _emit_ctx("SessionStart", " ".join(partes))
    return 0


# ---------------- control de cierre (evento Stop) ----------------
# Contrato verificado en la guia oficial de hooks (2026-11-30): el JSON trae stop_hook_active y
# last_assistant_message; {"decision": "block", "reason": ...} devuelve el motivo a Claude para que siga;
# Claude Code anula el hook tras 8 bloqueos seguidos. Aqui: como maximo 3 bloqueos por sesion y nunca
# dos veces por el mismo estado.
CIERRE_RE = re.compile(
    r"(?i)\b(listo|lista|terminad[oa]s?|completad[oa]s?|implementad[oa]s?|finalizad[oa]s?|hecho|corregid[oa]s?|"
    r"arreglad[oa]s?|solucionad[oa]s?|resuelt[oa]s?|ya funciona|funciona correctamente|"
    r"queda(n)? (operativ|funcionand|list)\w*|done|fixed|implemented|completed)\b")
CIERRE_TOTAL_RE = re.compile(
    r"(?i)(encargo|trabajo|tarea|todo)[^.\n]{0,40}\b(terminad[oa]|completad[oa]|finalizad[oa]|cerrad[oa]|concluid[oa])\b|"
    r"\b100([.,]0+)?\s?%|\bhe terminado\b|\bcumplimiento (total|integral|completo)\b")
NEG_RE = re.compile(r"(?i)\b(no|sin|falta|faltan|aun|aún|todavia|todavía|pendiente|pendientes|parcial)\b")
CODE_EXT = re.compile(r"(?i)\.(py|sh|ps1|psm1|bat|cmd|js|jsx|ts|tsx|mjs|go|rs|java|cs|php|rb|sql|html|css|json|ya?ml|toml|tf)$")
TRIVIAL_CMD = re.compile(r"^\s*(ls|dir|cat|head|tail|echo|pwd|cd|wc|grep|rg|find|git\s+(status|diff|log|show)|type|sed -n)\b")
MAX_GATES = 3


def _afirma(rx, texto):
    """True si el texto afirma cierre: hay coincidencia y la frase que la contiene no esta negada."""
    for m in rx.finditer(texto):
        ini = max(texto.rfind(".", 0, m.start()), texto.rfind("\n", 0, m.start())) + 1
        if not NEG_RE.search(texto[ini:m.end()]):
            return True
    return False


def _gate_state(sid):
    d = os.path.join(os.path.expanduser("~"), ".claude", "state", "stop_gate")
    os.makedirs(d, exist_ok=True)
    return os.path.join(d, re.sub(r"[^A-Za-z0-9_-]", "", sid or "sin")[:64] + ".json")


def _same_tree(a, b):
    try:
        a = os.path.realpath(a).lower().rstrip("\\/")
        b = os.path.realpath(b).lower().rstrip("\\/")
        return a == b or a.startswith(b + os.sep)
    except OSError:
        return False


def _encargos_de(C, cwd):
    """Encargos activos que corresponden a esta carpeta de trabajo (por su raiz o por su origen)."""
    out = []
    for root, e in C.encargos().items():
        if not os.path.isdir(root):
            continue
        if _same_tree(cwd, root) or (e.get("origen") and _same_tree(cwd, e["origen"])):
            out.append((root, e))
    return out


def _abiertos_ejecutables(C, root):
    lg = C.load_ledger(root)
    reqs = {r["id"]: r for r in lg["requirements"]}
    ab = [r for r in C.activos(lg) if r["estado"] not in ("demostrado", "bloqueado")]
    ej = [r for r in ab if not [x for x in r.get("deps", []) if x in reqs and reqs[x]["estado"] != "demostrado"
                                and reqs[x].get("vida", "vigente") in C.ACTIVE_LIFE]]
    return ab, ej, len(C.activos(lg))


def stop_gate(d):
    import sa_common as C
    import sa_extract as X
    if d.get("stop_hook_active") or d.get("agent_id"):
        return 0
    msg = d.get("last_assistant_message") or ""
    tr = d.get("transcript_path")
    sid = d.get("session_id") or (os.path.splitext(os.path.basename(tr))[0] if tr else "")
    cwd = d.get("cwd") or os.getcwd()
    if not msg or not (CIERRE_RE.search(msg) or CIERRE_TOTAL_RE.search(msg)):
        return 0
    sp = _gate_state(sid)
    st = C.load_json(sp, {})
    if st.get("n", 0) >= MAX_GATES:
        return 0
    motivo = None
    # A) encargo activo con requerimientos abiertos y un mensaje que declara cierre total
    if _afirma(CIERRE_TOTAL_RE, msg) and tr and os.path.isfile(tr):
        tocados = None
        for root, e in _encargos_de(C, cwd):
            if tocados is None:
                tocados = [p for p in X.parse(tr)[1]["files"]]
            # una sesion ajena al encargo (no escribio nada dentro de su carpeta) no se interrumpe
            if not any(_same_tree(p, root) for p in tocados):
                continue
            ab, ej, tot = _abiertos_ejecutables(C, root)
            clave = "enc:%s:%d" % (C.norm(root), len(ab))
            if ab and st.get("ultimo") != clave:
                motivo = ("[control de cierre] El encargo '%s' tiene %d de %d requerimientos sin demostrar (%d ejecutables ahora: %s). "
                          "No lo declares terminado: continua con el siguiente ejecutable "
                          "(`python -I %s/sa_ledger.py --cwd \"%s\" siguiente`) o registra el bloqueo real con sus seis campos. "
                          "Si solo informabas un avance, reescribe el cierre sin afirmar que esta completo." % (
                              e.get("titulo", "")[:60], len(ab), tot, len(ej), ",".join(r["id"] for r in ej[:6]),
                              C.norm(SKILL), C.norm(root)))
                st["ultimo"] = clave
                break
    # B) codigo editado y declarado listo sin haber ejecutado nada despues del ultimo cambio
    if not motivo and tr and os.path.isfile(tr) and _afirma(CIERRE_RE, msg):
        _, touched, _ = X.parse(tr)
        cod = {p: e for p, e in touched["files"].items()
               if CODE_EXT.search(p) and "/.claude/session-audit/" not in p and e.get("last_ts")}
        if cod:
            ult_ed = max(e["last_ts"] for e in cod.values())
            # un comando compuesto (cd X && python prueba.py) cuenta si alguno de sus segmentos no es trivial
            ejec = [c for c in touched["commands"] if c.get("ts", "") > ult_ed and any(
                s.strip() and not TRIVIAL_CMD.search(s) for s in re.split(r"&&|\|\||;|\|", c.get("cmd", "")))]
            clave = "cod:%s" % ult_ed
            if not ejec and st.get("ultimo") != clave:
                sin = sorted(cod, key=lambda p: cod[p]["last_ts"], reverse=True)[:4]
                motivo = ("[control de cierre] Declaras el trabajo listo, pero despues del ultimo cambio de codigo (%s) no se ejecuto "
                          "ninguna comprobacion. Antes de cerrar: ejecuta la prueba minima real (tabla de /session-audit verificar) "
                          "y muestra su salida; si aqui no se puede ejecutar, dilo como NO VERIFICADO con el motivo. "
                          "Excepcion: no ejecutes un generador que sobrescriba un documento que el usuario pudo editar a mano "
                          "(DOCX, PPTX, XLSX, PDF): pruebalo sobre una copia o solo compilalo. "
                          "No respondas solo con texto." % ", ".join(os.path.basename(p) for p in sin))
                st["ultimo"] = clave
    if not motivo:
        return 0
    st["n"] = st.get("n", 0) + 1
    st["ts"] = C.now_iso()
    C.save_json(sp, st)
    try:  # el estado por sesion no se acumula: se borran los de mas de 30 dias
        d = os.path.dirname(sp)
        for f in os.listdir(d):
            q = os.path.join(d, f)
            if time.time() - os.path.getmtime(q) > 30 * 86400:
                os.remove(q)
    except OSError:
        pass
    print(json.dumps({"decision": "block", "reason": motivo}, ensure_ascii=False))
    return 0


def main():
    for st in (sys.stdout, sys.stderr, sys.stdin):
        try:
            st.reconfigure(encoding="utf-8", errors="replace")
        except Exception:
            pass
    try:
        d = json.load(sys.stdin)
        ev = d.get("hook_event_name")
        if ev == "PreCompact":
            return pre_compact(d)
        if ev == "SessionStart":
            return session_start(d)
        if ev == "Stop":
            return stop_gate(d)
    except Exception as e:  # noqa: BLE001  un fallo propio nunca bloquea
        print("[session-audit hook] error ignorado: %s" % e, file=sys.stderr)
    return 0


if __name__ == "__main__":
    sys.exit(main())
