"""The model behind the page: projects, accounts, pieces, series, results and connections, from the board's own files, the
posts engine and the scheduler. `view()` is one JSON object, kept a few seconds and refreshed in the background.

A piece is anything made once: a video, a carousel, a written post. Its stage is idea, progress, ready, planned, published or
aside. What needs a person is built in today.py on top of this.
"""
import csv
import glob
import json
import os
import re
import statistics
import sys
import threading
import time
from datetime import date, datetime, timedelta
from urllib.parse import unquote
from zoneinfo import ZoneInfo

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import api  # noqa: E402
import collect as collector  # noqa: E402
import config  # noqa: E402
import formats as formats_mod  # noqa: E402
import scheduler  # noqa: E402
import series as series_mod  # noqa: E402
import storage  # noqa: E402

TTL = 20
STAGE = {"publiée": "published", "programmée": "planned", "prête": "ready", "en préparation": "progress", "retirée": "aside", "essai": "aside"}
POST_STAGE = {"review": "ready", "written": "ready", "approved": "planned", "scheduled": "planned", "to_click": "planned", "published": "published"}
POST_STATE = {"publiée": "published", "programmée": "planned", "supprimée": "removed"}
FORMAT_STATE = {"actif": "Active", "en test": "Being tried", "en préparation": "Waiting", "arrêté": "Stopped", "abandonné": "Stopped"}
DRAW_STATE = {series_mod.ON: "Active", series_mod.TO_MAKE: "To be tried", series_mod.TO_APPROVE: "Waiting for you", series_mod.OFF: "Stopped"}
SERVICES = {"twitter": "x"}


def zone():
    return ZoneInfo(config.get("BOARD_TIMEZONE") or "Europe/Paris")


def local(iso):
    """("2030-01-01", "19:00") in the board's time zone."""
    if not iso:
        return None, None
    t = datetime.fromisoformat(iso.replace("Z", "+00:00"))
    t = t.astimezone(zone()) if t.tzinfo else t
    return f"{t:%Y-%m-%d}", f"{t:%H:%M}"


# ---- written posts ------------------------------------------------------------------------------------------------

def posts_data(fresh=False, quick=False):
    """(data of the posts engine, error). Without written posts on this board both are empty."""
    from posts import common
    if not os.path.isdir(common.ACCOUNTS) or str(common.HOME) == os.path.join(HERE, "posts"):   # only the examples of the engine
        return {}, ""
    from posts import overview
    try:
        if not overview._cache["d"]:
            overview.load_last()
        d = overview.data(fresh, quick)
        return d, " ".join(d.get("errors", []))
    except Exception as error:  # noqa: BLE001 : the rest of the page stays readable, with the reason
        return {}, f"Written posts cannot be read ({type(error).__name__}: {error})"


def picture(url):
    """Address of a picture of the posts engine on this server."""
    return "/post-media/" + url[7:] if (url or "").startswith("/media/") else url


def post_file(path):
    """File behind /post-media/<account>/<folder>/<file>, /avatar/<id> or /thumb/<id>, or None."""
    from posts import overview
    kind, _, rest = path.lstrip("/").partition("/")
    if kind == "post-media":
        found = overview.media_file(unquote(rest))
        return str(found) if found else None
    if not re.fullmatch(r"[0-9a-f]{24}", rest):
        return None
    found = overview.CACHE / f"{kind}-{rest}.jpg"
    return str(found) if found.is_file() else None


def post_projects(d, series):
    """{account of the posts engine: project}: the project of its series, else the one of posts/projects.json."""
    of_series = {s["posts"]: s["project"] for s in series if s.get("posts")}
    return {a["id"]: of_series.get(a.get("account_name"), a["project"]) for a in d.get("accounts", [])}


def post_piece(p, project, account, series):
    day, hour = local(p["due"])
    text = p["text"] or ""
    title = p["title"] or next((x.strip() for x in text.split("\n") if x.strip()), "") or p["topic"] or p["format"]
    name = (p["ref"] or "").split("/")[0]
    s = next((s for s in series if s.get("posts") == name), None) if name else None
    stage = POST_STAGE.get(p["status"], "aside")
    return {"key": f"post:{p['ref'] or p['buffer_id']}", "project": project, "id": p["ref"] or p["buffer_id"], "ref": p["ref"],
            "kind": "post", "format": p["format"], "title": title[:160], "topic": p["topic"], "text": text, "stage": stage, "status": p["status"],
            "date": day, "image": picture(p["cover"]), "video": picture(p["video"]), "file": picture(p["file"]), "series": s["id"] if s else None,
            "error": p["error"], "task": p.get("task"), "click": p.get("click"),
            "posts": [{"account": account["id"], "platform": account["platform"], "date": day, "time": hour,
                       "state": {"published": "published", "planned": "planned"}.get(stage, "waiting"), "views": None, "url": ""}]}


