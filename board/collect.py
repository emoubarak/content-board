#!/usr/bin/env python3
"""Read every content project and the account registry and return one JSON object.

A project is a folder of the content root holding a `projet.json`. Nothing is written into projects. See docs/data.md."""
import csv, fnmatch, glob, io, json, os, re, sys, time, unicodedata
from datetime import date, datetime

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import config  # noqa: E402
import offline as out_of_service  # noqa: E402
import storage
import accounts as account_registry  # noqa: E402
import formats as formats_mod  # noqa: E402
import former_names  # noqa: E402

ROOT = config.ROOT

PLATFORMS = {  # display names; an unknown platform is shown as is
    "tiktok": "TikTok", "youtube": "YouTube", "instagram": "Instagram", "facebook": "Facebook",
    "x": "X", "linkedin": "LinkedIn", "site": "Website", "snapchat": "Snapchat", "pinterest": "Pinterest",
    "threads": "Threads", "douyin": "Douyin", "xiaohongshu": "Xiaohongshu (RED)", "kuaishou": "Kuaishou", "bilibili": "Bilibili",
    "kwai": "Kwai",
}
HOSTS = [("tiktok.com", "tiktok"), ("youtube.com", "youtube"), ("youtu.be", "youtube"), ("instagram.com", "instagram"),
         ("facebook.com", "facebook"), ("fb.watch", "facebook"), ("x.com", "x"), ("twitter.com", "x"), ("linkedin.com", "linkedin"),
         ("snapchat.com", "snapchat"), ("pinterest.", "pinterest"), ("pin.it", "pinterest"), ("threads.net", "threads"),
         ("threads.com", "threads"), ("douyin.com", "douyin"), ("xiaohongshu.com", "xiaohongshu"), ("xhslink.com", "xiaohongshu"),
         ("kuaishou.com", "kuaishou"), ("bilibili.com", "bilibili"), ("b23.tv", "bilibili"), ("kwai.com", "kwai")]
STATS = ["vues", "likes", "commentaires", "favoris", "partages", "abonnes"]
SP_FORMATS = {"arene": "Arena", "metronomes": "Metronomes", "galton": "Galton board", "territoire": "Territory",
              "duel": "Duel", "chaos": "Chaos", "course": "Race", "sable": "Sand", "fusion": "Merge", "fusion_perso": "Character merge",
              "dominos": "Dominoes", "pendules": "Pendulums", "evasion": "Escape",
              # some tools already name their formats in English
              "arena": "Arena", "merge": "Merge", "dominoes": "Dominoes", "pendulums": "Pendulums", "race": "Race",
              "territory": "Territory", "sand": "Sand", "escape": "Escape"}


def read_json(file_path):
    try:
        with open(file_path, encoding="utf-8") as f:
            return json.load(f)
    except (OSError, ValueError):
        return None


def number(v):
    """"14 K", "1 234", "1,2 k", "1,234" to a number; unreadable gives None, never an error."""
    v = re.sub(r"[\s  ]", "", v or "")
    m = re.fullmatch(r"([\d.,]+)([kKmM]?)", v)
    if not m:
        return None
    figures, mult = m.group(1), {"": 1, "k": 1e3, "m": 1e6}[m.group(2).lower()]
    if mult == 1 and re.fullmatch(r"\d{1,3}([.,]\d{3})+", figures):
        figures = re.sub(r"[.,]", "", figures)  # thousands separators
    else:
        figures = figures.replace(",", ".")
    try:
        n = float(figures) * mult
    except ValueError:
        return None
    return int(n) if n == int(n) else round(n, 2)


def platform_of(url):
    """Platform from the host name of a link, never from a substring."""
    m = re.match(r"\s*(?:[a-z][a-z0-9+.-]*://)?([^/?#:\s]+)", url or "", re.I)
    host_url = (m.group(1) if m else "").lower()
    for host_name, p in HOSTS:
        if host_name.endswith("."):  # every country domain
            if host_url.startswith(host_name) or ("." + host_name) in host_url:
                return p
        elif host_url == host_name or host_url.endswith("." + host_name):
            return p
    return ""


def relative_path(p):
    return os.path.relpath(p, ROOT)


