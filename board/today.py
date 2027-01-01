"""Today: the decisions only a person can take, and what each button does.

    content-board today [list|approve|reject|later] ...   the same queue from a terminal

Kinds: approve (pieces and posts waiting for a yes), grow (a format takes off), trust (a series earned the next level, or a
practice series has samples), drop (a format stays weak), reply (answers drafted in the owner's name), fix (needs a password, a
click or a choice). "Later" hides a card for a week, or until what it says changes.
"""
import argparse
import fnmatch
import json
import os
import re
import subprocess
import sys
import threading
import time
from datetime import date, datetime, timedelta

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import config  # noqa: E402
import deliver  # noqa: E402
import scheduler  # noqa: E402
import series as series_mod  # noqa: E402
import storage  # noqa: E402

GROW, GROW_POSTS = 3, 2      # a format at 3 times the usual views, seen twice
DROP, DROP_POSTS = .5, 6     # half the usual views after 6 tries
LATER_DAYS = 7
CAPTIONS = ("legende.txt", "caption.txt")
_lock = threading.Lock()


class Refused(Exception):
    pass


# ---- later --------------------------------------------------------------------------------------------------------

def later_file():
    return os.path.join(config.STATE, "today-later.json")


def put_off():
    try:
        with open(later_file(), encoding="utf-8") as f:
            return json.load(f)
    except (OSError, ValueError):
        return {}


def later(key, days=LATER_DAYS):
    with _lock:
        now = time.time()
        d = {k: t for k, t in put_off().items() if t > now}
        d[str(key)[:300]] = now + days * 86400
        os.makedirs(config.STATE, exist_ok=True)
        tmp = later_file() + ".tmp"
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump(d, f)
        os.replace(tmp, later_file())


# ---- the queue ----------------------------------------------------------------------------------------------------

def caption_file(project, content):
    return next((p for p in (os.path.join(config.ROOT, project, content, n) for n in CAPTIONS) if os.path.isfile(p)), None)


def caption(project, content):
    """(text, lines before it, lines after it) of the caption file: the whole file, or its "Description" section."""
    import posting
    path = caption_file(project, content)
    if not path:
        return "", None, None
    with open(path, encoding="utf-8") as f:
        raw = f.read().replace("\r\n", "\n")
    try:
        text = posting.caption_of_text(raw)[0] or ""
    except SystemExit:
        return raw.strip(), None, None
    if text == raw.strip():
        return text, "", ""
    if not text:
        return "", None, None
    before, found, after = raw.partition(text)   # the section is written back in place, its neighbours untouched
    return (text, before, after) if text and found and text not in after else (text, None, None)


def refused(last, piece):
    """True while a piece is still the version a person said no to."""
    return last["event"] == "rejected" and last.get("shown") in (None, series_mod.fingerprint(piece["project"], piece["id"], last.get("render")))


