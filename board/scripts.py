"""Spoken scripts of the videos (Scripts page): read, review, edit and save. A script is a `script*.txt|json|md` file
under a project. Three formats: review text (`H01 role | line`), script.json ([id, role, text]) and free text.
Saving never overwrites a newer version (checksum) and never touches ids or roles."""
import config
import plugins
import fcntl, hashlib, json, os, re, sys, tempfile, threading, time

ICI = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, ICI)
import collect as collecte  # noqa: E402
import guides  # noqa: E402
import autocommit as versionner  # noqa: E402

RACINE = collecte.RACINE
EXCLUS = {"spectateur", "recherche", "brut", "assets", "montage", "rendu", "rendus", "qa", "reference", "vendor", "node_modules", "__pycache__",
          "tableau", "docs", "comptes", "contenu-secrets", *config.names("BOARD_SCRIPT_EXCLUDE"), "stats", "archives",
          "audio", "audio_short", "verif", "publication", "renders"}
COURANT = re.compile(r"^script(-a-relire|-voix)?(-fr|-en)?\.(txt|json|md)$")
AUTRE = re.compile(r"^script.*\.(txt|json|md)$")
PROFONDEUR_MAX = 6
TAILLE_MAX = 400_000                      # bytes of a text sent by the page
AUTEUR = ("Content board", versionner.AUTEUR_TABLEAU[1])
REP_A = re.compile(r"^([A-Z]+\d+[a-z]?)(\s+)([^\s|:]+)(\s*\|\s?)(.*)$")      # H01 role | text
REP_B = re.compile(r"^([A-Z]+\d+[a-z]?)(\s*:\s?)(.*)$")                      # H01 : text
REP_C = re.compile(r"^([A-ZÀÂÇÉÈÊËÎÏÔÛÙÜŒ][A-ZÀÂÇÉÈÊËÎÏÔÛÙÜŒ'’ -]{1,30}?)(\s+:\s?)(.*)$")  # ROLE : text (capitals, no code)
VISUEL = re.compile(r"^#\s*\[Visuel", re.I)
SHA_GIT = re.compile(r"^[0-9a-f]{7,40}$")
LANGUES = {"fr": "French", "en": "English"}
MOTS_MAX_REPLIQUE = 60                    # short video: a line is one voice take, hard to follow beyond this
MOTS_MAX_PHRASE = 35                      # long voice-over: the sentence matters
MOTS_PAR_MIN_COURT = int(config.get("BOARD_SHORT_WPM", "200"))   # spoken words per minute of a short video
MAX_COURT_S = int(config.get("BOARD_SHORT_MAX_S", "75"))
SHORT_PATTERN = config.get("BOARD_SHORT_PATTERN")            # regex on a script path: which scripts are short videos
VOICE_PROJECT = config.get("BOARD_VOICE_COST_PROJECT")       # project whose depenses.jsonl measure the voice cost
MOTS_PAR_MIN = 165                        # long voice-over
FR_MOTS = {"le", "la", "les", "des", "une", "est", "pas", "que", "qui", "tu", "ton", "ta", "sur", "avec", "pour", "dans", "elle", "il", "mais", "ce"}
EN_MOTS = {"the", "and", "you", "your", "that", "this", "with", "for", "was", "are", "not", "but", "she", "he", "his", "her", "is", "of", "to"}
_verrou = threading.Lock()
_memo = {}


class Refus(Exception):
    def __init__(self, msg, code=400, extra=None):
        super().__init__(msg)
        self.code, self.extra = code, extra or {}


def sha(octets):
    return hashlib.sha1(octets).hexdigest()


def slug(t):
    return re.sub(r"[^a-z0-9]+", "-", t.lower()).strip("-")


def lire_texte(chemin):
    """(bytes, text, utf8_ok): a file that is not valid UTF-8 is read but never written."""
    with open(chemin, "rb") as f:
        o = f.read()
    try:
        return o, o.decode("utf-8"), True
    except UnicodeDecodeError:
        return o, o.decode("utf-8", "replace"), False


# ---------- analysis of a file ----------

def blocs_revue(texte):
    """Lines of a review text: sections, notes, comments, spoken lines."""
    out = []
    for i, l in enumerate(texte.split("\n")):
        if l.startswith("## "):
            out.append({"t": "sec", "i": i, "texte": l[3:].strip()})
        elif l.startswith("#>"):
            out.append({"t": "avis", "i": i, "texte": l[2:].strip()})
        elif l.startswith("#"):
            out.append({"t": "visuel" if VISUEL.match(l) else "note", "i": i, "texte": l[1:].strip()})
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


