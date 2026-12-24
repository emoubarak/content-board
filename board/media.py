"""Music and LoRA tabs of a project page: tracks of the `musique/` folders (identical copies merged, origin read from the
JSON of the same name), and <project>/commun/lora/loras.tsv."""
import csv, hashlib, json, os, re, time

import api
from collect import ROOT
import storage  # noqa: E402
import former_names  # noqa: E402

EXT_AUDIO = {".mp3": "audio/mpeg", ".wav": "audio/wav", ".m4a": "audio/mp4", ".ogg": "audio/ogg", ".flac": "audio/flac"}
SKIPPED = {"node_modules", ".git", "planches", "tableau-cache", ".hyperframes", "rendu", "brut", "plans"}
_cache = {}   # project to (time, tracks)
CACHE_TTL = 120


def _pid(project):
    p = os.path.basename(project or "")
    return p if p and not p.startswith(".") and os.path.isdir(os.path.join(ROOT, p)) else None


def _fingerprint(file_path, size_of):
    h = hashlib.sha1(str(size_of).encode())
    with open(file_path, "rb") as f:
        h.update(f.read(1 << 16))
        if size_of > 1 << 17:
            f.seek(-(1 << 16), 2)
            h.update(f.read())
    return h.hexdigest()[:16]


def _meta(file_path):
    j = os.path.splitext(file_path)[0] + ".json"
    try:
        with open(j, encoding="utf-8") as f:
            m = json.load(f)
        return m if isinstance(m, dict) else {}
    except (OSError, ValueError):
        return {}


def pieces(pid):
    """Unique tracks of a project, with their server-side path."""
    t = _cache.get(pid)
    if t and time.time() - t[0] < CACHE_TTL:
        return t[1]
    base, per_id = os.path.join(ROOT, pid), {}
    for d, dirs, files_list in os.walk(base):
        dirs[:] = [x for x in dirs if x not in SKIPPED and not x.endswith("-secrets") and not x.startswith(".")]
        if os.path.basename(d) != "musique":
            continue
        for n in sorted(files_list):
            ext = os.path.splitext(n)[1].lower()
            if ext not in EXT_AUDIO:
                continue
            ch = os.path.join(d, n)
            try:
                st = os.stat(ch)
                ident = _fingerprint(ch, st.st_size)
            except OSError:
                continue
            rel = os.path.relpath(d, base).split(os.sep)
            while rel and rel[-1] in ("musique", "assets"):
                rel = rel[:-1]
            where_at = "Shared" if not rel or rel[0] == "commun" else rel[-1]   # the content using it (folder above assets/)
            m = _meta(ch)
            e = per_id.get(ident)
            if e is None:
                e = per_id[ident] = {"id": ident, "nom": os.path.splitext(n)[0], "chemin": ch, "ext": ext, "taille": st.st_size,
                                     "date": time.strftime("%Y-%m-%d", time.localtime(st.st_mtime)), "utilise": [], "meta": {}}
            if m and not e["meta"]:
                e["meta"] = m
            if where_at not in e["utilise"]:
                e["utilise"].append(where_at)
            e["date"] = min(e["date"], time.strftime("%Y-%m-%d", time.localtime(st.st_mtime)))
    expenses = {}   # track name to the music line of depenses.jsonl
    for d, dirs, files_list in os.walk(base):
        dirs[:] = [x for x in dirs if x not in SKIPPED and x != "assets" and not x.endswith("-secrets") and not x.startswith(".")]
        if "depenses.jsonl" in files_list:
            with open(os.path.join(d, "depenses.jsonl"), encoding="utf-8", errors="replace") as f:
                for l in f:
                    try:
                        r = json.loads(l)
                    except ValueError:
                        continue
                    if isinstance(r, dict) and r.get("outil") in ("musique", "chanson") and r.get("detail"):
                        expenses.setdefault(str(r["detail"]).split()[0], r)
    out = []
    for e in per_id.values():
        m = e.pop("meta")
        if not m and e["nom"] in expenses:
            r = expenses[e["nom"]]
            m = {"modele": r.get("modele"), "cout": r.get("cout")}
        if m.get("consigne") or m.get("modele"):
            src = "generated"
        elif m.get("licence") or m.get("source") or re.search(r"-\d{6}$", e["nom"]):   # stock library name (author-title-123456)
            src = "library"
        else:
            src = "unknown"
        e.update(source=src, prompt=m.get("consigne") or m.get("note") or "", modele=m.get("modele") or "",
                 cout=m.get("cout") if isinstance(m.get("cout"), (int, float)) else None,
                 duree=m.get("duree") if isinstance(m.get("duree"), (int, float)) else None,
                 titre=m.get("titre") or "", auteur=m.get("auteur") or "", licence=m.get("licence") or "", page=m.get("page") or "")
        e["utilise"].sort(key=lambda x: (x != "Shared", x))
        out.append(e)
    # same name without origin: one track with N versions
    fus = {}
    for e in out:
        e["versions"] = 1
        k = e["nom"] if e["source"] == "unknown" else e["id"]
        if k in fus:
            f = fus[k]
            f["versions"] += 1
            f["utilise"] += [x for x in e["utilise"] if x not in f["utilise"]]
            f["date"] = max(f["date"], e["date"])
        else:
            fus[k] = e
    out = list(fus.values())
    # edit of a known track: its name starts with the original's
    known_ones = sorted((e["nom"] for e in out), key=len, reverse=True)
    for e in out:
        if e["source"] == "unknown":
            parent = next((c for c in known_ones if e["nom"] != c and e["nom"].startswith(c + "-")), None)
            if parent:
                e.update(source="edit", parent=parent)
    out.sort(key=lambda e: e["date"], reverse=True)
    out.sort(key=lambda e: e["source"] != "generated")
    _cache[pid] = (time.time(), out)
    return out


