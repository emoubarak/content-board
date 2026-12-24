"""Ideas tab: the ideas kept for a project, one line each in <project>/idees-retenues.tsv."""
import csv, json, os

import api
import config
import storage  # noqa: E402
import former_names  # noqa: E402

def groups(folder):
    """Optional <project>/idea-groups.json: {"group id": "Title"}."""
    try:
        with open(os.path.join(folder, "idea-groups.json"), encoding="utf-8") as f:
            return dict(json.load(f))
    except (OSError, ValueError):
        return {}


def ideas(d, q):
    project = os.path.basename((q.get("projet") or [""])[0])
    folder = os.path.join(config.ROOT, project)
    file_path = os.path.join(folder, "idees-retenues.tsv")
    if not project or not os.path.exists(file_path):
        return {"groupes": [], "total": 0}
    with open(file_path, encoding="utf-8") as f:
        rows_list = [r for r in storage.rows(csv.DictReader(f, delimiter="\t")) if r.get("titre")]
    names_list = groups(folder)
    out = []
    for g in dict.fromkeys(r["groupe"] for r in rows_list):
        items = sorted((r for r in rows_list if r["groupe"] == g), key=lambda r: int(r.get("ordre") or 99))
        out.append({"id": g, "nom": names_list.get(g, g), "items": items})
    return {"groupes": out, "total": len(rows_list)}


api.VIEWS["idees"] = ideas


former_names.install(__name__)