def waiting_pieces(view, series):
    """One card per piece a series made and may not publish yet."""
    out, free = [], {s["id"]: s for s in series if s["trust"] != "practice"}
    working = {s["id"] for s in series if s.get("task") and any(r.get("status") == "en_cours" for r in scheduler.runs(s["task"])[:3])}
    history = {p: series_mod.events(p) for p in {s["project"] for s in series}}
    platform = {a["id"]: a["platform"] for a in view["accounts"]}
    for p in view["pieces"]:
        s = free.get(p["series"])
        if not s or p["kind"] == "post" or (s.get("since") and (p["made"] or "") < s["since"]):
            continue
        last, state = series_mod.decision(p["project"], p["id"], history[p["project"]]), series_mod.states(history[p["project"]], p["id"])
        there = {x["account"] for x in p["posts"] if x["state"] != "removed"}
        gone = {x["account"] for x in p["posts"]} - there
        targets = [t for t in series_mod.goes_to(s, p["id"], history[p["project"]], there, gone) if state.get(t["account"]) != "blocked"]   # a blocked one has its own card
        if p["posts"]:   # already somewhere: only the rest of a piece that went through here can still need a look
            if not targets or not last:
                continue
        elif p["stage"] != "ready" or state and not targets:
            continue
        end = series_mod.finished(p["project"], p["id"], history[p["project"]])
        as_is = series_mod.fingerprint(p["project"], p["id"])
        if s["id"] in working and p["made"] == f"{date.today():%Y-%m-%d}" and end.get("hash") != as_is:
            continue   # the run is still working on it
        mark = series_mod.fingerprint(p["project"], p["id"], p["render"])
        agreed = series_mod.approved(s, p["id"], history[p["project"]])
        if agreed and agreed.get("hash") == series_mod.fingerprint(p["project"], p["id"], agreed.get("render")):
            continue   # it goes out
        if last and refused(last, p):
            continue
        text, before, _ = caption(p["project"], p["id"])
        pilot = series_mod.draw(s).get(p["format"] or "", {}).get("statut") in (series_mod.TO_MAKE, series_mod.TO_APPROVE)
        out.append({"id": f"piece:{p['key']}", "kind": "approve", "project": p["project"], "series": s["id"], "title": p["title"], "image": p["image"],
                    "video": p["video"], "content": p["id"], "shown": mark, "caption": text, "editable": before is not None, "piece": p["key"], "format": p["format"],
                    "platforms": [platform.get(t["account"], "") for t in targets], "pilot": pilot,
                    "day": day if last and last["event"] == "approved" and (day := (last.get("when") or "")[:10]) >= f"{date.today():%Y-%m-%d}" else "",
                    "targets": [{"account": t["account"], "time": deliver.time_of(t)} for t in targets], "changed": bool(last and last["event"] == "approved" and last.get("by") != series_mod.TRUST),
                    "why": "First piece of a new format. Your yes publishes it and adds the format to the draw." if pilot else
                           f"Its run asks for your opinion: {end['ask']}." if end.get("ask") else
                           "It changed since it was agreed on: look at it again." if last and last["event"] == "approved" and (agreed or last.get("by") != series_mod.TRUST) else
                           "Nobody said it was complete: watch it to the end before you approve it." if s.get("task") and end.get("hash") != as_is else
                           "It was already waiting for you when this series went on its own." if s["trust"] == "own" else
                           "This series asks you before each piece goes out."})
    return out


_findings = {}


def waiting_posts(view, series):
    """One card per account and week: a batch, one decision."""
    from posts import approval, common
    batches = {}
    for p in view["pieces"]:
        if p["kind"] == "post" and p.get("status") == "review" and p["ref"]:
            batches.setdefault(tuple(p["ref"].split("/")[:2]), []).append(p)
    out = []
    for (name, week), found in batches.items():
        s = next((s for s in series if s.get("posts") == name), None)
        if s and s["trust"] == "practice":
            continue
        rows = []
        for p in sorted(found, key=lambda p: (p["date"] or "", p["posts"][0]["time"] or "")):
            try:
                cfg, _, path, fmt = approval.locate(p["ref"])
                data = json.loads(path.read_text())
                post = data["posts"][fmt]
                if post["status"] != "pending" or p["date"] and p["date"] < view["today"]:   # decided meanwhile, or its time passed
                    continue
                shown = approval.shown_hash(cfg, data, post)
                key = (p["ref"], shown, json.dumps(cfg, default=str, sort_keys=True))
                if key not in _findings:   # the checks run a program each: once per version of a post
                    _findings[key] = approval.open_findings(cfg, data, fmt)
                rows.append({"ref": p["ref"], "title": p["title"], "text": post["text"], "image": p["image"], "file": p["file"], "format": p["format"],
                             "date": p["date"], "time": p["posts"][0]["time"], "shown": shown, "findings": _findings[key]})
            except (common.Refused, OSError, ValueError, KeyError) as error:
                rows.append({"ref": p["ref"], "title": p["title"], "text": p["text"], "image": p["image"], "file": p["file"], "format": p["format"],
                             "date": p["date"], "time": p["posts"][0]["time"], "shown": None, "findings": [f"Cannot be approved: {error}"]})
        if rows:
            first = found[0]
            out.append({"id": f"posts:{name}/{week}", "kind": "approve", "project": first["project"], "series": s["id"] if s else None,
                        "title": rows[0]["title"] if len(rows) == 1 else f"{len(rows)} posts to publish", "image": next((r["image"] for r in rows if r["image"]), None),
                        "platforms": [first["posts"][0]["platform"]], "batch": rows, "why": "This series asks you before each batch goes out."})
    return out


