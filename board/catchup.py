"""Catch-up tab: which episodes of a project went out on which account.

Rows: <project>/rattrapage.tsv (episode, translated version). Columns: <project>/catchup.json."""
import csv, json, os, re

import api
import config
import storage  # noqa: E402



def fichier(projet, nom):
    return os.path.join(config.ROOT, os.path.basename(projet or ""), nom)


def colonnes_de(projet):
    """<project>/catchup.json: {"columns": [["account id", "source" or "translated"], ...]}; the first one is the source."""
    try:
        with open(fichier(projet, "catchup.json"), encoding="utf-8") as f:
            return [(c, "en" if lang in ("en", "translated") else "fr") for c, lang in json.load(f)["columns"]]
    except (OSError, ValueError, KeyError, TypeError):
        return []


def disponible(projet):
    return bool(colonnes_de(projet)) and os.path.exists(fichier(projet, "rattrapage.tsv"))


RANG = {"publiée": 0, "programmée": 1, "privée": 2, "supprimée": 3}


def lignes_plan(chemin):
    with open(chemin, encoding="utf-8") as f:
        return [r for r in storage.rows(csv.DictReader(f, delimiter="\t")) if r.get("episode")]


def episode_de(contenu):
    m = re.match(r"(ep\d+)r?-", contenu or "")
    return m.group(1) if m else None


def case(pubs):
    """Best publication of an episode on an account."""
    if not pubs:
        return None
    p = sorted(pubs, key=lambda x: (RANG.get(x["etat"], 9), -(int((x["date_pub"] or "0").replace("-", "")))))[0]
    return {k: p.get(k) for k in ("contenu", "etat", "date_pub", "heure_pub", "vues", "url", "date_releve")} | {"refait": bool(re.match(r"ep\d+r-", p["contenu"] or ""))}


def titre_court(titre, ident):
    """Drop the series prefix of a title; a bare id becomes a sentence."""
    t = re.sub(r"^[^:]{0,60}(?:episode|épisode)\s*\d+\s*:\s*", "", titre or "", flags=re.I).strip().strip("«»").strip()
    if not t or t == ident:
        t = re.sub(r"^ep\d+r?-", "", ident).replace("-", " ").capitalize()
    return t


def matrice(d, q, chemin=None):
    PROJET = os.path.basename(api.p1(q, "projet") or api.p1(q, "project") or next((p["id"] for p in d["projets"] if disponible(p["id"])), ""))
    COLONNES = colonnes_de(PROJET)
    if not COLONNES:
        return {"projet": PROJET, "colonnes": [], "lignes": [], "total": {}, "total_tout": {}}
    chemin = chemin or fichier(PROJET, "rattrapage.tsv")
    titres = {x["id"]: x["titre"] for x in d["contenus"] if x["projet"] == PROJET}
    pubs = [p for p in d["publications"] if p["projet"] == PROJET]
    comptes = {c["id"]: c for c in d["comptes"]}
    lignes = []
    plan = lignes_plan(chemin)
    # a new episode of the source account is appended
    connus = {r["episode"] for r in plan}
    neufs = sorted({e for p in pubs if p["compte_id"] == COLONNES[0][0] and (e := episode_de(p["contenu"])) and e not in connus
                    and int(e[2:]) > max((int(x[2:]) for x in connus if x[2:].isdigit()), default=0)}, key=lambda e: int(e[2:]))
    plan += [{"ordre": str(len(plan) + i + 1), "episode": e, "en": "", "note": "nouveau"} for i, e in enumerate(neufs)]
    for r in plan:
        ep, en = r["episode"], (r.get("en") or "").strip()
        fr_id = next((i for i in sorted(titres) if re.match(rf"{ep}-", i)), ep)
        cases = []
        for cid, langue in COLONNES:
            if langue == "en" and not en:
                cases.append({"sans_version": True})
                continue
            if langue == "fr":
                lot = [p for p in pubs if p["compte_id"] == cid and episode_de(p["contenu"]) == ep]
            else:
                lot = [p for p in pubs if p["compte_id"] == cid and p["contenu"] == en]
            cases.append(case(lot) or {})
        lignes.append({"ordre": int(r["ordre"]), "episode": ep, "contenu": fr_id, "titre": titre_court(titres.get(fr_id), fr_id),
                       "en": en or None, "note": r.get("note") or "", "cases": cases})
    cols = [{"id": cid, "langue": lg, "plateforme": (comptes.get(cid) or {}).get("plateforme"),
             "nom": (comptes.get(cid) or {}).get("identifiant") or cid, "masque": bool((comptes.get(cid) or {}).get("masque"))}
            for cid, lg in COLONNES]
    total, tout = ({"publiée": 0, "programmée": 0, "a_faire": 0} for _ in range(2))
    for l in lignes:
        for c, col in list(zip(l["cases"], cols))[1:]:
            if c.get("sans_version"):
                continue
            k = c.get("etat") if c.get("etat") in ("publiée", "programmée") else "a_faire"
            tout[k] += 1
            if not col["masque"]:  # a hidden account has nothing to catch up
                total[k] += 1
    return {"projet": PROJET, "colonnes": cols, "lignes": lignes, "total": total, "total_tout": tout}


api.VUES["rattrapage"] = matrice