def lignes_json(data):
    return [{"t": "rep", "i": i, "id": str(x[0]), "role": str(x[1]), "texte": str(x[2])} for i, x in enumerate(data)]


def lire_json(texte):
    try:
        data = json.loads(texte)
    except ValueError:
        return None
    if isinstance(data, list) and data and all(isinstance(x, list) and len(x) == 3 and all(isinstance(y, str) for y in x) for x in data):
        return data
    return None


def indentation_json(texte):
    m = re.match(r"^\[\s*\n( +)\[", texte)
    return len(m.group(1)) if m else None


def json_identique(texte, data):
    """Does the JSON rewrite byte for byte? Otherwise the page does not edit it."""
    n = indentation_json(texte)
    if not n:
        return False
    sortie = json.dumps(data, ensure_ascii=False, indent=n)
    return sortie == texte or sortie + "\n" == texte


def langue_de(chemin, texte):
    nom = os.path.basename(chemin)
    if re.search(r"-fr\.", nom):
        return "fr"
    if re.search(r"-en\.", nom) or re.match(r"^en\d", os.path.basename(os.path.dirname(os.path.dirname(chemin))) if os.path.basename(os.path.dirname(chemin)) == "outils" else os.path.basename(os.path.dirname(chemin))):
        return "en"
    mots = re.findall(r"[a-zàâçéèêëîïôûùüÿœ']+", texte.lower())[:600]
    fr, en = sum(m in FR_MOTS for m in mots), sum(m in EN_MOTS for m in mots)
    return "en" if en > fr else "fr"


def dures(blocs, chemin):
    """Passages hard to follow by ear, with their cause."""
    reps = [(b.get("id") or "", b["texte"]) for b in blocs if b["t"] == "rep"]
    if court(os.path.relpath(chemin, RACINE).replace(os.sep, "/")):
        l = [("line", MOTS_MAX_REPLIQUE, i, len(x.split())) for i, x in reps]
    else:
        l = [("sentence", MOTS_MAX_PHRASE, i, len(p.split())) for i, x in reps for p in re.split(r"(?<=[.?!])\s+", x) if p]
    return [{"id": i, "mots": n, "max": m, "quoi": quoi} for quoi, m, i, n in l if n > m]


def analyser(chemin):
    """Format, blocks and figures of a file, cached until it changes."""
    st = os.stat(chemin)
    cle = (chemin, st.st_mtime_ns, st.st_size)
    if chemin in _memo and _memo[chemin][0] == cle:
        return _memo[chemin][1]
    octets, texte, utf8 = lire_texte(chemin)
    fmt, blocs, data = "texte", [], None
    if chemin.endswith(".json"):
        data = lire_json(texte)
        if data is not None:
            fmt, blocs = "json", lignes_json(data)
    elif chemin.endswith(".txt"):
        b = blocs_revue(texte)
        if any(x["t"] == "rep" for x in b):
            fmt, blocs = "revue", b
    voix = [b["texte"] for b in blocs if b["t"] == "rep"] if fmt != "texte" else [guides.plat(texte)]
    corps = " ".join(voix)
    titre = None
    if fmt == "revue":
        m = re.search(r"^#\s*(.+)$", texte, re.M)
        titre = re.sub(r"\s*\(v\d+[^)]*\)\s*:.*$", "", m.group(1)).strip() if m else None
        if titre and len(titre) > 80 and "»" in titre:   # the title stops at the quotation
            titre = titre[:titre.index("»") + 1]
    elif chemin.endswith(".md"):
        m = re.search(r"^#\s+(.+)$", texte, re.M)
        titre = m.group(1).strip() if m else None
    durs = dures(blocs, chemin) if fmt != "texte" else []
    r = {"format": fmt, "blocs": blocs, "sha": sha(octets), "taille": len(octets), "texte": texte, "titre": titre,
         "mots": len(corps.split()), "car": len(corps), "tirets": corps.count("—"),
         "avis": sum(b["t"] == "avis" for b in blocs), "repliques": sum(b["t"] == "rep" for b in blocs),
         "dures": durs, "longues": len(durs),
         **{field: check(corps) for field, check in plugins.SCRIPT_CHECKS.values()},
         "utf8": utf8, "voix": corps, "langue": langue_de(chemin, corps), "maj": st.st_mtime, "json": data}
    _memo[chemin] = (cle, r)
    return r