# ---- pieces of the board ------------------------------------------------------------------------------------------

def kind_of(c):
    t = (c.get("type") or "").lower()
    return "carousel" if "carrousel" in t or "carousel" in t else "long" if "longue" in t or "long" in t else "video" if "vid" in t or "short" in t else "other"


def script_ids(d):
    """{(project, content): id of its script}, for the script editor."""
    import scripts
    known, out = {(c["projet"], c["id"]) for c in d["contenus"]}, {}
    for e in scripts.catalog():
        key = (e["projet"], os.path.basename(e["episode"]))
        if e["courant"] and key in known:
            out.setdefault(key, e["id"])
    return out


def board_piece(c, mine, series, scripts):
    s = series_mod.owner(c["projet"], c["id"], series)
    stage = STAGE.get(c["statut"], "aside")
    return {"key": f"{c['projet']}:{c['id']}", "project": c["projet"], "id": c["id"], "kind": kind_of(c), "title": c["titre"],
            "stage": stage, "date": c.get("date_pub") or c.get("date_rendu") or c.get("date"), "made": c.get("date"),
            "image": f"/miniature?c={c['projet']}:{c['id']}" if c.get("rendu") else None,
            "video": f"/media?c={c['projet']}:{c['id']}" if (c.get("rendu") or "").endswith(".mp4") else None,
            "render": c.get("rendu"), "folder": c.get("dossier"), "format": c.get("format_video"), "series": s["id"] if s else None,
            "views": c.get("vues"), "note": c.get("note") or "", "parent": c.get("parent"), "cost": c.get("cout"), "script": scripts.get((c["projet"], c["id"])),
            "posts": [{"account": p["compte_id"] or "", "platform": p["plateforme"], "date": p["date_pub"], "time": p.get("heure_pub") or "",
                       "state": POST_STATE.get(p["etat"], "published"), "views": p["vues"], "url": p.get("url") or ""} for p in mine]}


# ---- series -------------------------------------------------------------------------------------------------------

def run_of(r):
    return {"run": r["run"], "task": r["task"], "at": r.get("started"), "minutes": round(r["duration"] / 60) if r.get("duration") else None,
            "state": "running" if r.get("status") == "en_cours" else "failed" if scheduler.failed(r) else "done",
            "text": (r.get("explanation") or r.get("summary") or "").strip()[:400]}


WEEK = ("mon", "tue", "wed", "thu", "fri", "sat", "sun")


def rhythm(task):
    """(days between two runs, readable text) from a systemd calendar."""
    raw, text = task.get("when") or "", task.get("when_text") or ""
    m = re.fullmatch(r"\*-\*-(?:\*|(\d+)/(\d+)) (\d{1,2}):(\d{2})(?::\d\d)?", raw.strip())
    if m:
        every = int(m[2] or 1)
        return every, f"every {every} days at {int(m[3]):02}:{m[4]}" if every > 1 else text
    return (7 if re.match(r"(Mon|Tue|Wed|Thu|Fri|Sat|Sun) ", raw) else None), text


def upcoming(s, task, slots, days=21):
    """[(day, hour)] when this series is expected to put something out, if nothing stops it."""
    every, _ = rhythm(task)
    if not every or task.get("paused") or not task.get("next"):
        return []
    first, out = datetime.fromtimestamp(task["next"], zone()), []
    for k in range(0, days, every):
        day = first + timedelta(days=k)
        for name, hour in slots:   # written posts: the slots of the account, in the week of the run
            at = day + timedelta(days=(WEEK.index(name) - day.weekday()) % 7)
            out.append((f"{at:%Y-%m-%d}", hour))
        if not slots and s.get("publish"):
            out.append((f"{day:%Y-%m-%d}", s["publish"][0].get("time") or "19:00"))
        elif not slots and s["kind"] == "article":
            out.append((f"{day:%Y-%m-%d}", f"{day:%H:%M}"))
    return out


def ratios(d):
    """{(project, content): [views / usual views of the account]} of the posts online for 3 days or more."""
    usual, out = formats_mod.references(d, date.today()), {}
    for p in formats_mod.measures(d, date.today()):
        ref = usual.get(p["compte_id"] or p["compte"])
        if ref:
            out.setdefault((p["projet"], p["contenu"]), []).append(p["vues"] / ref)
    return out


