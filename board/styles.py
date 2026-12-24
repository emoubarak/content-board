"""Styles page: art directions (what you see), video formats (editing and script) and their combinations to try.
Each project lists them in da.tsv and formats.tsv; planned tries are lines of essais-da.tsv."""
import argparse
import csv
import json
import os
import sys
from datetime import date

ICI = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, ICI)
import collect as collecte  # noqa: E402
import config  # noqa: E402
import formats as formats_mod  # noqa: E402
import cli  # noqa: E402
import storage  # noqa: E402

FICHIER = "da.tsv"
COLS = ["id", "nom", "nom_en", "statut", "debut", "contenus", "reference", "visuels", "look_en"]
ESSAIS = "essais-da.tsv"
STATUTS_ESSAI = ["prévu", "retiré"]
COLS_ESSAIS = ["date", "format", "da", "statut", "deja", "note", "source"]
STATUTS = ["actif", "en test", "pilote", "en préparation", "arrêté", "abandonné"]   # most alive first
IMAGES = (".jpg", ".jpeg", ".png", ".webp")


def lire(pid):
    return formats_mod.lire(os.path.join(collecte.RACINE, pid), FICHIER, COLS)


def lire_essais(pid):
    """Latest state of each planned (format, direction) pair."""
    f = os.path.join(collecte.RACINE, pid, ESSAIS)
    if not os.path.exists(f):
        return []
    with open(f, encoding="utf-8-sig", newline="") as fh:
        lignes = [{k: (r.get(k) or "").strip() for k in COLS_ESSAIS} for r in storage.rows(csv.DictReader(fh, delimiter="\t", quoting=csv.QUOTE_NONE))]
    par = {}
    for r in lignes:
        if r["format"] and r["da"]:
            par.pop((r["format"], r["da"]), None)
            par[(r["format"], r["da"])] = r
    return list(par.values())


def visuel(pid, ident, i):
    """Path of a pilot picture, only if listed in the registry, inside the content root and an image or video."""
    da = next((x for x in lire(pid) if x["id"] == ident), None) if pid in connus() else None
    vs = da["visuels"].split() if da else []
    if not 0 <= i < len(vs):
        return None
    racine = os.path.realpath(collecte.RACINE)
    p = os.path.realpath(os.path.join(racine, vs[i]))
    return p if p.startswith(racine + os.sep) and "-secrets" not in p and p.lower().endswith(IMAGES + (".mp4",)) and os.path.isfile(p) else None


def connus():
    return {n for n in os.listdir(collecte.RACINE) if os.path.exists(os.path.join(collecte.RACINE, n, "projet.json"))}


def images_de(src):
    """Slides of a carousel whose render is a contact sheet."""
    dossier = os.path.dirname(src)
    for sous in ("tiktok", "instagram", "."):
        d = os.path.join(dossier, sous)
        try:
            noms = sorted(n for n in os.listdir(d) if n.lower().endswith(IMAGES) and not n.startswith((".", "contact-sheet")))
        except OSError:
            continue
        if noms:
            return [os.path.join(d, n) for n in noms]
    return []


def _de(lignes, contenu):
    """First id whose pattern covers this content."""
    r = formats_mod.format_de(lignes, contenu)
    return r[0] if r else None


def index(d):
    """(project, content) to format and direction."""
    pids = [p["id"] for p in d["projets"]]   # project order: first named, first described
    fs, das = {p: formats_mod.lire(os.path.join(collecte.RACINE, p)) for p in pids}, {p: lire(p) for p in pids}
    cles = {(c["projet"], c["id"]) for c in d["contenus"]} | {(p["projet"], p["contenu"]) for p in d["publications"]}
    cles = {k for k in cles if k[0] in pids}
    return fs, das, {k: (_de(fs[k[0]], k[1]), _de(das[k[0]], k[1])) for k in cles}


