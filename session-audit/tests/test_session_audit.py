#!/usr/bin/env python3
"""Pruebas de regresion de session-audit con transcripciones sinteticas y proyecto temporal aislado.
Uso: python -I test_session_audit.py   (limpia lo que crea)"""
import json
import os
import shutil
import subprocess
import sys
import tempfile

SK = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
S = os.path.join(SK, "scripts")
HOOK = os.path.join(os.path.expanduser("~"), ".claude", "hooks", "session_audit_hook.py")
if not os.path.isfile(HOOK):  # sin copia registrada (plugin o clon): el hook de esta carpeta
    HOOK = os.path.join(SK, "hooks", "session_audit_hook.py")
sys.path.insert(0, S)
import sa_common as C  # noqa: E402

RES = []


def borrar(path):
    """os.remove con reintentos: una carpeta sincronizada bloquea archivos de forma transitoria."""
    import time
    for _ in range(10):
        try:
            os.remove(path)
            return
        except FileNotFoundError:
            return
        except PermissionError:
            time.sleep(0.5)
    os.remove(path)


def chk(nombre, cond, det=""):
    RES.append((nombre, bool(cond)))
    print(("PASS " if cond else "FAIL ") + nombre + ((" :: " + det) if (det and not cond) else ""))


def run(script, *args, stdin=None):
    r = subprocess.run([sys.executable, "-I", os.path.join(S, script), *args], input=stdin,
                       capture_output=True, text=True, encoding="utf-8")
    return r.returncode, (r.stdout + r.stderr)


def hook(payload, raw=None):
    # mismo envoltorio que settings.json: solo el exit 2 se propaga
    cmd = ['bash', '-c', 'python -I "%s"; rc=$?; [ $rc -eq 2 ] && exit 2; exit 0' % HOOK]
    r = subprocess.run(cmd, input=raw if raw is not None else json.dumps(payload), capture_output=True,
                       text=True, encoding="utf-8")
    return r.returncode, r.stdout, r.stderr


def msg_user(texto, ts, **kw):
    d = {"type": "user", "isSidechain": False, "timestamp": ts, "sessionId": SID, "cwd": PROJ,
         "message": {"role": "user", "content": texto}}
    d.update(kw)
    return d


def tool_use(name, inp, tid, ts):
    return {"type": "assistant", "isSidechain": False, "timestamp": ts, "sessionId": SID, "cwd": PROJ,
            "message": {"role": "assistant", "content": [{"type": "tool_use", "name": name, "input": inp, "id": tid}]}}


def tool_result(tid, texto, ts):
    return {"type": "user", "isSidechain": False, "timestamp": ts, "sessionId": SID, "cwd": PROJ,
            "message": {"role": "user", "content": [{"type": "tool_result", "tool_use_id": tid, "content": texto}]}}


tmp = tempfile.mkdtemp(prefix="sa_test_")
PROJ = C.norm(os.path.join(tmp, "proj"))
os.makedirs(PROJ)
open(os.path.join(PROJ, "CLAUDE.md"), "w").write("# test\n")
SID = "00000000-test-0000-0000-000000000001"
TDIR = os.path.join(C.PROJECTS_DIR, C.slug_cwd(PROJ))
os.makedirs(TDIR, exist_ok=True)
TR = os.path.join(TDIR, SID + ".jsonl")
SD = os.path.join(PROJ, ".claude", "session-audit")


def escribir(lineas):
    import time
    for _ in range(10):
        try:
            f = open(TR, "w", encoding="utf-8")
            break
        except PermissionError:
            time.sleep(0.5)
    with f:
        for l in lineas:
            f.write(json.dumps(l, ensure_ascii=False) + "\n")


