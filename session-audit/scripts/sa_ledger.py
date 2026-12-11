#!/usr/bin/env python3
"""sa_ledger.py - libro de requerimientos (trazabilidad) de session-audit.

El estado "demostrado" NUNCA se escribe a mano: lo calcula sa_verify.py al re-ejecutar
la evidencia. Aqui solo se registran requerimientos, evidencia y ciclo de vida.

Subcomandos (todos aceptan --cwd):
  add            JSON por stdin: [{"text","origin":"P3","criterio","tipo"}]  (dedup por texto)
  ciclo          R003 --vida vigente|modificado|cancelado|reemplazado [--por R007] [--origen P9] [--razon T]
  evidence       R003 --type T [--path P] [--pattern X] [--min N] [--cmd C] [--expect S] [--observado TXT]
  block          R003 --kind herramienta|entorno|usuario --razon T
  unblock        R003
  ratify         R003 --por auditor      (solo para evidencia tipo observed)
  note           --decision T | --conocimiento T | --bloqueo T | --objetivo T | --siguiente T | --reviewed N
  status         [--all]                 tabla compacta y porcentaje
  set            R003 [--criterio T] [--responsable T] [--deps R001,R002]
  start          R003                    marca "en ejecucion"
  fuente         --path PROMPT.md [--bloques bloques.json]   fija la fuente de verdad (sha256) para sa_lint
  deleg          add T-01 --reqs R001,R002 --agente N [--modelo M] [--entregable RUTA]
                 close T-01 --estado integrado|fallido|abandonado [--nota T]  |  list
  siguiente      [-n 5]                  siguiente tarea ejecutable segun dependencias
  parcial        R003 --razon T [--por auditor] | --quitar    el criterio se cumple solo en parte: no cuenta como validado
  block          admite ademas --evidencia --alternativas --impacto --condicion (los seis campos de un bloqueo)
  encargo        --activar "titulo" | --cerrar      ledger de larga duracion visible desde cualquier sesion
En add se aceptan ademas: "responsable" (por defecto "principal"), "deps":["R001"], "seccion", "bloques":["B001"].
"ciclo --vida no_aplica" exige --razon y saca el requerimiento del denominador (se informa aparte).
Tipos de evidencia: file_exists, file_absent, file_contains, file_not_contains, no_placeholders,
  json_valid, py_compile, sh_syntax, no_dash, file_sha, cmd, observed
"""
import argparse
import json
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import sa_common as C  # noqa: E402

TIPOS = {"file_exists", "file_absent", "file_contains", "file_not_contains", "no_placeholders",
         "json_valid", "py_compile", "sh_syntax", "no_dash", "file_sha", "cmd", "observed"}


def _root(a):
    cwd, root, _ = C.resolve_ctx(a.cwd, getattr(a, "session", None))
    return root


def _next_id(lg):
    n = 0
    for r in lg["requirements"]:
        try:
            n = max(n, int(r["id"][1:]))
        except ValueError:
            pass
    return "R%03d" % (n + 1)


def _get(lg, rid):
    for r in lg["requirements"]:
        if r["id"] == rid:
            return r
    print("ERROR: no existe %s" % rid)
    sys.exit(2)


def _sid(root, lg, cwd=None):
    cwd, _, tr = C.resolve_ctx(cwd, None)
    return os.path.splitext(os.path.basename(tr))[0] if tr else "?"


def cmd_add(a):
    root = _root(a)
    lg = C.load_ledger(root)
    items = json.load(sys.stdin)
    if isinstance(items, dict):
        items = [items]
    sid = a.sid or _sid(root, lg, a.cwd)
    existentes = {C.sha1(r["texto"].strip().lower()): r["id"] for r in lg["requirements"]}
    nuevos, dup = [], []
    for it in items:
        txt = (it.get("text") or "").strip()
        if not txt:
            continue
        h = C.sha1(txt.lower())
        if h in existentes:
            dup.append(existentes[h])
            continue
        rid = _next_id(lg)
        lg["requirements"].append({
            "id": rid, "texto": txt, "origen": {"sesion": sid, "prompt": it.get("origin", "?")},
            "tipo": it.get("tipo", "explicito"), "criterio": it.get("criterio", ""),
            "vida": "vigente", "estado": "pendiente", "evidencia": [], "creado": C.now_iso(),
            "responsable": it.get("responsable") or "principal", "deps": list(it.get("deps") or []),
            "seccion": str(it.get("seccion", "")), "bloques": list(it.get("bloques") or [])})
        existentes[h] = rid
        nuevos.append(rid)
    C.save_ledger(root, lg)
    print("agregados=%s duplicados_omitidos=%s" % (",".join(nuevos) or "-", ",".join(dup) or "-"))