def faits(d):
    """Content that really exists: rendered or posted, not abandoned."""
    pub = {(p["projet"], p["contenu"]) for p in d["publications"]}
    vus = {(p["projet"], p["contenu"]) for p in d["publications"] if p.get("vues") is not None}
    cs = {(c["projet"], c["id"]): c for c in d["contenus"]}
    return vus | {k for k in pub | set(cs) if cs.get(k, {}).get("statut") != "abandonnée" and (k in pub or cs[k].get("rendu"))}


def nb_couple(d, fid, da, idx=None):
    """Items made for a pair, across projects."""
    idx = index(d)[2] if idx is None else idx
    return sum(1 for k in faits(d) if idx.get(k) == (fid, da))


def _ordre(x):
    return ({"forte": 0, "moyenne": 0, "faible": 1, None: 2}[x["confiance"]], -(x["score"] or 0), -x["n"])


def _reference(ref, ids, contenus, pid):
    """Reference content: the one named in the registry, else the most viewed one with a render."""
    nomme = next((r for r in (ref, os.path.basename(ref.rstrip("/"))) if r and contenus.get((pid, r), {}).get("rendu")), None)
    if nomme and not contenus[(pid, nomme)].get("importe"):
        return nomme
    avec = [i for i in ids if contenus.get((pid, i), {}).get("rendu")]
    faits = [i for i in avec if not contenus[(pid, i)].get("importe")]
    return max(faits, key=lambda i: contenus[(pid, i)].get("vues") or 0, default=None) or nomme or max(avec, key=lambda i: contenus[(pid, i)].get("vues") or 0, default=None)