def growing(view, series):
    out = []
    for c in view["series"]:
        for f in c["formats"]:
            if not c["draws"] or c["trust"] == "practice" and not f["posts"]:
                continue
            base = {"project": c["project"], "series": c["id"], "format": f["id"], "title": f["name"], "score": f["score"], "posts": f["posts"],
                    "accounts": f["accounts"], "image": best_image(view, c, f), "platforms": c["platforms"]}
            if f["state"] == "Active" and (f["score"] or 0) >= GROW and f["posts"] >= GROW_POSTS and not f["next"]:
                out.append({**base, "id": f"grow:{c['id']}:{f['id']}:{f['posts']}", "kind": "grow",
                            "why": f"A format at {GROW} times the usual views is worth a push while it is fresh."})
            if f["state"] == "Active" and f["score"] is not None and f["score"] <= DROP and f["posts"] >= DROP_POSTS \
                    and sum(x["state"] == "Active" for x in c["formats"]) > 1:
                out.append({**base, "id": f"drop:{c['id']}:{f['id']}:{f['posts'] // DROP_POSTS}", "kind": "drop",
                            "why": f"{DROP_POSTS} posts are enough to judge a format."})
    return out


def best_image(view, card, f):
    mine = [p for p in view["pieces"] if p["series"] == card["id"] and p["format"] == f["id"] and p["image"]]
    return max(mine, key=lambda p: p["views"] or 0)["image"] if mine else card["image"]


def earned(view):
    out = []
    for c in view["series"]:
        base = {"kind": "trust", "project": c["project"], "series": c["id"], "title": c["name"], "image": c["image"], "platforms": c["platforms"]}
        if c["trust"] == "practice":
            made = [p for p in view["pieces"] if p["series"] == c["id"] and p["stage"] in ("ready", "planned", "published") and (p.get("made") or p["date"] or "") >= (c["since"] or "")]
            if made:
                out.append({**base, "id": f"trust:{c['id']}:asks", "level": "asks", "samples": [p["key"] for p in made[-6:]], "count": len(made),
                            "why": "A practice series publishes nothing until you have seen what it makes."})
        elif c["trust"] == "asks" and not c["auto_up"] and c["streak"] >= c["goal"]:
            out.append({**base, "id": f"trust:{c['id']}:own:{c['streak'] // c['goal']}", "level": "own", "count": c["streak"],
                        "why": f"It earned it: {c['goal']} approvals in a row without a correction."})
    return out


def answers(view):
    """Replies drafted for the person, one card per account. Only the tasks named by BOARD_REVIEW_TASKS are shown here."""
    patterns = config.names("BOARD_REVIEW_TASKS")
    groups = {}
    for d in scheduler.drafts():
        if any(fnmatch.fnmatchcase(d["task"], p) for p in patterns) and str(d.get("kind") or "").lower() != "post":
            groups.setdefault((d.get("project") or "", d.get("account") or d.get("platform") or ""), []).append(
                {"task": d["task"], "run": d["run"], "draft": d["id"], "text": d.get("text") or "", "link": d.get("link") or "",
                 "title": d.get("title") or "", "context": d.get("context") or "", "note": (re.search(r" \(([^()]+)\)$", d.get("title") or "") or ["", ""])[1],
                 "limit": d.get("limit") or 0, "like": bool(d.get("like")), "likeable": bool(d.get("likeable")), "talk": bool(d.get("ref")), "thread": [{"them": x.get("from") == "eux", "author": x.get("author") or "", "text": x.get("text") or ""}
                                                                                                for x in d.get("thread") or []][-6:]})
    known = {p["id"] for p in view["projects"]}
    by_name = {a["id"]: a for a in view["accounts"]}
    out = []
    for (project, account), rows in groups.items():
        out.append({"id": f"reply:{project}:{account}", "kind": "reply", "project": project if project in known else None, "title": f"{len(rows)} {'reply' if len(rows) == 1 else 'replies'} to read",
                    "account": account, "image": None, "platforms": sorted({(r["text"] and d_platform(r, by_name)) or "" for r in rows} - {""}), "replies": rows,
                    "why": "Replies speak in your name. Thanks and emojis are already sorted without you."})
    return out