def make_paths(project_dir, template_item, folder, ident, parent=""):
    rel = relative_path(folder) if folder else ""
    project_rel = os.path.relpath(folder, project_dir) if folder else ""
    pattern_value = template_item.replace("{dossier}", project_rel).replace("{id}", ident).replace("{parent}", parent)
    return sorted(glob.glob(os.path.join(project_dir, pattern_value)), key=os.path.getmtime)


def expenses(folder):
    """Sum of the costs noted in depenses.jsonl, and the first date."""
    total, first_one = 0.0, None
    try:
        with open(os.path.join(folder, "depenses.jsonl"), encoding="utf-8") as f:
            for row in f:
                try:
                    d = json.loads(row)
                except ValueError:
                    continue
                total += float(d.get("cout") or 0)
                if d.get("date") and (first_one is None or d["date"] < first_one):
                    first_one = d["date"]
    except OSError:
        return None, None
    return round(total, 2), (first_one or "")[:10] or None


def file_date(p):
    return datetime.fromtimestamp(os.path.getmtime(p)).strftime("%Y-%m-%d")


def first_line(file_path):
    """First non-empty line of a text describing a content item."""
    try:
        with open(file_path, encoding="utf-8", errors="replace") as f:
            for l in f:
                l = unicodedata.normalize("NFKC", l).strip().lstrip("#").strip()  # NFKC turns styled Unicode letters into plain text
                if l and not l.endswith(":"):  # a title label: the title is on the next line
                    return {"titre": l if len(l) <= 120 else l[:117].rsplit(" ", 1)[0] + "…"}
    except OSError:
        pass
    return None


def value_item(d, file_path):
    for k in file_path.split("."):
        if isinstance(d, list):
            d = d[int(k)] if k.isdigit() and int(k) < len(d) else None
        elif isinstance(d, dict):
            d = d.get(k)
        else:
            return None
    return d


def one_content(pid, project_dir, source, meta_path, ident, meta, parent=None):
    folder = os.path.dirname(meta_path) if meta_path and not meta_path.endswith(".mp4") else None
    type_ = source.get("type") or "vidéo"
    fmt = (meta or {}).get("format")
    if source.get("type_par_format") and fmt in source["type_par_format"]:
        type_ = source["type_par_format"][fmt]
    title_text = None
    if meta:
        title_text = value_item(meta, source["titre_depuis"]) if source.get("titre_depuis") else meta.get("titre")
    if source.get("titre_modele") and meta:
        title_text = source["titre_modele"].format(id=ident, format=SP_FORMATS.get(fmt, str(fmt or "").capitalize()))
    if not title_text:
        name_value = os.path.splitext(os.path.basename(meta_path))[0] if meta_path.endswith(".mp4") else ident
        title_text = re.sub(r"^\d+[-_ ]*", "", name_value).replace("-", " ").replace("_", " ").strip().capitalize() or name_value
    title_text = " ".join(str(title_text).split())
    renders = []
    if meta_path.endswith(".mp4"):
        renders = [meta_path]
    else:
        for template_item in source.get("rendus", []):
            renders += make_paths(project_dir, template_item, folder, ident.split("/")[-1], parent or "")
        # "rendu_depuis": the content file says where its render is (relative path, possibly
        # outside the content root)
        v = (meta or {}).get(source["rendu_depuis"]) if source.get("rendu_depuis") and folder and not parent else None
        for p in ([v] if isinstance(v, str) else v if isinstance(v, list) else []):
            r = render_allowed(folder, p)
            if r:
                renders.append(r)
    excluded = source.get("exclure_rendus", [])
    renders = [r for r in renders if not any(fnmatch.fnmatch(os.path.basename(r), e) for e in excluded)]
    renders = sorted({os.path.realpath(r) for r in renders if os.path.exists(r)}, key=os.path.getmtime)
    cost, start_at = expenses(folder) if folder and not parent else (None, None)
    video = next((r for r in reversed(renders) if r.endswith(".mp4")), None)
    image = next((r for r in reversed(renders) if r.endswith((".jpg", ".png"))), None)
    c = {
        "projet": pid, "id": ident, "titre": title_text, "type": type_, "format": fmt if isinstance(fmt, str) else None,
        "dossier": relative_path(folder) if folder else relative_path(os.path.dirname(meta_path)),
        "rendu": relative_path(video) if video else (relative_path(image) if image else None),
        "nb_rendus": len(renders), "cout": cost,
        "date": start_at or (file_date(renders[-1]) if renders else file_date(meta_path)),
        "date_rendu": file_date(renders[-1]) if renders else None,
        "duree": (meta or {}).get("duree_s") or (meta or {}).get("duree"),
        "accroche": (meta or {}).get(source["accroche_depuis"]) if source.get("accroche_depuis") else None,
        "parent": parent,
    }
    return c