def cmd_ciclo(a):
    root = _root(a)
    lg = C.load_ledger(root)
    r = _get(lg, a.id)
    if a.vida == "no_aplica" and not a.razon:
        print("ERROR: no_aplica exige --razon verificable (no sirve para ocultar una limitacion)")
        return 2
    if a.vida in ("cancelado", "reemplazado") and not (a.origen or a.razon):
        print("ERROR: cancelar/reemplazar exige --origen (prompt que lo indica) o --razon")
        return 2
    r["vida"] = a.vida
    if a.por:
        _get(lg, a.por)
        r["reemplazado_por"] = a.por
    r["ciclo_origen"] = a.origen or r.get("ciclo_origen", "")
    if a.razon:
        r["ciclo_razon"] = a.razon
    r["actualizado"] = C.now_iso()
    C.save_ledger(root, lg)
    print("%s -> %s" % (a.id, a.vida))


def cmd_evidence(a):
    if a.type not in TIPOS:
        print("ERROR: tipo invalido. Validos: %s" % ",".join(sorted(TIPOS)))
        return 2
    root = _root(a)
    lg = C.load_ledger(root)
    r = _get(lg, a.id)
    ev = {"tipo": a.type}
    for k in ("path", "pattern", "min", "cmd", "expect", "observado", "sha"):
        v = getattr(a, k, None)
        if v is not None:
            ev[k] = v
    if a.path:
        ev["path"] = C.norm(a.path if os.path.isabs(a.path) else os.path.join(root, a.path))
    if a.type in ("file_exists", "file_absent", "file_contains", "file_not_contains", "no_placeholders",
                  "json_valid", "py_compile", "sh_syntax", "no_dash", "file_sha") and not ev.get("path"):
        print("ERROR: %s exige --path" % a.type)
        return 2
    if a.type in ("file_contains", "file_not_contains") and not ev.get("pattern"):
        print("ERROR: %s exige --pattern" % a.type)
        return 2
    if a.type == "cmd" and not ev.get("cmd"):
        print("ERROR: cmd exige --cmd")
        return 2
    if a.type == "observed" and not ev.get("observado"):
        print("ERROR: observed exige --observado (salida real pegada, max 400 car)")
        return 2
    if a.type == "observed":
        ev["observado"] = ev["observado"][:400]
        ev["ts"] = C.now_iso()
        ev["ratificado"] = False
    if a.type == "file_sha":
        ev["sha"] = ev.get("sha") or C.sha256_file(ev["path"])
    if any({k: v for k, v in e.items() if k != "ultimo"} == ev for e in r["evidencia"]):
        print("evidencia ya registrada (idempotente)")
        return 0
    r["evidencia"].append(ev)
    if r["estado"] == "demostrado":
        r["estado"] = "pendiente"  # nueva evidencia exige re-verificar
    C.save_ledger(root, lg)
    print("%s +evidencia %s (total %d); ejecutar sa_verify.py" % (a.id, a.type, len(r["evidencia"])))


def cmd_block(a):
    root = _root(a)
    lg = C.load_ledger(root)
    r = _get(lg, a.id)
    r["bloqueo"] = {"tipo": a.kind, "razon": a.razon, "ts": C.now_iso()}
    for k in ("evidencia", "alternativas", "impacto", "condicion"):
        v = getattr(a, k, None)
        if v:
            r["bloqueo"][k] = v
    r["estado"] = "bloqueado"
    C.save_ledger(root, lg)
    print("%s bloqueado (%s)" % (a.id, a.kind))


