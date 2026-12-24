"""Spoken scripts of the videos (Scripts page): read, review, edit and save. A script is a `script*.txt|json|md` file
under a project. Three formats: review text (`H01 role | line`), script.json ([id, role, text]) and free text.
Saving never overwrites a newer version (checksum) and never touches ids or roles."""
import config
import plugins
import fcntl, hashlib, json, os, re, sys, tempfile, threading, time

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import collect as collecte  # noqa: E402
import guides  # noqa: E402
import autocommit as versionner  # noqa: E402
import former_names  # noqa: E402

ROOT = collecte.ROOT
EXCLUDED_SET = {"spectateur", "recherche", "brut", "assets", "montage", "rendu", "rendus", "qa", "reference", "vendor", "node_modules", "__pycache__",
          "tableau", "docs", "comptes", "contenu-secrets", *config.names("BOARD_SCRIPT_EXCLUDE"), "stats", "archives",
          "audio", "audio_short", "verif", "publication", "renders"}
CURRENT = re.compile(r"^script(-a-relire|-voix)?(-fr|-en)?\.(txt|json|md)$")
OTHER = re.compile(r"^script.*\.(txt|json|md)$")
MAX_DEPTH = 6
MAX_SIZE = 400_000                      # bytes of a text sent by the page
AUTHOR = ("Content board", versionner.BOARD_AUTHOR[1])
REP_A = re.compile(r"^([A-Z]+\d+[a-z]?)(\s+)([^\s|:]+)(\s*\|\s?)(.*)$")      # H01 role | text
REP_B = re.compile(r"^([A-Z]+\d+[a-z]?)(\s*:\s?)(.*)$")                      # H01 : text
REP_C = re.compile(r"^([A-ZÀÂÇÉÈÊËÎÏÔÛÙÜŒ][A-ZÀÂÇÉÈÊËÎÏÔÛÙÜŒ'’ -]{1,30}?)(\s+:\s?)(.*)$")  # ROLE : text (capitals, no code)
VISUAL = re.compile(r"^#\s*\[Visuel", re.I)
GIT_SHA = re.compile(r"^[0-9a-f]{7,40}$")
LANGUAGES_SET = {"fr": "French", "en": "English"}
MAX_LINE_WORDS = 60                    # short video: a line is one voice take, hard to follow beyond this
MAX_SENTENCE_WORDS = 35                      # long voice-over: the sentence matters
SHORT_WORDS_PER_MIN = int(config.get("BOARD_SHORT_WPM", "200"))   # spoken words per minute of a short video
MAX_SHORT_SECONDS = int(config.get("BOARD_SHORT_MAX_S", "75"))
SHORT_PATTERN = config.get("BOARD_SHORT_PATTERN")            # regex on a script path: which scripts are short videos
VOICE_PROJECT = config.get("BOARD_VOICE_COST_PROJECT")       # project whose depenses.jsonl measure the voice cost
WORDS_PER_MIN = 165                        # long voice-over
FR_WORDS = {"le", "la", "les", "des", "une", "est", "pas", "que", "qui", "tu", "ton", "ta", "sur", "avec", "pour", "dans", "elle", "il", "mais", "ce"}
EN_WORDS = {"the", "and", "you", "your", "that", "this", "with", "for", "was", "are", "not", "but", "she", "he", "his", "her", "is", "of", "to"}
_lock = threading.Lock()
_memo = {}


class Refusal(Exception):
    def __init__(self, msg, code=400, extra=None):
        super().__init__(msg)
        self.code, self.extra = code, extra or {}


def sha(bytes_count):
    return hashlib.sha1(bytes_count).hexdigest()


def slug(t):
    return re.sub(r"[^a-z0-9]+", "-", t.lower()).strip("-")


def read_text(file_path):
    """(bytes, text, utf8_ok): a file that is not valid UTF-8 is read but never written."""
    with open(file_path, "rb") as f:
        o = f.read()
    try:
        return o, o.decode("utf-8"), True
    except UnicodeDecodeError:
        return o, o.decode("utf-8", "replace"), False