def styles(d, q, aujourdhui=None, visibles=None):
    """Everything the page shows, hidden projects included (flagged)."""
    aujourdhui = aujourdhui or date.today()
    fs, das, idx = index(d)
    contenus, ok = {(c["projet"], c["id"]): c for c in d["contenus"]}, faits(d)
    masque = {p["id"]: bool(p.get("masque")) for p in d["projets"]}
    v = visibles or d
    ref = {**formats_mod.references(d, aujourdhui), **formats_mod.references(v, aujourdhui)}
    rap = {}
    for p in formats_mod.mesures(v, aujourdhui) + ([x for x in formats_mod.mesures(d, aujourdhui) if masque.get(x["projet"])] if v is not d else []):
        r = ref.get(p["compte_id"] or p["compte"])
        if r:
            rap.setdefault((p["projet"], p["contenu"]), []).append(p["vues"] / r)
    somme = lambda cles: formats_mod.note([x for k in cles for x in rap.get(k, [])])  # noqa: E731
    vues = lambda cles: sum(contenus.get(k, {}).get("vues") or 0 for k in cles) or None  # noqa: E731

    def vignettes(cles, refs, n=8):
        """Content to show: the reference, then the most viewed with a render."""
        avec = [k for k in cles if contenus.get(k, {}).get("rendu")]
        avec.sort(key=lambda k: (k not in refs, bool(contenus[k].get("importe")), -(contenus[k].get("vues") or 0), k))
        return [{"c": f"{k[0]}:{k[1]}", "t": contenus[k]["titre"], "vues": contenus[k].get("vues"), "h": contenus[k].get("format") in ("16:9", "horizontal"), "mp4": contenus[k]["rendu"].lower().endswith(".mp4")} for k in avec[:n]]

    def affiche(k):
        c = contenus.get(k, {})
        return {"projet": k[0], "id": k[1], "titre": c.get("titre") or k[1], "vues": c.get("vues"), "rendu": c.get("rendu"), "statut": c.get("statut")}

    tous = lambda cles: [affiche(k) for k in sorted(cles, key=lambda k: (-(contenus.get(k, {}).get("vues") or -1), k))]  # noqa: E731
    pal = _cache_palettes()
    pal_avant = json.dumps(pal, sort_keys=True)
    racine = collecte.RACINE

    def _palette_da(refs, cles, l):
        """Colours of a direction, taken from its reference content."""
        src = next((os.path.join(racine, contenus[k]["rendu"]) for k in sorted(refs) + sorted(cles, key=lambda k: -(contenus.get(k, {}).get("vues") or 0))
                    if contenus.get(k, {}).get("rendu") and not os.path.basename(contenus[k]["rendu"]).startswith("contact-sheet")), None)
        if not src:
            src = next((visuel(pid, x["id"], 0) for pid, x in l if x["visuels"]), None)
        return palette(src, pal) if src else []

    par_da = {}
    for pid, l in das.items():
        for x in l:
            par_da.setdefault(x["id"], []).append((pid, x))
    out_da = []
    for ident, l in par_da.items():
        cache = all(masque[pid] for pid, _ in l)   # a hidden project does not count in a visible direction
        l = l if cache else [(pid, x) for pid, x in l if not masque[pid]]
        cles = {k for k, (_, a) in idx.items() if a == ident and k in ok and (cache or not masque[k[0]])}
        refs = {(pid, r) for pid, x in l for r in [_reference(x["reference"], [k[1] for k in cles if k[0] == pid], contenus, pid)] if r}
        prem = lambda c, l=par_da[ident]: next((x[c] for _, x in l if x[c]), "")  # noqa: E731
        st = sorted((x["statut"] for _, x in l), key=lambda s: STATUTS.index(s) if s in STATUTS else 9)
        vis = [{"v": f"{pid}:{ident}:{i}"} for pid, x in l for i in range(len(x["visuels"].split())) if visuel(pid, ident, i)]
        out_da.append({"id": ident, "nom": prem("nom_en") or prem("nom"), "nom_fr": prem("nom"), "look": prem("look_en"), "statut": st[0], "debut": min((x["debut"] for _, x in l if x["debut"]), default=""),
                       "projets": [pid for pid, _ in l], "tous": [pid for pid, _ in par_da[ident]], "masque": cache, "n": len(cles), "vues": vues(cles), **somme(cles),
                       "vignettes": vignettes(cles, refs) or vis, "visuels": [v for _, x in l for v in x["visuels"].split()],
                       "ref": sorted(f"{p}:{r}" for p, r in refs), "dossiers": sorted({contenus[k].get("dossier") for k in refs if contenus[k].get("dossier")}),
                       "contenus": tous(cles), "palette": _palette_da(refs, cles, l)})
    if pal_avant != json.dumps(pal, sort_keys=True):
        _sauver_palettes(pal)
    out_f = []
    for pid, l in fs.items():
        for x in l:
            cles = {k for k, (f, _) in idx.items() if k[0] == pid and f == x["id"] and k in ok}
            r = _reference(x["reference"], [k[1] for k in cles], contenus, pid)
            c = contenus.get((pid, r), {}) if r else {}
            out_f.append({"id": x["id"], "projet": pid, "cle": f"{pid}/{x['id']}", "nom": x["nom_en"] or x["nom"], "nom_fr": x["nom"], "statut": x["statut"], "debut": x["debut"],
                          "duree": x["duree"], "etapes": [e.strip() for e in x["etapes_en"].split(">") if e.strip()], "masque": masque[pid], "n": len(cles), "vues": vues(cles), **somme(cles),
                          "ref": f"{pid}:{r}" if r else "", "ref_mp4": (c.get("rendu") or "").lower().endswith(".mp4"), "film": bool(r) and (c["rendu"].lower().endswith(".mp4") or os.path.basename(c["rendu"]).startswith("contact-sheet")),
                          "vignettes": vignettes(cles, {(pid, r)}, 6), "ref_titre": c.get("titre", ""), "horizontal": c.get("format") in ("16:9", "horizontal"), "dossier": c.get("dossier") or "",
                          "reference": x["reference"], "contenus": tous(cles)})
    cel = {}
    for k, (f, a) in idx.items():
        if f and a and k in ok and any(x["id"] == f for x in fs[k[0]]):
            for p, l in fs.items():   # a format reused under the same id also counts for its origin
                if (p == k[0] or not masque[k[0]]) and any(x["id"] == f for x in l):
                    cel.setdefault((f"{p}/{f}", a), set()).add(k)
    cellules = [{"f": f, "da": a, "n": len(cles), **somme(cles), "contenus": tous(cles)} for (f, a), cles in cel.items()]
    essais = []
    for pid in fs:
        for e in lire_essais(pid):
            cle = (f"{pid}/{e['format']}", e["da"])
            n, deja = nb_couple(d, e["format"], e["da"], idx), int(e["deja"]) if e["deja"].isdigit() else 0
            if e["statut"] != "prévu" or not any(x["cle"] == cle[0] for x in out_f) or e["da"] not in par_da:
                continue
            essais.append({"f": cle[0], "da": e["da"], "date": e["date"], "note": e["note"], "fait": n > deja, "n": n})
    return {"projets": {p["id"]: {"nom": p["nom"], "couleur": p.get("couleur"), "masque": masque[p["id"]]} for p in d["projets"]},
            "da": sorted(out_da, key=_ordre), "formats": sorted(out_f, key=_ordre), "cellules": cellules, "essais": essais,
            "cast": cast(d, [p["id"] for p in d["projets"] if not masque[p["id"]] or p["id"] in (q.get("projet") or [])])}


