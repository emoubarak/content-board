"""Styles page: art directions (what you see), video formats (editing and script) and their combinations to try.
Each project lists them in da.tsv and formats.tsv; planned tries are lines of essais-da.tsv."""
import argparse
import csv
import json
import os
import sys
from datetime import date

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import collect as collector  # noqa: E402
import config  # noqa: E402
import formats as formats_mod  # noqa: E402
import cli  # noqa: E402
import storage  # noqa: E402
import former_names  # noqa: E402

FILE_PATH = "da.tsv"
COLS = ["id", "nom", "nom_en", "statut", "debut", "contenus", "reference", "visuels", "look_en"]
TESTS = "essais-da.tsv"
TEST_STATUSES = ["prévu", "retiré"]
TEST_COLS = ["date", "format", "da", "statut", "deja", "note", "source"]
STATUSES = ["actif", "en test", "pilote", "en préparation", "arrêté", "abandonné"]   # most alive first
IMAGES = (".jpg", ".jpeg", ".png", ".webp")


def read_it(pid):
    return formats_mod.read_it(os.path.join(collector.ROOT, pid), FILE_PATH, COLS)


def read_trials(pid):
    """Latest state of each planned (format, direction) pair."""
    f = os.path.join(collector.ROOT, pid, TESTS)
    if not os.path.exists(f):
        return []
    with open(f, encoding="utf-8-sig", newline="") as fh:
        rows_list = [{k: (r.get(k) or "").strip() for k in TEST_COLS} for r in storage.rows(csv.DictReader(fh, delimiter="\t", quoting=csv.QUOTE_NONE))]
    group_by = {}
    for r in rows_list:
        if r["format"] and r["da"]:
            group_by.pop((r["format"], r["da"]), None)
            group_by[(r["format"], r["da"])] = r
    return list(group_by.values())


def visual(pid, ident, i):
    """Path of a pilot picture, only if listed in the registry, inside the content root and an image or video."""
    da = next((x for x in read_it(pid) if x["id"] == ident), None) if pid in known_ones() else None
    vs = da["visuels"].split() if da else []
    if not 0 <= i < len(vs):
        return None
    root_dir = os.path.realpath(collector.ROOT)
    p = os.path.realpath(os.path.join(root_dir, vs[i]))
    return p if p.startswith(root_dir + os.sep) and "-secrets" not in p and p.lower().endswith(IMAGES + (".mp4",)) and os.path.isfile(p) else None


def known_ones():
    return {n for n in os.listdir(collector.ROOT) if os.path.exists(os.path.join(collector.ROOT, n, "projet.json"))}


def images_of(src):
    """Slides of a carousel whose render is a contact sheet."""
    folder = os.path.dirname(src)
    for under in ("tiktok", "instagram", "."):
        d = os.path.join(folder, under)
        try:
            names_list = sorted(n for n in os.listdir(d) if n.lower().endswith(IMAGES) and not n.startswith((".", "contact-sheet")))
        except OSError:
            continue
        if names_list:
            return [os.path.join(d, n) for n in names_list]
    return []


def _de(rows_list, content_item):
    """First id whose pattern covers this content."""
    r = formats_mod.format_of(rows_list, content_item)
    return r[0] if r else None


def index(d):
    """(project, content) to format and direction."""
    pids = [p["id"] for p in d["projets"]]   # project order: first named, first described
    fs, das = {p: formats_mod.read_it(os.path.join(collector.ROOT, p)) for p in pids}, {p: read_it(p) for p in pids}
    key_list = {(c["projet"], c["id"]) for c in d["contenus"]} | {(p["projet"], p["contenu"]) for p in d["publications"]}
    key_list = {k for k in key_list if k[0] in pids}
    return fs, das, {k: (_de(fs[k[0]], k[1]), _de(das[k[0]], k[1])) for k in key_list}


