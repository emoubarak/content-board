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
import former_names  # noqa: E402

FILE_PATH = "formats.tsv"
COLS = ["id", "nom", "nom_en", "statut", "debut", "contenus", "reference", "description", "verdict", "duree", "etapes_en"]


def read_it(project_dir, file_name=FILE_PATH, cols=None):
    """Lines of <project>/formats.tsv (or da.tsv), with content patterns split."""
    cols = cols or COLS
    f = os.path.join(project_dir, file_name)
    if not os.path.exists(f):
        return []
    with open(f, encoding="utf-8-sig", newline="") as fh:
        rows_list = storage.rows(csv.DictReader(fh, delimiter="\t", quoting=csv.QUOTE_NONE))
    out = []
    for r in rows_list:
        if not (r.get("id") or "").strip():
            continue
        d = {k: (r.get(k) or "").strip() for k in cols}
        d["motifs"] = d["contenus"].split()
        out.append(d)
    return out


def format_of(formats, content_item):
    """Ids of the formats whose pattern covers this content."""
    return [f["id"] for f in formats if any(fnmatch.fnmatchcase(content_item, m) for m in f["motifs"])]


def median_of(xs):
    xs = [x for x in xs if x is not None]
    return statistics.median(xs) if xs else None


def measures(d, today_day, min_age=3):
    """Publications online for at least age_min days with known views."""
    return [p for p in d["publications"] if p["vues"] is not None and p["date_pub"] and p["etat"] not in ("programmée", "supprimée")
            and (today_day - date.fromisoformat(p["date_pub"])).days >= min_age]


def references(d, today_day, min_age=3):
    """Baseline of each account: median views of its measured posts; a post scores views / median."""
    ref = {}
    for p in measures(d, today_day, min_age):
        ref.setdefault(p["compte_id"] or p["compte"], []).append(p["vues"])
    return {k: median_of(v) for k, v in ref.items() if len(v) >= 3}


def note(reports):
    """Score of a group of posts: median ratio x 100; confidence depends on the number of posts."""
    n = len(reports)
    return {"score": round(100 * median_of(reports)) if reports else None, "score_n": n,
            "confiance": "forte" if n >= 8 else "moyenne" if n >= 4 else "faible" if n else None}


def summary(d, pid, min_age=3, account=None, today_day=None):
    """Per format then per account: measured posts, median views, likes per 100 views, best content."""
    from collect import ROOT
    today_day = today_day or date.today()
    formats = read_it(os.path.join(ROOT, pid))
    content_list = [c for c in d["contenus"] if c["projet"] == pid]
    posts_list = [p for p in d["publications"] if p["projet"] == pid and p["vues"] is not None and p["date_pub"]
            and p["etat"] not in ("programmée", "supprimée")]
    ref = references(d, today_day, min_age)
    res = []
    for f in formats:
        ids = {c["id"] for c in content_list if f["id"] in format_of(formats, c["id"])}
        ids |= {p["contenu"] for p in posts_list if f["id"] in format_of(formats, p["contenu"])}
        per_account = {}
        for p in posts_list:
            if p["contenu"] not in ids:
                continue
            age = (today_day - date.fromisoformat(p["date_pub"])).days
            if age < min_age:
                continue
            cid = p["compte_id"] or p["compte"]
            if account and cid != account:
                continue
            per_account.setdefault(cid, []).append((p, age))
        rows_list, reports = [], []
        order = ["tiktok", "instagram", "youtube", "facebook"]
        key_name = lambda kv: (order.index(kv[1][0][0]["plateforme"]) if kv[1][0][0]["plateforme"] in order else 9, kv[0])  # noqa: E731
        for cid, ps in sorted(per_account.items(), key=key_name):
            best = max(ps, key=lambda x: x[0]["vues"])[0]
            rate_value = [100 * p["likes"] / p["vues"] for p, _ in ps if p["likes"] is not None and p["vues"]]
            my_replies = [p["vues"] / ref[cid] for p, _ in ps if ref.get(cid)]
            reports += my_replies
            rows_list.append({"compte": cid, "score": round(100 * median_of(my_replies)) if my_replies else None, "ref": ref.get(cid), "n": len(ps), "vues_med": round(median_of([p["vues"] for p, _ in ps])), "plateforme": ps[0][0]["plateforme"],
                           "vues_min": min(p["vues"] for p, _ in ps), "vues_max": max(p["vues"] for p, _ in ps),
                           "likes_pour_100": median_of(rate_value), "age_med": median_of([a for _, a in ps]),
                           "meilleur": best["contenu"], "meilleur_vues": best["vues"]})
        res.append({**{k: f[k] for k in COLS if k != "contenus"}, "nb_contenus": len(ids), "comptes": rows_list, **note(reports)})
    rank_no = {"forte": 0, "moyenne": 1, "faible": 2, None: 3}
    res.sort(key=lambda f: (rank_no[f["confiance"]] == 3, rank_no[f["confiance"]] == 2, -(f["score"] or 0)))
    return res


def check(d, pid):
    from collect import ROOT
    formats = read_it(os.path.join(ROOT, pid))
    ids = {c["id"] for c in d["contenus"] if c["projet"] == pid}
    ids |= {p["contenu"] for p in d["publications"] if p["projet"] == pid}
    missing_ids = sorted(i for i in ids if not format_of(formats, i))
    duplicates = sorted((i, format_of(formats, i)) for i in ids if len(format_of(formats, i)) > 1)
    empty_ones = [f["id"] for f in formats if not any(fnmatch.fnmatchcase(i, m) for i in ids for m in f["motifs"])]
    return missing_ids, duplicates, empty_ones


def nb(x, dec=0):
    if x is None:
        return "–"
    return f"{x:,.{dec}f}".replace(",", " ").replace(".", ",")


def main():
    sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
    import cli
    import collect as collector
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("projet", metavar="project")
    ap.add_argument("--account", dest="compte")
    ap.add_argument("--age-min", type=int, default=3)
    ap.add_argument("--check", dest="verifier", action="store_true")
    a = ap.parse_args(cli.translate(None, {"--compte": "--account", "--verifier": "--check"}))
    d = collector.collect_all()
    if not read_it(os.path.join(collector.ROOT, a.projet)):
        sys.exit(f"{a.projet}/{FILE_PATH} is missing or empty")
    missing_ids, duplicates, empty_ones = check(d, a.projet)
    if a.verifier:
        for i in missing_ids:
            print(f"no format: {i}")
        for i, fs in duplicates:
            print(f"in two formats: {i} ({', '.join(fs)})")
        for f in empty_ones:
            print(f"format without any known content: {f}")
        sys.exit(1 if missing_ids or duplicates else 0)
    for f in summary(d, a.projet, a.age_min, a.compte):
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
    if missing_ids or duplicates:
        print(f"\n{len(missing_ids)} items without a format, {len(duplicates)} in two formats: --check lists them", file=sys.stderr)


former_names.install(__name__)

if __name__ == "__main__":
    main()