def d_platform(reply, _accounts):
    m = re.search(r"tiktok|youtube|instagram|facebook|linkedin|(?<![\w.])x\.com", f"{reply['link']} {reply['title']}".lower())
    return {"x.com": "x"}.get(m[0], m[0]) if m else ""


def repairs(view):
    """What needs a person, never what repairs itself."""
    names = {a["id"]: a["name"] for a in view["accounts"]}
    home = {a["id"]: a["project"] for a in view["accounts"]}
    platform = {a["id"]: a["platform"] for a in view["accounts"]}
    profile = {a["id"]: a["url"] or (f"https://www.instagram.com/{a['name'].lstrip('@')}/" if a["platform"] == "instagram" else "") for a in view["accounts"]}
    titles = {p["key"]: p for p in view["pieces"]}
    out = []
    for project in series_mod.projects():
        last, history = {}, series_mod.events(project)
        for e in history:
            if e.get("content") and e.get("account") and e["event"] in ("delivered", "blocked", "retry", "unsure"):
                last[(e["content"], e["account"])] = e
        for (content, account), e in last.items():
            piece, state = titles.get(f"{project}:{content}"), series_mod.states(history, content).get(account)
            if state == "unsure" and piece and not series_mod.link(project, content, account):   # the registry still says planned
                out.append({"id": f"fix:unsure:{project}:{content}:{account}:{e['at']}", "kind": "fix", "project": project, "series": e.get("series") or None, "image": piece["image"],
                            "title": f"May be out on {names.get(account, account)}", "text": f"{piece['title']}. {e.get('why') or ''}", "account": account, "content": content,
                            "platforms": [platform.get(account, "")], "where": names.get(account, account), "do": "unsure", "link": profile.get(account, ""),
                            "why": "It is not sent again unless you say it is not there."})
            if state != "blocked" or not piece or any(x["account"] == account and x["state"] != "removed" for x in piece["posts"]):
                continue
            last_word = series_mod.decision(project, content, history)
            if last_word and refused(last_word, piece):
                continue   # a no needs nothing more; the next version brings this back
            out.append({"id": f"fix:blocked:{project}:{content}:{account}:{e['at']}", "kind": "fix", "project": project, "series": e.get("series") or None, "image": piece["image"],
                        "title": f"{piece['title']} did not go out", "text": e.get("why") or "", "account": account, "content": content, "platforms": [platform.get(account, "")],
                        "where": names.get(account, account), "do": "retry", "why": "A publication that stopped halfway is never sent again without you."})
    for a in view["alerts"]:
        if a.get("niveau") == "info":
            continue
        ids = [i for i in a.get("comptes", []) if i in names]
        out.append({"id": f"fix:alert:{a['regle']}:{','.join(sorted(a.get('faits') or ids))}"[:300], "kind": "fix", "project": home.get(ids[0]) if len({home.get(i) for i in ids}) == 1 else None,
                    "title": a["titre"], "text": a.get("detail") or "", "accounts": ids, "platforms": sorted({platform[i] for i in ids}), "image": None, "do": "accounts",
                    "why": "Repairs run alone. You only see what they could not solve."})
    for a in view["post_alerts"]:
        if a["sev"] == "bad" or "waiting for your click" in a["text"]:
            out.append({"id": f"fix:posts:{a['account']}:{a['text']}"[:300], "kind": "fix", "project": next((x["project"] for x in view["accounts"] if x["id"] == a["account"] or x.get("posts_account") == a["account"]), None),
                        "title": a["text"], "text": a["fix"], "platforms": [platform[a["account"]]] if a["account"] in platform else [], "image": None, "do": "link" if a.get("link") else "none",
                        "link": a.get("link"), "why": "A publication that stopped halfway is never sent again without you."})
    for c in view["series"]:
        if c["problems"]:
            out.append({"id": f"fix:task:{c['id']}", "kind": "fix", "project": c["project"], "series": c["id"], "title": f"{c['name']} cannot run", "text": " ".join(map(str, c["problems"])),
                        "platforms": [], "image": c["image"], "do": "series", "why": "Its scheduled task has a mistake in its settings."})
    return out


