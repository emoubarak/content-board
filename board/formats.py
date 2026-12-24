"""Video formats of a project (the recipe: structure, pace, packaging) and the figures each gave, from <project>/formats.tsv."""
import argparse
import csv
import fnmatch
import os
import statistics
import sys
from datetime import date
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import storage  # noqa: E402

FICHIER = "formats.tsv"
COLS = ["id", "nom", "nom_en", "statut", "debut", "contenus", "reference", "description", "verdict", "duree", "etapes_en"]


def lire(projet_dir, fichier=FICHIER, cols=None):
    """Lines of <project>/formats.tsv (or da.tsv), with content patterns split."""
    cols = cols or COLS
    f = os.path.join(projet_dir, fichier)
    if not os.path.exists(f):
        return []
    with open(f, encoding="utf-8-sig", newline="") as fh:
        lignes = storage.rows(csv.DictReader(fh, delimiter="\t", quoting=csv.QUOTE_NONE))
    out = []
    for r in lignes:
        if not (r.get("id") or "").strip():
            continue
        d = {k: (r.get(k) or "").strip() for k in cols}
        d["motifs"] = d["contenus"].split()
        out.append(d)
    return out


def format_de(formats, contenu):
    """Ids of the formats whose pattern covers this content."""
    return [f["id"] for f in formats if any(fnmatch.fnmatchcase(contenu, m) for m in f["motifs"])]


def mediane(xs):
    xs = [x for x in xs if x is not None]
    return statistics.median(xs) if xs else None


def mesures(d, aujourdhui, age_min=3):
    """Publications online for at least age_min days with known views."""
    return [p for p in d["publications"] if p["vues"] is not None and p["date_pub"] and p["etat"] not in ("programmée", "supprimée")
            and (aujourdhui - date.fromisoformat(p["date_pub"])).days >= age_min]


def references(d, aujourdhui, age_min=3):
    """Baseline of each account: median views of its measured posts; a post scores views / median."""
    ref = {}
    for p in mesures(d, aujourdhui, age_min):
        ref.setdefault(p["compte_id"] or p["compte"], []).append(p["vues"])
    return {k: mediane(v) for k, v in ref.items() if len(v) >= 3}


def note(rapports):
    """Score of a group of posts: median ratio x 100; confidence depends on the number of posts."""
    n = len(rapports)
    return {"score": round(100 * mediane(rapports)) if rapports else None, "score_n": n,
            "confiance": "forte" if n >= 8 else "moyenne" if n >= 4 else "faible" if n else None}


def bilan(d, pid, age_min=3, compte=None, aujourdhui=None):
    """Per format then per account: measured posts, median views, likes per 100 views, best content."""
    from collect import RACINE
    aujourdhui = aujourdhui or date.today()
    formats = lire(os.path.join(RACINE, pid))
    contenus = [c for c in d["contenus"] if c["projet"] == pid]
    pubs = [p for p in d["publications"] if p["projet"] == pid and p["vues"] is not None and p["date_pub"]
            and p["etat"] not in ("programmée", "supprimée")]
    ref = references(d, aujourdhui, age_min)
    res = []
    for f in formats:
        ids = {c["id"] for c in contenus if f["id"] in format_de(formats, c["id"])}
        ids |= {p["contenu"] for p in pubs if f["id"] in format_de(formats, p["contenu"])}
        par_compte = {}
        for p in pubs:
            if p["contenu"] not in ids:
                continue
            age = (aujourdhui - date.fromisoformat(p["date_pub"])).days
            if age < age_min:
                continue
            cid = p["compte_id"] or p["compte"]
            if compte and cid != compte:
                continue
            par_compte.setdefault(cid, []).append((p, age))
        lignes, rapports = [], []
        ordre = ["tiktok", "instagram", "youtube", "facebook"]
        cle = lambda kv: (ordre.index(kv[1][0][0]["plateforme"]) if kv[1][0][0]["plateforme"] in ordre else 9, kv[0])  # noqa: E731
        for cid, ps in sorted(par_compte.items(), key=cle):
            meilleur = max(ps, key=lambda x: x[0]["vues"])[0]
            taux = [100 * p["likes"] / p["vues"] for p, _ in ps if p["likes"] is not None and p["vues"]]
            mes_r = [p["vues"] / ref[cid] for p, _ in ps if ref.get(cid)]
            rapports += mes_r
            lignes.append({"compte": cid, "score": round(100 * mediane(mes_r)) if mes_r else None, "ref": ref.get(cid), "n": len(ps), "vues_med": round(mediane([p["vues"] for p, _ in ps])), "plateforme": ps[0][0]["plateforme"],
                           "vues_min": min(p["vues"] for p, _ in ps), "vues_max": max(p["vues"] for p, _ in ps),
                           "likes_pour_100": mediane(taux), "age_med": mediane([a for _, a in ps]),
                           "meilleur": meilleur["contenu"], "meilleur_vues": meilleur["vues"]})
        res.append({**{k: f[k] for k in COLS if k != "contenus"}, "nb_contenus": len(ids), "comptes": lignes, **note(rapports)})
    rang = {"forte": 0, "moyenne": 1, "faible": 2, None: 3}
    res.sort(key=lambda f: (rang[f["confiance"]] == 3, rang[f["confiance"]] == 2, -(f["score"] or 0)))
    return res


