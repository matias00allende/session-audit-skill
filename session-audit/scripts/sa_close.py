#!/usr/bin/env python3
"""sa_close.py - persistencia y control de cierre de session-audit.

  handoff   genera HANDOFF.md + AUDIT-<fecha>-<sid8>.md, actualiza el bloque CONTEXT de wip.md
            y registra el sello de auditoria (audit-stamp.json) que usa el hook PreCompact.
  check     control de cierre: consistencia, recuperabilidad, secretos, docs; imprime SALIDA FINAL.
  recover   simula una sesion nueva: lee SOLO HANDOFF.md + ledger y valida que alcance para continuar.

Uso: sa_close.py handoff|check|recover [--cwd D] [--json]
"""
import argparse
import glob
import json
import os
import re
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import sa_common as C  # noqa: E402

SECCIONES = ["Objetivo", "Estado", "Abiertos", "Bloqueos", "Decisiones", "Conocimiento", "Archivos clave",
             "Como verificar", "Proximo paso"]
CTX_RE = re.compile(r"<!-- CONTEXT -->(.*?)<!-- /CONTEXT -->", re.S)
DOC_RE = re.compile(r"(?i)(readme|changelog|docs[/\\]|knowledge|\.md$)")
CODE_RE = re.compile(r"(?i)\.(py|sh|ps1|js|ts|json|ya?ml|toml|cfg|ini|bat|css|html)$")


def _sid_actual(a):
    cwd, root, tr = C.resolve_ctx(a.cwd, getattr(a, "session", None))
    sid = os.path.splitext(os.path.basename(tr))[0] if tr else "sin-sesion"
    return cwd, root, tr, sid


def _touched(root, sid):
    return C.load_json(os.path.join(C.state_dir(root), "digest", "touched-%s.json" % sid), {})


def _fmt_req(r):
    ev = ", ".join(e["tipo"] for e in r["evidencia"]) or "sin evidencia"
    return "- %s [%s] %s (origen %s; evidencia: %s)" % (r["id"], C.etiqueta(r), r["texto"].replace("\n", " ")[:160],
                                                       r["origen"].get("prompt", "?"), ev)


def construir_handoff(root, lg, sid, tr):
    pct, ok, tot = C.porcentaje(lg)
    act = C.activos(lg)
    abiertos = [r for r in act if r["estado"] not in ("demostrado", "bloqueado")]
    bloq = [r for r in act if r["estado"] == "bloqueado"]
    t = _touched(root, sid)
    verif = []
    for r in act:
        for e in r["evidencia"]:
            if e["tipo"] == "cmd" and e["cmd"] not in verif:
                verif.append(e["cmd"])
    L = ["# HANDOFF de sesion (generado por /session-audit - no editar a mano)", "",
         "Proyecto: %s | Sesion: %s | Generado: %s" % (C.norm(root), sid, C.now_iso()), ""]
    L += ["## Objetivo", lg["meta"].get("objetivo") or "(no registrado: completar con `sa_ledger.py note --objetivo`)", ""]
    L += ["## Estado", "Cumplimiento demostrado: %.1f%% (%d de %d requerimientos vigentes)." % (pct, ok, tot),
          "Demostrados: %s." % (", ".join(r["id"] for r in act if r["estado"] == "demostrado") or "ninguno"), ""]
    na = [r for r in lg["requirements"] if r.get("vida") == "no_aplica"]
    if na:
        L[-1:] = ["Exclusiones justificadas (fuera del denominador): %s." % "; ".join(
            "%s (%s)" % (r["id"], (r.get("ciclo_razon") or "")[:80]) for r in na), ""]
    L += ["## Abiertos"] + ([_fmt_req(r) for r in abiertos] or ["- ninguno"])
    dl = [d for d in lg.get("delegations", []) if d.get("estado") != "integrado"]
    if dl:
        L += ["- Delegaciones sin integrar: %s" % "; ".join("%s (%s)" % (d["id"], d["estado"]) for d in dl)]
    L += [""]
    L += ["## Bloqueos"]
    L += ["- %s (%s): %s" % (r["id"], r["bloqueo"]["tipo"], r["bloqueo"]["razon"]) for r in bloq] or ["- ninguno"]
    L += ["- " + b["texto"] for b in lg["blockers"][-10:]] + [""]
    L += ["## Decisiones"] + (["- %s (%s)" % (d["texto"], d["ts"][:10]) for d in lg["decisions"][-25:]] or ["- ninguna"]) + [""]
    L += ["## Conocimiento"] + (["- " + k["texto"] for k in lg["knowledge"][-25:]] or ["- ninguno"]) + [""]
    L += ["## Archivos clave"]
    fs = sorted(((k, v) for k, v in t.get("files", {}).items() if os.path.exists(k)),
                key=lambda kv: kv[1].get("last_ts", ""), reverse=True)[:25]  # solo archivos que siguen existiendo
    L += ["- %s (%s)" % (p, "/".join(e["ops"])) for p, e in fs] or ["- ninguno"]
    L += [""]
    L += ["## Como verificar", "Re-ejecutar: `python -I \"%s/sa_verify.py\" --cwd \"%s\"`" % (
              C.norm(os.path.dirname(os.path.abspath(__file__))), C.norm(root))]
    L += ["- `%s`" % c for c in verif[:10]] + [""]
    sig = lg["meta"].get("siguiente_paso") or (
        "Resolver %s" % ", ".join(r["id"] for r in abiertos[:5]) if abiertos else "Sin pendientes: revisar bloqueos o cerrar")
    L += ["## Proximo paso", sig, ""]
    L += ["Ledger completo: %s" % C.norm(C.ledger_path(root))]
    return "\n".join(L) + "\n"