ORDER = ("approve", "grow", "trust", "drop", "reply", "fix")


def queue(view, series, posts):
    found = waiting_pieces(view, series) + (waiting_posts(view, series) if posts else []) + growing(view, series) + earned(view) + answers(view) + repairs(view)
    hidden, now = put_off(), time.time()
    return sorted((q for q in found if hidden.get(q["id"], 0) < now), key=lambda q: ORDER.index(q["kind"]))


# ---- the buttons --------------------------------------------------------------------------------------------------

def text_of(body, key, limit, need=False):
    v = body.get(key)
    v = v.strip() if isinstance(v, str) else ""
    if need and not v:
        raise Refused(f"{key} is missing")
    if len(v) > limit:
        raise Refused(f"{key} is too long")
    return v


def project_of(body):
    name = text_of(body, "project", 80, True)
    if not re.fullmatch(r"[\w-]+", name) or not os.path.isfile(os.path.join(config.ROOT, name, "projet.json")):
        raise Refused("unknown project")
    return name


def content_of(body):
    project = project_of(body)
    import posting
    try:
        return project, posting.content_of(project, text_of(body, "content", 200, True))
    except SystemExit as error:
        raise Refused(str(error)) from None


def day_of(body, key="date"):
    v = text_of(body, key, 10)
    if v:
        try:
            if date.fromisoformat(v) < date.today():
                raise Refused("that day is over")
        except ValueError:
            raise Refused("unreadable date") from None
    return v or None


def deliver_now():
    """The delivery task is started at once when there is one; its timer does it a few minutes later otherwise."""
    task = config.get("BOARD_DELIVER_TASK")
    if task and scheduler.enabled():
        try:
            scheduler.launch(task)
        except scheduler.Refused:
            pass


def approve_posts(body):
    from posts import approval
    rows, done = body.get("posts"), 0
    if not isinstance(rows, list) or not rows or len(rows) > 40:
        raise Refused("nothing to approve")
    for r in rows:
        ref, shown = text_of(r, "ref", 200, True), text_of(r, "shown", 100, True)
        edited = approval.approve_shown(ref, shown, text_of(r, "text", 6000, True))
        note(ref, "corrected" if edited else "approved", text=r["text"] if edited else None)
        done += 1
    return f"{done} approved"


def note(ref, event, **more):
    """A decision on a written post, in the history of its series."""
    s = next((s for s in series_mod.every() if s.get("posts") == ref.split("/")[0]), None)
    if s:
        series_mod.log(s["project"], s["id"], event, content=ref, by="you", **more)


def reject_posts(body):
    from posts import approval
    refs, why = body.get("refs"), text_of(body, "why", 400)
    if not isinstance(refs, list) or not refs or len(refs) > 40 or not all(isinstance(r, str) for r in refs):
        raise Refused("nothing to reject")
    for ref in refs:
        approval.reject(ref)
        note(ref, "rejected", why=why or None)
    keep(body, next((s["id"] for s in series_mod.every() if s.get("posts") == refs[0].split("/")[0]), None), why)
    return f"{len(refs)} rejected"


def keep(body, ident, why):
    """The correction becomes a rule of the series when the person ticked it."""
    if ident and why and body.get("rule"):
        series_mod.add_rule(ident, why, source="your correction")


def write_caption(project, content, text):
    path = caption_file(project, content)
    _, before, after = caption(project, content)
    if before is None:
        raise Refused("this caption is edited in its file")
    tmp = f"{path}.{os.getpid()}.tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        f.write(before + text.strip() + (after or "\n"))
    os.replace(tmp, path)


