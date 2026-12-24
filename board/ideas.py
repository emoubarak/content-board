"""Ideas tab: the ideas kept for a project, one line each in <project>/idees-retenues.tsv."""
import csv, json, os

import api
import config
import storage  # noqa: E402

def groupes(dossier):
    """Optional <project>/idea-groups.json: {"group id": "Title"}."""
    try:
        with open(os.path.join(dossier, "idea-groups.json"), encoding="utf-8") as f:
            return dict(json.load(f))
    except (OSError, ValueError):
        return {}


def idees(d, q):
    projet = os.path.basename((q.get("projet") or [""])[0])
    dossier = os.path.join(config.ROOT, projet)
    chemin = os.path.join(dossier, "idees-retenues.tsv")
    if not projet or not os.path.exists(chemin):
        return {"groupes": [], "total": 0}
    with open(chemin, encoding="utf-8") as f:
        lignes = [r for r in storage.rows(csv.DictReader(f, delimiter="\t")) if r.get("titre")]
    noms = groupes(dossier)
    out = []
    for g in dict.fromkeys(r["groupe"] for r in lignes):
        items = sorted((r for r in lignes if r["groupe"] == g), key=lambda r: int(r.get("ordre") or 99))
        out.append({"id": g, "nom": noms.get(g, g), "items": items})
    return {"groupes": out, "total": len(lignes)}


api.VUES["idees"] = idees