# ---------- analysis of a file ----------

def review_blocks(text_value):
    """Lines of a review text: sections, notes, comments, spoken lines."""
    out = []
    for i, l in enumerate(text_value.split("\n")):
        if l.startswith("## "):
            out.append({"t": "sec", "i": i, "texte": l[3:].strip()})
        elif l.startswith("#>"):
            out.append({"t": "avis", "i": i, "texte": l[2:].strip()})
        elif l.startswith("#"):
            out.append({"t": "visuel" if VISUAL.match(l) else "note", "i": i, "texte": l[1:].strip()})
        else:
            m = REP_A.match(l)
            if m:
                out.append({"t": "rep", "i": i, "id": m.group(1), "role": m.group(3), "texte": m.group(5)})
                continue
            m = REP_B.match(l)
            if m:
                out.append({"t": "rep", "i": i, "id": m.group(1), "role": "", "texte": m.group(3)})
                continue
            m = REP_C.match(l)
            if m:
                out.append({"t": "rep", "i": i, "id": "", "role": m.group(1).strip().lower(), "texte": m.group(3)})
            elif l.strip():
                out.append({"t": "autre", "i": i, "texte": l})
    return out


def json_lines(data):
    return [{"t": "rep", "i": i, "id": str(x[0]), "role": str(x[1]), "texte": str(x[2])} for i, x in enumerate(data)]


def read_json(text_value):
    try:
        data = json.loads(text_value)
    except ValueError:
        return None
    if isinstance(data, list) and data and all(isinstance(x, list) and len(x) == 3 and all(isinstance(y, str) for y in x) for x in data):
        return data
    return None


def json_indent(text_value):
    m = re.match(r"^\[\s*\n( +)\[", text_value)
    return len(m.group(1)) if m else None


def same_json(text_value, data):
    """Does the JSON rewrite byte for byte? Otherwise the page does not edit it."""
    n = json_indent(text_value)
    if not n:
        return False
    output = json.dumps(data, ensure_ascii=False, indent=n)
    return output == text_value or output + "\n" == text_value


def language_of(file_path, text_value):
    name_value = os.path.basename(file_path)
    if re.search(r"-fr\.", name_value):
        return "fr"
    if re.search(r"-en\.", name_value) or re.match(r"^en\d", os.path.basename(os.path.dirname(os.path.dirname(file_path))) if os.path.basename(os.path.dirname(file_path)) == "outils" else os.path.basename(os.path.dirname(file_path))):
        return "en"
    words = re.findall(r"[a-zàâçéèêëîïôûùüÿœ']+", text_value.lower())[:600]
    fr, en = sum(m in FR_WORDS for m in words), sum(m in EN_WORDS for m in words)
    return "en" if en > fr else "fr"


def hard_ones(blocks, file_path):
    """Passages hard to follow by ear, with their cause."""
    reply_list = [(b.get("id") or "", b["texte"]) for b in blocks if b["t"] == "rep"]
    if short(os.path.relpath(file_path, ROOT).replace(os.sep, "/")):
        l = [("line", MAX_LINE_WORDS, i, len(x.split())) for i, x in reply_list]
    else:
        l = [("sentence", MAX_SENTENCE_WORDS, i, len(p.split())) for i, x in reply_list for p in re.split(r"(?<=[.?!])\s+", x) if p]
    return [{"id": i, "mots": n, "max": m, "quoi": what} for what, m, i, n in l if n > m]