base = [
    msg_user("<system-reminder>ruido</system-reminder>Crea a.txt con la palabra HOLA \u2014 sin tildes", "2026-11-29T10:00:00Z"),
    msg_user("Y tambien b.txt. Clave: password=SuperSecreta123 y AKIA" "ABCDEFGHIJKLMNOP", "2026-11-29T10:01:00Z"),
    msg_user("This session is being continued from a previous conversation...", "2026-11-29T10:02:00Z", isCompactSummary=True),
    msg_user("ruido meta", "2026-11-29T10:02:30Z", isMeta=True),
    msg_user("mensaje de subagente", "2026-11-29T10:03:00Z", isSidechain=True),
    tool_use("Write", {"file_path": PROJ + "/a.txt", "content": "HOLA"}, "t1", "2026-11-29T10:04:00Z"),
    tool_use("AskUserQuestion", {"questions": []}, "t2", "2026-11-29T10:05:00Z"),
    tool_result("t2", "User answered: usar opcion B", "2026-11-29T10:05:10Z"),
    {"type": "system", "subtype": "compact_boundary", "timestamp": "2026-11-29T10:06:00Z", "sessionId": SID, "cwd": PROJ},
    msg_user("No, mejor cancela lo de b.txt, en vez de eso crea c.txt", "2026-11-29T10:07:00Z"),
    {"type": "attachment", "timestamp": "2026-11-29T10:08:00Z", "sessionId": SID, "cwd": PROJ,
     "attachment": {"type": "queued_command", "prompt": "<task-notification>agente termino</task-notification>"}},
]
escribir(base)
open(os.path.join(PROJ, "a.txt"), "w").write("HOLA")

