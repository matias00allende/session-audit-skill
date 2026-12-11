#!/usr/bin/env python3
"""sa_verify.py - re-ejecuta la evidencia del ledger y calcula el estado "demostrado".

Un requerimiento queda "demostrado" solo si tiene >=1 evidencia y TODA su evidencia pasa
en esta ejecucion (observed solo cuenta si fue ratificada por el auditor). Sin evidencia
=> "pendiente". Idempotente. Con --incremental omite evidencia de archivo cuyo sha no cambio.

Uso: sa_verify.py [--cwd D] [--ids R001,R002] [--incremental] [--json]
"""
import argparse
import os
import re
import shlex
import subprocess
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import sa_common as C  # noqa: E402

PLACEHOLDERS = re.compile(r"(?i)\b(TODO|FIXME|XXX|lorem ipsum|PLACEHOLDER|CAMBIAR_ESTO|REEMPLAZAR|dummy data|"
                          r"datos de ejemplo|NotImplemented(Error)?)\b")
# comandos de solo lectura / verificacion permitidos en evidencia tipo cmd
CMD_OK = {"python", "python3", "node", "bash", "grep", "rg", "ls", "cat", "test", "wc", "head", "tail",
          "diff", "cmp", "sha256sum", "jq", "git", "npm", "pytest", "cargo", "tsc", "findstr", "echo"}
GIT_OK = {"status", "diff", "log", "show", "ls-files", "rev-parse", "branch", "cat-file", "check-ignore"}
CMD_DENY = re.compile(r"[;&`]|\$\(|>|<<?|\brm\b|\bmv\b|\bcp\b|\bdel\b|\bchmod\b|\bcurl\b|\bwget\b|\baws\b|"
                      r"\bsudo\b|git\s+(push|commit|reset|checkout|clean|rebase|merge)|npm\s+(install|publish|i\b)|"
                      r"pip\s+install|--force|-rf\b")


def _cmd_permitido(cmd):
    if CMD_DENY.search(cmd):
        return False, "comando con operador o verbo no permitido (solo lectura/verificacion)"
    for seg in cmd.split("|"):
        try:
            toks = shlex.split(seg.strip(), posix=True)
        except ValueError:
            return False, "comando mal formado"
        if not toks:
            return False, "segmento vacio"
        prog = os.path.basename(toks[0]).lower().replace(".exe", "")
        if prog not in CMD_OK:
            return False, "programa no permitido: %s" % prog
        if prog == "git" and (len(toks) < 2 or toks[1] not in GIT_OK):
            return False, "git solo lectura"
        if prog == "npm" and (len(toks) < 2 or toks[1] not in ("test", "run", "view", "ls")):
            return False, "npm solo test/run/view/ls"
    return True, ""


def _leer(path):
    with open(path, encoding="utf-8", errors="replace") as f:
        return f.read()


_MEMO = {}  # un cmd identico se ejecuta una sola vez por corrida de sa_verify


def check(ev, root):
    """Devuelve (ok, detalle)."""
    if ev["tipo"] == "cmd":
        k = (ev["cmd"], ev.get("expect"))
        if k not in _MEMO:
            _MEMO[k] = _check(ev, root)
        return _MEMO[k]
    return _check(ev, root)


def _check(ev, root):
    t, p = ev["tipo"], ev.get("path")
    try:
        if t == "file_exists":
            return os.path.isfile(p) or os.path.isdir(p), "existe" if os.path.exists(p) else "no existe"
        if t == "file_absent":
            return (not os.path.exists(p)), "ausente" if not os.path.exists(p) else "aun existe"
        if t in ("file_contains", "file_not_contains"):
            if not os.path.isfile(p):
                return False, "archivo no existe"
            n = len(re.findall(ev["pattern"], _leer(p), re.M))
            if t == "file_contains":
                return n >= int(ev.get("min") or 1), "coincidencias=%d" % n
            return n == 0, "coincidencias prohibidas=%d" % n
        if t == "no_placeholders":
            if not os.path.isfile(p):
                return False, "archivo no existe"
            ms = PLACEHOLDERS.findall(_leer(p))
            return not ms, "placeholders=%d" % len(ms)
        if t == "json_valid":
            import json
            json.loads(_leer(p))
            return True, "json valido"
        if t == "py_compile":
            r = subprocess.run([sys.executable, "-I", "-m", "py_compile", p], capture_output=True, text=True, timeout=60)
            return r.returncode == 0, (r.stderr or "compila").strip()[:120]
        if t == "sh_syntax":
            r = subprocess.run(["bash", "-n", p], capture_output=True, text=True, timeout=60)
            return r.returncode == 0, (r.stderr or "sintaxis ok").strip()[:120]
        if t == "no_dash":
            if not os.path.isfile(p):
                return False, "archivo no existe"
            n = len(C.DASH_RE.findall(_leer(p)))
            return n == 0, "em/en dash=%d" % n
        if t == "file_sha":
            if not os.path.isfile(p):
                return False, "archivo no existe"
            cur = C.sha256_file(p)
            return cur == ev["sha"], "sha %s" % ("igual" if cur == ev["sha"] else "cambio")
        if t == "cmd":
            ok, why = _cmd_permitido(ev["cmd"])
            if not ok:
                return False, "RECHAZADO: " + why
            r = subprocess.run(ev["cmd"], shell=True, cwd=root, capture_output=True, text=True,
                               timeout=120, encoding="utf-8", errors="replace")
            out = (r.stdout or "") + (r.stderr or "")
            if r.returncode != 0:
                return False, "exit=%d %s" % (r.returncode, out.strip()[-300:])
            if ev.get("expect") and ev["expect"] not in out:
                return False, "salida sin '%s'" % ev["expect"]
            return True, "exit=0"
        if t == "observed":
            return bool(ev.get("ratificado")), "ratificada por %s" % ev.get("ratificado_por") if ev.get("ratificado") \
                else "observada, sin ratificar por auditor independiente"
    except subprocess.TimeoutExpired:
        return False, "timeout"
    except Exception as e:  # noqa: BLE001
        return False, "error: %s" % str(e)[:100]
    return False, "tipo desconocido"