def analyze(file_path):
    """Format, blocks and figures of a file, cached until it changes."""
    st = os.stat(file_path)
    key_name = (file_path, st.st_mtime_ns, st.st_size)
    if file_path in _memo and _memo[file_path][0] == key_name:
        return _memo[file_path][1]
    bytes_count, text_value, utf8 = read_text(file_path)
    fmt, blocks, data = "texte", [], None
    if file_path.endswith(".json"):
        data = read_json(text_value)
        if data is not None:
            fmt, blocks = "json", json_lines(data)
    elif file_path.endswith(".txt"):
        b = review_blocks(text_value)
        if any(x["t"] == "rep" for x in b):
            fmt, blocks = "revue", b
    voice = [b["texte"] for b in blocks if b["t"] == "rep"] if fmt != "texte" else [guides.flat(text_value)]
    body = " ".join(voice)
    title_text = None
    if fmt == "revue":
        m = re.search(r"^#\s*(.+)$", text_value, re.M)
        title_text = re.sub(r"\s*\(v\d+[^)]*\)\s*:.*$", "", m.group(1)).strip() if m else None
        if title_text and len(title_text) > 80 and "»" in title_text:   # the title stops at the quotation
            title_text = title_text[:title_text.index("»") + 1]
    elif file_path.endswith(".md"):
        m = re.search(r"^#\s+(.+)$", text_value, re.M)
        title_text = m.group(1).strip() if m else None
    hard_list = hard_ones(blocks, file_path) if fmt != "texte" else []
    r = {"format": fmt, "blocs": blocks, "sha": sha(bytes_count), "taille": len(bytes_count), "texte": text_value, "titre": title_text,
         "mots": len(body.split()), "car": len(body), "tirets": body.count("—"),
         "avis": sum(b["t"] == "avis" for b in blocks), "repliques": sum(b["t"] == "rep" for b in blocks),
         "dures": hard_list, "longues": len(hard_list),
         **{field: check(body) for field, check in plugins.SCRIPT_CHECKS.values()},
         "utf8": utf8, "voix": body, "langue": language_of(file_path, body), "maj": st.st_mtime, "json": data}
    _memo[file_path] = (key_name, r)
    return r


# ---------- catalogue ----------

def folder_ok(name_value):
    return not (name_value in EXCLUDED_SET or name_value.startswith(".") or name_value.endswith(("-secrets", "-reponses", "-importes")))


def episode_of(rel):
    d = os.path.dirname(rel)
    parts = d.split("/")
    if parts and parts[-1] in ("outils", "scripts") and len(parts) > 1:
        parts = parts[:-1]
    return "/".join(parts)


def short(rel):
    return bool(SHORT_PATTERN and re.match(SHORT_PATTERN, rel))


def catalog():
    """All scripts of the content root."""
    found_ones = []
    for project in sorted(os.listdir(ROOT)):
        base = os.path.join(ROOT, project)
        if not os.path.isdir(base) or not folder_ok(project):
            continue
        for folder, under, files_list in os.walk(base):
            rel_d = os.path.relpath(folder, ROOT)
            if rel_d.count(os.sep) >= MAX_DEPTH:
                under[:] = []
            under[:] = sorted(s for s in under if folder_ok(s))
            for n in sorted(files_list):
                if OTHER.match(n) and os.path.isfile(os.path.join(folder, n)):
                    found_ones.append(os.path.join(rel_d, n).replace(os.sep, "/"))
    res, seen = [], set()
    for rel in found_ones:
        i = slug(rel)
        while i in seen:
            i += "-2"
        seen.add(i)
        res.append({"id": i, "chemin": rel, "projet": rel.split("/")[0], "episode": episode_of(rel), "nom": os.path.basename(rel),
                    "courant": bool(CURRENT.match(os.path.basename(rel)))})
    return res


def entry_item(ident):
    return next((e for e in catalog() if e["id"] == ident), None)


def content_of(e, d):
    """Board content whose text this script is."""
    key_name = os.path.basename(e["episode"])
    return next(({"projet": c["projet"], "id": c["id"], "titre": c.get("titre") or c["id"], "statut": c.get("statut")} for c in d["contenus"]
                 if c["projet"] == e["projet"] and c["id"] == key_name), None)


def title_from(e, a, d):
    c = content_of(e, d)
    base = a["titre"] or (c["titre"] if c else None) or os.path.basename(e["episode"]) or e["nom"]
    return base


def debit_et_max(e):
    return (SHORT_WORDS_PER_MIN, MAX_SHORT_SECONDS) if short(e["chemin"]) else (WORDS_PER_MIN, None)


def duration_seconds(words, e):
    return round(words / debit_et_max(e)[0] * 60)