CAST = os.path.join("characters", "cast.tsv")
COLS_CAST = ["id", "surnom", "replique", "moteur_en", "planche"]
PALETTES = os.path.join(config.CACHE, "palettes.json")


def lire_cast(pid):
    """Recurring characters of a project (characters/cast.tsv). The real id never leaves the server."""
    f = os.path.join(collecte.RACINE, pid, CAST)
    if not os.path.exists(f):
        return []
    with open(f, encoding="utf-8-sig", newline="") as fh:
        return [{k: (r.get(k) or "").strip() for k in COLS_CAST} for r in storage.rows(csv.DictReader(fh, delimiter="\t", quoting=csv.QUOTE_NONE)) if (r.get("surnom") or "").strip()]


def planche_perso(pid, i):
    """Sheet of the i-th character, only if it is an image inside the content root, outside private references."""
    l = lire_cast(pid) if pid in connus() else []
    if not 0 <= i < len(l):
        return None
    racine = os.path.realpath(collecte.RACINE)
    p = os.path.realpath(os.path.join(racine, l[i]["planche"]))
    ok = p.startswith(racine + os.sep) and "-secrets" not in p and "/refs/" not in p and p.lower().endswith(IMAGES)
    return p if ok and os.path.isfile(p) else None


def _texte_scripts(dossier):
    """Text of a content item's scripts, to find who plays in it."""
    d = os.path.join(collecte.RACINE, dossier or "")
    try:
        noms = [n for n in os.listdir(d) if n.startswith("script") and n.endswith((".txt", ".md", ".json"))]
    except OSError:
        return ""
    out = []
    for n in noms:
        try:
            with open(os.path.join(d, n), encoding="utf-8", errors="replace") as fh:
                out.append(fh.read(200_000))
        except OSError:
            pass
    return "\n".join(out)


def cast(d, pids):
    """Per project: each character and the content whose script names it."""
    import re
    ok, contenus, out = faits(d), {(c["projet"], c["id"]): c for c in d["contenus"]}, {}
    for pid in pids:
        l = lire_cast(pid)
        if not l:
            continue
        textes = {k: _texte_scripts(contenus[k].get("dossier")) for k in ok if k[0] == pid and k in contenus}
        persos = []
        for i, x in enumerate(l):
            motif = re.compile(r"\b(%s)\b" % "|".join(re.escape(m) for m in {x["replique"], x["surnom"]} if m))
            joue = sorted((k for k, t in textes.items() if motif.search(t)), key=lambda k: -(contenus[k].get("vues") or 0))
            persos.append({"i": i, "nom": x["surnom"], "moteur": x["moteur_en"], "image": bool(planche_perso(pid, i)),
                           "contenus": [{"projet": k[0], "id": k[1], "titre": contenus[k].get("titre") or k[1], "vues": contenus[k].get("vues"),
                                         "rendu": contenus[k].get("rendu"), "statut": contenus[k].get("statut")} for k in joue]})
        out[pid] = persos
    return out