RENDER_EXT = (".mp4", ".png", ".jpg", ".jpeg", ".webp")


def render_allowed(folder, p):
    """A render path given by a content file must be a relative media file, outside secret and hidden folders."""
    if not isinstance(p, str) or not p.strip() or os.path.isabs(p) or any(ch in p for ch in "*?[]{}"):
        return None
    reel = os.path.realpath(os.path.join(folder, p.strip()))
    base = os.path.realpath(os.path.dirname(ROOT))
    parts = os.path.relpath(reel, base).split(os.sep)
    if parts[0] == ".." or any(x.endswith("-secrets") or x.startswith(".") for x in parts):
        return None
    return reel if reel.lower().endswith(RENDER_EXT) and os.path.isfile(reel) else None


def content_list(pid, project_dir, sheet):
    out = []
    for source in sheet.get("contenus", []):
        ignore_it = set(source.get("ignorer", []))
        for meta_path in sorted(glob.glob(os.path.join(project_dir, source["motif"]))):
            if meta_path.endswith(".mp4"):
                ident = os.path.basename(os.path.dirname(meta_path)) + "/" + os.path.splitext(os.path.basename(meta_path))[0]
                meta = None
            else:
                ident = os.path.basename(os.path.dirname(meta_path))
                meta = storage.keys(read_json(meta_path)) if meta_path.endswith(".json") else storage.keys(first_line(meta_path))
            if ident in ignore_it:
                continue
            out.append(one_content(pid, project_dir, source, meta_path, ident, meta))
            enf = source.get("enfants")
            if enf and meta and isinstance(meta.get(enf["cle"]), list):
                for e in meta[enf["cle"]]:
                    if not isinstance(e, dict) or not e.get("id"):
                        continue
                    s = {"type": enf.get("type", "short"), "rendus": enf.get("rendus", [])}
                    out.append(one_content(pid, project_dir, s, meta_path, f"{ident}/{e['id']}",
                                          {"titre": e.get("titre") or e["id"]}, parent=ident))
    return out + imported_content(pid, project_dir, {c["id"] for c in out})


IMPORTED_COLS = ["id", "titre", "type", "date", "image", "note", "source"]
IMPORTED_FILE = "importes.tsv"


def imported_content(pid, project_dir, already=()):
    """<project>/importes.tsv: published content without a folder (older posts, posts made by hand)."""
    field_list = {}
    for r in account_registry.read_tsv(os.path.join(project_dir, IMPORTED_FILE)):
        ident = (r.get("id") or "").strip()
        if not ident or ident in already:
            continue
        x = field_list.setdefault(ident, {})
        for k in IMPORTED_COLS[1:]:  # a newer line only replaces the fields it gives
            if (r.get(k) or "").strip():
                x[k] = r[k].strip()
    out = {}
    storage_place = os.path.realpath(os.path.join(project_dir, f"{pid}-importes"))
    for ident, r in field_list.items():
        # cover: only a plain image stored in <project>-importes/
        img = render_allowed(project_dir, r["image"]) if r.get("image") else None
        img = img if img and img.startswith(storage_place + os.sep) and not img.lower().endswith(".mp4") else None
        out[ident] = {"projet": pid, "id": ident, "titre": " ".join((r.get("titre") or ident).split()),
                      "type": r.get("type") or "vidéo", "format": None, "dossier": None,
                      "rendu": relative_path(img) if img else None, "nb_rendus": 0, "cout": None,
                      "date": date_time(r.get("date"))[0] or None, "date_rendu": None, "duree": None, "accroche": None,
                      "parent": None, "importe": True, "note_import": r.get("note") or "", "source_import": r.get("source") or ""}
    return list(out.values())