def pair_of(e, all_of):
    """Same text in the other language."""
    m = re.match(r"^(.*?)(-fr|-en)?(\.\w+)$", e["nom"])
    base = m.group(1) + m.group(3)
    others = [x for x in all_of if x["episode"] == e["episode"] and x["id"] != e["id"] and x["courant"]
              and re.sub(r"-(fr|en)(?=\.)", "", x["nom"]) == base]
    return others[0]["id"] if others else None


def resume_text(e, d, all_of=None):
    a = analyze(os.path.join(ROOT, e["chemin"]))
    wpm, mx = debit_et_max(e)
    s = duration_seconds(a["mots"], e)
    c = content_of(e, d)
    return {"id": e["id"], "titre": title_from(e, a, d), "projet": e["projet"], "episode": e["episode"], "chemin": e["chemin"], "nom": e["nom"],
            "format": a["format"], "langue": a["langue"], "mots": a["mots"], "car": a["car"], "secondes": s, "max_s": mx, "mots_par_min": wpm,
            "tirets": a["tirets"], "avis": a["avis"], "longues": a["longues"], "dures": a["dures"],
            **{field: a[field] for field, _ in plugins.SCRIPT_CHECKS.values()},
            "maj": a["maj"], "contenu": c,
            "trop_long": bool(mx and s > mx and not (c and c.get("statut") == "publiée"))}  # an already published episode is not flagged as too long


def flags_list(r):
    s = []
    if r["avis"]:
        s.append("avis")
    if r["tirets"]:
        s.append("tiret")
    if r["trop_long"]:
        s.append("long")
    if r["longues"]:
        s.append("replique")
    s += [name for name, (field, _) in plugins.SCRIPT_CHECKS.items() if r[field]]
    return s


def voice_cost():
    """Measured voice cost in dollars per 1,000 characters."""
    key_name = "cout_voix"
    if key_name in _memo and time.time() - _memo[key_name][0] < 300:
        return _memo[key_name][1]
    c = n = 0
    base = os.path.join(ROOT, VOICE_PROJECT) if VOICE_PROJECT else ""
    for name_value in sorted(os.listdir(base)) if os.path.isdir(base) else []:
        f = os.path.join(base, name_value, "depenses.jsonl")
        if not os.path.isfile(f):
            continue
        for l in open(f, encoding="utf-8", errors="replace"):
            try:
                x = json.loads(l)
            except ValueError:
                continue
            m = re.search(r"(\d+) car", x.get("detail", ""))
            if x.get("outil") == "voix" and "elevenlabs" in x.get("modele", "").lower() and m and isinstance(x.get("cout"), (int, float)):
                c += x["cout"]
                n += int(m.group(1))
    r = round(c / n * 1000, 4) if n >= 500 else None
    _memo[key_name] = (time.time(), r)
    return r


# ---------- one script ----------

def git_history(rel, n=20):
    r = versionner.git("log", f"-n{n}", "--format=%H%x1f%an%x1f%at%x1f%s", "--", rel)
    if r.returncode:
        return []
    out = []
    for l in r.stdout.strip().splitlines():
        h, author, when_at, subject = (l.split("\x1f") + ["", "", "", ""])[:4]
        out.append({"sha": h, "auteur": author, "quand": int(when_at or 0), "sujet": subject})
    return out


def git_text(rel, sha_c):
    if not GIT_SHA.match(sha_c or ""):
        raise Refusal("invalid version")
    r = versionner.git("show", f"{sha_c}:{rel}", bytes_count=True)
    if r.returncode:
        raise Refusal("this version does not contain the file", 404)
    return r.stdout.decode("utf-8", "replace")


def extra_files(e):
    """Review notes (spectateur/ folder of the episode), read on demand."""
    base = os.path.join(ROOT, e["episode"], "spectateur")
    if not os.path.isdir(base):
        return []
    return [{"nom": n, "taille": os.path.getsize(os.path.join(base, n))} for n in sorted(os.listdir(base))
            if n.endswith((".md", ".txt")) and os.path.isfile(os.path.join(base, n)) and os.path.getsize(os.path.join(base, n)) <= 400_000]