def format_rows(s, measured):
    """The formats of a series: its draw when it has one, else what its project measured."""
    in_draw, share = series_mod.draw(s), series_mod.shares(s)
    known = {f["id"]: f for f in measured}
    rows = []
    for ident in in_draw or known:
        f = known.get(ident, {})
        state = DRAW_STATE.get(in_draw[ident].get("statut", series_mod.ON), "Active") if in_draw else FORMAT_STATE.get(f.get("statut"), f.get("statut") or "")
        name = f.get("nom_en") or f.get("nom") or ident.replace("-", " ").capitalize()
        rows.append({"id": ident, "name": name, "score": f["score"] / 100 if f.get("score") is not None else None, "posts": f.get("score_n") or 0,
                     "state": state, "share": share.get(ident, 0) if in_draw else None, "next": in_draw.get(ident, {}).get("relance") or 0,
                     "pieces": f.get("nb_contenus") or 0, "accounts": [{"account": a["compte"], "score": a["score"] / 100 if a["score"] is not None else None,
                                                                       "posts": a["n"], "views": a["vues_med"], "usual": a["ref"]} for a in f.get("comptes", [])]})
    return sorted(rows, key=lambda r: (r["state"] == "Stopped", -(r["share"] or 0), -(r["score"] or 0)))


def series_card(s, tasks, pieces, scores, measured, accounts, slots):
    mine = [p for p in pieces if p["series"] == s["id"]]
    runs = [run_of(r) for r in scheduler.runs(s["task"])][:12] if s.get("task") else []
    task = tasks.get(s.get("task")) or {}
    done = [r["minutes"] for r in runs if r["state"] == "done" and r["minutes"]]
    found = [x for p in mine for x in scores.get((p["project"], p["id"]), [])]
    used = [t["account"] for t in s.get("publish", [])] or s["accounts"] or [a["id"] for a in accounts if a.get("posts_account") and a["posts_account"] == s.get("posts")]
    platforms = list(dict.fromkeys(a["platform"] for i in used for a in accounts if a["id"] == i))
    image = next((p["image"] for p in sorted(mine, key=lambda p: p["date"] or "", reverse=True) if p["image"]), None)
    history = series_mod.events(s["project"], s["id"])
    return {"id": s["id"], "project": s["project"], "name": s["name"], "kind": s["kind"], "about": s.get("about", ""), "trust": s["trust"],
            "goal": series_mod.goal(s), "streak": series_mod.streak(s, history), "auto_up": bool(s.get("auto_up")), "since": s.get("since"),
            "paused": bool(task.get("paused")) or not task, "task": s.get("task"), "has_task": bool(task), "when": rhythm(task)[1], "upcoming": upcoming(s, task, slots.get(s.get("posts"), [])),
            "next": None if task.get("paused") else task.get("next"), "running": bool(task.get("running")), "brain": task.get("engine_text") or "",
            "problems": task.get("problems") or [], "runs": runs, "minutes": round(statistics.median(done)) if done else None,
            "score": round(statistics.median(found), 2) if found else None, "measured": len(found), "accounts": used, "platforms": platforms,
            "image": image, "steps": s.get("steps", {}), "formats": format_rows(s, measured) if s.get("draw") or s.get("formats") else [],
            "rules": s["rules"], "orders": s["orders"], "limits": s.get("limits", {}), "posts": s.get("posts"), "draws": bool(series_mod.draw_path(s)),
            "publish": [{"account": t["account"], "time": t.get("time") or "19:00"} for t in s.get("publish", [])],
            "pieces": len(mine), "log": [{k: v for k, v in e.items() if k != "hash"} for e in history[-40:]][::-1]}


# ---- the whole page -----------------------------------------------------------------------------------------------