# ---------- catalogue ----------

def dossier_ok(nom):
    return not (nom in EXCLUS or nom.startswith(".") or nom.endswith(("-secrets", "-reponses", "-importes")))


def episode_de(rel):
    d = os.path.dirname(rel)
    parts = d.split("/")
    if parts and parts[-1] in ("outils", "scripts") and len(parts) > 1:
        parts = parts[:-1]
    return "/".join(parts)


def court(rel):
    return bool(SHORT_PATTERN and re.match(SHORT_PATTERN, rel))


def catalogue():
    """All scripts of the content root."""
    trouves = []
    for projet in sorted(os.listdir(RACINE)):
        base = os.path.join(RACINE, projet)
        if not os.path.isdir(base) or not dossier_ok(projet):
            continue
        for dossier, sous, fichiers in os.walk(base):
            rel_d = os.path.relpath(dossier, RACINE)
            if rel_d.count(os.sep) >= PROFONDEUR_MAX:
                sous[:] = []
            sous[:] = sorted(s for s in sous if dossier_ok(s))
            for n in sorted(fichiers):
                if AUTRE.match(n) and os.path.isfile(os.path.join(dossier, n)):
                    trouves.append(os.path.join(rel_d, n).replace(os.sep, "/"))
    res, vus = [], set()
    for rel in trouves:
        i = slug(rel)
        while i in vus:
            i += "-2"
        vus.add(i)
        res.append({"id": i, "chemin": rel, "projet": rel.split("/")[0], "episode": episode_de(rel), "nom": os.path.basename(rel),
                    "courant": bool(COURANT.match(os.path.basename(rel)))})
    return res


def entree(ident):
    return next((e for e in catalogue() if e["id"] == ident), None)


def contenu_de(e, d):
    """Board content whose text this script is."""
    cle = os.path.basename(e["episode"])
    return next(({"projet": c["projet"], "id": c["id"], "titre": c.get("titre") or c["id"], "statut": c.get("statut")} for c in d["contenus"]
                 if c["projet"] == e["projet"] and c["id"] == cle), None)


def titre_de(e, a, d):
    c = contenu_de(e, d)
    base = a["titre"] or (c["titre"] if c else None) or os.path.basename(e["episode"]) or e["nom"]
    return base


def debit_et_max(e):
    return (MOTS_PAR_MIN_COURT, MAX_COURT_S) if court(e["chemin"]) else (MOTS_PAR_MIN, None)


def duree_s(mots, e):
    return round(mots / debit_et_max(e)[0] * 60)


def paire_de(e, tous):
    """Same text in the other language."""
    m = re.match(r"^(.*?)(-fr|-en)?(\.\w+)$", e["nom"])
    base = m.group(1) + m.group(3)
    autres = [x for x in tous if x["episode"] == e["episode"] and x["id"] != e["id"] and x["courant"]
              and re.sub(r"-(fr|en)(?=\.)", "", x["nom"]) == base]
    return autres[0]["id"] if autres else None


def resume(e, d, tous=None):
    a = analyser(os.path.join(RACINE, e["chemin"]))
    wpm, mx = debit_et_max(e)
    s = duree_s(a["mots"], e)
    c = contenu_de(e, d)
    return {"id": e["id"], "titre": titre_de(e, a, d), "projet": e["projet"], "episode": e["episode"], "chemin": e["chemin"], "nom": e["nom"],
            "format": a["format"], "langue": a["langue"], "mots": a["mots"], "car": a["car"], "secondes": s, "max_s": mx, "mots_par_min": wpm,
            "tirets": a["tirets"], "avis": a["avis"], "longues": a["longues"], "dures": a["dures"],
            **{field: a[field] for field, _ in plugins.SCRIPT_CHECKS.values()},
            "maj": a["maj"], "contenu": c,
            "trop_long": bool(mx and s > mx and not (c and c.get("statut") == "publiée"))}  # an already published episode is not flagged as too long


def signalements(r):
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


def cout_voix():
    """Measured voice cost in dollars per 1,000 characters."""
    cle = "cout_voix"
    if cle in _memo and time.time() - _memo[cle][0] < 300:
        return _memo[cle][1]
    c = n = 0
    base = os.path.join(RACINE, VOICE_PROJECT) if VOICE_PROJECT else ""
    for nom in sorted(os.listdir(base)) if os.path.isdir(base) else []:
        f = os.path.join(base, nom, "depenses.jsonl")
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
    _memo[cle] = (time.time(), r)
    return r