def publications(project_dir, sheet):
    rows_list = []
    for reg in sheet.get("registres", []):
        f = os.path.join(project_dir, reg["fichier"])
        if not os.path.exists(f):
            continue
        cols = reg.get("colonnes") or {}
        try:
            with open(f, encoding="utf-8-sig", newline="") as fh:
                text_value = fh.read()
        except UnicodeDecodeError:
            with open(f, encoding="cp1252", errors="replace", newline="") as fh:  # Excel export
                text_value = fh.read()
        if text_value:
            reader = csv.DictReader(io.StringIO(text_value, newline=""), delimiter="\t", quoting=csv.QUOTE_NONE)
            for r in storage.rows(reader, keep=set(cols.values())):
                g = (lambda k: (r.get(cols.get(k, k)) or "").strip())
                if not g("contenu"):
                    continue
                url = g("url")
                jp, hp = date_time(g("date_pub"))
                p = {"contenu": g("contenu"), "plateforme": (g("plateforme") or platform_of(url)).lower(),
                     "compte": g("compte"), "url": url if re.match(r"https?://", url) else "", "date_pub": jp,
                     "heure_pub": hp, "etat": g("etat").lower(), "date_releve": date_time(g("date_releve"))[0],
                     "source": g("source") or reg["fichier"], "note": g("note"), "ordre": len(rows_list)}
                for k in STATS:
                    p[k] = number(g(k))
                rows_list.append(p)
    return rows_list


def date_time(v):
    """"YYYY-MM-DD" or "YYYY-MM-DD HH:MM", really validated; empty otherwise."""
    m = re.match(r"\s*(\d{4}-\d{2}-\d{2})(?:[ T](\d{1,2}):(\d{2}))?", v or "")
    if not m:
        return "", ""
    try:
        date.fromisoformat(m.group(1))
    except ValueError:
        return "", ""
    h = ""
    if m.group(2) is not None and int(m.group(2)) < 24 and int(m.group(3)) < 60:
        h = f"{int(m.group(2)):02d}:{m.group(3)}"
    return m.group(1), h


def merge_in(rows_list):
    """One publication per (project, content, platform, account): the last written state, link and date win; each figure
    comes from the most recent reading that gives it. `lien_supprime` is True when the last line of a link says deleted."""
    fus = {}
    key_of = lambda p: (p["projet"], p["contenu"], p["plateforme"], p["compte_id"] or account_registry.key_name(p["compte"]))  # noqa: E731
    last_state = {}   # state of the last line written for each link
    for p in sorted(rows_list, key=lambda x: x["ordre"]):
        if p["url"]:
            last_state[p["url"]] = p["etat"]
        base = fus.get(key_of(p))
        if not base:
            fus[key_of(p)] = dict(p, releves=1, **{x: None for x in STATS}, date_releve="", dates_stats={})
            continue
        base["releves"] += 1
        for key_name in ("url", "source", "note", "compte", "etat"):
            if p[key_name]:
                base[key_name] = p[key_name]
        if p["date_pub"]:
            base["date_pub"], base["heure_pub"] = p["date_pub"], p["heure_pub"]
    for p in sorted(rows_list, key=lambda x: (x["date_releve"] or "", x["ordre"])):
        if any(p[x] is not None for x in STATS):
            base = fus[key_of(p)]
            for x in STATS:
                if p[x] is not None:
                    base[x] = p[x]
                    base["dates_stats"][x] = p["date_releve"] or ""  # date of each figure
            base["date_releve"] = p["date_releve"] or base["date_releve"]
            if p["vues"] is not None and p["date_releve"]:  # views curve: one point per reading day (highest of the day)
                sv = base.setdefault("_serie_vues", {})
                sv[p["date_releve"]] = max(p["vues"], sv.get(p["date_releve"], 0))
    for p in fus.values():
        p["gains"] = gains_per_day(p.pop("_serie_vues", {}), p.get("date_pub"))
        p["etat"] = p["etat"] or "publiée"
        p["lien_supprime"] = bool(p["url"]) and last_state.get(p["url"]) == "supprimée"
        p.pop("ordre", None)
    return list(fus.values())


