#!/usr/bin/env python3
"""sa_extract.py - reconstruye el alcance de la sesion desde la transcripcion original (.jsonl).

Determinista, sin LLM. Idempotente: regenerar produce el mismo resultado.
Salida en <proyecto>/.claude/session-audit/digest/<sid>.jsonl y touched-<sid>.json.

Uso:
  sa_extract.py run   [--cwd D] [--session ID|RUTA] [--quiet]   extrae y resume
  sa_extract.py show  [--since N] [--max 500] [--id P7 --full]    lista prompts (para el modelo)
  sa_extract.py files                                            archivos tocados y su estado actual
"""
import argparse
import json
import os
import re
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import sa_common as C  # noqa: E402

MAXTXT = 6000
MOD_RE = re.compile(
    r"(?i)\b(no (lo |la |los |las )?(hagas|uses|toques|borres|modifiques|ejecutes|envíes|envies)|"
    r"en vez de|en lugar de|mejor |olvida|cancela|ignora|deja de|ya no|cambia(r|lo)?\b|excepto|salvo|"
    r"corrige|me equivoqu|no, |espera|detente|para (ya|eso)|rev(ierte|ertir))")
NORM_RE = re.compile(r"(?i)\b(debe(rá)?n?|obligatori|prohib|nunca|siempre|inviolable|exactamente|"
                     r"únicamente|solo si|no (puede|debe)|requisito|mínimo|máximo)")
SKIP_PREFIX = ("<command-name>", "<local-command", "Caveat:", "<bash-", "<task-notification",
               "[Request interrupted", "<teammate-message", "[SYSTEM NOTIFICATION")
PEGADO_RE = re.compile(r"<pasted_content[^>]*>.*?</pasted_content[^>]*>", re.S)


def _marca_mod(txt):
    """La marca de correccion se calcula sobre lo que escribio el usuario, no sobre texto pegado."""
    return bool(MOD_RE.search(PEGADO_RE.sub(" ", txt)))
WRITE_TOOLS = {"Write", "Edit", "NotebookEdit", "MultiEdit"}
SHELL_TOOLS = {"Bash", "PowerShell"}


def _texto_user(content):
    """Texto real escrito por el usuario (sin system-reminder ni tool_result). '' si no hay."""
    if isinstance(content, str):
        parts = [content]
    else:
        parts = [b.get("text", "") for b in content if isinstance(b, dict) and b.get("type") == "text"]
    t = "\n".join(parts)
    t = C.SYSREM_RE.sub("", t).strip()
    return t