def read_only(file_path, a):
    """Why this script cannot be edited from the page (None if it can)."""
    if not a["utf8"]:
        return "This file is not valid UTF-8: saving would damage it, so it is read only here."
    if file_path.endswith(".json") and a["format"] == "texte":
        return "This JSON file is not a list of [id, role, text] lines, so it is read only here: edit it by hand."
    if a["format"] == "json" and not same_json(a["texte"], a["json"]):
        return "This JSON file uses a layout the board cannot rewrite exactly, so it is read only here: edit it by hand."
    return None


def one(d, q):
    ident = (q.get("id") or [""])[0]
    e = entry_item(ident)
    if not e:
        return None
    all_of = catalog()
    a = analyze(os.path.join(ROOT, e["chemin"]))
    r = resume_text(e, d)
    versions = [{"id": x["id"], "nom": x["nom"], "maj": os.path.getmtime(os.path.join(ROOT, x["chemin"]))}
                for x in all_of if x["episode"] == e["episode"] and x["id"] != e["id"] and not x["courant"]]
    return {**r, "texte": a["texte"], "sha": a["sha"], "blocs": a["blocs"], "modifiable_ligne": a["format"] in ("revue", "json"),
            "modifiable_brut": a["format"] in ("revue", "texte") and not e["chemin"].endswith(".json"),
            "lecture_seule": read_only(e["chemin"], a),
            "paire": pair_of(e, all_of), "memes": same_of(e, d), "courant": e["courant"], "versions": versions, "avis_panel": extra_files(e),
            "historique": git_history(e["chemin"]), "cout_1000": voice_cost(), "mots_par_min": debit_et_max(e)[0],
            "signalements": flags_list(r)}


def extra_file(d, q):
    e = entry_item((q.get("id") or [""])[0])
    name_value = (q.get("f") or [""])[0]
    if not e or name_value not in {x["nom"] for x in extra_files(e)}:
        return None
    _, t, _ = read_text(os.path.join(ROOT, e["episode"], "spectateur", name_value))
    return {"nom": name_value, "texte": t}


def git_version(d, q):
    e = entry_item((q.get("id") or [""])[0])
    if not e:
        return None
    try:
        return {"texte": git_text(e["chemin"], (q.get("v") or [""])[0])}
    except Refusal:
        return None


PRIORITY = {"revue": 0, "json": 1, "texte": 2}


def row_list(d):
    """One line per script (an episode in one language)."""
    groups = {}
    for e in catalog():
        if not e["courant"]:
            continue
        r = resume_text(e, d)
        r["signalements"] = flags_list(r)
        a = analyze(os.path.join(ROOT, e["chemin"]))
        r["_texte"], r["_voix"] = a["texte"], a["voix"]
        groups.setdefault((e["episode"], r["langue"]), []).append(r)
    res = []
    for g in groups.values():
        g.sort(key=lambda r: (PRIORITY[r["format"]], r["nom"]))
        p = g[0]
        p["memes"] = [{"id": x["id"], "format": x["format"], "nom": x["nom"]} for x in g[1:]]
        p["maj"] = max(x["maj"] for x in g)
        res.append(p)
    return res


def same_of(e, d):
    """Other current files of the same script."""
    a = analyze(os.path.join(ROOT, e["chemin"]))
    out = []
    for x in catalog():
        if x["id"] != e["id"] and x["courant"] and x["episode"] == e["episode"]:
            b = analyze(os.path.join(ROOT, x["chemin"]))
            if b["langue"] == a["langue"]:
                out.append({"id": x["id"], "format": b["format"], "nom": x["nom"]})
    return out


# ---------- writing ----------