def account_rows(d, posts, where):
    hidden = api.hidden_set(d)
    rows = []
    for c in d["comptes"]:
        if c["id"] in hidden:
            continue
        rows.append({"id": c["id"], "project": c.get("projet") or next(iter(c.get("projets_publies") or []), None), "platform": c["plateforme"],
                     "name": c.get("identifiant") or c.get("nom") or c["id"], "followers": c.get("abonnes"), "url": c.get("url") or "",
                     "status": c.get("statut") or "", "down": bool(c.get("hors_service")), "alerts": c.get("alertes") or [], "read": c.get("releve") or "",
                     "gained": api.followers_gained(c, date.today(), 7), "via": "board"})
    known = {(r["platform"], r["name"].lstrip("@").lower()): r for r in rows}
    of_posts = {}
    for a in posts.get("accounts", []):
        platform = SERVICES.get(a["service"], a["service"])
        handle = ("@" + (a["handle"] or "").lstrip("@")) if platform == "x" else a["name"]
        row = known.get((platform, handle.lstrip("@").lower()))
        if not row:
            row = {"id": a["id"], "project": where.get(a["id"]), "platform": platform, "name": handle, "followers": None, "url": "", "status": "",
                   "down": False, "alerts": [], "read": "", "gained": None, "via": a["via"]}
            rows.append(row)
        row.update(posts_account=a["account_name"] or "", down=row["down"] or a["disconnected"], avatar=a["avatar"])
        of_posts[a["id"]] = row
    gains = {}
    for p in d["publications"]:
        g = gains.setdefault(p["compte_id"], [0, 0, 0, False])
        g[0] += api.gain_total(p.get("gains", {}), date.today(), 0, 7)
        g[1] += api.gain_total(p.get("gains", {}), date.today(), 7, 14)
        g[3] = g[3] or bool(p.get("gains"))
    for r in rows:
        g = gains.get(r["id"])
        r["views7"], r["before7"] = (g[0], g[1]) if g and g[3] else (None, None)
    return rows, of_posts


def ideas(projects):
    out = []
    for p in projects:
        try:
            with open(os.path.join(config.ROOT, p["id"], "idees-retenues.tsv"), encoding="utf-8") as f:
                rows = [r for r in storage.rows(csv.DictReader(f, delimiter="\t")) if r.get("titre")]
        except OSError:
            continue
        for r in rows:
            state = r.get("statut") or ""
            out.append({"project": p["id"], "title": r["titre"], "why": r.get("pitch") or "", "source": r.get("source") or "", "state": state,
                        "open": not re.match(r"dropped|done|made|published|abandon|écart|fait|publi", state, re.I)})
    return out


def connections(accounts, cards):
    """Where pieces go and what makes them. <root>/plugs/*.json adds makers and scouts: one small file each (docs/series.md)."""
    plugs = []
    for path in sorted(glob.glob(os.path.join(config.ROOT, "plugs", "*.json"))):
        entry = collector.read_json(path)
        if isinstance(entry, dict) and entry.get("name"):
            plugs.append({"id": os.path.basename(path)[:-5], "job": entry.get("job", "make"), "name": entry["name"], "what": entry.get("what", ""),
                          "cost": entry.get("cost", ""), "use": entry.get("use", ""),
                          "used": [s["id"] for s in cards if os.path.basename(path)[:-5] in s["steps"].get("plugs", [])]})
    platforms = {}
    for a in accounts:
        platforms.setdefault(a["platform"], []).append(a["id"])
    return {"platforms": [{"id": p, "accounts": ids, **WHAT_WORKS.get(p, {"via": "By hand", "publish": "hand", "numbers": "no", "comments": "no", "reply": "no"})}
                          for p, ids in sorted(platforms.items(), key=lambda x: -len(x[1]))],
            "plugs": plugs, "scheduler": {"url": scheduler.url(), "error": scheduler.error(), "on": scheduler.enabled()}}


# What this engine does on each platform: "auto" alone, "go" once a person agreed, "hand" the person does it, "no".
WHAT_WORKS = {
    "tiktok": {"via": "Browser, TikTok Studio", "publish": "go", "numbers": "auto", "comments": "auto", "reply": "go"},
    "youtube": {"via": "Official API", "publish": "auto", "numbers": "auto", "comments": "auto", "reply": "go"},
    "instagram": {"via": "Official API, or the phone", "publish": "auto", "numbers": "auto", "comments": "auto", "reply": "go"},
    "facebook": {"via": "Official API", "publish": "auto", "numbers": "auto", "comments": "auto", "reply": "go"},
    "linkedin": {"via": "Buffer", "publish": "auto", "numbers": "auto", "comments": "no", "reply": "hand"},
    "x": {"via": "Browser, or the paid API", "publish": "go", "numbers": "auto", "comments": "no", "reply": "go"},
}


def changed(series, days=30):
    """What the board did alone."""
    since = (datetime.now() - timedelta(days=days)).isoformat()
    out = [{**{k: v for k, v in e.items() if k != "hash"}, "project": s["project"], "name": s["name"]} for s in series
           for e in series_mod.events(s["project"], s["id"]) if e["at"] >= since and (e["event"] in ("delivered", "blocked") or e.get("by") == "the board")]
    return sorted(out, key=lambda e: e["at"], reverse=True)[:40]


