#!/usr/bin/env python3
"""sa_learn.py - registro de mejora continua del entorno (sin LLM).

Ciclo: detectar un problema real -> registrar evidencia y causa -> ver si es aislado o recurrente -> proponer
una mejora proporcional a la capacidad responsable -> probarla -> adoptarla, revertirla o descartarla -> dejar
el aprendizaje. Un problema aislado NO genera regla: solo desde la segunda ocurrencia (en sesiones distintas o
dos veces en la misma) el registro lo marca como recurrente.

Registro: ~/.claude/state/mejora-continua/registro.jsonl (o --registro RUTA). Sin datos personales ni secretos.

  add        --clave SLUG --capacidad NOMBRE --problema T --evidencia T [--causa T] [--sesion SID] [--alcance global|proyecto:X]
  list       [--abiertos]
  recurrentes [--min 2]                 claves con N o mas ocurrencias y sin mejora adoptada
  resolver   --clave SLUG --accion T --prueba T --resultado adoptada|revertida|descartada [--antes T] [--despues T]
Capacidad: la pieza responsable (skill:redactar, hook:validador_de_comandos, regla:CLAUDE.md global, agente:x, herramienta:y).
"""
import argparse
import json
import os
import re
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import sa_common as C  # noqa: E402

DEF = os.path.join(os.path.expanduser("~"), ".claude", "state", "mejora-continua", "registro.jsonl").replace("\\", "/")


def cargar(p):
    out = []
    if os.path.isfile(p):
        with open(p, encoding="utf-8") as f:
            for line in f:
                line = line.strip()
                if line:
                    try:
                        out.append(json.loads(line))
                    except ValueError:
                        pass
    return out


def guardar(p, items):
    C.atomic_write(p, "".join(json.dumps({k: v for k, v in x.items() if k != "_pos"}, ensure_ascii=False) + "\n" for x in items))


def resumen(items):
    """clave -> {n, sesiones, capacidad, estado, ultima}"""
    r = {}
    for pos, x in enumerate(items):
        x["_pos"] = pos
    for x in items:
        if x.get("tipo") == "ocurrencia":
            e = r.setdefault(x["clave"], {"n": 0, "sesiones": set(), "capacidad": x.get("capacidad", ""), "estado": "abierta",
                                          "problema": x.get("problema", ""), "ultima": ""})
            e["n"] += 1
            e["sesiones"].add(x.get("sesion") or "?")
            e["ultima"] = x.get("ts", "")
        elif x.get("tipo") == "resolucion":
            e = r.setdefault(x["clave"], {"n": 0, "sesiones": set(), "capacidad": "", "estado": "abierta", "problema": "", "ultima": ""})
            e["estado"] = x.get("resultado", "abierta")
            e["resuelta_pos"] = x["_pos"]
    # una ocurrencia posterior a una mejora adoptada la reabre: la mejora no basto
    for x in items:
        if x.get("tipo") == "ocurrencia":
            e = r[x["clave"]]
            if e["estado"] == "adoptada" and x["_pos"] > e.get("resuelta_pos", -1):
                e["estado"] = "reabierta"
    return r


def main():
    C.utf8_stdout()
    ap = argparse.ArgumentParser()
    ap.add_argument("--registro", default=DEF)
    sp = ap.add_subparsers(dest="c", required=True)
    s = sp.add_parser("add")
    for k in ("clave", "capacidad", "problema", "evidencia"):
        s.add_argument("--" + k, required=True)
    for k in ("causa", "sesion", "alcance"):
        s.add_argument("--" + k)
    s = sp.add_parser("list"); s.add_argument("--abiertos", action="store_true")
    s = sp.add_parser("recurrentes"); s.add_argument("--min", type=int, default=2)
    s = sp.add_parser("resolver")
    for k in ("clave", "accion", "prueba", "resultado"):
        s.add_argument("--" + k, required=True)
    for k in ("antes", "despues"):
        s.add_argument("--" + k)
    a = ap.parse_args()
    items = cargar(a.registro)

    if a.c == "add":
        clave = re.sub(r"[^a-z0-9-]", "-", a.clave.lower()).strip("-")
        if not clave:
            print("ERROR: --clave vacia")
            return 2
        items.append({"tipo": "ocurrencia", "clave": clave, "capacidad": a.capacidad, "problema": C.sanear(a.problema)[:400],
                      "evidencia": C.sanear(a.evidencia)[:400], "causa": C.sanear(a.causa or "")[:300],
                      "sesion": (a.sesion or "")[:12], "alcance": a.alcance or "global", "ts": C.now_iso()})
        guardar(a.registro, items)
        e = resumen(items)[clave]
        nivel = "RECURRENTE" if e["n"] >= 2 else "aislado"
        print("%s registrada: ocurrencias=%d sesiones=%d -> %s" % (clave, e["n"], len(e["sesiones"]), nivel))
        if e["n"] >= 2 and e["estado"] in ("abierta", "reabierta", "revertida"):
            print("ACCION: proponer una mejora proporcional a %s, probarla de forma aislada y registrarla con 'resolver'." % e["capacidad"])
        else:
            print("Sin accion: un caso aislado no justifica una regla permanente.")
        return 0
    if a.c == "resolver":
        if a.resultado not in ("adoptada", "revertida", "descartada"):
            print("ERROR: --resultado adoptada|revertida|descartada")
            return 2
        r = resumen(items)
        if a.clave not in r:
            print("ERROR: no hay ocurrencias con la clave %s" % a.clave)
            return 2
        if a.resultado == "adoptada" and r[a.clave]["n"] < 2:
            print("ERROR: %s tiene una sola ocurrencia; una regla permanente exige recurrencia (o descartar)." % a.clave)
            return 2
        items.append({"tipo": "resolucion", "clave": a.clave, "accion": C.sanear(a.accion)[:400], "prueba": C.sanear(a.prueba)[:400],
                      "resultado": a.resultado, "antes": a.antes or "", "despues": a.despues or "", "ts": C.now_iso()})
        guardar(a.registro, items)
        print("%s -> %s" % (a.clave, a.resultado))
        return 0
    r = resumen(items)
    if a.c == "recurrentes":
        n = 0
        for k, e in sorted(r.items(), key=lambda kv: -kv[1]["n"]):
            if e["n"] >= a.min and e["estado"] in ("abierta", "reabierta", "revertida"):
                n += 1
                print("%s x%d (%d sesiones) [%s] %s -> %s" % (k, e["n"], len(e["sesiones"]), e["estado"], e["capacidad"], e["problema"][:90]))
        print("recurrentes_sin_mejora=%d" % n)
        return 0
    for k, e in sorted(r.items()):
        if a.abiertos and e["estado"] in ("adoptada", "descartada"):
            continue
        print("%s x%d [%s] %s" % (k, e["n"], e["estado"], e["capacidad"]))
    print("claves=%d ocurrencias=%d" % (len(r), sum(e["n"] for e in r.values())))
    return 0


if __name__ == "__main__":
    sys.exit(main())