def cmd_unblock(a):
    root = _root(a)
    lg = C.load_ledger(root)
    r = _get(lg, a.id)
    r.pop("bloqueo", None)
    r["estado"] = "pendiente"
    C.save_ledger(root, lg)
    print("%s desbloqueado; re-verificar" % a.id)


def cmd_ratify(a):
    root = _root(a)
    lg = C.load_ledger(root)
    r = _get(lg, a.id)
    n = 0
    for ev in r["evidencia"]:
        if ev["tipo"] == "observed" and not ev.get("ratificado"):
            ev["ratificado"] = True
            ev["ratificado_por"] = a.por
            n += 1
    C.save_ledger(root, lg)
    print("%s evidencias observed ratificadas=%d" % (a.id, n))


def cmd_note(a):
    root = _root(a)
    lg = C.load_ledger(root)
    sid = _sid(root, lg, a.cwd)
    ts = C.now_iso()
    if a.decision:
        d = {"texto": a.decision, "ts": ts, "sesion": sid}
        if d["texto"] not in [x["texto"] for x in lg["decisions"]]:
            lg["decisions"].append(d)
    if a.conocimiento:
        if a.conocimiento not in [x["texto"] for x in lg["knowledge"]]:
            lg["knowledge"].append({"texto": a.conocimiento, "ts": ts, "sesion": sid})
    if a.bloqueo:
        if a.bloqueo not in [x["texto"] for x in lg["blockers"]]:
            lg["blockers"].append({"texto": a.bloqueo, "ts": ts, "sesion": sid})
    if a.objetivo:
        lg["meta"]["objetivo"] = a.objetivo
    if a.siguiente:
        lg["meta"]["siguiente_paso"] = a.siguiente
    if a.reviewed is not None:
        lg["sessions"].setdefault(sid, {})["reviewed_upto"] = a.reviewed
    C.save_ledger(root, lg)
    print("ok")


def cmd_set(a):
    root = _root(a)
    lg = C.load_ledger(root)
    r = _get(lg, a.id)
    if a.criterio is not None:
        r["criterio"] = a.criterio
    if a.responsable is not None:
        r["responsable"] = a.responsable
    if a.deps is not None:
        deps = [x for x in a.deps.split(",") if x]
        for d in deps:
            _get(lg, d)
        r["deps"] = deps
    r["actualizado"] = C.now_iso()
    C.save_ledger(root, lg)
    print("%s actualizado" % a.id)


def cmd_start(a):
    root = _root(a)
    lg = C.load_ledger(root)
    r = _get(lg, a.id)
    r["en_curso"] = True
    r["actualizado"] = C.now_iso()
    C.save_ledger(root, lg)
    print("%s en ejecucion" % a.id)


def cmd_fuente(a):
    root = _root(a)
    lg = C.load_ledger(root)
    p = C.norm(os.path.abspath(a.path))
    if not os.path.isfile(p):
        print("ERROR: no existe %s" % p)
        return 2
    f = {"path": p, "sha256": C.sha256_file(p), "ts": C.now_iso()}
    if a.bloques:
        b = C.norm(os.path.abspath(a.bloques))
        if not os.path.isfile(b):
            print("ERROR: no existe %s" % b)
            return 2
        f["bloques"] = b
    lg["meta"]["fuente"] = f
    C.save_ledger(root, lg)
    print("fuente fijada sha256=%s" % f["sha256"])


