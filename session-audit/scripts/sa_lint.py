#!/usr/bin/env python3
"""sa_lint.py - verificador determinista de la integridad del ledger (sin LLM).

Comprueba la consistencia del REGISTRO; no reemplaza a sa_verify.py, que comprueba la
implementacion real re-ejecutando la evidencia. Ambas cosas deben pasar.

Detecta (codigo entre corchetes):
  [RESP]   requerimiento vigente sin responsable
  [CRIT]   requerimiento vigente sin criterio de aceptacion
  [EVID]   "demostrado" sin evidencia, o con evidencia que no paso en la ultima verificacion
  [ARCH]   evidencia que apunta a un archivo inexistente
  [DEP]    dependencia inexistente, o requerimiento demostrado con una dependencia sin demostrar
  [OBSOL]  validacion obsoleta: el archivo cambio despues de la ultima verificacion
  [DELEG]  tarea delegada sin cerrar, con entregable inexistente, vinculada a un requerimiento inexistente,
           o dos delegaciones abiertas que escriben el mismo entregable (conflicto de escritura)
  [BLOQ]   bloqueo sin tipo o sin razon
  [NA]     exclusion "no_aplica" sin justificacion
  [FUENTE] la fuente de verdad cambio (sha256 distinto) o ya no existe
  [COBERT] bloque o seccion de la fuente sin ningun requerimiento que lo cubra
  [CIERRE] declaracion de cierre o de 100 % incompatible con el estado real
  [SINPRUEBA] (aviso) archivo de codigo tocado en la sesion despues de la ultima verificacion

Uso: sa_lint.py [--cwd D] [--json] [--estricto]
     --estricto: los requerimientos pendientes o fallidos sin bloqueo tambien cuentan como problema, igual que
                 un bloqueo sin sus seis campos, los cambios de codigo sin verificacion posterior y la falta de
                 responsable o criterio en requerimientos antiguos.
     Tambien se vigilan RESUMEN*.md e INFORME*.md de la carpeta raiz del ledger ([CIERRE]).
Salida: exit 0 sin problemas, 1 con problemas.
"""
import argparse
import json
import os
import re
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import sa_common as C  # noqa: E402

TIPOS_ARCHIVO = {"file_exists", "file_contains", "file_not_contains", "no_placeholders", "json_valid",
                 "py_compile", "sh_syntax", "no_dash", "file_sha"}
CIEN_RE = re.compile(r"(?i)\b100([.,]0+)?\s?%|\bcumplimiento (total|integral|completo)\b|\btodo (esta )?(cumplido|completado)\b")
RUTA_RE = re.compile(r"[A-Za-z]:/[^\s\"'|]+")


# archivos que Claude Code reescribe a cada sesion: su fecha no indica que la evidencia quedo obsoleta
VOLATILES = {".claude.json"}

def _ts(s):
    try:
        return time.mktime(time.strptime(s[:19], "%Y-%m-%dT%H:%M:%S"))
    except (ValueError, TypeError):
        return None