# ---------- one script ----------

def historique_git(rel, n=20):
    r = versionner.git("log", f"-n{n}", "--format=%H%x1f%an%x1f%at%x1f%s", "--", rel)
    if r.returncode:
        return []
    out = []
    for l in r.stdout.strip().splitlines():
        h, auteur, quand, sujet = (l.split("\x1f") + ["", "", "", ""])[:4]
        out.append({"sha": h, "auteur": auteur, "quand": int(quand or 0), "sujet": sujet})
    return out


def texte_git(rel, sha_c):
    if not SHA_GIT.match(sha_c or ""):
        raise Refus("invalid version")
    r = versionner.git("show", f"{sha_c}:{rel}", octets=True)
    if r.returncode:
        raise Refus("this version does not contain the file", 404)
    return r.stdout.decode("utf-8", "replace")


def annexes(e):
    """Review notes (spectateur/ folder of the episode), read on demand."""
    base = os.path.join(RACINE, e["episode"], "spectateur")
    if not os.path.isdir(base):
        return []
    return [{"nom": n, "taille": os.path.getsize(os.path.join(base, n))} for n in sorted(os.listdir(base))
            if n.endswith((".md", ".txt")) and os.path.isfile(os.path.join(base, n)) and os.path.getsize(os.path.join(base, n)) <= 400_000]


def lecture_seule(chemin, a):
    """Why this script cannot be edited from the page (None if it can)."""
    if not a["utf8"]:
        return "This file is not valid UTF-8: saving would damage it, so it is read only here."
    if chemin.endswith(".json") and a["format"] == "texte":
        return "This JSON file is not a list of [id, role, text] lines, so it is read only here: edit it by hand."
    if a["format"] == "json" and not json_identique(a["texte"], a["json"]):
        return "This JSON file uses a layout the board cannot rewrite exactly, so it is read only here: edit it by hand."
    return None


def un(d, q):
    ident = (q.get("id") or [""])[0]
    e = entree(ident)
    if not e:
        return None
    tous = catalogue()
    a = analyser(os.path.join(RACINE, e["chemin"]))
    r = resume(e, d)
    versions = [{"id": x["id"], "nom": x["nom"], "maj": os.path.getmtime(os.path.join(RACINE, x["chemin"]))}
                for x in tous if x["episode"] == e["episode"] and x["id"] != e["id"] and not x["courant"]]
    return {**r, "texte": a["texte"], "sha": a["sha"], "blocs": a["blocs"], "modifiable_ligne": a["format"] in ("revue", "json"),
            "modifiable_brut": a["format"] in ("revue", "texte") and not e["chemin"].endswith(".json"),
            "lecture_seule": lecture_seule(e["chemin"], a),
            "paire": paire_de(e, tous), "memes": memes_de(e, d), "courant": e["courant"], "versions": versions, "avis_panel": annexes(e),
            "historique": historique_git(e["chemin"]), "cout_1000": cout_voix(), "mots_par_min": debit_et_max(e)[0],
            "signalements": signalements(r)}


def annexe(d, q):
    e = entree((q.get("id") or [""])[0])
    nom = (q.get("f") or [""])[0]
    if not e or nom not in {x["nom"] for x in annexes(e)}:
        return None
    _, t, _ = lire_texte(os.path.join(RACINE, e["episode"], "spectateur", nom))
    return {"nom": nom, "texte": t}


def version_git(d, q):
    e = entree((q.get("id") or [""])[0])
    if not e:
        return None
    try:
        return {"texte": texte_git(e["chemin"], (q.get("v") or [""])[0])}
    except Refus:
        return None


PRIORITE = {"revue": 0, "json": 1, "texte": 2}


def liste_lignes(d):
    """One line per script (an episode in one language)."""
    groupes = {}
    for e in catalogue():
        if not e["courant"]:
            continue
        r = resume(e, d)
        r["signalements"] = signalements(r)
        a = analyser(os.path.join(RACINE, e["chemin"]))
        r["_texte"], r["_voix"] = a["texte"], a["voix"]
        groupes.setdefault((e["episode"], r["langue"]), []).append(r)
    res = []
    for g in groupes.values():
        g.sort(key=lambda r: (PRIORITE[r["format"]], r["nom"]))
        p = g[0]
        p["memes"] = [{"id": x["id"], "format": x["format"], "nom": x["nom"]} for x in g[1:]]
        p["maj"] = max(x["maj"] for x in g)
        res.append(p)
    return res