def facts(d):
    """Content that really exists: rendered or posted, not abandoned."""
    pub = {(p["projet"], p["contenu"]) for p in d["publications"]}
    seen = {(p["projet"], p["contenu"]) for p in d["publications"] if p.get("vues") is not None}
    cs = {(c["projet"], c["id"]): c for c in d["contenus"]}
    return seen | {k for k in pub | set(cs) if cs.get(k, {}).get("statut") != "abandonnée" and (k in pub or cs[k].get("rendu"))}


def pair_count(d, fid, da, idx=None):
    """Items made for a pair, across projects."""
    idx = index(d)[2] if idx is None else idx
    return sum(1 for k in facts(d) if idx.get(k) == (fid, da))


def _order(x):
    return ({"forte": 0, "moyenne": 0, "faible": 1, None: 2}[x["confiance"]], -(x["score"] or 0), -x["n"])


def _reference(ref, ids, content_list, pid):
    """Reference content: the one named in the registry, else the most viewed one with a render."""
    named = next((r for r in (ref, os.path.basename(ref.rstrip("/"))) if r and content_list.get((pid, r), {}).get("rendu")), None)
    if named and not content_list[(pid, named)].get("importe"):
        return named
    with_items = [i for i in ids if content_list.get((pid, i), {}).get("rendu")]
    facts = [i for i in with_items if not content_list[(pid, i)].get("importe")]
    return max(facts, key=lambda i: content_list[(pid, i)].get("vues") or 0, default=None) or named or max(with_items, key=lambda i: content_list[(pid, i)].get("vues") or 0, default=None)


