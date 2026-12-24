"""Catch-up tab: which episodes of a project went out on which account.

Rows: <project>/rattrapage.tsv (episode, translated version). Columns: <project>/catchup.json."""
import csv, json, os, re

import api
import config
import storage  # noqa: E402
import former_names  # noqa: E402



def file_name(project, name_value):
    return os.path.join(config.ROOT, os.path.basename(project or ""), name_value)


def columns_of(project):
    """<project>/catchup.json: {"columns": [["account id", "source" or "translated"], ...]}; the first one is the source."""
    try:
        with open(file_name(project, "catchup.json"), encoding="utf-8") as f:
            return [(c, "en" if lang in ("en", "translated") else "fr") for c, lang in json.load(f)["columns"]]
    except (OSError, ValueError, KeyError, TypeError):
        return []


def available_flag(project):
    return bool(columns_of(project)) and os.path.exists(file_name(project, "rattrapage.tsv"))


RANK = {"publiée": 0, "programmée": 1, "privée": 2, "supprimée": 3}


def plan_lines(file_path):
    with open(file_path, encoding="utf-8") as f:
        return [r for r in storage.rows(csv.DictReader(f, delimiter="\t")) if r.get("episode")]


def episode_of(content_item):
    m = re.match(r"(ep\d+)r?-", content_item or "")
    return m.group(1) if m else None


def cell(posts_list):
    """Best publication of an episode on an account."""
    if not posts_list:
        return None
    p = sorted(posts_list, key=lambda x: (RANK.get(x["etat"], 9), -(int((x["date_pub"] or "0").replace("-", "")))))[0]
    return {k: p.get(k) for k in ("contenu", "etat", "date_pub", "heure_pub", "vues", "url", "date_releve")} | {"refait": bool(re.match(r"ep\d+r-", p["contenu"] or ""))}


def short_title(title_text, ident):
    """Drop the series prefix of a title; a bare id becomes a sentence."""
    t = re.sub(r"^[^:]{0,60}(?:episode|épisode)\s*\d+\s*:\s*", "", title_text or "", flags=re.I).strip().strip("«»").strip()
    if not t or t == ident:
        t = re.sub(r"^ep\d+r?-", "", ident).replace("-", " ").capitalize()
    return t


def matrice(d, q, file_path=None):
    PROJECT_DIR = os.path.basename(api.p1(q, "projet") or api.p1(q, "project") or next((p["id"] for p in d["projets"] if available_flag(p["id"])), ""))
    COLUMNS = columns_of(PROJECT_DIR)
    if not COLUMNS:
        return {"projet": PROJECT_DIR, "colonnes": [], "lignes": [], "total": {}, "total_tout": {}}
    file_path = file_path or file_name(PROJECT_DIR, "rattrapage.tsv")
    titles = {x["id"]: x["titre"] for x in d["contenus"] if x["projet"] == PROJECT_DIR}
    posts_list = [p for p in d["publications"] if p["projet"] == PROJECT_DIR]
    accounts_list = {c["id"]: c for c in d["comptes"]}
    rows_list = []
    plan = plan_lines(file_path)
    # a new episode of the source account is appended
    known_ones = {r["episode"] for r in plan}
    fresh_ones = sorted({e for p in posts_list if p["compte_id"] == COLUMNS[0][0] and (e := episode_of(p["contenu"])) and e not in known_ones
                    and int(e[2:]) > max((int(x[2:]) for x in known_ones if x[2:].isdigit()), default=0)}, key=lambda e: int(e[2:]))
    plan += [{"ordre": str(len(plan) + i + 1), "episode": e, "en": "", "note": "nouveau"} for i, e in enumerate(fresh_ones)]
    for r in plan:
        ep, en = r["episode"], (r.get("en") or "").strip()
        fr_id = next((i for i in sorted(titles) if re.match(rf"{ep}-", i)), ep)
        cells = []
        for cid, language_code in COLUMNS:
            if language_code == "en" and not en:
                cells.append({"sans_version": True})
                continue
            if language_code == "fr":
                batch = [p for p in posts_list if p["compte_id"] == cid and episode_of(p["contenu"]) == ep]
            else:
                batch = [p for p in posts_list if p["compte_id"] == cid and p["contenu"] == en]
            cells.append(cell(batch) or {})
        rows_list.append({"ordre": int(r["ordre"]), "episode": ep, "contenu": fr_id, "titre": short_title(titles.get(fr_id), fr_id),
                       "en": en or None, "note": r.get("note") or "", "cases": cells})
    cols = [{"id": cid, "langue": lg, "plateforme": (accounts_list.get(cid) or {}).get("plateforme"),
             "nom": (accounts_list.get(cid) or {}).get("identifiant") or cid, "masque": bool((accounts_list.get(cid) or {}).get("masque"))}
            for cid, lg in COLUMNS]
    total, everything = ({"publiée": 0, "programmée": 0, "a_faire": 0} for _ in range(2))
    for l in rows_list:
        for c, col in list(zip(l["cases"], cols))[1:]:
            if c.get("sans_version"):
                continue
            k = c.get("etat") if c.get("etat") in ("publiée", "programmée") else "a_faire"
            everything[k] += 1
            if not col["masque"]:  # a hidden account has nothing to catch up
                total[k] += 1
    return {"projet": PROJECT_DIR, "colonnes": cols, "lignes": rows_list, "total": total, "total_tout": everything}


api.VIEWS["rattrapage"] = matrice


former_names.install(__name__)