def find_again(a, i, ident, orig, overwrite):
    """Target line: index i if it still has this id, else the only line with that id; else 409."""
    reply_list = [b for b in a["blocs"] if b["t"] == "rep"]
    cur = next((b for b in reply_list if b["i"] == i), None)
    if ident is not None and not (cur and cur["id"] == ident):
        same_ones = [b for b in reply_list if b["id"] == ident]
        cur = same_ones[0] if len(same_ones) == 1 else None
    if not cur:
        raise Refusal(f"line {ident or i} moved or was removed since you opened the script: reload it", 409, {"sha": a["sha"], "texte": a["texte"], "ligne": True})
    if orig is not None and not overwrite and cur["texte"] != orig:
        raise Refusal(f"line {cur['id']} changed since you opened the script: reload it", 409, {"sha": a["sha"], "texte": a["texte"], "ligne": True})
    return cur


def apply_rows(a, e, rows_list, overwrite=False):
    """Replace the text of given lines, found by id; `orig` must be their current text."""
    if not isinstance(rows_list, dict) or not rows_list:
        raise Refusal("nothing to change")
    text_value = a["texte"]
    targets = []
    for k, v in rows_list.items():
        i = int(k)
        ident, orig, fresh_one = (v.get("id"), v.get("orig"), v.get("texte")) if isinstance(v, dict) else (None, None, v)
        if isinstance(v, dict) and not isinstance(ident, str):
            raise Refusal("id expected")
        b = find_again(a, i, ident, orig, overwrite)
        targets.append((b["i"], clean_up(fresh_one)))
    if a["format"] == "json":
        data = json.loads(text_value)
        if not same_json(text_value, data):
            raise Refusal("this JSON file uses a layout the board cannot reproduce exactly: edit it by hand")
        for i, fresh_one in targets:
            if not 0 <= i < len(data):
                raise Refusal("unknown line")
            data[i][2] = fresh_one
        n = json_indent(text_value)
        output = json.dumps(data, ensure_ascii=False, indent=n) + ("\n" if text_value.endswith("\n") else "")
        return output
    if a["format"] != "revue":
        raise Refusal("this script can only be edited as raw text")
    ls = text_value.split("\n")
    for i, fresh_one in targets:
        if not 0 <= i < len(ls):
            raise Refusal("unknown line")
        m = REP_A.match(ls[i])
        if m:
            ls[i] = ls[i][:m.start(5)] + fresh_one
            continue
        m = REP_B.match(ls[i]) or REP_C.match(ls[i])
        if not m:
            raise Refusal("this line is not a spoken line")
        ls[i] = ls[i][:m.start(3)] + fresh_one
    return "\n".join(ls)


def clean_up(v):
    if not isinstance(v, str):
        raise Refusal("text expected")
    if "\x00" in v:
        raise Refusal("forbidden character")
    return re.sub(r"\s*\n\s*", " ", v).strip()


def write_file(file_path, text_value):
    """Atomic write in the same folder, keeping mode and owner."""
    folder = os.path.dirname(file_path)
    mode = os.stat(file_path).st_mode & 0o7777 if os.path.exists(file_path) else 0o644
    fd, tmp = tempfile.mkstemp(prefix=".tmp-" + os.path.basename(file_path), dir=folder)
    try:
        with os.fdopen(fd, "wb") as f:
            f.write(text_value.encode("utf-8"))
            f.flush()
            os.fsync(f.fileno())
        os.chmod(tmp, mode)
        os.replace(tmp, file_path)
    except BaseException:
        if os.path.exists(tmp):
            os.unlink(tmp)
        raise


def own_file(rel):
    """Is the file identical to HEAD? Uncommitted changes of someone else must not be committed."""
    r = versionner.git("status", "--porcelain", "--", rel)
    return r.returncode == 0 and r.stdout.strip() == ""


def commit_it(rel, summary_text):
    """Commit this single file."""
    if not config.flag("BOARD_AUTOCOMMIT"):
        return "skipped", "not committed: automatic commits are off"
    try:
        reason = versionner.repo_state_ok()
    except RuntimeError as ex:
        return "skipped", str(ex)
    if reason:
        return "skipped", f"not committed: {reason}"
    g = versionner.git
    a = g("add", "--", rel)
    if a.returncode:
        return "failed", "git add failed: " + (a.stderr or "").strip()[-160:]
    c = g("-c", f"user.name={AUTHOR[0]}", "-c", f"user.email={AUTHOR[1]}", "-c", "commit.gpgsign=false", "commit", "-q",
          "-m", f"Script edited in the content board: {rel}", "-m", summary_text, "--", rel)
    if c.returncode:
        output = ((c.stdout or "") + (c.stderr or "")).strip()
        return ("ok", "nothing to commit") if "nothing to commit" in output or "no changes added" in output else ("failed", output[-200:])
    return "ok", "committed"