def actualizar_wip(root, sid, pct):
    wip = os.path.join(root, ".claude", "wip.md")
    nuevo = ("<!-- CONTEXT -->\n**Cierre session-audit:** %s - sesion %s - cumplimiento demostrado %.1f%%\n"
             "**Siguiente paso:** leer `.claude/session-audit/HANDOFF.md` y retomar desde sus Abiertos.\n<!-- /CONTEXT -->"
             % (C.now_iso()[:16], sid[:8], pct))
    txt = open(wip, encoding="utf-8").read() if os.path.isfile(wip) else "# WIP\n\n"
    m = CTX_RE.search(txt)
    if m:
        previo = m.group(1)
        if "Cierre session-audit" not in previo and "[Sin contexto guardado]" not in previo and previo.strip():
            nuevo = nuevo.replace("<!-- /CONTEXT -->", "**Contexto previo conservado:**" + previo.rstrip() + "\n<!-- /CONTEXT -->")
        txt = txt[:m.start()] + nuevo + txt[m.end():]
    else:
        txt = txt.rstrip() + "\n\n" + nuevo + "\n"
    C.atomic_write(wip, txt)


def cmd_handoff(a):
    cwd, root, tr, sid = _sid_actual(a)
    lg = C.load_ledger(root)
    sd = C.state_dir(root)
    pct, ok, tot = C.porcentaje(lg)
    hand = construir_handoff(root, lg, sid, tr)
    C.atomic_write(os.path.join(sd, "HANDOFF.md"), C.sanear(hand))
    rep = os.path.join(sd, "AUDIT-%s-%s.md" % (time.strftime("%Y%m%d"), sid[:8]))
    C.atomic_write(rep, C.sanear("# Auditoria de sesion %s\n\n%s" % (sid, hand.split("\n", 2)[2])))
    actualizar_wip(root, sid, pct)
    ses = lg["sessions"].setdefault(sid, {})
    ses.setdefault("audits", []).append({"ts": C.now_iso(), "pct": pct})
    ses["audits"] = ses["audits"][-10:]
    C.save_ledger(root, lg)
    print("HANDOFF=%s\nINFORME=%s" % (C.norm(os.path.join(sd, "HANDOFF.md")), C.norm(rep)))
    return 0


def _secciones_ok(txt):
    falt = [s for s in SECCIONES if not re.search(r"^## %s\b" % s, txt, re.M)]
    vacias = []
    for s in SECCIONES:
        m = re.search(r"^## %s\b.*?\n(.*?)(?=^## |\Z)" % s, txt, re.M | re.S)
        if m and not m.group(1).strip():
            vacias.append(s)
    return falt, vacias