def lint(root, estricto=False):
    lg = C.load_ledger(root)
    probs, avisos = [], []
    reqs = {r["id"]: r for r in lg["requirements"]}
    act = C.activos(lg)

    for r in act:
        rid = r["id"]
        # un requerimiento creado antes de la v2 (sin el campo "responsable") solo genera aviso
        dest = probs if "responsable" in r else avisos
        if not (r.get("responsable") or "").strip():
            dest.append("[RESP] %s sin responsable" % rid)
        if not (r.get("criterio") or "").strip():
            dest.append("[CRIT] %s sin criterio de aceptacion" % rid)
        evs = r.get("evidencia", [])
        if r.get("estado") == "demostrado":
            if not evs:
                probs.append("[EVID] %s demostrado sin evidencia" % rid)
            elif not all(e.get("ultimo", {}).get("ok") for e in evs):
                probs.append("[EVID] %s demostrado con evidencia sin verificar o fallida" % rid)
        for e in evs:
            p = e.get("path")
            if e["tipo"] in TIPOS_ARCHIVO and p and not os.path.exists(p):
                probs.append("[ARCH] %s evidencia %s apunta a un archivo inexistente: %s" % (rid, e["tipo"], C.norm(p)))
            ult = e.get("ultimo") or {}
            t_ult = _ts(ult.get("ts", ""))
            if ult.get("ok") and t_ult:
                rutas = [p] if p else RUTA_RE.findall(e.get("cmd", ""))
                for q in rutas:
                    if q and os.path.basename(q) not in VOLATILES and os.path.isfile(q) and os.path.getmtime(q) > t_ult + 2:
                        probs.append("[OBSOL] %s validacion anterior al ultimo cambio de %s (re-ejecutar sa_verify)" % (
                            rid, C.norm(q)))
                        break
        for d in r.get("deps", []):
            if d not in reqs:
                probs.append("[DEP] %s depende de %s, que no existe" % (rid, d))
            elif r.get("estado") == "demostrado" and reqs[d].get("vida", "vigente") in C.ACTIVE_LIFE \
                    and reqs[d].get("estado") != "demostrado":
                probs.append("[DEP] %s esta demostrado pero su dependencia %s no (%s)" % (rid, d, C.etiqueta(reqs[d])))
        if r.get("estado") == "bloqueado":
            b = r.get("bloqueo") or {}
            if not b.get("tipo") or not (b.get("razon") or "").strip():
                probs.append("[BLOQ] %s bloqueado sin tipo o sin razon documentada" % rid)
            elif "responsable" in r and not all(b.get(k) for k in ("evidencia", "alternativas", "impacto", "condicion")):
                avisos.append("[BLOQ] %s bloqueo sin evidencia, alternativas, impacto o condicion de salida" % rid)
        elif r.get("estado") in ("pendiente", "fallido"):
            (probs if estricto else avisos).append("[ABIERTO] %s %s sin bloqueo registrado" % (rid, C.etiqueta(r)))

    for r in lg["requirements"]:
        if r.get("vida") == "no_aplica" and not (r.get("ciclo_razon") or "").strip():
            probs.append("[NA] %s marcado no_aplica sin justificacion" % r["id"])

    # delegaciones
    for d in lg.get("delegations", []):
        for rid in d.get("reqs", []):
            if rid not in reqs:
                probs.append("[DELEG] %s vinculada a %s, que no existe" % (d["id"], rid))
        if d.get("estado") == "abierta":
            probs.append("[DELEG] %s (%s) sin cerrar: resultado no integrado" % (d["id"], d.get("agente", "?")))
        if d.get("estado") == "integrado" and d.get("entregable") and not os.path.exists(d["entregable"]):
            probs.append("[DELEG] %s integrada pero su entregable no existe: %s" % (d["id"], d["entregable"]))
        if d.get("estado") in ("abierta", "fallido", "abandonado"):
            for rid in d.get("reqs", []):
                r = reqs.get(rid)
                if r and r.get("estado") == "demostrado" and d.get("estado") != "abierta":
                    avisos.append("[DELEG] %s %s; %s figura demostrado: confirmar que no dependia de ella" % (
                        d["id"], d["estado"], rid))
                if r and r.get("estado") == "demostrado" and d.get("estado") == "abierta":
                    probs.append("[DELEG] %s demostrado con la delegacion %s aun abierta" % (rid, d["id"]))

    # conflicto de escritura: dos delegaciones abiertas con el mismo entregable
    vistos = {}
    for d in lg.get("delegations", []):
        e = (d.get("entregable") or "").lower()
        if e and d.get("estado") == "abierta":
            if e in vistos:
                probs.append("[DELEG] %s y %s estan abiertas y escriben el mismo entregable: %s" % (vistos[e], d["id"], d["entregable"]))
            vistos[e] = d["id"]

    # fuente de verdad y cobertura
    f = lg["meta"].get("fuente")
    if f:
        if not os.path.isfile(f["path"]):
            probs.append("[FUENTE] no existe %s" % f["path"])
        elif C.sha256_file(f["path"]) != f.get("sha256"):
            probs.append("[FUENTE] %s cambio desde que se fijo (sha256 distinto)" % f["path"])
        if f.get("bloques"):
            bl = C.load_json(f["bloques"], None)
            if bl is None:
                probs.append("[FUENTE] no se puede leer %s" % f["bloques"])
            else:
                # cubren los vigentes y los no_aplica justificados; un cancelado no cubre nada
                cubiertos, secciones = set(), set()
                for r in lg["requirements"]:
                    if r.get("vida", "vigente") in C.ACTIVE_LIFE or r.get("vida") == "no_aplica":
                        cubiertos.update(r.get("bloques", []))
                ids = {b["id"] for b in bl}
                for r in lg["requirements"]:
                    for b in r.get("bloques", []):
                        if b not in ids:
                            probs.append("[COBERT] %s referencia el bloque %s, que no existe en la fuente" % (r["id"], b))
                sin = [b for b in bl if b["id"] not in cubiertos]
                for b in sin[:40]:
                    probs.append("[COBERT] bloque %s (seccion %s, L%d-%d) sin requerimiento: %s" % (
                        b["id"], b["seccion"], b["l1"], b["l2"], b["texto"][:70].replace("\n", " ")))
                if len(sin) > 40:
                    probs.append("[COBERT] ... y %d bloques mas sin cubrir" % (len(sin) - 40))
                for b in bl:
                    if b["id"] in cubiertos:
                        secciones.add(b["seccion"])
                for s in sorted({b["seccion"] for b in bl} - secciones):
                    probs.append("[COBERT] seccion %s completa sin cobertura" % s)

    # declaraciones de cierre incompatibles con el estado real
    pct, ok, tot = C.porcentaje(lg)
    if tot and ok < tot:
        import glob as _glob
        docs = [os.path.join(C.state_dir(root), "HANDOFF.md")] + list(lg["meta"].get("informes", []))
        docs += _glob.glob(os.path.join(root, "RESUMEN*.md")) + _glob.glob(os.path.join(root, "INFORME*.md"))
        for p in docs:
            if os.path.isfile(p):
                txt = open(p, encoding="utf-8", errors="replace").read()
                for m in CIEN_RE.finditer(txt):
                    ctx = txt[max(0, m.start() - 60):m.end() + 20].replace("\n", " ")
                    if re.search(r"(?i)\bno\b|sin |nunca|mientras|antes de|si (el|todo)", ctx):
                        continue  # frases como "no declarar 100 %" no son una declaracion de cierre
                    probs.append("[CIERRE] %s declara cumplimiento total con %d de %d demostrados: '%s'" % (
                        C.norm(p), ok, tot, ctx.strip()[:110]))
                    break
    if lg["meta"].get("cerrado") and tot and ok < tot:
        probs.append("[CIERRE] el ledger esta marcado como cerrado con %d de %d demostrados" % (ok, tot))

    # cambios de codigo posteriores a la ultima verificacion (aviso)
    t_ver = _ts((lg["meta"].get("ultima_verificacion") or {}).get("ts", ""))
    sd = C.state_dir(root)
    if t_ver:
        for sid in lg.get("sessions", {}):
            t = C.load_json(os.path.join(sd, "digest", "touched-%s.json" % sid), {})
            for p in t.get("files", {}):
                if re.search(r"(?i)\.(py|sh|ps1|js|ts|json)$", p) and "/.claude/session-audit/" not in p \
                        and os.path.isfile(p) and os.path.getmtime(p) > t_ver + 2:
                    avisos.append("[SINPRUEBA] %s cambio despues de la ultima verificacion" % p)
    if estricto:  # en modo estricto, bloqueo incompleto y cambios sin pruebas dejan de ser avisos
        prom = [v for v in avisos if v.startswith(("[BLOQ]", "[SINPRUEBA]", "[RESP]", "[CRIT]"))]
        probs += prom
        avisos = [v for v in avisos if v not in prom]
    return {"problemas": probs, "avisos": sorted(set(avisos)), "pct": pct, "ok": ok, "total": tot,
            "no_aplica": [r["id"] for r in lg["requirements"] if r.get("vida") == "no_aplica"]}


def main():
    C.utf8_stdout()
    ap = argparse.ArgumentParser()
    ap.add_argument("--cwd")
    ap.add_argument("--json", action="store_true")
    ap.add_argument("--estricto", action="store_true")
    a = ap.parse_args()
    _, root, _ = C.resolve_ctx(a.cwd)
    res = lint(root, a.estricto)
    if a.json:
        print(json.dumps(res, ensure_ascii=False))
    else:
        for p in res["problemas"]:
            print("PROBLEMA " + p)
        for v in res["avisos"][:60]:
            print("AVISO " + v)
        print("lint: problemas=%d avisos=%d cumplimiento_demostrado=%.1f%% (%d/%d) exclusiones=%d" % (
            len(res["problemas"]), len(res["avisos"]), res["pct"], res["ok"], res["total"], len(res["no_aplica"])))
    return 1 if res["problemas"] else 0


if __name__ == "__main__":
    sys.exit(main())