def approve_piece(body):
    project, c = content_of(body)
    shown = text_of(body, "shown", 100, True)
    if series_mod.fingerprint(project, c["id"], c["rendu"]) != shown:
        raise Refused("it changed since it was shown: look at it again")
    text, edited = text_of(body, "caption", 5000), False
    if text and text != caption(project, c["id"])[0]:
        write_caption(project, c["id"], text)
        shown, edited = None, True
    targets, left_out = body.get("targets"), []
    if targets is not None:
        import accounts as registry
        import collect
        known = registry.Register(config.ROOT, collect.number).per_id
        if not isinstance(targets, list) or not targets or not all(isinstance(t, dict) and t.get("account") in known and re.fullmatch(r"([01]\d|2[0-3]):[0-5]\d", t.get("time") or "19:00")
                                                                     for t in targets):
            raise Refused("choose at least one account")
        there = series_mod.registry(project, c["id"])[0]
        left_out = [f"{known[t['account']]['identifiant']} ({known[t['account']]['plateforme']})" for t in targets if t["account"] in there]
        targets = [{"account": t["account"], "time": t.get("time") or "19:00"} for t in targets if t["account"] not in there]
        if not targets:
            raise Refused("it is already on these accounts: take it down there first")
    event = series_mod.approve(project, c["id"], c["rendu"], when=day_of(body), targets=targets, shown=shown, edited=edited)
    s = series_mod.owner(project, c["id"])
    fmt = body.get("format")
    if s and fmt and series_mod.draw(s).get(fmt, {}).get("statut") in (series_mod.TO_MAKE, series_mod.TO_APPROVE):
        series_mod.set_draw(s["id"], fmt, statut=series_mod.ON)
    deliver_now()
    said = "Approved. It goes out " + (f"on {event['when']}, or the next free day" if event.get("when") else "at the first free slot")
    return said + (f". Left out, it is already there: {', '.join(left_out)}" if left_out else "")


def reject_piece(body):
    project, c = content_of(body)
    why = text_of(body, "why", 400)
    s = series_mod.owner(project, c["id"])
    series_mod.reject(project, c["id"], why, render=c["rendu"])
    keep(body, s and s["id"], why)
    if s and body.get("redo"):
        series_mod.order(s["id"], f"Redo {c['id']} ({c['titre']}): {why or 'not good enough'}")
        return "It will be made again with your remark"
    return "Rejected"


REPLY_SAID = {"approve": "Sent with the next pass", "reject": "Dropped", "stop": "Conversation stopped: nothing more is prepared for it",
              "like_only": "Liked with the next pass, no reply", "like": "Will be liked", "unlike": "Not liked", "restore": "Back in the list"}


def act_reply(body):
    """What the scheduler lets a person do with a drafted reply. "restore" undoes it until the sender has passed."""
    action = body.get("action")
    if not isinstance(action, str) or action not in REPLY_SAID:
        raise Refused("unknown action")
    task = text_of(body, "task", 100, True)
    if not any(fnmatch.fnmatchcase(task, p) for p in config.names("BOARD_REVIEW_TASKS")):
        raise Refused("this one is decided in the scheduler")
    scheduler.decide(task, text_of(body, "run", 60, True), text_of(body, "draft", 40, True), action, text_of(body, "text", 4000, True) if action == "approve" else None)
    return REPLY_SAID[action]


def grow(body):
    ident, fmt = text_of(body, "series", 80, True), text_of(body, "format", 80, True)
    try:
        n = max(1, min(6, int(body.get("count") or 3)))
    except (TypeError, ValueError):
        raise Refused("unreadable number") from None
    series_mod.set_draw(ident, fmt, relance=n)
    return f"The next {n} pieces use this format"


def drop(body):
    series_mod.set_draw(text_of(body, "series", 80, True), text_of(body, "format", 80, True), statut=series_mod.OFF)
    return "Stopped. Its place goes to the next format"


def bring_back(body):
    series_mod.set_draw(text_of(body, "series", 80, True), text_of(body, "format", 80, True), statut=series_mod.ON, relance=0)
    return "Back in the draw"


def trust(body):
    s = series_mod.set_trust(text_of(body, "series", 80, True), body.get("level"))
    return f"{s['name']}: {series_mod.SAYS[s['trust']]}"