def memes_de(e, d):
    """Other current files of the same script."""
    a = analyser(os.path.join(RACINE, e["chemin"]))
    out = []
    for x in catalogue():
        if x["id"] != e["id"] and x["courant"] and x["episode"] == e["episode"]:
            b = analyser(os.path.join(RACINE, x["chemin"]))
            if b["langue"] == a["langue"]:
                out.append({"id": x["id"], "format": b["format"], "nom": x["nom"]})
    return out


# ---------- writing ----------

def retrouver(a, i, ident, orig, ecraser):
    """Target line: index i if it still has this id, else the only line with that id; else 409."""
    reps = [b for b in a["blocs"] if b["t"] == "rep"]
    cur = next((b for b in reps if b["i"] == i), None)
    if ident is not None and not (cur and cur["id"] == ident):
        memes = [b for b in reps if b["id"] == ident]
        cur = memes[0] if len(memes) == 1 else None
    if not cur:
        raise Refus(f"line {ident or i} moved or was removed since you opened the script: reload it", 409, {"sha": a["sha"], "texte": a["texte"], "ligne": True})
    if orig is not None and not ecraser and cur["texte"] != orig:
        raise Refus(f"line {cur['id']} changed since you opened the script: reload it", 409, {"sha": a["sha"], "texte": a["texte"], "ligne": True})
    return cur


def appliquer_lignes(a, e, lignes, ecraser=False):
    """Replace the text of given lines, found by id; `orig` must be their current text."""
    if not isinstance(lignes, dict) or not lignes:
        raise Refus("nothing to change")
    texte = a["texte"]
    cibles = []
    for k, v in lignes.items():
        i = int(k)
        ident, orig, neuf = (v.get("id"), v.get("orig"), v.get("texte")) if isinstance(v, dict) else (None, None, v)
        if isinstance(v, dict) and not isinstance(ident, str):
            raise Refus("id expected")
        b = retrouver(a, i, ident, orig, ecraser)
        cibles.append((b["i"], nettoyer(neuf)))
    if a["format"] == "json":
        data = json.loads(texte)
        if not json_identique(texte, data):
            raise Refus("this JSON file uses a layout the board cannot reproduce exactly: edit it by hand")
        for i, neuf in cibles:
            if not 0 <= i < len(data):
                raise Refus("unknown line")
            data[i][2] = neuf
        n = indentation_json(texte)
        sortie = json.dumps(data, ensure_ascii=False, indent=n) + ("\n" if texte.endswith("\n") else "")
        return sortie
    if a["format"] != "revue":
        raise Refus("this script can only be edited as raw text")
    ls = texte.split("\n")
    for i, neuf in cibles:
        if not 0 <= i < len(ls):
            raise Refus("unknown line")
        m = REP_A.match(ls[i])
        if m:
            ls[i] = ls[i][:m.start(5)] + neuf
            continue
        m = REP_B.match(ls[i]) or REP_C.match(ls[i])
        if not m:
            raise Refus("this line is not a spoken line")
        ls[i] = ls[i][:m.start(3)] + neuf
    return "\n".join(ls)


def nettoyer(v):
    if not isinstance(v, str):
        raise Refus("text expected")
    if "\x00" in v:
        raise Refus("forbidden character")
    return re.sub(r"\s*\n\s*", " ", v).strip()


def ecrire_fichier(chemin, texte):
    """Atomic write in the same folder, keeping mode and owner."""
    dossier = os.path.dirname(chemin)
    mode = os.stat(chemin).st_mode & 0o7777 if os.path.exists(chemin) else 0o644
    fd, tmp = tempfile.mkstemp(prefix=".tmp-" + os.path.basename(chemin), dir=dossier)
    try:
        with os.fdopen(fd, "wb") as f:
            f.write(texte.encode("utf-8"))
            f.flush()
            os.fsync(f.fileno())
        os.chmod(tmp, mode)
        os.replace(tmp, chemin)
    except BaseException:
        if os.path.exists(tmp):
            os.unlink(tmp)
        raise


def fichier_propre(rel):
    """Is the file identical to HEAD? Uncommitted changes of someone else must not be committed."""
    r = versionner.git("status", "--porcelain", "--", rel)
    return r.returncode == 0 and r.stdout.strip() == ""


