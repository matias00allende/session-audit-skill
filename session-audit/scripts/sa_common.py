#!/usr/bin/env python3
"""sa_common.py - utilidades compartidas de la skill session-audit.

Solo biblioteca estandar. Sin red. Todo texto persistido pasa por sanear():
redacta secretos y reemplaza em/en dash por guion simple (evita problemas de codificacion en consolas).
"""
import hashlib
import json
import os
import re
import sys
import tempfile
import time

HOME = os.path.expanduser("~")
PROJECTS_DIR = os.path.join(HOME, ".claude", "projects")
STATE_SUBDIR = os.path.join(".claude", "session-audit")

# Patrones de secretos (no exhaustivos: red de seguridad, no garantia).
SECRET_PATTERNS = [
    (re.compile(r"AKIA[0-9A-Z]{16}"), "[REDACTADO:aws-key]"),
    (re.compile(r"(?<![A-Za-z0-9])ASIA[0-9A-Z]{16}(?![A-Za-z0-9])"), "[REDACTADO:aws-sts]"),
    (re.compile(r"gh[pousr]_[A-Za-z0-9]{30,}"), "[REDACTADO:github-token]"),
    (re.compile(r"github_pat_[A-Za-z0-9_]{40,}"), "[REDACTADO:github-token]"),
    (re.compile(r"sk-[A-Za-z0-9_\-]{24,}"), "[REDACTADO:api-key]"),
    (re.compile(r"xox[baprs]-[A-Za-z0-9\-]{20,}"), "[REDACTADO:slack-token]"),
    (re.compile(r"-----BEGIN [A-Z ]*PRIVATE KEY-----.*?(-----END [A-Z ]*PRIVATE KEY-----|$)", re.S),
     "[REDACTADO:clave-privada]"),
    (re.compile(r"(?i)(password|passwd|pwd|secret|token|api[_-]?key|clave|contrase\w*)\s*[:=]\s*[\"']?([^\s\"',;]{6,})"),
     r"\1=[REDACTADO]"),
    (re.compile(r"(?i)bearer\s+[A-Za-z0-9\-_.=]{20,}"), "Bearer [REDACTADO]"),
    (re.compile(r"eyJ[A-Za-z0-9_\-]{10,}\.eyJ[A-Za-z0-9_\-]{10,}\.[A-Za-z0-9_\-]{10,}"), "[REDACTADO:jwt]"),
]
DASH_RE = re.compile("[\u2013\u2014]")
SYSREM_RE = re.compile(r"<system-reminder>.*?</system-reminder>", re.S)


def utf8_stdout():
    for s in (sys.stdout, sys.stderr):
        try:
            s.reconfigure(encoding="utf-8", errors="replace")
        except Exception:
            pass


def redactar(texto):
    for rx, rep in SECRET_PATTERNS:
        texto = rx.sub(rep, texto)
    return texto


def sanear(texto):
    """Redacta secretos y normaliza guiones. Idempotente."""
    if not isinstance(texto, str):
        return texto
    return DASH_RE.sub("-", redactar(texto))


def contiene_secreto(texto):
    """True si el texto aun contiene algo que parezca secreto sin redactar."""
    for rx, _ in SECRET_PATTERNS:
        for m in rx.finditer(texto):
            frag = m.group(0)
            if "[REDACTADO" in frag:
                continue
            return True
    return False


def sha1(s):
    return hashlib.sha1(s.encode("utf-8", "replace")).hexdigest()[:12]