def gains_per_day(series_item, date_pub, first_max_age=3):
    """Views gained per reading day. The first reading only counts if taken within `age_max_premier` days of posting."""
    out, prec = {}, None
    for d in sorted(series_item):
        v = series_item[d]
        if prec is None:
            try:
                recent = bool(date_pub) and (date.fromisoformat(d) - date.fromisoformat(date_pub)).days <= first_max_age
            except ValueError:
                recent = False
            if recent and v:
                out[d] = v
        elif v > prec:
            out[d] = v - prec
        prec = v if prec is None else max(prec, v)
    return out


CONTENT_STATUSES = ["en préparation", "prête", "programmée", "publiée", "essai", "retirée", "abandonnée"]
SETTING_COLS = ["date", "contenu", "statut", "titre", "note", "source"]
DELIVERY = "auto"   # value that clears a manual setting


def current_state(p, now_time, account=None):
    """A scheduled publication becomes published once its time has passed; the registry is not rewritten."""
    p["prevue"] = p["auto"] = False
    if p["etat"] != "programmée" or not p["date_pub"]:
        return p
    p["prevue"] = True
    if p["heure_pub"]:
        past = datetime.fromisoformat(f'{p["date_pub"]} {p["heure_pub"]}') <= now_time
    else:
        past = date.fromisoformat(p["date_pub"]) < now_time.date()
    planned = datetime.fromisoformat(f'{p["date_pub"]} {p["heure_pub"] or "12:00"}')
    if past and not out_of_service.during_stop(account, planned):   # account down at that time: it did not go out
        p["etat"], p["auto"] = "publiée", True
    return p


def content_settings(project_dir):
    """<project>/contenus.tsv: status, title or note set by hand; the last value of each field wins, "auto" clears it."""
    out = {}
    for r in account_registry.read_tsv(os.path.join(project_dir, "contenus.tsv")):
        if not r.get("contenu"):
            continue
        x = out.setdefault(r["contenu"], {})
        for k in ("statut", "titre", "note"):
            v = r.get(k, "")
            if v == DELIVERY:
                x.pop(k, None)
            elif v and (k != "statut" or (v in CONTENT_STATUSES and v != "programmée")):  # "scheduled" is derived, never set
                x[k] = v
    return out


def project_expenses(project_dir):
    """All costs of a project, including those outside content folders."""
    total = 0.0
    for d, under, files_list in os.walk(project_dir):
        under[:] = [x for x in under if x not in ("node_modules", ".git", ".venv", "__pycache__")]
        if "depenses.jsonl" in files_list:
            total += expenses(d)[0] or 0
    return round(total, 2)