def _cache_palettes():
    try:
        with open(PALETTES, encoding="utf-8") as fh:
            return json.load(fh)
    except (OSError, ValueError):
        return {}


def palette(src, cache, n=5):
    """The n dominant colours of an image or video, cached."""
    try:
        st = os.stat(src)
    except OSError:
        return []
    cle = f"{src}:{st.st_mtime_ns}:{st.st_size}"
    if cle in cache:
        return cache[cle]
    import subprocess
    entree = ["-ss", "2", "-i", src] if src.lower().endswith(".mp4") else ["-i", src]
    r = subprocess.run(["ffmpeg", "-v", "error", *entree, "-frames:v", "1", "-vf", "scale=48:48:flags=area", "-f", "rawvideo",
                        "-pix_fmt", "rgb24", "-"], capture_output=True, timeout=30)
    px = [tuple(r.stdout[i:i + 3]) for i in range(0, len(r.stdout) - 2, 3)]
    if not px:
        return []
    seaux = {}
    for p in px:   # 4 bits per channel buckets, averaged
        k = (p[0] >> 4, p[1] >> 4, p[2] >> 4)
        a = seaux.setdefault(k, [0, 0, 0, 0])
        a[0] += p[0]; a[1] += p[1]; a[2] += p[2]; a[3] += 1
    moy = sorted(([a[0] // a[3], a[1] // a[3], a[2] // a[3], a[3]] for a in seaux.values()), key=lambda a: -a[3])
    choisies = []
    for c in moy:   # distinct enough to form a palette
        if all(sum((c[j] - o[j]) ** 2 for j in range(3)) > 1800 for o in choisies):
            choisies.append(c)
        if len(choisies) == n:
            break
    cache[cle] = ["%02x%02x%02x" % tuple(c[:3]) for c in choisies]
    return cache[cle]


def _sauver_palettes(cache):
    try:
        os.makedirs(os.path.dirname(PALETTES), exist_ok=True)
        tmp = PALETTES + ".tmp"
        with open(tmp, "w", encoding="utf-8") as fh:
            json.dump(cache, fh)
        os.replace(tmp, PALETTES)
    except OSError:
        pass


def verifier(d, pid):
    das = lire(pid)
    ids = {c["id"] for c in d["contenus"] if c["projet"] == pid and c.get("rendu")} | {p["contenu"] for p in d["publications"] if p["projet"] == pid}
    sans = sorted(i for i in ids if not formats_mod.format_de(das, i))
    doubles = sorted((i, r) for i in ids for r in [formats_mod.format_de(das, i)] if len(r) > 1)
    perdus = [v for x in das for n, v in enumerate(x["visuels"].split()) if not visuel(pid, x["id"], n)]
    return sans, doubles, perdus


def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("projet", metavar="project")
    ap.add_argument("--check", dest="verifier", action="store_true")
    a = ap.parse_args(cli.translate(None, {"--compte": "--account", "--verifier": "--check"}))
    d = collecte.collecter()
    if not lire(a.projet):
        sys.exit(f"{a.projet}/{FICHIER} is missing or empty")
    if a.verifier:
        sans, doubles, perdus = verifier(d, a.projet)
        for i in sans:
            print(f"no art direction: {i}")
        for i, r in doubles:
            print(f"in two directions: {i} ({', '.join(r)})")
        for v in perdus:
            print(f"visual not found: {v}")
        sys.exit(1 if sans or doubles else 0)
    for x in styles(d, {})["da"]:
        if a.projet in x["projets"]:
            print(f"{x['id']} : {x['nom']} ({x['statut']}), {x['n']} items, score {x['score'] if x['score'] is not None else '–'} "
                  f"on {x['score_n']} posts, confidence {x['confiance'] or '–'}")


if __name__ == "__main__":
    main()