def verifier(d, pid):
    from collect import RACINE
    formats = lire(os.path.join(RACINE, pid))
    ids = {c["id"] for c in d["contenus"] if c["projet"] == pid}
    ids |= {p["contenu"] for p in d["publications"] if p["projet"] == pid}
    sans = sorted(i for i in ids if not format_de(formats, i))
    doubles = sorted((i, format_de(formats, i)) for i in ids if len(format_de(formats, i)) > 1)
    vides = [f["id"] for f in formats if not any(fnmatch.fnmatchcase(i, m) for i in ids for m in f["motifs"])]
    return sans, doubles, vides


def nb(x, dec=0):
    if x is None:
        return "–"
    return f"{x:,.{dec}f}".replace(",", " ").replace(".", ",")


def main():
    sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
    import cli
    import collect as collecte
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("projet", metavar="project")
    ap.add_argument("--account", dest="compte")
    ap.add_argument("--age-min", type=int, default=3)
    ap.add_argument("--check", dest="verifier", action="store_true")
    a = ap.parse_args(cli.translate(None, {"--compte": "--account", "--verifier": "--check"}))
    d = collecte.collecter()
    if not lire(os.path.join(collecte.RACINE, a.projet)):
        sys.exit(f"{a.projet}/{FICHIER} is missing or empty")
    sans, doubles, vides = verifier(d, a.projet)
    if a.verifier:
        for i in sans:
            print(f"no format: {i}")
        for i, fs in doubles:
            print(f"in two formats: {i} ({', '.join(fs)})")
        for f in vides:
            print(f"format without any known content: {f}")
        sys.exit(1 if sans or doubles else 0)
    for f in bilan(d, a.projet, a.age_min, a.compte):
        print(f"\n## {f['id']} : {f['nom']} ({f['statut']}, since {f['debut']}, {f['nb_contenus']} items)")
        print(f"Score: {nb(f['score'])} on {f['score_n']} publications, confidence {f['confiance'] or '–'} "
              "(views of each post / median views of its account, median x 100; 100 = as usual)")
        print(f"Reference: {f['reference']}")
        if f["verdict"]:
            print(f"Verdict: {f['verdict']}")
        if not f["comptes"]:
            print(f"No measured publication older than {a.age_min} days.")
            continue
        print("| Account | Score | Publications | Median views | Min - max | Likes / 100 views | Median age (d) | Best |")
        print("|---|---|---|---|---|---|---|---|")
        for c in f["comptes"]:
            print(f"| {c['compte']} | {nb(c['score'])} | {c['n']} | {nb(c['vues_med'])} | {nb(c['vues_min'])} – {nb(c['vues_max'])} | {nb(c['likes_pour_100'], 1)} | {nb(c['age_med'])} "
                  f"| {c['meilleur']} ({nb(c['meilleur_vues'])}) |")
    if sans or doubles:
        print(f"\n{len(sans)} items without a format, {len(doubles)} in two formats: --check lists them", file=sys.stderr)


if __name__ == "__main__":
    main()