def parse(tr):
    """Itera el .jsonl y devuelve (digest, touched, stats)."""
    digest, files, cmds, deleg, tu_index = [], {}, [], [], {}
    stats = {"lineas": 0, "malas": 0, "compactaciones": 0, "sidechain": 0, "interrupciones": 0}
    sid, cwd0, n_prompt = None, None, 0
    with open(tr, encoding="utf-8", errors="replace") as f:
        for line in f:
            stats["lineas"] += 1
            try:
                d = json.loads(line)
            except ValueError:
                stats["malas"] += 1
                continue
            sid = sid or d.get("sessionId")
            cwd0 = cwd0 or d.get("cwd")
            t, ts = d.get("type"), d.get("timestamp", "")
            if d.get("isSidechain"):
                stats["sidechain"] += 1
                continue
            if t == "system" and d.get("subtype") == "compact_boundary":
                stats["compactaciones"] += 1
                digest.append({"k": "compact", "ts": ts, "text": "limite de compactacion"})
                continue
            if t == "user":
                msg = d.get("message", {})
                content = msg.get("content")
                if d.get("isCompactSummary"):
                    continue  # resumen derivado: no es fuente de requerimientos
                # resultados de herramientas
                if isinstance(content, list):
                    for b in content:
                        if isinstance(b, dict) and b.get("type") == "tool_result":
                            tid = b.get("tool_use_id")
                            ref = tu_index.get(tid)
                            if ref is not None:
                                ref["error"] = bool(b.get("is_error"))
                                body = b.get("content")
                                if isinstance(body, list):
                                    body = " ".join(x.get("text", "") for x in body if isinstance(x, dict))
                                body = C.sanear(str(body or ""))
                                if ref.get("tool") == "AskUserQuestion":
                                    digest.append({"k": "decision", "ts": ts, "text": body[:800]})
                                elif ref.get("tool") == "Agent":
                                    ref["resultado"] = body[:300]
                if d.get("isMeta"):
                    continue
                txt = _texto_user(content)
                if not txt or txt.startswith(SKIP_PREFIX):
                    if txt.startswith("[Request interrupted"):
                        stats["interrupciones"] += 1
                    continue
                if txt.startswith("This session is being continued"):
                    continue
                txt = C.sanear(txt)
                n_prompt += 1
                digest.append({
                    "k": "prompt", "n": n_prompt, "ts": ts, "text": txt[:MAXTXT],
                    "truncado": len(txt) > MAXTXT, "sha": C.sha1(txt), "_full": txt if len(txt) > MAXTXT else None,
                    "mod": _marca_mod(txt), "norm": bool(NORM_RE.search(txt))})
                continue
            if t == "attachment":
                # mensajes del usuario enviados a mitad de turno llegan como queued_command
                at = d.get("attachment") or {}
                if at.get("type") == "queued_command" and isinstance(at.get("prompt"), str):
                    txt = C.SYSREM_RE.sub("", at["prompt"]).strip()
                    if txt and not txt.startswith(SKIP_PREFIX + ("<task-notification", "[SYSTEM NOTIFICATION")):
                        txt = C.sanear(txt)
                        n_prompt += 1
                        digest.append({
                            "k": "prompt", "n": n_prompt, "ts": ts, "text": txt[:MAXTXT], "cola": True,
                            "truncado": len(txt) > MAXTXT, "sha": C.sha1(txt), "_full": txt if len(txt) > MAXTXT else None,
                            "mod": _marca_mod(txt), "norm": bool(NORM_RE.search(txt))})
                continue
            if t == "assistant":
                for b in d.get("message", {}).get("content", []):
                    if not isinstance(b, dict) or b.get("type") != "tool_use":
                        continue
                    name, inp, tid = b.get("name"), b.get("input", {}) or {}, b.get("id")
                    if name in WRITE_TOOLS:
                        p = C.norm(inp.get("file_path") or inp.get("notebook_path") or "")
                        if p:
                            e = files.setdefault(p, {"ops": [], "n": 0})
                            e["n"] += 1
                            e["last_ts"] = ts
                            if name not in e["ops"]:
                                e["ops"].append(name)
                            tu_index[tid] = e
                            e["tool"] = name
                    elif name in SHELL_TOOLS:
                        c = {"tool": name, "ts": ts, "cmd": C.sanear(str(inp.get("command", "")))[:220]}
                        cmds.append(c)
                        tu_index[tid] = c
                    elif name == "Agent":
                        a = {"tool": "Agent", "ts": ts, "desc": C.sanear(str(inp.get("description", "")))[:120],
                             "tipo": inp.get("subagent_type", ""), "modelo": inp.get("model", "")}
                        deleg.append(a)
                        tu_index[tid] = a
                    elif name == "AskUserQuestion":
                        tu_index[tid] = {"tool": "AskUserQuestion"}
    touched = {"sid": sid, "cwd": cwd0, "files": files, "commands": cmds[-300:],
               "delegations": deleg, "n_commands": len(cmds)}
    return digest, touched, stats


def fingerprint(tr):
    """Huella barata del trabajo de la sesion: prompts reales y ediciones fuera del estado de la skill."""
    digest, touched, _ = parse(tr)
    for x in digest:
        x.pop("_full", None)
    ed = 0
    for p, e in touched["files"].items():
        if "/.claude/session-audit/" in p or p.endswith("/.claude/wip.md"):
            continue
        ed += e["n"]
    return {"prompts": sum(1 for x in digest if x["k"] == "prompt"), "edits": ed}


def estado_archivos(touched):
    out = {}
    for p, e in touched["files"].items():
        ex = os.path.isfile(p)
        out[p] = dict(e, existe=ex, mtime=int(os.path.getmtime(p)) if ex else None,
                      sha256=C.sha256_file(p)[:16] if ex and os.path.getsize(p) < 50_000_000 else None)
    return out


def cmd_run(a):
    cwd, root, tr = C.resolve_ctx(a.cwd, a.session)
    if not tr:
        print("ERROR: no se encontro transcripcion para cwd=%s (usar --session)" % cwd)
        return 2
    digest, touched, stats = parse(tr)
    sid = touched["sid"] or os.path.splitext(os.path.basename(tr))[0]
    otras = C.candidatas_recientes(cwd, tr)
    C.fijar_sesion(root, tr)
    if otras and not a.quiet:
        print("AVISO: hay otras transcripciones activas en este proyecto (%s). Sesion fijada: %s. "
              "Si no es la correcta, repetir con --session <id>." % (", ".join(o[:8] for o in otras), sid[:8]))
    sd = C.state_dir(root)
    os.makedirs(os.path.join(sd, "digest"), exist_ok=True)
    # Un prompt mas largo que MAXTXT se guarda integro aparte: el digest solo lleva el inicio.
    for x in digest:
        full = x.pop("_full", None)
        if full is not None:
            fp = os.path.join(sd, "digest", "%s-P%d.txt" % (sid, x["n"]))
            C.atomic_write(fp, full)
            x["full"] = C.norm(fp)
            x["full_sha256"] = C.sha256_file(fp)
    C.atomic_write(os.path.join(sd, "digest", sid + ".jsonl"),
                   "\n".join(json.dumps(x, ensure_ascii=False) for x in digest) + "\n")
    touched["files"] = estado_archivos(touched)
    C.save_json(os.path.join(sd, "digest", "touched-%s.json" % sid), touched)
    lg = C.load_ledger(root)
    ses = lg["sessions"].setdefault(sid, {"reviewed_upto": 0})
    ses.update({"transcript": C.norm(tr), "cwd": C.norm(touched["cwd"] or cwd),
                "prompts": sum(1 for x in digest if x["k"] == "prompt"),
                "compactaciones": stats["compactaciones"], "extraido": C.now_iso()})
    C.save_ledger(root, lg)
    if not a.quiet:
        nuevos = ses["prompts"] - ses.get("reviewed_upto", 0)
        print("sesion=%s proyecto=%s" % (sid, C.norm(root)))
        print("prompts=%d (nuevos sin revisar=%d) compactaciones=%d decisiones=%d archivos=%d "
              "comandos=%d delegaciones=%d interrupciones=%d lineas_malas=%d" % (
                  ses["prompts"], nuevos, stats["compactaciones"],
                  sum(1 for x in digest if x["k"] == "decision"), len(touched["files"]),
                  touched["n_commands"], len(touched["delegations"]), stats["interrupciones"], stats["malas"]))
    return 0


