"""Guides: the Markdown files of docs/, grouped by theme (docs/sommaire.json). The browser only sends ids, never paths."""
import config
import json, os, re, unicodedata

ICI = os.path.dirname(os.path.abspath(__file__))
RACINE = config.ROOT
DOCS = os.path.join(RACINE, "docs")
DEPOT = config.get("BOARD_DOCS_URL")   # web address of the docs folder, for links between guides
A_CLASSER = {"id": "a-classer", "nom": "Unsorted", "description": "Guides found in docs/ but missing from the contents file."}
VO = re.compile(r"\s*\((?:VO :|Original:)\s*«[^»]*»([^()]*)\)")  # original quote and its source after the comma


def p1(q, k, d=""):
    v = q.get(k)
    return (v[0] if isinstance(v, list) else v) if v else d


def plat(t):
    """Plain text for search and excerpts."""
    t = VO.sub(lambda m: f" ({m.group(1).strip(' ,')})" if m.group(1).strip(" ,") else "", t)
    t = re.sub(r"\[([^\]]*)\]\([^)]*\)", r"\1", t)
    t = re.sub(r"^#+\s*", "", t, flags=re.M)
    t = re.sub(r"[*`|]", "", t)
    t = re.sub(r"^\s*([-:]+\s*)+$", "", t, flags=re.M)
    return re.sub(r"\s+", " ", t).strip()


def sans_accents(t):
    return "".join(c for c in unicodedata.normalize("NFD", t.lower()) if unicodedata.category(c) != "Mn")


def catalogue():
    try:
        with open(os.path.join(DOCS, "sommaire.json"), encoding="utf-8") as f:
            s = json.load(f)
    except (OSError, ValueError) as e:
        s = {"themes": [], "guides": [], "erreur": f"sommaire.json unreadable: {type(e).__name__}"}
    themes = list(s.get("themes", []))
    guides, vus = [], set()
    for g in s.get("guides", []):
        chemin = os.path.normpath(os.path.join(DOCS, g.get("fichier", "")))
        if not chemin.startswith(DOCS + os.sep) or not chemin.endswith(".md") or not os.path.isfile(chemin):
            continue
        vus.add(chemin)
        guides.append({**g, "chemin": chemin})
    for dossier, _, fichiers in sorted(os.walk(DOCS)):
        for n in sorted(fichiers):
            chemin = os.path.join(dossier, n)
            if n.endswith(".md") and n != "README.md" and chemin not in vus:
                rel = os.path.relpath(chemin, DOCS)
                guides.append({"id": "a-classer-" + re.sub(r"[^a-z0-9]+", "-", rel.lower()).strip("-"), "fichier": rel,
                               "theme": A_CLASSER["id"], "plateformes": [], "resume": "", "chemin": chemin})
    if any(g["theme"] == A_CLASSER["id"] for g in guides):
        themes.append(A_CLASSER)
    connus = {t["id"] for t in themes}
    for g in guides:
        if g["theme"] not in connus:
            g["theme"] = A_CLASSER["id"]
            if A_CLASSER not in themes:
                themes.append(A_CLASSER)
        with open(g["chemin"], encoding="utf-8") as f:
            g["md"] = f.read()
        m = re.search(r"^#\s+(.+)$", g["md"], re.M)
        g["titre"] = m.group(1).strip() if m else os.path.basename(g["fichier"])[:-3]
        g["texte"] = plat(re.sub(r"^#\s+.+$", "", g["md"], count=1, flags=re.M))  # the title is already shown
        g["mots"] = len(g["texte"].split())
        g["maj"] = os.path.getmtime(g["chemin"])
    return themes, guides, s.get("date", "")


def leger(g):
    return {k: g[k] for k in ("id", "titre", "theme", "plateformes", "resume", "mots")}


def extraits(texte, mots, n=2, large=90):
    base = sans_accents(texte)
    vus, out = [], []
    for m in mots:
        i = base.find(m)
        while i >= 0 and len(out) < n:
            if all(abs(i - j) > large for j in vus):
                vus.append(i)
                a, b = max(0, i - large), min(len(texte), i + len(m) + large)
                while 0 < a < i and texte[a - 1] != " ":  # cut between two words
                    a += 1
                while b < len(texte) and texte[b - 1] != " " and b < i + len(m) + large + 25:
                    b += 1
                out.append(("… " if a else "") + texte[a:b].strip() + (" …" if b < len(texte) else ""))
            i = base.find(m, i + 1)
    return out


def liste(d, q):
    themes, guides, date = catalogue()
    filtre = {v for v in q.get("plateforme", []) if v}
    texte = sans_accents(p1(q, "q").strip())
    mots = [m for m in re.split(r"\s+", texte) if len(m) > 1]
    facettes = {}
    for g in guides:
        for p in g["plateformes"]:
            facettes[p] = facettes.get(p, 0) + 1
    res = []
    for g in guides:
        if filtre and not filtre & set(g["plateformes"]):
            continue
        r = leger(g)
        if mots:
            base = sans_accents(g["titre"] + " " + g["resume"] + " " + g["texte"])
            if not all(m in base for m in mots):
                continue
            corps = sans_accents(g["texte"])
            r["score"] = (30 * sum(m in sans_accents(g["titre"]) for m in mots) + 10 * sum(m in sans_accents(g["resume"]) for m in mots)
                          + sum(min(corps.count(m), 10) for m in mots))  # a long file does not win by repetition alone
            if g["theme"] == "sources":  # summaries before detailed notes
                r["score"] = r["score"] * 0.4
            r["extraits"] = extraits(g["texte"], mots)
        res.append(r)
    if mots:
        res.sort(key=lambda r: -r["score"])
    return {"themes": [t for t in themes if any(r["theme"] == t["id"] for r in res) or not (mots or filtre)],
            "guides": res, "total": len(guides), "facettes": {"plateforme": facettes}, "date": date,
            "erreur": None}


def un(d, q):
    themes, guides, date = catalogue()
    ident = p1(q, "id")
    i = next((k for k, g in enumerate(guides) if g["id"] == ident), None)
    if i is None:
        return None
    g = guides[i]
    t = next((t for t in themes if t["id"] == g["theme"]), A_CLASSER)
    dossier = os.path.dirname(g["chemin"])
    liens = {}  # relative link to guide id
    for h in guides:
        liens[os.path.relpath(h["chemin"], dossier)] = h["id"]
    voisin = lambda k: leger(guides[k]) if 0 <= k < len(guides) else None
    return {**leger(g), "md": g["md"], "theme_nom": t["nom"], "liens": liens, "date": date,
            "fichier": g["fichier"], "github": DEPOT + g["fichier"],
            "precedent": voisin(i - 1), "suivant": voisin(i + 1)}