def account_of(body):
    """(project, content, account, what the series log says of it there)."""
    project, c = content_of(body)
    account = text_of(body, "account", 80, True)
    return project, c, account, series_mod.states(series_mod.events(project), c["id"]).get(account)


def retry(body):
    project, c, account, state = account_of(body)
    if state == "unsure":
        raise Refused("it may be out already: answer its card first")
    return send_again(project, c, account)


def unsure_of(body):
    """The account of a card "May be out", refused once it is settled: an old page never sends a second time."""
    project, c, account, state = account_of(body)
    if state != "unsure" or series_mod.link(project, c["id"], account):
        raise Refused("this one is settled already")
    return project, c, account


def it_is_there(body):
    with _lock:
        project, c, account = unsure_of(body)
        s = series_mod.owner(project, c["id"])
        series_mod.log(project, s["id"] if s else "", "delivered", content=c["id"], account=account, by="you")
    return "Noted: it is out"


def it_is_not_there(body):
    import phone_instagram
    with _lock:
        project, c, account = unsure_of(body)
        if not phone_instagram.forget_share(project, c["id"], account):
            raise Refused("the phone is busy: try again in a moment")
        r = subprocess.run([sys.executable, "-I", os.path.join(HERE, "ledger.py"), "publication", project, c["id"], "--account", account,
                            "--state", "supprimée", "--source", "Today", "--note", "Not found on the profile"], capture_output=True, text=True)
        if r.returncode:
            raise Refused(f"the registry was not written: {(r.stderr or r.stdout).strip()[-200:]}")
        return send_again(project, c, account)


def send_again(project, c, account):
    s = series_mod.owner(project, c["id"])
    if not series_mod.decision(project, c["id"]):   # handed over outside Today: this click is the yes, for this account
        series_mod.approve(project, c["id"], c["rendu"], targets=[{"account": account}])
    series_mod.log(project, s["id"] if s else "", "retry", content=c["id"], account=account, by="you")
    if series_mod.refusal(project, c["id"], c.get("date")):
        return "It changed since it was approved: look at it again in Today"
    deliver_now()
    return "Trying again"


def pause(body):
    s = series_mod.find(text_of(body, "series", 80, True))
    if not s.get("task"):
        raise Refused("this series has no scheduled task yet")
    scheduler.pause(s["task"], bool(body.get("paused")))
    for extra in s.get("tasks", []):
        scheduler.pause(extra, bool(body.get("paused")))
    return "Paused" if body.get("paused") else "On again"


def run(body):
    s = series_mod.find(text_of(body, "series", 80, True))
    if not s.get("task"):
        raise Refused("this series has no scheduled task yet")
    if any(r.get("status") == "en_cours" for r in scheduler.runs(s["task"])):
        raise Refused("it is already making one")
    scheduler.launch(s["task"])
    return "Started"


def order(body):
    series_mod.order(text_of(body, "series", 80, True), text_of(body, "text", 600, True), body.get("count") if isinstance(body.get("count"), int) else 1)
    return "Next in line"


def rule(body):
    ident, text = text_of(body, "series", 80, True), text_of(body, "text", 400, True)
    series_mod.remove_rule(ident, text) if body.get("remove") else series_mod.add_rule(ident, text, source="you")
    return "Removed" if body.get("remove") else "Every next piece is checked against it"


def move(body):
    """Another day for something that has not left yet."""
    when = day_of(body)
    if not when:
        raise Refused("choose a day")
    if body.get("ref"):
        from posts import approval
        approval.move(text_of(body, "ref", 200, True), when)
        return f"Moved to {when}"
    project, c = content_of(body)
    last = series_mod.decision(project, c["id"])
    sent = [e for e in series_mod.events(project) if e.get("content") == c["id"] and e["event"] == "delivered"]
    if not last or last["event"] != "approved" or sent:
        raise Refused("it is already on its platforms: change the day there")
    series_mod.approve(project, c["id"], last.get("render"), by=last.get("by") or "you", when=when, shown=last.get("hash"), edited=bool(last.get("edited")))
    return f"Moved to {when}"