def styles(d, q, today_day=None, visible_ones=None):
    """Everything the page shows, hidden projects included (flagged)."""
    today_day = today_day or date.today()
    fs, das, idx = index(d)
    content_list, ok = {(c["projet"], c["id"]): c for c in d["contenus"]}, facts(d)
    hidden_flag = {p["id"]: bool(p.get("masque")) for p in d["projets"]}
    v = visible_ones or d
    ref = {**formats_mod.references(d, today_day), **formats_mod.references(v, today_day)}
    report_item = {}
    for p in formats_mod.measures(v, today_day) + ([x for x in formats_mod.measures(d, today_day) if hidden_flag.get(x["projet"])] if v is not d else []):
        r = ref.get(p["compte_id"] or p["compte"])
        if r:
            report_item.setdefault((p["projet"], p["contenu"]), []).append(p["vues"] / r)
    total = lambda key_list: formats_mod.note([x for k in key_list for x in report_item.get(k, [])])  # noqa: E731
    views = lambda key_list: sum(content_list.get(k, {}).get("vues") or 0 for k in key_list) or None  # noqa: E731

    def thumbnails(key_list, refs, n=8):
        """Content to show: the reference, then the most viewed with a render."""
        with_items = [k for k in key_list if content_list.get(k, {}).get("rendu")]
        with_items.sort(key=lambda k: (k not in refs, bool(content_list[k].get("importe")), -(content_list[k].get("vues") or 0), k))
        return [{"c": f"{k[0]}:{k[1]}", "t": content_list[k]["titre"], "vues": content_list[k].get("vues"), "h": content_list[k].get("format") in ("16:9", "horizontal"), "mp4": content_list[k]["rendu"].lower().endswith(".mp4")} for k in with_items[:n]]

    def displayed(k):
        c = content_list.get(k, {})
        return {"projet": k[0], "id": k[1], "titre": c.get("titre") or k[1], "vues": c.get("vues"), "rendu": c.get("rendu"), "statut": c.get("statut")}

    all_of = lambda key_list: [displayed(k) for k in sorted(key_list, key=lambda k: (-(content_list.get(k, {}).get("vues") or -1), k))]  # noqa: E731
    pal = _cache_palettes()
    pal_avant = json.dumps(pal, sort_keys=True)
    root_dir = collector.ROOT

    def _art_palette(refs, key_list, l):
        """Colours of a direction, taken from its reference content."""
        src = next((os.path.join(root_dir, content_list[k]["rendu"]) for k in sorted(refs) + sorted(key_list, key=lambda k: -(content_list.get(k, {}).get("vues") or 0))
                    if content_list.get(k, {}).get("rendu") and not os.path.basename(content_list[k]["rendu"]).startswith("contact-sheet")), None)
        if not src:
            src = next((visual(pid, x["id"], 0) for pid, x in l if x["visuels"]), None)
        return palette(src, pal) if src else []

    per_art = {}
    for pid, l in das.items():
        for x in l:
            per_art.setdefault(x["id"], []).append((pid, x))
    out_da = []
    for ident, l in per_art.items():
        cache = all(hidden_flag[pid] for pid, _ in l)   # a hidden project does not count in a visible direction
        l = l if cache else [(pid, x) for pid, x in l if not hidden_flag[pid]]
        key_list = {k for k, (_, a) in idx.items() if a == ident and k in ok and (cache or not hidden_flag[k[0]])}
        refs = {(pid, r) for pid, x in l for r in [_reference(x["reference"], [k[1] for k in key_list if k[0] == pid], content_list, pid)] if r}
        first_item = lambda c, l=per_art[ident]: next((x[c] for _, x in l if x[c]), "")  # noqa: E731
        st = sorted((x["statut"] for _, x in l), key=lambda s: STATUSES.index(s) if s in STATUSES else 9)
        vis = [{"v": f"{pid}:{ident}:{i}"} for pid, x in l for i in range(len(x["visuels"].split())) if visual(pid, ident, i)]
        out_da.append({"id": ident, "nom": first_item("nom_en") or first_item("nom"), "nom_fr": first_item("nom"), "look": first_item("look_en"), "statut": st[0], "debut": min((x["debut"] for _, x in l if x["debut"]), default=""),
                       "projets": [pid for pid, _ in l], "tous": [pid for pid, _ in per_art[ident]], "masque": cache, "n": len(key_list), "vues": views(key_list), **total(key_list),
                       "vignettes": thumbnails(key_list, refs) or vis, "visuels": [v for _, x in l for v in x["visuels"].split()],
                       "ref": sorted(f"{p}:{r}" for p, r in refs), "dossiers": sorted({content_list[k].get("dossier") for k in refs if content_list[k].get("dossier")}),
                       "contenus": all_of(key_list), "palette": _art_palette(refs, key_list, l)})
    if pal_avant != json.dumps(pal, sort_keys=True):
        _save_palettes(pal)
    out_f = []
    for pid, l in fs.items():
        for x in l:
            key_list = {k for k, (f, _) in idx.items() if k[0] == pid and f == x["id"] and k in ok}
            r = _reference(x["reference"], [k[1] for k in key_list], content_list, pid)
            c = content_list.get((pid, r), {}) if r else {}
            out_f.append({"id": x["id"], "projet": pid, "cle": f"{pid}/{x['id']}", "nom": x["nom_en"] or x["nom"], "nom_fr": x["nom"], "statut": x["statut"], "debut": x["debut"],
                          "duree": x["duree"], "etapes": [e.strip() for e in x["etapes_en"].split(">") if e.strip()], "masque": hidden_flag[pid], "n": len(key_list), "vues": views(key_list), **total(key_list),
                          "ref": f"{pid}:{r}" if r else "", "ref_mp4": (c.get("rendu") or "").lower().endswith(".mp4"), "film": bool(r) and (c["rendu"].lower().endswith(".mp4") or os.path.basename(c["rendu"]).startswith("contact-sheet")),
                          "vignettes": thumbnails(key_list, {(pid, r)}, 6), "ref_titre": c.get("titre", ""), "horizontal": c.get("format") in ("16:9", "horizontal"), "dossier": c.get("dossier") or "",
                          "reference": x["reference"], "contenus": all_of(key_list)})
    cel = {}
    for k, (f, a) in idx.items():
        if f and a and k in ok and any(x["id"] == f for x in fs[k[0]]):
            for p, l in fs.items():   # a format reused under the same id also counts for its origin
                if (p == k[0] or not hidden_flag[k[0]]) and any(x["id"] == f for x in l):
                    cel.setdefault((f"{p}/{f}", a), set()).add(k)
    cell_list = [{"f": f, "da": a, "n": len(key_list), **total(key_list), "contenus": all_of(key_list)} for (f, a), key_list in cel.items()]
    trials = []
    for pid in fs:
        for e in read_trials(pid):
            key_name = (f"{pid}/{e['format']}", e["da"])
            n, already = pair_count(d, e["format"], e["da"], idx), int(e["deja"]) if e["deja"].isdigit() else 0
            if e["statut"] != "prévu" or not any(x["cle"] == key_name[0] for x in out_f) or e["da"] not in per_art:
                continue
            trials.append({"f": key_name[0], "da": e["da"], "date": e["date"], "note": e["note"], "fait": n > already, "n": n})
    return {"projets": {p["id"]: {"nom": p["nom"], "couleur": p.get("couleur"), "masque": hidden_flag[p["id"]]} for p in d["projets"]},
            "da": sorted(out_da, key=_order), "formats": sorted(out_f, key=_order), "cellules": cell_list, "essais": trials,
            "cast": cast(d, [p["id"] for p in d["projets"] if not hidden_flag[p["id"]] or p["id"] in (q.get("projet") or [])])}