def cmd_deleg(a):
    root = _root(a)
    lg = C.load_ledger(root)
    ds = lg.setdefault("delegations", [])
    if a.op == "list":
        for d in ds:
            print("%s %-10s %s (%s) reqs=%s entregable=%s" % (
                d["id"], d["estado"], d.get("agente", ""), d.get("modelo", ""),
                ",".join(d.get("reqs", [])), d.get("entregable", "-")))
        return 0
    if not a.id:
        print("ERROR: falta el identificador de la tarea delegada")
        return 2
    cur = next((d for d in ds if d["id"] == a.id), None)
    if a.op == "add":
        reqs = [x for x in (a.reqs or "").split(",") if x]
        if not reqs:
            print("ERROR: toda tarea delegada se vincula a requerimientos concretos (--reqs)")
            return 2
        for r in reqs:
            _get(lg, r)
        if cur is None:
            cur = {"id": a.id, "creado": C.now_iso()}
            ds.append(cur)
        cur.update({"reqs": reqs, "agente": a.agente or "", "modelo": a.modelo or "", "estado": "abierta"})
        if a.entregable:
            cur["entregable"] = C.norm(a.entregable)
    else:
        if cur is None:
            print("ERROR: no existe la delegacion %s" % a.id)
            return 2
        if a.estado not in ("integrado", "fallido", "abandonado"):
            print("ERROR: --estado integrado|fallido|abandonado")
            return 2
        cur["estado"] = a.estado
        cur["cerrado"] = C.now_iso()
        if a.nota:
            cur["nota"] = a.nota
    C.save_ledger(root, lg)
    print("%s %s" % (a.id, cur["estado"]))


def cmd_parcial(a):
    """Marca que el criterio se cumple solo en parte (juicio del auditor o del principal). Con --quitar se retira."""
    root = _root(a)
    lg = C.load_ledger(root)
    r = _get(lg, a.id)
    if a.quitar:
        r.pop("parcial", None)
    else:
        if not a.razon:
            print("ERROR: --razon es obligatoria (que parte no se cumple y por que)")
            return 2
        r["parcial"] = {"razon": a.razon, "por": a.por or "principal", "ts": C.now_iso()}
        if r.get("estado") == "demostrado":
            r["estado"] = "fallido"
    r["actualizado"] = C.now_iso()
    C.save_ledger(root, lg)
    print("%s parcial=%s" % (a.id, "no" if a.quitar else "si"))


def cmd_siguiente(a):
    """Siguiente tarea ejecutable: primer requerimiento abierto, sin bloqueo, con todas sus dependencias demostradas."""
    root = _root(a)
    lg = C.load_ledger(root)
    reqs = {r["id"]: r for r in lg["requirements"]}
    listos, esperando = [], []
    for r in C.activos(lg):
        if r["estado"] in ("demostrado", "bloqueado"):
            continue
        falt = [d for d in r.get("deps", []) if d in reqs and reqs[d].get("vida", "vigente") in C.ACTIVE_LIFE
                and reqs[d]["estado"] != "demostrado"]
        (esperando if falt else listos).append((r, falt))
    listos.sort(key=lambda x: (0 if x[0].get("en_curso") else 1, x[0]["id"]))
    if not listos and not esperando:
        print("siguiente: ninguna (todo demostrado o bloqueado)")
        return 0
    for r, _ in listos[:a.n]:
        print("EJECUTABLE %s [%s] %s" % (r["id"], C.etiqueta(r), " ".join(r["texto"][:110].split())))
    print("ejecutables=%d en_espera_de_dependencias=%d" % (len(listos), len(esperando)))
    if not listos:
        for r, falt in esperando[:a.n]:
            print("ESPERA %s <- %s" % (r["id"], ",".join(falt)))
    return 0


def cmd_encargo(a):
    root = _root(a)
    if a.cerrar:
        C.encargo_set(root, activo=False)
        print("encargo cerrado: %s" % C.norm(root))
    else:
        C.encargo_set(root, a.activar, origen=a.origen)
        print("encargo activo: %s" % C.norm(root))