def _firma(ev):
    p = ev.get("path")
    if p and os.path.isfile(p):
        try:
            return "%d:%d" % (os.path.getsize(p), int(os.path.getmtime(p)))
        except OSError:
            pass
    return None


def run(root, ids=None, incremental=False):
    lg = C.load_ledger(root)
    reejec = 0
    for r in lg["requirements"]:
        if r.get("vida", "vigente") not in C.ACTIVE_LIFE or (ids and r["id"] not in ids):
            continue
        if r.get("estado") == "bloqueado" and r.get("bloqueo"):
            continue
        for ev in r["evidencia"]:
            sig = _firma(ev)
            ult = ev.get("ultimo", {})
            if incremental and sig and ult.get("firma") == sig and ult.get("ok") and ev["tipo"] not in ("cmd",):
                continue
            ok, det = check(ev, root)
            ev["ultimo"] = {"ok": bool(ok), "detalle": det, "ts": C.now_iso(), "firma": sig}
            reejec += 1
        if not r["evidencia"]:
            r["estado"] = "pendiente"
        elif r.get("parcial"):
            r["estado"] = "fallido"  # cumplimiento parcial declarado: la evidencia que pasa no alcanza para validar
        elif all(e.get("ultimo", {}).get("ok") for e in r["evidencia"]):
            r["estado"] = "demostrado"
            r["validado"] = C.now_iso()
            r.pop("en_curso", None)
        elif any(e.get("ultimo", {}).get("ok") is False and e["tipo"] != "observed" for e in r["evidencia"]):
            r["estado"] = "fallido"
        else:
            r["estado"] = "pendiente"
    pct, ok, tot = C.porcentaje(lg)
    lg["meta"]["ultima_verificacion"] = {"ts": C.now_iso(), "pct": pct, "ok": ok, "total": tot}
    C.save_ledger(root, lg)
    return lg, reejec


def main():
    C.utf8_stdout()
    ap = argparse.ArgumentParser()
    ap.add_argument("--cwd")
    ap.add_argument("--ids")
    ap.add_argument("--incremental", action="store_true")
    a = ap.parse_args()
    _, root, _ = C.resolve_ctx(a.cwd)
    lg, n = run(root, set(a.ids.split(",")) if a.ids else None, a.incremental)
    pct, ok, tot = C.porcentaje(lg)
    print("evidencias_reejecutadas=%d cumplimiento_demostrado=%.1f%% (%d/%d)" % (n, pct, ok, tot))
    cat = {}
    for r in C.activos(lg):
        e = C.etiqueta(r)
        cat[e] = cat.get(e, 0) + 1
    print("clasificacion: " + "; ".join("%s=%d" % kv for kv in sorted(cat.items())))
    na = [r["id"] for r in lg["requirements"] if r.get("vida") == "no_aplica"]
    if na:
        print("exclusiones justificadas (fuera del denominador): %s" % ",".join(na))
    for r in C.activos(lg):
        if r["estado"] != "demostrado":
            fall = [e["ultimo"]["detalle"][:70] for e in r["evidencia"] if e.get("ultimo", {}).get("ok") is False]
            print("  %s %s [%s] ev=%d %s%s" % (r["id"], r["estado"], C.etiqueta(r), len(r["evidencia"]), r["texto"][:70].replace("\n", " "),
                                          (" -> " + "; ".join(fall)) if fall else ""))
    return 0


if __name__ == "__main__":
    sys.exit(main())
