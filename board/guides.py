"""Guides: the Markdown files of docs/, grouped by theme (docs/sommaire.json). The browser only sends ids, never paths."""
import config
import json, os, re, unicodedata
import former_names  # noqa: E402

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = config.ROOT
DOCS = os.path.join(ROOT, "docs")
REPO_DIR = config.get("BOARD_DOCS_URL")   # web address of the docs folder, for links between guides
TO_SORT = {"id": "a-classer", "nom": "Unsorted", "description": "Guides found in docs/ but missing from the contents file."}
VO = re.compile(r"\s*\((?:VO :|Original:)\s*«[^»]*»([^()]*)\)")  # original quote and its source after the comma


def p1(q, k, d=""):
    v = q.get(k)
    return (v[0] if isinstance(v, list) else v) if v else d


def flat(t):
    """Plain text for search and excerpts."""
    t = VO.sub(lambda m: f" ({m.group(1).strip(' ,')})" if m.group(1).strip(" ,") else "", t)
    t = re.sub(r"\[([^\]]*)\]\([^)]*\)", r"\1", t)
    t = re.sub(r"^#+\s*", "", t, flags=re.M)
    t = re.sub(r"[*`|]", "", t)
    t = re.sub(r"^\s*([-:]+\s*)+$", "", t, flags=re.M)
    return re.sub(r"\s+", " ", t).strip()


def strip_accents(t):
    return "".join(c for c in unicodedata.normalize("NFD", t.lower()) if unicodedata.category(c) != "Mn")


def catalog():
    try:
        with open(os.path.join(DOCS, "sommaire.json"), encoding="utf-8") as f:
            s = json.load(f)
    except (OSError, ValueError) as e:
        s = {"themes": [], "guides": [], "erreur": f"sommaire.json unreadable: {type(e).__name__}"}
    themes = list(s.get("themes", []))
    guides, seen = [], set()
    for g in s.get("guides", []):
        file_path = os.path.normpath(os.path.join(DOCS, g.get("fichier", "")))
        if not file_path.startswith(DOCS + os.sep) or not file_path.endswith(".md") or not os.path.isfile(file_path):
            continue
        seen.add(file_path)
        guides.append({**g, "chemin": file_path})
    for folder, _, files_list in sorted(os.walk(DOCS)):
        for n in sorted(files_list):
            file_path = os.path.join(folder, n)
            if n.endswith(".md") and n != "README.md" and file_path not in seen:
                rel = os.path.relpath(file_path, DOCS)
                guides.append({"id": "a-classer-" + re.sub(r"[^a-z0-9]+", "-", rel.lower()).strip("-"), "fichier": rel,
                               "theme": TO_SORT["id"], "plateformes": [], "resume": "", "chemin": file_path})
    if any(g["theme"] == TO_SORT["id"] for g in guides):
        themes.append(TO_SORT)
    known_ones = {t["id"] for t in themes}
    for g in guides:
        if g["theme"] not in known_ones:
            g["theme"] = TO_SORT["id"]
            if TO_SORT not in themes:
                themes.append(TO_SORT)
        with open(g["chemin"], encoding="utf-8") as f:
            g["md"] = f.read()
        m = re.search(r"^#\s+(.+)$", g["md"], re.M)
        g["titre"] = m.group(1).strip() if m else os.path.basename(g["fichier"])[:-3]
        g["texte"] = flat(re.sub(r"^#\s+.+$", "", g["md"], count=1, flags=re.M))  # the title is already shown
        g["mots"] = len(g["texte"].split())
        g["maj"] = os.path.getmtime(g["chemin"])
    return themes, guides, s.get("date", "")


def light(g):
    return {k: g[k] for k in ("id", "titre", "theme", "plateformes", "resume", "mots")}


def excerpts(text_value, words, n=2, wide=90):
    base = strip_accents(text_value)
    seen, out = [], []
    for m in words:
        i = base.find(m)
        while i >= 0 and len(out) < n:
            if all(abs(i - j) > wide for j in seen):
                seen.append(i)
                a, b = max(0, i - wide), min(len(text_value), i + len(m) + wide)
                while 0 < a < i and text_value[a - 1] != " ":  # cut between two words
                    a += 1
                while b < len(text_value) and text_value[b - 1] != " " and b < i + len(m) + wide + 25:
                    b += 1
                out.append(("… " if a else "") + text_value[a:b].strip() + (" …" if b < len(text_value) else ""))
            i = base.find(m, i + 1)
    return out


def items_list(d, q):
    themes, guides, date = catalog()
    filter_by = {v for v in q.get("plateforme", []) if v}
    text_value = strip_accents(p1(q, "q").strip())
    words = [m for m in re.split(r"\s+", text_value) if len(m) > 1]
    facets = {}
    for g in guides:
        for p in g["plateformes"]:
            facets[p] = facets.get(p, 0) + 1
    res = []
    for g in guides:
        if filter_by and not filter_by & set(g["plateformes"]):
            continue
        r = light(g)
        if words:
            base = strip_accents(g["titre"] + " " + g["resume"] + " " + g["texte"])
            if not all(m in base for m in words):
                continue
            body = strip_accents(g["texte"])
            r["score"] = (30 * sum(m in strip_accents(g["titre"]) for m in words) + 10 * sum(m in strip_accents(g["resume"]) for m in words)
                          + sum(min(body.count(m), 10) for m in words))  # a long file does not win by repetition alone
            if g["theme"] == "sources":  # summaries before detailed notes
                r["score"] = r["score"] * 0.4
            r["extraits"] = excerpts(g["texte"], words)
        res.append(r)
    if words:
        res.sort(key=lambda r: -r["score"])
    return {"themes": [t for t in themes if any(r["theme"] == t["id"] for r in res) or not (words or filter_by)],
            "guides": res, "total": len(guides), "facettes": {"plateforme": facets}, "date": date,
            "erreur": None}


def one(d, q):
    themes, guides, date = catalog()
    ident = p1(q, "id")
    i = next((k for k, g in enumerate(guides) if g["id"] == ident), None)
    if i is None:
        return None
    g = guides[i]
    t = next((t for t in themes if t["id"] == g["theme"]), TO_SORT)
    folder = os.path.dirname(g["chemin"])
    links = {}  # relative link to guide id
    for h in guides:
        links[os.path.relpath(h["chemin"], folder)] = h["id"]
    neighbor = lambda k: light(guides[k]) if 0 <= k < len(guides) else None
    return {**light(g), "md": g["md"], "theme_nom": t["nom"], "liens": links, "date": date,
            "fichier": g["fichier"], "github": REPO_DIR + g["fichier"],
            "precedent": neighbor(i - 1), "suivant": neighbor(i + 1)}


former_names.install(__name__)