def _cargar_digest(a):
    cwd, root, tr = C.resolve_ctx(a.cwd, a.session)
    if not tr:
        print("ERROR: sin transcripcion")
        sys.exit(2)
    sid = os.path.splitext(os.path.basename(tr))[0]
    p = os.path.join(C.state_dir(root), "digest", sid + ".jsonl")
    if not os.path.isfile(p):
        cmd_run(argparse.Namespace(cwd=a.cwd, session=a.session, quiet=True))
    with open(p, encoding="utf-8") as f:
        return root, sid, [json.loads(l) for l in f if l.strip()]


def cmd_show(a):
    root, sid, dg = _cargar_digest(a)
    if a.id:
        n = int(a.id.lstrip("Pp"))
        for x in dg:
            if x["k"] == "prompt" and x["n"] == n:
                if a.full and x.get("full") and os.path.isfile(x["full"]):
                    print(open(x["full"], encoding="utf-8").read())
                else:
                    print(x["text"] if a.full else x["text"][:a.max])
        return 0
    for x in dg:
        if x["k"] == "prompt":
            if x["n"] <= a.since:
                continue
            fl = ("M" if x["mod"] else "-") + ("N" if x["norm"] else "-")
            t = x["text"] if len(x["text"]) <= a.max else x["text"][:a.max] + " [...+%d car; --id P%d --full]" % (
                len(x["text"]) - a.max, x["n"])
            print("P%d [%s] %s: %s" % (x["n"], x["ts"][:16], fl, t.replace("\n", " / ")))
        elif x["k"] == "decision" and not a.no_decisions:
            print("   DECISION(AskUserQuestion) [%s]: %s" % (x["ts"][:16], x["text"][:a.max].replace("\n", " / ")))
        elif x["k"] == "compact":
            print("   --- compactacion [%s] ---" % x["ts"][:16])
    return 0


def cmd_files(a):
    cwd, root, tr = C.resolve_ctx(a.cwd, a.session)
    sid = os.path.splitext(os.path.basename(tr))[0]
    p = os.path.join(C.state_dir(root), "digest", "touched-%s.json" % sid)
    if not os.path.isfile(p):
        cmd_run(argparse.Namespace(cwd=a.cwd, session=a.session, quiet=True))
    t = C.load_json(p, {})
    for path, e in sorted(t.get("files", {}).items()):
        print("%s %s x%d %s" % ("OK " if e.get("existe") else "FALTA", path, e["n"], "/".join(e["ops"])))
    for d in t.get("delegations", []):
        print("AGENTE %s (%s) -> %s" % (d["desc"], d.get("modelo") or d.get("tipo"), d.get("resultado", "sin resultado")[:100]))
    return 0


def cmd_bench(a):
    """Mide el costo de la huella del hook sobre una transcripcion (--session RUTA)."""
    import time
    if not a.session or not os.path.isfile(a.session):
        print("ERROR: --session RUTA.jsonl")
        return 2
    t = time.time()
    fp = fingerprint(a.session)
    print("tamano_MB=%.1f segundos=%.2f huella=%s" % (os.path.getsize(a.session) / 1e6, time.time() - t, fp))
    return 0


def main():
    C.utf8_stdout()
    ap = argparse.ArgumentParser()
    ap.add_argument("cmd", choices=["run", "show", "files", "bench"])
    ap.add_argument("--cwd")
    ap.add_argument("--session")
    ap.add_argument("--quiet", action="store_true")
    ap.add_argument("--since", type=int, default=0)
    ap.add_argument("--max", type=int, default=500)
    ap.add_argument("--id")
    ap.add_argument("--full", action="store_true")
    ap.add_argument("--no-decisions", action="store_true")
    a = ap.parse_args()
    return {"run": cmd_run, "show": cmd_show, "files": cmd_files, "bench": cmd_bench}[a.cmd](a)


if __name__ == "__main__":
    sys.exit(main())