def push_later():
    def work_item():
        time.sleep(1)
        try:
            status, msg = versionner.push_it()
            if msg:
                print(f"push (scripts) {status}: {msg}", file=sys.stderr, flush=True)
        except Exception as ex:  # noqa: BLE001
            print(f"push (scripts) failed: {type(ex).__name__} {ex}", file=sys.stderr, flush=True)
    threading.Thread(target=work_item, daemon=True).start()


def record(d, body, push_it=True):
    """POST /api/script-ecrire: {id, base, mode: "lignes"|"texte", lignes | texte}. Returns (code, object)."""
    try:
        if not isinstance(body, dict):
            raise Refusal("JSON body expected")
        ident, base, mode = body.get("id"), body.get("base"), body.get("mode")
        if not isinstance(ident, str) or not isinstance(base, str) or mode not in ("lignes", "texte"):
            raise Refusal("id, base and mode are required")
        e = entry_item(ident)
        if not e:
            raise Refusal("unknown script")
        if not e["courant"]:
            raise Refusal("an older version is read only")
        file_path = os.path.join(ROOT, e["chemin"])
        os.makedirs(config.CACHE, exist_ok=True)
        with _lock, open(os.path.join(config.CACHE, "scripts.lock"), "w") as vf:
            fcntl.flock(vf, fcntl.LOCK_EX)
            _memo.pop(file_path, None)
            a = analyze(file_path)
            if a["sha"] != base:
                raise Refusal("this script changed on disk since you opened it", 409, {"sha": a["sha"], "texte": a["texte"], "maj": a["maj"]})
            if not a["utf8"] or read_only(e["chemin"], a):
                raise Refusal(read_only(e["chemin"], a) or "this file is read only here")
            clean_one = own_file(e["chemin"])
            if mode == "lignes":
                new_one = apply_rows(a, e, body.get("lignes"), body.get("ecraser") is True)
            else:
                new_one = body.get("texte")
                if not isinstance(new_one, str) or "\x00" in new_one:
                    raise Refusal("text expected")
                if a["format"] == "json":
                    raise Refusal("a JSON script is edited line by line (ids and roles stay fixed)")
            try:
                new_one.encode("utf-8")
            except UnicodeEncodeError:
                raise Refusal("unreadable character") from None
            if len(new_one.encode("utf-8")) > MAX_SIZE:
                raise Refusal(f"too long ({MAX_SIZE // 1000} KB at most)", 413)
            if new_one == a["texte"]:
                return 200, {"ok": True, "message": "Nothing changed.", "sha": a["sha"], "commit": "none"}
            if a["format"] == "revue" and mode == "texte" and not any(b["t"] == "rep" for b in review_blocks(new_one)):
                raise Refusal("no spoken line left: this would turn the review text into plain text")
            write_file(file_path, new_one)
            _memo.pop(file_path, None)
            b = analyze(file_path)
            if clean_one:
                status, msg = commit_it(e["chemin"], f"{b['mots']} words, {b['repliques']} spoken lines, edited from the board")
            else:
                status, msg = "skipped", "not committed: this file had changes nobody committed yet (Claude's session); they will be committed together"
        if push_it and status == "ok" and msg == "committed":
            push_later()
        return 200, {"ok": True, "message": "Saved." if status == "ok" else f"Saved. {msg}", "sha": b["sha"], "commit": status, "detail": msg}
    except Refusal as r:
        return r.code, {"erreur": str(r), **r.extra}
    except (ValueError, KeyError) as ex:
        return 400, {"erreur": f"invalid request ({type(ex).__name__})"}


former_names.install(__name__)