def cmd_status(a):
    root = _root(a)
    lg = C.load_ledger(root)
    pct, ok, tot = C.porcentaje(lg)
    print("cumplimiento_demostrado=%.1f%% (%d/%d activos)" % (pct, ok, tot))
    na = [r["id"] for r in lg["requirements"] if r.get("vida") == "no_aplica"]
    if na:
        print("exclusiones justificadas (no_aplica): %s" % ",".join(na))
    for r in lg["requirements"]:
        act = r.get("vida", "vigente") in C.ACTIVE_LIFE
        if not a.all and (r["estado"] == "demostrado" or not act):
            continue
        bl = ""
        if r.get("bloqueo"):
            bl = " BLOQUEO[%s]: %s" % (r["bloqueo"]["tipo"], r["bloqueo"]["razon"][:80])
        fail = [e.get("ultimo", {}).get("detalle", "")[:60] for e in r["evidencia"] if e.get("ultimo", {}).get("ok") is False]
        print("%s %-26s %-10s ev=%d %s%s%s" % (r["id"], C.etiqueta(r), r["vida"], len(r["evidencia"]),
                                              r["texto"][:90].replace("\n", " "), bl,
                                              (" FALLA: " + "; ".join(fail)) if fail else ""))


def main():
    C.utf8_stdout()
    ap = argparse.ArgumentParser()
    ap.add_argument("--cwd")
    sp = ap.add_subparsers(dest="c", required=True)
    s = sp.add_parser("add"); s.add_argument("--sid"); s.set_defaults(f=cmd_add)
    s = sp.add_parser("ciclo"); s.add_argument("id"); s.add_argument("--vida", required=True,
        choices=["vigente", "modificado", "cancelado", "reemplazado", "no_aplica"])
    s.add_argument("--por"); s.add_argument("--origen"); s.add_argument("--razon"); s.set_defaults(f=cmd_ciclo)
    s = sp.add_parser("evidence"); s.add_argument("id"); s.add_argument("--type", required=True)
    for k in ("path", "pattern", "cmd", "expect", "observado", "sha"):
        s.add_argument("--" + k)
    s.add_argument("--min", type=int); s.set_defaults(f=cmd_evidence)
    s = sp.add_parser("block"); s.add_argument("id"); s.add_argument("--kind", required=True,
        choices=["herramienta", "entorno", "usuario"]); s.add_argument("--razon", required=True)
    for k in ("evidencia", "alternativas", "impacto", "condicion"):
        s.add_argument("--" + k)
    s.set_defaults(f=cmd_block)
    s = sp.add_parser("unblock"); s.add_argument("id"); s.set_defaults(f=cmd_unblock)
    s = sp.add_parser("ratify"); s.add_argument("id"); s.add_argument("--por", default="auditor"); s.set_defaults(f=cmd_ratify)
    s = sp.add_parser("note")
    for k in ("decision", "conocimiento", "bloqueo", "objetivo", "siguiente"):
        s.add_argument("--" + k)
    s.add_argument("--reviewed", type=int); s.set_defaults(f=cmd_note)
    s = sp.add_parser("status"); s.add_argument("--all", action="store_true"); s.set_defaults(f=cmd_status)
    s = sp.add_parser("set"); s.add_argument("id")
    for k in ("criterio", "responsable", "deps"):
        s.add_argument("--" + k)
    s.set_defaults(f=cmd_set)
    s = sp.add_parser("start"); s.add_argument("id"); s.set_defaults(f=cmd_start)
    s = sp.add_parser("fuente"); s.add_argument("--path", required=True); s.add_argument("--bloques")
    s.set_defaults(f=cmd_fuente)
    s = sp.add_parser("deleg"); s.add_argument("op", choices=["add", "close", "list"]); s.add_argument("id", nargs="?")
    for k in ("reqs", "agente", "modelo", "entregable", "estado", "nota"):
        s.add_argument("--" + k)
    s.set_defaults(f=cmd_deleg)
    s = sp.add_parser("siguiente"); s.add_argument("-n", type=int, default=5); s.set_defaults(f=cmd_siguiente)
    s = sp.add_parser("parcial"); s.add_argument("id"); s.add_argument("--razon"); s.add_argument("--por")
    s.add_argument("--quitar", action="store_true"); s.set_defaults(f=cmd_parcial)
    s = sp.add_parser("encargo"); s.add_argument("--activar"); s.add_argument("--cerrar", action="store_true")
    s.add_argument("--origen", help="carpeta de trabajo desde la que se ejecuta el encargo")
    s.set_defaults(f=cmd_encargo)
    a = ap.parse_args()
    return a.f(a) or 0


if __name__ == "__main__":
    sys.exit(main())