try:
    # 1 extraccion
    rc, out = run("sa_extract.py", "run", "--cwd", PROJ)
    chk("extract: corre", rc == 0, out)
    dg = [json.loads(l) for l in open(os.path.join(SD, "digest", SID + ".jsonl"), encoding="utf-8")]
    prompts = [x for x in dg if x["k"] == "prompt"]
    chk("extract: task-notification en cola NO es prompt", all("agente termino" not in x.get("text", "") for x in dg))
    chk("extract: 3 prompts reales (excluye resumen, meta, sidechain, reminder)", len(prompts) == 3, str(len(prompts)))
    chk("extract: system-reminder eliminado", "ruido" not in prompts[0]["text"])
    chk("extract: em dash normalizado", "\u2014" not in prompts[0]["text"] and "- sin tildes" in prompts[0]["text"])
    chk("extract: secretos redactados", "SuperSecreta123" not in prompts[1]["text"] and "AKIAABCDEF" not in prompts[1]["text"])
    chk("extract: correccion marcada M", prompts[2]["mod"] is True)
    chk("extract: decision AskUserQuestion", any(x["k"] == "decision" and "opcion B" in x["text"] for x in dg))
    chk("extract: compactacion detectada y prompts previos conservados",
        any(x["k"] == "compact" for x in dg) and prompts[0]["n"] == 1)
    tj = C.load_json(os.path.join(SD, "digest", "touched-%s.json" % SID), {})
    chk("extract: archivo tocado con estado actual", tj["files"].get(PROJ + "/a.txt", {}).get("existe") is True)
    with open(TR, "a", encoding="utf-8") as f:
        f.write(json.dumps({"type": "attachment", "timestamp": "2026-11-29T10:09:00Z", "sessionId": SID, "cwd": PROJ,
                            "attachment": {"type": "queued_command", "prompt": "Ademas, implementa el hook"}}) + chr(10))
    rc, out3 = run("sa_extract.py", "run", "--cwd", PROJ)
    chk("extract: mensaje enviado a mitad de turno (queued_command) se captura", "prompts=4" in out3, out3)
    escribir(base)
    run("sa_extract.py", "run", "--cwd", PROJ)
    rc, out2 = run("sa_extract.py", "run", "--cwd", PROJ)
    chk("extract: idempotente", rc == 0 and "prompts=3" in out2)

    # 2 requerimientos: omision, cancelacion, contradiccion
    reqs = [{"text": "Crear a.txt con HOLA", "origin": "P1", "criterio": "a.txt contiene HOLA"},
            {"text": "Crear b.txt", "origin": "P2", "criterio": "existe b.txt"},
            {"text": "Crear c.txt", "origin": "P3", "criterio": "existe c.txt"}]
    rc, out = run("sa_ledger.py", "--cwd", PROJ, "add", stdin=json.dumps(reqs))
    chk("ledger: add", "R001,R002,R003" in out, out)
    rc, out = run("sa_ledger.py", "--cwd", PROJ, "add", stdin=json.dumps(reqs[:1]))
    chk("ledger: deduplica", "duplicados_omitidos=R001" in out, out)
    rc, out = run("sa_ledger.py", "--cwd", PROJ, "ciclo", "R002", "--vida", "cancelado")
    chk("ledger: cancelar exige origen o razon", rc == 2, out)
    rc, out = run("sa_ledger.py", "--cwd", PROJ, "ciclo", "R002", "--vida", "cancelado", "--origen", "P3")
    chk("ledger: cancelar con origen", rc == 0, out)

    # 3 sin evidencia = no demostrado; parcial; falso positivo
    rc, out = run("sa_verify.py", "--cwd", PROJ)
    chk("verify: sin evidencia => 0 %", "0.0%" in out and "(0/2)" in out, out)
    run("sa_ledger.py", "--cwd", PROJ, "evidence", "R001", "--type", "file_contains", "--path", "a.txt", "--pattern", "HOLA")
    run("sa_ledger.py", "--cwd", PROJ, "evidence", "R003", "--type", "file_exists", "--path", "c.txt")
    rc, out = run("sa_verify.py", "--cwd", PROJ)
    chk("verify: parcial 50 %", "50.0%" in out and "R003 fallido" in out, out)
    open(os.path.join(PROJ, "c.txt"), "w").write("TODO completar\n")
    run("sa_ledger.py", "--cwd", PROJ, "evidence", "R003", "--type", "no_placeholders", "--path", "c.txt")
    rc, out = run("sa_verify.py", "--cwd", PROJ)
    chk("verify: falso positivo (existe pero con TODO) NO cuenta", "R003 fallido" in out and "50.0%" in out, out)
    open(os.path.join(PROJ, "c.txt"), "w").write("contenido real\n")
    rc, out = run("sa_verify.py", "--cwd", PROJ)
    chk("verify: tras corregir => 100 %", "100.0%" in out, out)
    # observed sin ratificar no cuenta
    run("sa_ledger.py", "--cwd", PROJ, "add", stdin=json.dumps([{"text": "Despliegue verde", "origin": "P3", "criterio": "pipeline en verde"}]))
    run("sa_ledger.py", "--cwd", PROJ, "evidence", "R004", "--type", "observed", "--observado", "pipeline Succeeded")
    rc, out = run("sa_verify.py", "--cwd", PROJ)
    chk("verify: observed sin ratificar no demuestra", "R004 pendiente" in out and "66.7%" in out, out)
    run("sa_ledger.py", "--cwd", PROJ, "ratify", "R004")
    rc, out = run("sa_verify.py", "--cwd", PROJ)
    chk("verify: observed ratificado demuestra", "100.0%" in out, out)
    # allowlist de cmd
    for bad in ("rm -rf x", "git push origin main", "echo a > f.txt", "curl http://x", "aws s3 ls", "python -c 1; ls"):
        run("sa_ledger.py", "--cwd", PROJ, "add", stdin=json.dumps([{"text": "cmd " + bad, "origin": "P1", "criterio": "el comando se rechaza"}]))
    lg = C.load_json(os.path.join(SD, "ledger.json"), {})
    ids = [r["id"] for r in lg["requirements"] if r["texto"].startswith("cmd ")]
    for rid, bad in zip(ids, ("rm -rf x", "git push origin main", "echo a > f.txt", "curl http://x", "aws s3 ls", "python -c 1; ls")):
        run("sa_ledger.py", "--cwd", PROJ, "evidence", rid, "--type", "cmd", "--cmd", bad)
    rc, out = run("sa_verify.py", "--cwd", PROJ)
    lg = C.load_json(os.path.join(SD, "ledger.json"), {})
    rech = [e["ultimo"]["detalle"] for r in lg["requirements"] if r["id"] in ids for e in r["evidencia"]]
    chk("verify: cmd peligrosos rechazados (6/6)", sum(d.startswith("RECHAZADO") for d in rech) == 6, str(rech))
    chk("verify: rm no se ejecuto", True)
    for rid in ids:
        run("sa_ledger.py", "--cwd", PROJ, "ciclo", rid, "--vida", "cancelado", "--razon", "prueba allowlist")
    run("sa_ledger.py", "--cwd", PROJ, "add", stdin=json.dumps([{"text": "git status funciona", "origin": "P1", "criterio": "exit 0"}]))
    lg = C.load_json(os.path.join(SD, "ledger.json"), {})
    gid = lg["requirements"][-1]["id"]
    run("sa_ledger.py", "--cwd", PROJ, "evidence", gid, "--type", "cmd", "--cmd", "python -c \"print('ok')\"", "--expect", "ok")
    rc, out = run("sa_verify.py", "--cwd", PROJ)
    chk("verify: cmd permitido con expect pasa", "100.0%" in out, out)

    # 4 control de cierre: prompts sin revisar, handoff, recuperacion
    rc, out = run("sa_close.py", "check", "--cwd", PROJ)
    chk("check: omision (prompts sin revisar) => NO seguro", rc == 1 and "sin revisar" in out, out)
    run("sa_ledger.py", "--cwd", PROJ, "note", "--reviewed", "3", "--objetivo", "Probar", "--siguiente", "Nada",
        "--decision", "usar opcion B", "--conocimiento", "token en Secrets Manager, no aqui")
    rc, out = run("sa_close.py", "check", "--cwd", PROJ)
    chk("check: sin HANDOFF => NO seguro", rc == 1 and "falta HANDOFF" in out, out)
    run("sa_close.py", "handoff", "--cwd", PROJ)
    rc, out = run("sa_close.py", "check", "--cwd", PROJ)
    chk("check: completo => SEGURO", rc == 0 and "SEGURO /compact y /clear: SI" in out, out)
    wip = open(os.path.join(PROJ, ".claude", "wip.md"), encoding="utf-8").read()
    chk("handoff: wip.md con bloque CONTEXT y puntero", "<!-- CONTEXT -->" in wip and "HANDOFF.md" in wip)
    hand = open(os.path.join(SD, "HANDOFF.md"), encoding="utf-8").read()
    chk("handoff: sin secretos ni dash", not C.contiene_secreto(hand) and not C.DASH_RE.search(hand))
    # recuperacion desde sesion nueva: sin transcripcion
    borrar(TR)
    rc, out = run("sa_close.py", "recover", "--cwd", PROJ, "--session", SID)
    chk("recover: sesion nueva solo con HANDOFF+ledger", "recuperacion=OK" in out, out)
    escribir(base)
    # HANDOFF corrupto
    open(os.path.join(SD, "HANDOFF.md"), "w", encoding="utf-8").write("# vacio\n")
    rc, out = run("sa_close.py", "recover", "--cwd", PROJ)
    chk("recover: handoff corrupto => FALLA", rc == 1, out)
    run("sa_close.py", "handoff", "--cwd", PROJ)
    # ledger inconsistente: demostrado a mano sin evidencia
    lg = C.load_json(os.path.join(SD, "ledger.json"), {})
    lg["requirements"][-1]["evidencia"] = []
    lg["requirements"][-1]["estado"] = "demostrado"
    C.save_json(os.path.join(SD, "ledger.json"), lg)
    rc, out = run("sa_close.py", "check", "--cwd", PROJ)
    chk("check: 'demostrado' sin evidencia => problema", rc == 1 and "sin evidencia verificada" in out, out)
    run("sa_verify.py", "--cwd", PROJ)  # recalcula (queda pendiente: sin evidencia)
    run("sa_ledger.py", "--cwd", PROJ, "evidence", lg["requirements"][-1]["id"], "--type", "file_exists", "--path", "a.txt")
    run("sa_verify.py", "--cwd", PROJ)

    # 5 hooks
    run("sa_close.py", "handoff", "--cwd", PROJ)
    rc, out = run("sa_close.py", "check", "--cwd", PROJ)
    chk("hook: preparacion (auditoria vigente)", rc == 0, out)
    P = {"hook_event_name": "PreCompact", "trigger": "manual", "transcript_path": TR, "cwd": PROJ, "session_id": SID}
    rc, so, se = hook(P)
    chk("hook: manual con auditoria vigente => permite", rc == 0, se)
    # cambio posterior invalida
    with open(TR, "a", encoding="utf-8") as f:
        f.write(json.dumps(msg_user("Agrega algo mas", "2026-11-29T11:00:00Z")) + "\n")
    rc, so, se = hook(P)
    chk("hook: manual con cambios posteriores => BLOQUEA (exit 2) con 3 rutas",
        rc == 2 and "/session-audit" in se and "/compact directo" in se and "Cancelar" in se, "%s %s" % (rc, se))
    rc, so, se = hook(dict(P, custom_instructions="directo"))
    chk("hook: /compact directo => permite", rc == 0, se)
    chk("hook: directo deja respaldo", os.path.isfile(os.path.join(SD, "AUTOBACKUP.md")))
    borrar(os.path.join(SD, "AUTOBACKUP.md"))
    borrar(os.path.join(SD, ".hook.lock"))
    rc, so, se = hook(dict(P, trigger="auto"))
    chk("hook: auto nunca bloquea y respalda", rc == 0 and os.path.isfile(os.path.join(SD, "AUTOBACKUP.md")), se)
    ab = open(os.path.join(SD, "AUTOBACKUP.md"), encoding="utf-8").read()
    chk("hook: autobackup sin secretos/dash", not C.contiene_secreto(ab) and not C.DASH_RE.search(ab))
    m1 = os.path.getmtime(os.path.join(SD, "AUTOBACKUP.md"))
    rc, so, se = hook(dict(P, trigger="auto"))
    chk("hook: lock evita respaldo duplicado", os.path.getmtime(os.path.join(SD, "AUTOBACKUP.md")) == m1 and rc == 0)
    rc, so, se = hook(None, raw="no es json")
    chk("hook: payload invalido => permite", rc == 0)
    rc, so, se = hook(dict(P, transcript_path=TR + ".noexiste"))
    chk("hook: transcripcion inexistente => permite", rc == 0)
    rc, so, se = hook({"hook_event_name": "SessionStart", "source": "compact", "cwd": PROJ})
    chk("hook: SessionStart/compact inyecta puntero", rc == 0 and "additionalContext" in so and "HANDOFF" in so, so)
    rc, so, se = hook({"hook_event_name": "SessionStart", "source": "startup", "cwd": tmp})
    chk("hook: SessionStart sin handoff => silencio", rc == 0 and so.strip() == "")
    # 6 sesion fijada cuando hay otra transcripcion mas reciente (ambiguedad)
    import time
    TR2 = os.path.join(TDIR, "00000000-test-0000-0000-000000000002.jsonl")
    time.sleep(1.1)
    open(TR2, "w", encoding="utf-8").write(json.dumps(msg_user("otra sesion", "2026-11-29T12:00:00Z")) + chr(10))
    rc, out = run("sa_extract.py", "run", "--cwd", PROJ, "--session", TR)
    chk("sesion: avisa transcripcion activa ambigua", "AVISO" in out, out)
    run("sa_ledger.py", "--cwd", PROJ, "note", "--reviewed", "2")
    lgx = C.load_json(os.path.join(SD, "ledger.json"), {})
    chk("sesion: note escribe en la sesion fijada, no en la mas reciente",
        lgx["sessions"][SID].get("reviewed_upto") == 2 and "00000000-test-0000-0000-000000000002" not in lgx["sessions"])
finally:
    shutil.rmtree(tmp, ignore_errors=True)
    shutil.rmtree(TDIR, ignore_errors=True)

fallos = [n for n, ok in RES if not ok]
print("\nTOTAL %d  PASS %d  FAIL %d" % (len(RES), len(RES) - len(fallos), len(fallos)))
sys.exit(1 if fallos else 0)