def look(body):
    """The fingerprint of a piece as it is now, for a page about to approve it."""
    project, c = content_of(body)
    mark = series_mod.fingerprint(project, c["id"], c["rendu"])
    if not mark:
        raise Refused("nothing to publish in this piece yet")
    return {"shown": mark}


def put_later(body):
    later(text_of(body, "key", 300, True))
    return "Hidden for a week"


def stop_post(body):
    """Takes an approved post back before it leaves."""
    from posts import approval
    ref = text_of(body, "ref", 200, True)
    approval.withdraw(ref)
    return "Back in the drafts"


ACTIONS = {"approve_posts": approve_posts, "reject_posts": reject_posts, "approve_piece": approve_piece, "reject_piece": reject_piece, "reply": act_reply,
           "grow": grow, "drop": drop, "bring_back": bring_back, "trust": trust, "retry": retry, "there": it_is_there, "not_there": it_is_not_there,
           "pause": pause, "run": run, "order": order, "rule": rule,
           "look": look, "move": move, "later": put_later, "withdraw": stop_post}


def act(body):
    """(HTTP code, answer) of POST /api/studio {"do": name, ...}."""
    import studio
    from posts import common
    do = ACTIONS.get(body.get("do")) if isinstance(body, dict) else None
    if not do:
        return 404, {"error": "unknown action"}
    try:
        said = do(body)
    except (Refused, series_mod.Refused, scheduler.Refused, common.Refused) as error:
        return 400, {"error": str(error)[:1].upper() + str(error)[1:]}
    finally:
        studio.forget()
    return 200, {"ok": True, **(said if isinstance(said, dict) else {"said": said})}


# ---- command line -------------------------------------------------------------------------------------------------

def main(argv=None):
    ap = argparse.ArgumentParser(prog="content-board today", description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("verb", nargs="?", default="list", choices=("list", "approve", "reject", "later"))
    ap.add_argument("key", nargs="?", help="the id shown by list")
    ap.add_argument("--why", default="")
    ap.add_argument("--redo", action="store_true", help="with reject: make it again with the remark")
    ap.add_argument("--rule", action="store_true", help="with reject: keep the remark as a rule of the series")
    ap.add_argument("--json", action="store_true")
    a = ap.parse_args(argv)
    import studio
    view = studio.build(True)
    if a.verb == "list":
        if a.json:
            print(json.dumps(view["queue"], ensure_ascii=False, indent=1))
            return 0
        for q in view["queue"]:
            print(f"{q['kind']:<8} {q['id']}\n         {q['title']}")
        print(f"{len(view['queue'])} waiting" if view["queue"] else "Nothing waits for you.")
        return 0
    if series_mod.inside_a_run():
        print("refused: a run may not decide for the person", file=sys.stderr)
        return 2
    q = next((q for q in view["queue"] if q["id"] == a.key), None)
    if not q:
        print(f"refused: not in the queue: {a.key}", file=sys.stderr)
        return 2
    if a.verb == "later":
        body = {"do": "later", "key": q["id"]}
    elif q["kind"] == "approve" and a.verb == "approve":
        body = {"do": "approve_posts", "posts": q["batch"]} if q.get("batch") else {"do": "approve_piece", "date": q["day"], **{k: q[k] for k in ("project", "content", "shown", "format")}}
    elif q["kind"] == "approve":
        body = {"do": "reject_posts", "refs": [r["ref"] for r in q["batch"]]} if q.get("batch") else {"do": "reject_piece", "project": q["project"], "content": q["content"], "redo": a.redo}
        body.update(why=a.why, rule=a.rule)
    elif a.verb == "approve" and q["kind"] in ("grow", "drop", "trust"):
        body = {"do": q["kind"], **{k: q[k] for k in ("series", "format", "level") if k in q}}
    else:
        print("refused: decide this one in the page", file=sys.stderr)
        return 2
    code, answer = act(body)
    print(answer.get("said") or answer.get("error"), file=sys.stdout if code == 200 else sys.stderr)
    return 0 if code == 200 else 2


if __name__ == "__main__":
    sys.exit(main())