def sha256_file(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for b in iter(lambda: f.read(1 << 20), b""):
            h.update(b)
    return h.hexdigest()


def now_iso():
    return time.strftime("%Y-%m-%dT%H:%M:%S")


def norm(p):
    return os.path.normpath(p).replace("\\", "/") if p else p


def slug_cwd(cwd):
    """Replica el slug de ~/.claude/projects: ':', '\\', '/', '.' pasan a '-'."""
    return re.sub(r"[:\\/.]", "-", cwd)


def find_transcript(cwd, session=None):
    """Devuelve la ruta del .jsonl de la sesion. session: id, ruta o None (mas reciente)."""
    if session and os.path.isfile(session):
        return session
    cands = []
    d = os.path.join(PROJECTS_DIR, slug_cwd(cwd))
    if os.path.isdir(d):
        cands = [os.path.join(d, f) for f in os.listdir(d) if f.endswith(".jsonl")]
    if session:
        for base, _, files in os.walk(PROJECTS_DIR):
            for f in files:
                if f == session + ".jsonl":
                    return os.path.join(base, f)
        return None
    if not cands:
        return None
    # sesion fijada por sa_extract run (varias transcripciones activas hacen ambigua la "mas reciente")
    act = load_json(os.path.join(project_root(cwd), STATE_SUBDIR, "active.json"), {})
    t = act.get("transcript")
    if t and os.path.isfile(t) and time.time() - os.path.getmtime(t) < 6 * 3600:
        return t
    return max(cands, key=os.path.getmtime)


def fijar_sesion(root, transcript):
    save_json(os.path.join(state_dir(root), "active.json"),
              {"transcript": norm(transcript), "sid": os.path.splitext(os.path.basename(transcript))[0], "ts": now_iso()})


def candidatas_recientes(cwd, tr, ventana=900):
    """Otras transcripciones del mismo proyecto modificadas en los ultimos 15 min (ambiguedad)."""
    d = os.path.join(PROJECTS_DIR, slug_cwd(cwd))
    if not os.path.isdir(d):
        return []
    return [f for f in os.listdir(d) if f.endswith(".jsonl") and norm(os.path.join(d, f)) != norm(tr)
            and time.time() - os.path.getmtime(os.path.join(d, f)) < ventana]


def project_root(cwd):
    """Raiz del proyecto: primer ancestro (incluido cwd) con CLAUDE.md, .claude o .git."""
    cur = os.path.abspath(cwd)
    while True:
        for m in ("CLAUDE.md", ".claude", ".git"):
            if os.path.exists(os.path.join(cur, m)):
                return cur
        par = os.path.dirname(cur)
        if par == cur or cur.rstrip("\\/") == HOME.rstrip("\\/"):
            return os.path.abspath(cwd)
        cur = par


def state_dir(root):
    d = os.path.join(root, STATE_SUBDIR)
    os.makedirs(d, exist_ok=True)
    return d


def atomic_write(path, text):
    d = os.path.dirname(path)
    os.makedirs(d, exist_ok=True)
    fd, tmp = tempfile.mkstemp(dir=d, prefix=".sa_", suffix=".tmp")
    try:
        with os.fdopen(fd, "w", encoding="utf-8", newline="\n") as f:
            f.write(text)
        for intento in range(12):  # una carpeta sincronizada (Dropbox, OneDrive) bloquea archivos de forma transitoria (Acceso denegado)
            try:
                os.replace(tmp, path)
                break
            except PermissionError:
                if intento == 11:
                    raise
                time.sleep(0.4)
    except Exception:
        try:
            os.unlink(tmp)
        except OSError:
            pass
        raise


def load_json(path, default):
    try:
        with open(path, encoding="utf-8") as f:
            return json.load(f)
    except (OSError, ValueError):
        return default


def save_json(path, obj):
    atomic_write(path, json.dumps(obj, ensure_ascii=False, indent=1))


# ---------- ledger ----------
LEDGER_VERSION = 1


def ledger_path(root):
    return os.path.join(state_dir(root), "ledger.json")


def new_ledger(root):
    return {"version": LEDGER_VERSION, "project": norm(root), "meta": {}, "sessions": {},
            "requirements": [], "decisions": [], "knowledge": [], "blockers": []}


def load_ledger(root):
    lg = load_json(ledger_path(root), None)
    if lg is None:
        lg = new_ledger(root)
    return lg


def save_ledger(root, lg):
    # Todo texto del ledger se sanea al guardar (idempotente).
    def clean(o):
        if isinstance(o, str):
            return sanear(o)
        if isinstance(o, list):
            return [clean(x) for x in o]
        if isinstance(o, dict):
            return {k: clean(v) for k, v in o.items()}
        return o
    save_json(ledger_path(root), clean(lg))


ACTIVE_LIFE = ("vigente", "modificado")


def activos(lg):
    return [r for r in lg["requirements"] if r.get("vida", "vigente") in ACTIVE_LIFE]


def porcentaje(lg):
    act = activos(lg)
    if not act:
        return 0.0, 0, 0
    ok = sum(1 for r in act if r.get("estado") == "demostrado")
    return round(100.0 * ok / len(act), 1), ok, len(act)


def etiqueta(r):
    """Estado legible e inequivoco de un requerimiento (derivado; nunca se escribe a mano)."""
    vida = r.get("vida", "vigente")
    if vida == "no_aplica":
        return "No aplicable (justificado)"
    if vida not in ACTIVE_LIFE:
        return vida.capitalize()
    est = r.get("estado", "pendiente")
    if est == "demostrado":
        return "Validado con evidencia"
    if est == "bloqueado":
        return "Bloqueado"
    evs = r.get("evidencia", [])
    if r.get("parcial"):
        return "Parcialmente cumplido"
    if est == "fallido":
        return "Parcialmente cumplido" if any(e.get("ultimo", {}).get("ok") for e in evs) else "Incumplido"
    if evs and all(e.get("ultimo") is None for e in evs):
        return "Implementado sin validar"
    if evs and any(e["tipo"] == "observed" and not e.get("ratificado") for e in evs):
        return "No verificable"
    if r.get("en_curso"):
        return "En ejecucion"
    return "Pendiente"


# ---------- encargos de larga duracion (ledger propio, visible desde cualquier sesion) ----------
ENCARGOS = os.path.join(HOME, ".claude", "state", "encargos.json")


def encargos():
    d = load_json(ENCARGOS, {})
    return d if isinstance(d, dict) else {}


def encargo_set(root, titulo=None, activo=True, origen=None):
    d = encargos()
    k = norm(root)
    if activo:
        prev = d.get(k, {})
        d[k] = {"titulo": titulo or prev.get("titulo") or os.path.basename(k), "ts": now_iso()}
        if origen or prev.get("origen"):
            d[k]["origen"] = norm(origen) if origen else prev["origen"]
    else:
        d.pop(k, None)
    save_json(ENCARGOS, d)


def resolve_ctx(args_cwd=None, args_session=None):
    """cwd -> (cwd, root, transcript). Falla con mensaje claro si no hay transcripcion."""
    cwd = args_cwd or os.getcwd()
    tr = find_transcript(cwd, args_session)
    if tr and not args_cwd:
        # el cwd real de la sesion manda sobre el cwd del proceso
        c = _cwd_from_transcript(tr)
        if c:
            cwd = c
    return cwd, project_root(cwd), tr


def _cwd_from_transcript(tr):
    try:
        with open(tr, encoding="utf-8") as f:
            for i, line in enumerate(f):
                if i > 400:
                    break
                try:
                    d = json.loads(line)
                except ValueError:
                    continue
                if d.get("cwd"):
                    return d["cwd"]
    except OSError:
        pass
    return None