CAST = os.path.join("characters", "cast.tsv")
COLS_CAST = ["id", "surnom", "replique", "moteur_en", "planche"]
PALETTES = os.path.join(config.CACHE, "palettes.json")


def read_cast(pid):
    """Recurring characters of a project (characters/cast.tsv). The real id never leaves the server."""
    f = os.path.join(collector.ROOT, pid, CAST)
    if not os.path.exists(f):
        return []
    with open(f, encoding="utf-8-sig", newline="") as fh:
        return [{k: (r.get(k) or "").strip() for k in COLS_CAST} for r in storage.rows(csv.DictReader(fh, delimiter="\t", quoting=csv.QUOTE_NONE)) if (r.get("surnom") or "").strip()]


def character_sheet(pid, i):
    """Sheet of the i-th character, only if it is an image inside the content root, outside private references."""
    l = read_cast(pid) if pid in known_ones() else []
    if not 0 <= i < len(l):
        return None
    root_dir = os.path.realpath(collector.ROOT)
    p = os.path.realpath(os.path.join(root_dir, l[i]["planche"]))
    ok = p.startswith(root_dir + os.sep) and "-secrets" not in p and "/refs/" not in p and p.lower().endswith(IMAGES)
    return p if ok and os.path.isfile(p) else None


def _script_text(folder):
    """Text of a content item's scripts, to find who plays in it."""
    d = os.path.join(collector.ROOT, folder or "")
    try:
        names_list = [n for n in os.listdir(d) if n.startswith("script") and n.endswith((".txt", ".md", ".json"))]
    except OSError:
        return ""
    out = []
    for n in names_list:
        try:
            with open(os.path.join(d, n), encoding="utf-8", errors="replace") as fh:
                out.append(fh.read(200_000))
        except OSError:
            pass
    return "\n".join(out)