def collect_all(now_time=None):
    now_time = now_time or datetime.now()
    reg = account_registry.Register(ROOT, number)
    projects, all_of, posts_list = [], [], []
    for sheet_path in sorted(glob.glob(os.path.join(ROOT, "*", "projet.json"))):
        project_dir = os.path.dirname(sheet_path)
        pid = os.path.basename(project_dir)
        sheet = storage.keys(read_json(sheet_path))
        try:
            if not isinstance(sheet, dict):
                raise ValueError("unreadable file (invalid JSON)")
            cs = content_list(pid, project_dir, sheet)
            ps = publications(project_dir, sheet)
        except Exception as e:  # noqa: BLE001 : l'erreur s'affiche sur la carte du projet, les autres restent lisibles
            name_value = sheet.get("nom", pid) if isinstance(sheet, dict) else pid
            projects.append({"id": pid, "nom": name_value, "description": "", "statut": "erreur",
                            "note": f"{pid}/projet.json : {type(e).__name__} {e}", "couleur": "#ff453a",
                            "plateformes": [], "cout_total": None})
            continue
        known_ones = {c["id"] for c in cs}
        for p in ps:
            p["projet"] = pid
            p["inconnu"] = p["contenu"] not in known_ones
            p["compte_id"] = reg.resolve_it(p["plateforme"], p["compte"], p["url"])
        ps = [current_state(p, now_time, reg.per_id.get(p["compte_id"])) for p in merge_in(ps)]
        per_content = {}
        for p in ps:
            per_content.setdefault(p["contenu"], []).append(p)
        manual_ones = content_settings(project_dir)
        fmts = formats_mod.read_it(project_dir)  # <project>/formats.tsv: recipe of each content item
        for c in cs:
            my_items = per_content.get(c["id"], [])
            c["publications"] = [p["plateforme"] for p in my_items]
            c["comptes"] = sorted({p["compte_id"] for p in my_items if p["compte_id"]})
            upcoming = sorted((p for p in my_items if p["etat"] == "programmée"), key=lambda p: (p["date_pub"], p["heure_pub"]))
            c["prevue"] = {"date": upcoming[0]["date_pub"], "heure": upcoming[0]["heure_pub"]} if upcoming else None
            if any(p["etat"] == "publiée" for p in my_items):
                c["statut"] = "publiée"
            elif upcoming:
                c["statut"] = "programmée"
            elif my_items:
                c["statut"] = "retirée"
            elif c.get("importe"):
                c["statut"] = "publiée"  # imported from the platform: it was published
            elif c["type"] == "pilote":
                c["statut"] = "essai"  # a pilot tests a format and waits for no publication
            elif c["nb_rendus"]:
                c["statut"] = "prête"
            else:
                c["statut"] = "en préparation"
            c["vues"] = sum(p["vues"] or 0 for p in my_items) if any(p["vues"] is not None for p in my_items) else None
            c["date_pub"] = min((p["date_pub"] for p in my_items if p["date_pub"]), default=None)
            m = manual_ones.get(c["id"], {})
            c["statut_auto"], c["statut_manuel"] = c["statut"], bool(m.get("statut"))
            c["statut"] = m.get("statut") or c["statut"]
            c["titre_auto"], c["titre_manuel"] = c["titre"], bool(m.get("titre"))
            c["titre"] = m.get("titre") or c["titre"]
            c["note"] = m.get("note", c.get("note_import", ""))
            fv = formats_mod.format_of(fmts, c["id"])
            c["format_video"] = fv[0] if fv else None
        projects.append({
            "id": pid, "nom": sheet.get("nom", pid), "description": sheet.get("description", ""),
            "statut": sheet.get("statut", "actif"), "note": sheet.get("note", ""), "couleur": sheet.get("couleur"),
            "plateformes": [x for x in sheet.get("plateformes", []) if isinstance(x, dict)],
            "cout_total": project_expenses(project_dir),
        })
        all_of += cs
        posts_list += ps
    hidden_list = {}  # comptes/projets-masques.tsv: the last line of a project wins
    for r in account_registry.read_tsv(os.path.join(ROOT, "comptes", "projets-masques.tsv")):
        if (r.get("projet") or "").strip():
            hidden_list[r["projet"].strip()] = (r.get("masque") or "").strip().lower() == "oui"
    without_comments = account_registry.projects_without_comments(ROOT)
    for pr in projects:
        pr["masque"] = hidden_list.get(pr["id"], False)
        pr["commentaires_coupes"] = pr["id"] in without_comments
    accounts_list, alerts_list, ignored = account_registry.compute(reg, posts_list)
    for pr in projects:
        pr["comptes"] = [c["id"] for c in accounts_list if c.get("projet") == pr["id"] or pr["id"] in c["projets_publies"]]
    return {"genere": datetime.now().isoformat(timespec="seconds"), "projets": projects, "contenus": all_of,
            "publications": posts_list, "comptes": accounts_list, "alertes": alerts_list, "alertes_ignorees": ignored, "libelles_plateformes": PLATFORMS}


former_names.install(__name__)

if __name__ == "__main__":
    import plugins
    plugins.load()   # the printed object carries the same alerts and fields as the page
    t = time.time()
    d = collect_all()
    json.dump(d, sys.stdout, ensure_ascii=False, indent=1)
    print(f"\n{len(d['projets'])} projets, {len(d['comptes'])} comptes, {len(d['contenus'])} contenus, {len(d['publications'])} publications "
          f"en {time.time() - t:.2f} s", file=sys.stderr)