def build(fresh=False, quick=False):
    """fresh: everything is read again. quick: the files only, right after a click of the page."""
    d = api.visible(collector.collect_all())
    errors = []
    try:
        series = series_mod.every()
    except series_mod.Refused as error:
        series, _ = [], errors.append(str(error))
    visible = {p["id"] for p in d["projets"]}
    hidden = set(d.get("projets_masques", []))
    series = [s for s in series if s["project"] in visible]
    posts, error = posts_data(fresh, quick)
    if error:
        errors.append(error)
    tasks = scheduler.tasks()
    if scheduler.error():
        errors.append(f"Series runs are not up to date: {scheduler.error()}")
    where = post_projects(posts, series)
    accounts, of_posts = account_rows(d, posts, where)
    by_content = {}
    for p in d["publications"]:
        by_content.setdefault((p["projet"], p["contenu"]), []).append(p)
    texts = script_ids(d)
    pieces = [board_piece(c, by_content.get((c["projet"], c["id"]), []), series, texts) for c in d["contenus"]]
    pieces += [post_piece(p, where.get(p["account"]), of_posts[p["account"]], series) for p in posts.get("posts", [])
               if p["account"] in of_posts and where.get(p["account"]) not in hidden]
    projects = [{"id": p["id"], "name": p["nom"], "color": p.get("couleur") or "#8e8e93", "about": p.get("description") or "", "status": p.get("statut") or "",
                 "note": p.get("note") or "", "cost": p.get("cout_total"), **setup_of(p["id"])} for p in d["projets"]]
    for p in posts.get("projects", []):   # written posts of a project that has no folder on the board
        if p["id"] not in visible | hidden and any(a["project"] == p["id"] for a in accounts):
            projects.append({"id": p["id"], "name": p["name"], "color": p["color"], "about": "", "status": "", "note": "", "cost": None, "voice": "", "sources": [], "folder": False})
    scores = ratios(d)
    slots = {a["account_name"]: a["slots"] for a in posts.get("accounts", []) if a["account_name"]}
    measured = {p: formats_mod.summary(d, p) for p in {s["project"] for s in series}}
    cards = [series_card(s, tasks, pieces, scores, measured[s["project"]], accounts, slots) for s in series]
    for p in pieces:
        found = scores.get((p["project"], p["id"]))
        p["score"] = round(statistics.median(found), 2) if found else None
    view = {"at": datetime.now().isoformat(timespec="seconds"), "today": date.today().isoformat(), "errors": errors, "projects": projects,
            "accounts": accounts, "pieces": pieces, "series": cards, "ideas": ideas(projects), "changed": changed(series),
            "alerts": d["alertes"], "post_alerts": posts.get("alerts", []), "connections": connections(accounts, cards),
            "night": config.get("BOARD_STUDIO_HOURS") or "02:00-08:00", "refreshing": bool(posts.get("refreshing")),
            "links": {"scheduler": config.get("BOARD_SCHEDULER_LINK") or scheduler.url(), "browser": config.get("BOARD_BROWSER_URL")}}
    import today
    view["queue"] = today.queue(view, series, posts)
    return view


def setup_of(project):
    sheet = collector.read_json(os.path.join(config.ROOT, project, "projet.json"))
    sheet = sheet if isinstance(sheet, dict) else {}
    return {"voice": str(sheet.get("voice") or ""), "sources": [str(x) for x in sheet.get("sources") or [] if x], "folder": True}


_cache = {"t": 0, "d": None}
_lock = threading.Lock()


def _work(fresh, quick=False):
    _cache.update(d=build(fresh, quick), t=time.time())


def waiting():
    """What Today holds, short, for a hub or a morning message: {"count", "items": [{"kind", "project", "title"}]}."""
    d = view()
    names = {p["id"]: p["name"] for p in d["projects"]}
    items = [{"kind": q["kind"], "project": names.get(q["project"], ""), "title": q["title"]} for q in d["queue"]]
    return {"count": len(items), "items": items}


def view(fresh=False, quick=False):
    """The page's data. An old reading is given at once and read again behind ("stale")."""
    if fresh or quick or not _cache["d"]:
        with _lock:
            if fresh or quick or not _cache["d"]:
                _work(fresh, quick)
        return _cache["d"]
    if time.time() - _cache["t"] <= TTL:
        return _cache["d"]
    if _lock.acquire(blocking=False):
        def go():
            try:
                _work(False)
            except Exception as error:  # noqa: BLE001 : the last good reading stays
                print(f"studio: {type(error).__name__}: {error}", file=sys.stderr, flush=True)
            finally:
                _lock.release()
        threading.Thread(target=go, daemon=True).start()
    return {**_cache["d"], "stale": True}


def forget():
    """The next reading is a new one: something was just written."""
    _cache["t"] = 0


if __name__ == "__main__":
    json.dump(build(True), sys.stdout, ensure_ascii=False, indent=1)