def cast(d, pids):
    """Per project: each character and the content whose script names it."""
    import re
    ok, content_list, out = facts(d), {(c["projet"], c["id"]): c for c in d["contenus"]}, {}
    for pid in pids:
        l = read_cast(pid)
        if not l:
            continue
        text_list = {k: _script_text(content_list[k].get("dossier")) for k in ok if k[0] == pid and k in content_list}
        characters = []
        for i, x in enumerate(l):
            pattern_value = re.compile(r"\b(%s)\b" % "|".join(re.escape(m) for m in {x["replique"], x["surnom"]} if m))
            played = sorted((k for k, t in text_list.items() if pattern_value.search(t)), key=lambda k: -(content_list[k].get("vues") or 0))
            characters.append({"i": i, "nom": x["surnom"], "moteur": x["moteur_en"], "image": bool(character_sheet(pid, i)),
                           "contenus": [{"projet": k[0], "id": k[1], "titre": content_list[k].get("titre") or k[1], "vues": content_list[k].get("vues"),
                                         "rendu": content_list[k].get("rendu"), "statut": content_list[k].get("statut")} for k in played]})
        out[pid] = characters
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
    key_name = f"{src}:{st.st_mtime_ns}:{st.st_size}"
    if key_name in cache:
        return cache[key_name]
    import subprocess
    entry_item = ["-ss", "2", "-i", src] if src.lower().endswith(".mp4") else ["-i", src]
    try:
        r = subprocess.run(["ffmpeg", "-v", "error", *entry_item, "-frames:v", "1", "-vf", "scale=48:48:flags=area", "-f", "rawvideo",
                            "-pix_fmt", "rgb24", "-"], capture_output=True, timeout=30)
    except (OSError, subprocess.TimeoutExpired):   # ffmpeg is optional: no palette without it
        return []
    px = [tuple(r.stdout[i:i + 3]) for i in range(0, len(r.stdout) - 2, 3)]
    if not px:
        return []
    buckets = {}
    for p in px:   # 4 bits per channel buckets, averaged
        k = (p[0] >> 4, p[1] >> 4, p[2] >> 4)
        a = buckets.setdefault(k, [0, 0, 0, 0])
        a[0] += p[0]; a[1] += p[1]; a[2] += p[2]; a[3] += 1
    average = sorted(([a[0] // a[3], a[1] // a[3], a[2] // a[3], a[3]] for a in buckets.values()), key=lambda a: -a[3])
    chosen_ones = []
    for c in average:   # distinct enough to form a palette
        if all(sum((c[j] - o[j]) ** 2 for j in range(3)) > 1800 for o in chosen_ones):
            chosen_ones.append(c)
        if len(chosen_ones) == n:
            break
    cache[key_name] = ["%02x%02x%02x" % tuple(c[:3]) for c in chosen_ones]
    return cache[key_name]


def _save_palettes(cache):
    try:
        os.makedirs(os.path.dirname(PALETTES), exist_ok=True)
        tmp = PALETTES + ".tmp"
        with open(tmp, "w", encoding="utf-8") as fh:
            json.dump(cache, fh)
        os.replace(tmp, PALETTES)
    except OSError:
        pass


def check(d, pid):
    das = read_it(pid)
    ids = {c["id"] for c in d["contenus"] if c["projet"] == pid and c.get("rendu")} | {p["contenu"] for p in d["publications"] if p["projet"] == pid}
    missing_ids = sorted(i for i in ids if not formats_mod.format_of(das, i))
    duplicates = sorted((i, r) for i in ids for r in [formats_mod.format_of(das, i)] if len(r) > 1)
    lost = [v for x in das for n, v in enumerate(x["visuels"].split()) if not visual(pid, x["id"], n)]
    return missing_ids, duplicates, lost


def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("projet", metavar="project")
    ap.add_argument("--check", dest="verifier", action="store_true")
    a = ap.parse_args(cli.translate(None, {"--compte": "--account", "--verifier": "--check"}))
    d = collector.collect_all()
    if not read_it(a.projet):
        sys.exit(f"{a.projet}/{FILE_PATH} is missing or empty")
    if a.verifier:
        missing_ids, duplicates, lost = check(d, a.projet)
        for i in missing_ids:
            print(f"no art direction: {i}")
        for i, r in duplicates:
            print(f"in two directions: {i} ({', '.join(r)})")
        for v in lost:
            print(f"visual not found: {v}")
        sys.exit(1 if missing_ids or duplicates else 0)
    for x in styles(d, {})["da"]:
        if a.projet in x["projets"]:
            print(f"{x['id']} : {x['nom']} ({x['statut']}), {x['n']} items, score {x['score'] if x['score'] is not None else '–'} "
                  f"on {x['score_n']} posts, confidence {x['confiance'] or '–'}")


former_names.install(__name__)

if __name__ == "__main__":
    main()