def commiter(rel, resume_txt):
    """Commit this single file."""
    if not config.flag("BOARD_AUTOCOMMIT"):
        return "skipped", "not committed: automatic commits are off"
    try:
        raison = versionner.etat_depot_ok()
    except RuntimeError as ex:
        return "skipped", str(ex)
    if raison:
        return "skipped", f"not committed: {raison}"
    g = versionner.git
    a = g("add", "--", rel)
    if a.returncode:
        return "failed", "git add failed: " + (a.stderr or "").strip()[-160:]
    c = g("-c", f"user.name={AUTEUR[0]}", "-c", f"user.email={AUTEUR[1]}", "-c", "commit.gpgsign=false", "commit", "-q",
          "-m", f"Script edited in the content board: {rel}", "-m", resume_txt, "--", rel)
    if c.returncode:
        sortie = ((c.stdout or "") + (c.stderr or "")).strip()
        return ("ok", "nothing to commit") if "nothing to commit" in sortie or "no changes added" in sortie else ("failed", sortie[-200:])
    return "ok", "committed"


def pousser_plus_tard():
    def travail():
        time.sleep(1)
        try:
            statut, msg = versionner.pousser()
            if msg:
                print(f"push (scripts) {statut}: {msg}", file=sys.stderr, flush=True)
        except Exception as ex:  # noqa: BLE001
            print(f"push (scripts) failed: {type(ex).__name__} {ex}", file=sys.stderr, flush=True)
    threading.Thread(target=travail, daemon=True).start()


def enregistrer(d, corps, pousser=True):
    """POST /api/script-ecrire: {id, base, mode: "lignes"|"texte", lignes | texte}. Returns (code, object)."""
    try:
        if not isinstance(corps, dict):
            raise Refus("JSON body expected")
        ident, base, mode = corps.get("id"), corps.get("base"), corps.get("mode")
        if not isinstance(ident, str) or not isinstance(base, str) or mode not in ("lignes", "texte"):
            raise Refus("id, base and mode are required")
        e = entree(ident)
        if not e:
            raise Refus("unknown script")
        if not e["courant"]:
            raise Refus("an older version is read only")
        chemin = os.path.join(RACINE, e["chemin"])
        os.makedirs(config.CACHE, exist_ok=True)
        with _verrou, open(os.path.join(config.CACHE, "scripts.lock"), "w") as vf:
            fcntl.flock(vf, fcntl.LOCK_EX)
            _memo.pop(chemin, None)
            a = analyser(chemin)
            if a["sha"] != base:
                raise Refus("this script changed on disk since you opened it", 409, {"sha": a["sha"], "texte": a["texte"], "maj": a["maj"]})
            if not a["utf8"] or lecture_seule(e["chemin"], a):
                raise Refus(lecture_seule(e["chemin"], a) or "this file is read only here")
            propre = fichier_propre(e["chemin"])
            if mode == "lignes":
                nouveau = appliquer_lignes(a, e, corps.get("lignes"), corps.get("ecraser") is True)
            else:
                nouveau = corps.get("texte")
                if not isinstance(nouveau, str) or "\x00" in nouveau:
                    raise Refus("text expected")
                if a["format"] == "json":
                    raise Refus("a JSON script is edited line by line (ids and roles stay fixed)")
            try:
                nouveau.encode("utf-8")
            except UnicodeEncodeError:
                raise Refus("unreadable character") from None
            if len(nouveau.encode("utf-8")) > TAILLE_MAX:
                raise Refus(f"too long ({TAILLE_MAX // 1000} KB at most)", 413)
            if nouveau == a["texte"]:
                return 200, {"ok": True, "message": "Nothing changed.", "sha": a["sha"], "commit": "none"}
            if a["format"] == "revue" and mode == "texte" and not any(b["t"] == "rep" for b in blocs_revue(nouveau)):
                raise Refus("no spoken line left: this would turn the review text into plain text")
            ecrire_fichier(chemin, nouveau)
            _memo.pop(chemin, None)
            b = analyser(chemin)
            if propre:
                statut, msg = commiter(e["chemin"], f"{b['mots']} words, {b['repliques']} spoken lines, edited from the board")
            else:
                statut, msg = "skipped", "not committed: this file had changes nobody committed yet (Claude's session); they will be committed together"
        if pousser and statut == "ok" and msg == "committed":
            pousser_plus_tard()
        return 200, {"ok": True, "message": "Saved." if statut == "ok" else f"Saved. {msg}", "sha": b["sha"], "commit": statut, "detail": msg}
    except Refus as r:
        return r.code, {"erreur": str(r), **r.extra}
    except (ValueError, KeyError) as ex:
        return 400, {"erreur": f"invalid request ({type(ex).__name__})"}