def has_music(pid):
    base = os.path.join(ROOT, pid)
    for d, dirs, files_list in os.walk(base):
        dirs[:] = [x for x in dirs if x not in SKIPPED and not x.endswith("-secrets") and not x.startswith(".")]
        if os.path.basename(d) == "musique" and any(os.path.splitext(n)[1].lower() in EXT_AUDIO for n in files_list):
            return True
    return False


def audio_path(project, ident):
    pid = _pid(project)
    if not pid:
        return None
    return next((e["chemin"] for e in pieces(pid) if e["id"] == ident), None)


def music_view(d, q):
    pid = _pid((q.get("projet") or [""])[0])
    if not pid:
        return None
    items = [{k: v for k, v in e.items() if k != "chemin"} for e in pieces(pid)]
    gen = [e for e in items if e["source"] == "generated"]
    return {"items": items, "total": len(items), "generes": len(gen),
            "cout": round(sum(e["cout"] or 0 for e in gen), 2) if gen else None}


LORA_FILE = os.path.join("commun", "lora", "loras.tsv")


def has_lora(pid):
    return os.path.exists(os.path.join(ROOT, pid, LORA_FILE))


def lora_view(d, q):
    pid = _pid((q.get("projet") or [""])[0])
    if not pid or not has_lora(pid):
        return {"items": []}
    with open(os.path.join(ROOT, pid, LORA_FILE), encoding="utf-8") as f:
        rows_list = [r for r in storage.rows(csv.DictReader(f, delimiter="\t")) if r.get("fichier")]
    for r in rows_list:
        r["exemples"] = [x for x in (r.get("exemples") or "").split() if _lora_image(pid, x)]
        r["present"] = os.path.exists(os.path.join(ROOT, pid, "commun", "lora", os.path.basename(r["fichier"])))
    return {"items": rows_list}


def _lora_image(pid, name_value):
    n = os.path.basename(name_value or "")
    if not n or os.path.splitext(n)[1].lower() not in (".jpg", ".jpeg", ".png", ".webp"):
        return None
    ch = os.path.join(ROOT, pid, "commun", "lora", "exemples", n)
    return ch if os.path.isfile(ch) else None


def image_lora(project, name_value):
    pid = _pid(project)
    return _lora_image(pid, name_value) if pid else None


api.VIEWS["musique"] = music_view
api.VIEWS["lora"] = lora_view


former_names.install(__name__)