def cmd_check(a):
    cwd, root, tr, sid = _sid_actual(a)
    lg = C.load_ledger(root)
    sd = C.state_dir(root)
    probs, avisos = [], []
    pct, ok, tot = C.porcentaje(lg)
    # 1 consistencia: demostrado sin evidencia ok
    for r in C.activos(lg):
        if r["estado"] == "demostrado" and not (r["evidencia"] and all(e.get("ultimo", {}).get("ok") for e in r["evidencia"])):
            probs.append("%s marcado demostrado sin evidencia verificada" % r["id"])
    # 2 todos los prompts revisados
    ses = lg["sessions"].get(sid, {})
    sin_rev = ses.get("prompts", 0) - ses.get("reviewed_upto", 0)
    if sin_rev > 1:  # el propio prompt que invoca la auditoria puede quedar fuera
        probs.append("%d prompts de la sesion sin revisar (reviewed_upto=%s)" % (sin_rev, ses.get("reviewed_upto", 0)))
    # 3 handoff
    hp = os.path.join(sd, "HANDOFF.md")
    if not os.path.isfile(hp):
        probs.append("falta HANDOFF.md (ejecutar handoff)")
    else:
        txt = open(hp, encoding="utf-8").read()
        if os.path.getmtime(hp) < os.path.getmtime(C.ledger_path(root)) - 2:
            probs.append("HANDOFF.md anterior al ledger (regenerar)")
        falt, vac = _secciones_ok(txt)
        if falt or vac:
            probs.append("HANDOFF incompleto: faltan=%s vacias=%s" % (falt, vac))
        if C.contiene_secreto(txt):
            probs.append("HANDOFF contiene un posible secreto")
        if C.DASH_RE.search(txt):
            probs.append("HANDOFF contiene em/en dash")
    # 4 secretos en ledger y digest
    for f in [C.ledger_path(root)] + glob.glob(os.path.join(sd, "digest", "*")) + glob.glob(os.path.join(sd, "AUDIT-*.md")):
        try:
            if C.contiene_secreto(open(f, encoding="utf-8", errors="replace").read()):
                probs.append("posible secreto en %s" % C.norm(f))
        except OSError:
            pass
    # 5 wip.md apunta al handoff
    wip = os.path.join(root, ".claude", "wip.md")
    if not (os.path.isfile(wip) and "HANDOFF.md" in open(wip, encoding="utf-8").read()):
        probs.append("wip.md no referencia HANDOFF.md")
    # 6 documentacion del proyecto (regla: cambios a scripts/config se reflejan en docs)
    t = _touched(root, sid)
    ficheros = [p for p in t.get("files", {}) if p.startswith(C.norm(root) + "/")]
    cod = [p for p in ficheros if CODE_RE.search(p) and "/.claude/session-audit/" not in p]
    docs = [p for p in ficheros if DOC_RE.search(p)]
    if cod and not docs:
        avisos.append("se modificaron %d archivos de codigo/config sin tocar docs del proyecto" % len(cod))
    # 7 requerimientos fallidos/pendientes sin bloqueo
    pend = [r["id"] for r in C.activos(lg) if r["estado"] in ("pendiente", "fallido")]
    if pend:
        avisos.append("sin demostrar y sin bloqueo registrado: %s" % ",".join(pend))
    # 8 integridad del registro (verificador determinista)
    import sa_lint
    li = sa_lint.lint(root)
    probs += li["problemas"]
    avisos += [v for v in li["avisos"] if not v.startswith("[ABIERTO]")]
    seguro = not probs
    if seguro and tr and os.path.isfile(tr):
        import sa_extract as X
        ses2 = lg["sessions"].setdefault(sid, {})
        ses2["audit_stamp"] = {"ts": C.now_iso(), "pct": pct, "safe": True, "fp": X.fingerprint(tr)}
        C.save_ledger(root, lg)
    res = {"pct": pct, "ok": ok, "total": tot, "problemas": probs, "avisos": avisos,
           "seguro_compactar": seguro, "pendientes": pend,
           "bloqueados": [r["id"] for r in C.activos(lg) if r["estado"] == "bloqueado"],
           "handoff": C.norm(hp)}
    if a.json:
        print(json.dumps(res, ensure_ascii=False))
    else:
        print("cumplimiento_demostrado=%.1f%% (%d/%d)" % (pct, ok, tot))
        print("omisiones/pendientes: %s" % (",".join(pend) or "ninguna"))
        print("bloqueos reales: %s" % (",".join(res["bloqueados"]) or "ninguno"))
        print("registros: %s" % C.norm(sd))
        for p in probs:
            print("PROBLEMA: " + p)
        for v in avisos:
            print("AVISO: " + v)
        print("SEGURO /compact y /clear: %s" % ("SI" if seguro else "NO"))
    return 0 if seguro else 1


def cmd_recover(a):
    """Sesion nueva simulada: solo HANDOFF.md y ledger; sin transcripcion ni chat."""
    cwd, root, tr, sid = _sid_actual(a)
    hp = os.path.join(C.state_dir(root), "HANDOFF.md")
    if not os.path.isfile(hp):
        print("RECUPERACION FALLA: no hay HANDOFF.md")
        return 1
    txt = open(hp, encoding="utf-8").read()
    falt, vac = _secciones_ok(txt)
    lg = C.load_ledger(root)
    act = C.activos(lg)
    ids_hand = set(re.findall(r"\bR\d{3}\b", txt))
    ids_abiertos = {r["id"] for r in act if r["estado"] not in ("demostrado",)}
    perdidos = sorted(ids_abiertos - ids_hand - {r["id"] for r in act if r["estado"] == "bloqueado"})
    rutas = re.findall(r"^- ([A-Za-z]:/\S+)", txt, re.M)
    faltan = [p for p in rutas if not os.path.exists(p)]
    sig = re.search(r"^## Proximo paso\n(.+)", txt, re.M)
    ok = not (falt or vac or perdidos) and bool(sig)
    print("recuperacion=%s secciones_faltantes=%s vacias=%s abiertos_no_recuperables=%s rutas_inexistentes=%d" % (
        "OK" if ok else "FALLA", falt, vac, perdidos, len(faltan)))
    if sig:
        print("proximo_paso: " + sig.group(1)[:200])
    return 0 if ok else 1


def main():
    C.utf8_stdout()
    ap = argparse.ArgumentParser()
    ap.add_argument("cmd", choices=["handoff", "check", "recover"])
    ap.add_argument("--cwd")
    ap.add_argument("--session")
    ap.add_argument("--json", action="store_true")
    a = ap.parse_args()
    return {"handoff": cmd_handoff, "check": cmd_check, "recover": cmd_recover}[a.cmd](a)


if __name__ == "__main__":
    sys.exit(main())
