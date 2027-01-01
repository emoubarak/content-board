"""Series: what gets made again and again for a project, and how much it is trusted to do alone.

<project>/series.json holds them (docs/series.md). A series names the scheduled task that makes its pieces, the content
it owns, where a piece goes, its formats, the rules learned from corrections and a trust level:

    practice   pieces are made, nothing is ever published
    asks       a person approves each piece in Today, then it is published
    own        pieces go out without a question

The publishers refuse a piece its series may not publish (posting.refusal), so the level holds whoever runs them. Trust goes
down to "asks" by itself after two failed runs in a row; it goes back up after `goal` approvals in a row without a
correction, alone when `auto_up` is set, else when the person accepts it in Today.

    content-board series list [--json]
    content-board series brief <series>        what the next run must know: orders, rules, what becomes of its piece
    content-board series finish <series> <piece> [--ask "why"]   the piece is complete: it waits in Today, or goes out by trust
    content-board series gate <series>         exit 0 publish, 10 ask first, 20 practice
    content-board series trust <series> practice|asks|own --why "..."
    content-board series rule <series> "..."   keep a correction
    content-board series order <series> "..." [--count 3]
    content-board series done <series>         the order of this run was made
"""
import argparse
import collections
import contextlib
import csv
import fcntl
import fnmatch
import hashlib
import json
import os
import re
import sys
from datetime import datetime

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import config  # noqa: E402
import storage  # noqa: E402

LEVELS = ("practice", "asks", "own")
SAYS = {"practice": "Practice", "asks": "Asks you", "own": "On its own"}
GATE = {"own": 0, "asks": 10, "practice": 20}
GOAL = 5
TRUST = "trust"   # who approved, when nobody had to
KINDS = ("video", "carousel", "post", "article")
STEPS = ("find", "write", "make", "check", "publish", "learn")


class Refused(Exception):
    pass


def path_of(project):
    return os.path.join(config.ROOT, project, "series.json")


def read(project):
    try:
        with open(path_of(project), encoding="utf-8") as f:
            found = json.load(f).get("series", [])
    except FileNotFoundError:
        return []
    except (OSError, ValueError, AttributeError) as error:
        raise Refused(f"{project}/series.json cannot be read: {error}") from None
    out = []
    for s in found:
        if isinstance(s, dict) and s.get("id"):
            s = {"name": s["id"], "kind": "video", "trust": "asks", "accounts": [], "contents": [], "rules": [], "orders": [], **s}
            s["trust"] = s["trust"] if s["trust"] in LEVELS else "asks"   # a typo never publishes alone
            out.append({**s, "project": project})
    return out


def projects():
    """Projects that have a series or a history of approvals."""
    try:
        return sorted(n for n in os.listdir(config.ROOT) if os.path.isfile(path_of(n)) or os.path.isfile(log_path(n)))
    except OSError:
        return []


def every():
    return [s for p in projects() for s in read(p)]


def find(ident):
    found = next((s for s in every() if s["id"] == ident), None)
    if not found:
        raise Refused(f"unknown series: {ident}")
    return found


@contextlib.contextmanager
def _locked(project):
    folder = os.path.join(config.STATE, "locks")
    os.makedirs(folder, exist_ok=True)
    with open(os.path.join(folder, f"series-{project}"), "w") as f:
        fcntl.flock(f, fcntl.LOCK_EX)
        yield


def _write(project, series):
    path = path_of(project)
    tmp = f"{path}.{os.getpid()}.tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump({"series": [{k: v for k, v in s.items() if k != "project"} for s in series]}, f, ensure_ascii=False, indent=1)
        f.write("\n")
    os.replace(tmp, path)


def change(ident, apply):
    """Reads, changes and writes one series under a lock. `apply` receives it and may raise Refused."""
    project = find(ident)["project"]
    with _locked(project):
        all_of = read(project)
        s = next(x for x in all_of if x["id"] == ident)
        apply(s)
        _write(project, all_of)
    return s


def add(project, entry):
    if not os.path.isfile(os.path.join(config.ROOT, project, "projet.json")):
        raise Refused(f"unknown project: {project}")
    if not re.fullmatch(r"[a-z0-9][a-z0-9-]{1,60}", entry.get("id", "")):
        raise Refused("a series id is made of small letters, digits and dashes")
    if any(s["id"] == entry["id"] for s in every()):
        raise Refused(f"a series already has this id: {entry['id']}")
    with _locked(project):
        _write(project, [*read(project), entry])
    log(project, entry["id"], "created")
    return find(entry["id"])


# ---- what happened ------------------------------------------------------------------------------------------------

def log_path(project):
    return os.path.join(config.ROOT, project, "series-log.jsonl")


def log(project, ident, event, **more):
    line = {"at": datetime.now().isoformat(timespec="seconds"), "series": ident, "event": event, **{k: v for k, v in more.items() if v is not None}}
    with open(log_path(project), "a", encoding="utf-8") as f:
        f.write(json.dumps(line, ensure_ascii=False) + "\n")
    return line


def events(project, ident=None):
    """Oldest first."""
    try:
        with open(log_path(project), encoding="utf-8") as f:
            lines = [json.loads(x) for x in f if x.strip()]
    except FileNotFoundError:
        return []
    except ValueError as error:   # a broken history must not read as "approved"
        raise Refused(f"{project}/series-log.jsonl cannot be read: {error}") from None
    return [e for e in lines if ident is None or e.get("series") == ident]


# ---- trust --------------------------------------------------------------------------------------------------------

def set_trust(ident, level, why="", by="you"):
    if level not in LEVELS:
        raise Refused(f"trust is one of {', '.join(LEVELS)}")
    before = find(ident)["trust"]
    s = change(ident, lambda s: s.update(trust=level))
    if before != level:
        log(s["project"], ident, "trust", level=level, before=before, why=why or None, by=by)
    return s


def _counts_as(s, content):
    """What one approval counts for. The pieces matching "counts" when the series has it (a translation is not one more piece),
    one week of written posts as one."""
    if s.get("posts"):
        return "/".join(content.split("/")[:2])
    return content if any(fnmatch.fnmatchcase(content, m) for m in s.get("counts") or ["*"]) else None


def streak(s, history=None):
    """Pieces a person approved in a row without a correction, since the level last changed."""
    found = set()
    for e in reversed(history if history is not None else events(s["project"], s["id"])):
        if e["event"] in ("trust", "rejected", "corrected", "failed"):
            break
        if e["event"] == "approved" and e.get("by") != TRUST:
            if e.get("edited"):
                break
            found.add(_counts_as(s, e.get("content") or e["at"]))
    return len(found - {None})


def goal(s):
    return int(s.get("goal") or GOAL)


def settle(s, runs, failed):
    """Applies the two automatic rules. `runs` newest first, `failed(run)`. Returns the event written, or None."""
    history = events(s["project"], s["id"])
    done = [r for r in runs if r.get("status") != "en_cours"][:2]
    last = next((e for e in reversed(history) if e["event"] == "trust"), {})
    since = datetime.fromisoformat(last["at"]).timestamp() if last else 0
    if s["trust"] == "own" and len(done) == 2 and all(failed(r) and r.get("started", 0) > since for r in done):
        set_trust(s["id"], "asks", "Two runs in a row did not finish", by="the board")
        return events(s["project"], s["id"])[-1]
    if s["trust"] == "asks" and s.get("auto_up") and streak(s, history) >= goal(s):
        set_trust(s["id"], "own", f"{goal(s)} pieces approved in a row", by="the board")
        return events(s["project"], s["id"])[-1]
    return None


# ---- pieces -------------------------------------------------------------------------------------------------------

def owner(project, content, series=None):
    """The series a content item belongs to: the first whose "contents" match it and whose "except" do not."""
    for s in series if series is not None else read(project):
        if s["project"] == project and any(fnmatch.fnmatchcase(content, m) for m in s["contents"]) \
                and not any(fnmatch.fnmatchcase(content, m) for m in s.get("except") or []):
            return s
    return None


def _left_out(project, content):
    """Names of working files in rendu/ that the project never publishes ("exclure_rendus" of projet.json)."""
    try:
        with open(os.path.join(config.ROOT, project, "projet.json"), encoding="utf-8") as f:
            sheet = storage.keys(json.load(f))
        return [x for c in sheet.get("contenus") or [] if fnmatch.fnmatchcase(f"{content}/video.json", c.get("motif", "")) for x in c.get("exclure_rendus") or []]
    except (OSError, ValueError, AttributeError, TypeError):
        return []   # every file counts


def _files(project, content):
    """What the person sees before approving: the render and the caption. Working files may go away without voiding a yes."""
    folder, left_out = os.path.join(config.ROOT, project, content), _left_out(project, content)
    out = [os.path.join(folder, name) for name in ("legende.txt", "caption.txt")]
    if not any(map(os.path.isfile, out)):
        out = [os.path.join(folder, "script.md")]   # the caption is a section of it
    for base, _, names in os.walk(os.path.join(folder, "rendu")):
        out += [os.path.join(base, n) for n in names if n.lower().endswith((".mp4", ".jpg", ".jpeg", ".png", ".webp"))
                and not any(fnmatch.fnmatch(n, x) for x in left_out)]
    return sorted(p for p in out if os.path.isfile(p))


_digests = {}


def _digest(path):
    """sha256 of a file, read again as soon as anything about it moved."""
    s = os.stat(path)
    key = (s.st_dev, s.st_ino, s.st_size, s.st_mtime_ns, s.st_ctime_ns)
    if _digests.get(path, (None,))[0] != key:
        with open(path, "rb") as f:
            _digests[path] = (key, hashlib.file_digest(f, "sha256").digest())
    return _digests[path][1]


def fingerprint(project, content, render=None):
    """Identifies exactly what was shown. A new render or caption voids the approval."""
    files = _files(project, content)
    if render:
        p = os.path.join(config.ROOT, render)
        files += [p] if os.path.isfile(p) and p not in files else []
    h = hashlib.sha256()
    for p in files:
        h.update(os.path.basename(p).encode() + b"\0" + _digest(p))
    return h.hexdigest() if files else ""


def decision(project, content, history=None):
    """The last word on a content item: the "approved" or "rejected" event, or None."""
    for e in reversed(history if history is not None else events(project)):
        if e.get("content") == content and e["event"] in ("approved", "rejected"):
            return e
    return None


def targets_for(s, content):
    """The "publish" entries of a series for one piece: an entry may name the pieces it takes ("contents": "en*")."""
    return [t for t in s.get("publish", []) if fnmatch.fnmatchcase(content, t.get("contents", "*"))]


def targets_of(event, series):
    """Where an approved piece goes: the accounts chosen with the approval, else those its series had that day. An account keeps
    the options its series gives it."""
    known = {t["account"]: t for s in series for t in s.get("publish", [])}
    own = next((s for s in series if s["id"] == event.get("series")), {})
    chosen = event.get("targets") or targets_for(own, event["content"])
    return [{**known.get(t["account"], {}), **t} for t in chosen if t["account"] in event.get("accounts", [t["account"]])]


def states(history, content):
    """{account: "delivered", "blocked", "retry" or "unsure"} of a piece. No new decision sends a delivered or a blocked one again
    (it may be halfway out): a person says "Try again" for that account, or ticks it by hand. An unsure one may be out: no yes
    and no delivery sends it again before a person has looked at the profile."""
    out = {}
    for e in history:
        if e.get("content") == content:
            if e["event"] in ("approved", "rejected"):
                ticked = {t["account"] for t in e.get("targets") or []} if "accounts" not in e else set()
                again = ticked | set(e.get("accounts", ()))   # one that is out is named by a yes only once it was taken down
                out = {account: state for account, state in out.items() if account not in {"blocked": ticked, "delivered": again, "unsure": ()}.get(state, (account,))}
            elif e["event"] in ("delivered", "blocked", "retry", "unsure"):
                out[e.get("account")] = e["event"]
    return out


def agreed(event, series, state):
    """The accounts of a yes, plus those a person said "Try again" for since: one that had already gone out is not in the last
    yes, and its publication can still break afterwards."""
    targets = targets_of(event, series)
    known = {t["account"]: t for s in series for t in s.get("publish", [])}
    return targets + [{**known.get(a, {}), "account": a} for a, x in state.items() if x == "retry" and a not in {t["account"] for t in targets}]


def _publications(project):
    try:
        with open(os.path.join(config.ROOT, project, "publications.tsv"), encoding="utf-8", newline="") as f:
            return list(storage.rows(csv.DictReader(f, delimiter="\t")))
    except FileNotFoundError:
        return []


def registry(project, content):
    """(accounts where this piece is out or planned, accounts it was taken down from), by the last line of publications.tsv on
    each account."""
    last = {r["compte"]: r["etat"] for r in _publications(project) if r.get("contenu") == content and r.get("compte") and r.get("etat")}
    gone = {account for account, state in last.items() if state == "supprimée"}
    return set(last) - gone, gone


def removals(project, content):
    """{account: how many lines of publications.tsv say this piece was taken down from it}."""
    return dict(collections.Counter(r["compte"] for r in _publications(project)
                                    if r.get("contenu") == content and r.get("compte") and r.get("etat") == "supprimée"))


def taken_down(project, content, history, series):
    """Accounts of the last yes where this piece was taken down since, and that the log says nothing of: it has had it there."""
    last, state = decision(project, content, history), states(history, content)
    if not last or last["event"] != "approved" or "removals" not in last:
        return []
    named = [t["account"] for t in targets_of(last, series) if t["account"] not in state]
    now = removals(project, content) if named else {}
    return [a for a in named if now.get(a, 0) > last["removals"].get(a, 0)]


def note_taken_down(project, content, history, series):
    """Writes them down as delivered, before a pass or a new yes decides where the piece goes."""
    for account in taken_down(project, content, history, series):
        log(project, decision(project, content, history).get("series", ""), "delivered", content=content, account=account, by="registry")


def link(project, content, account):
    """The link of the post of a piece on an account, or "". That of a post taken down since does not count."""
    found = {}
    for r in _publications(project):
        if r.get("contenu") == content and r.get("compte") == account and r.get("url"):
            found[r["url"]] = r.get("etat") or found.get(r["url"], "")
    return next((url for url, state in found.items() if state != "supprimée"), "")


def goes_to(s, content, history, there=(), gone=()):
    """Where a yes sends a piece, less where it already is: the accounts agreed on before, else those of its series today. After
    a no, the next version may also go back where the former one was taken down."""
    last, state = decision(None, content, history), states(history, content)
    if last and last["event"] == "approved":
        found, gone = agreed(last, [s] if s else [], state), ()
    else:
        found = targets_for(s or {}, content)
        before = next((e for e in reversed(history) if e.get("content") == content and e["event"] == "approved"), {})
        found = found + [t for t in before.get("targets") or [] if t["account"] not in {x["account"] for x in found}]
    return [t for t in found if t["account"] not in there and state.get(t["account"]) != "unsure"
            and (state.get(t["account"]) != "delivered" or t["account"] in gone)]


def _after_hand_over(event, project, content, account, why):
    if owner(project, content) or states(events(project), content).get(account):
        log(project, (owner(project, content) or {}).get("id", ""), event, content=content, account=account, why=why[:300])


def broke_later(project, content, account, why):
    """A publication that had been handed over (queued, scheduled) did not go out after all: Today says so."""
    _after_hand_over("blocked", project, content, account, why)


def may_be_out(project, content, account, why):
    """A publisher stopped after the step that posts, without seeing the post: Today asks whether it is there."""
    _after_hand_over("unsure", project, content, account, why)


def approve(project, content, render=None, by="you", when=None, targets=None, shown=None, edited=False):
    """A person approves a piece. `shown` is the fingerprint the page displayed; `targets` the accounts chosen by hand, those of
    the last yes or of the series otherwise; `edited` when the person had to correct it first."""
    s, accounts = owner(project, content), None
    note_taken_down(project, content, events(project), read(project))
    if not targets:
        history = events(project)
        last, left = decision(project, content, history) or {}, goes_to(s, content, history, *registry(project, content))
        accounts = [t["account"] for t in left]
        if last.get("event") == "approved" and last.get("targets") or set(accounts) - {t["account"] for t in targets_for(s or {}, content)}:
            targets = [{k: t[k] for k in ("account", "time") if k in t} for t in left]
        if not accounts:
            raise Refused(f"{content} has no account left to go to: choose where it goes")
    mark = fingerprint(project, content, render)
    if not mark:
        raise Refused(f"{content} has nothing to approve yet")
    if shown is not None and shown != mark:
        raise Refused("it changed since it was shown: look at it again")
    return log(project, s["id"] if s else "", "approved", content=content, hash=mark, render=render, by=by, when=when, targets=targets, accounts=accounts, edited=edited or None,
               removals=removals(project, content))


def finished(project, content, history=None):
    """The last time a run said this piece was complete, or {}."""
    return next((e for e in reversed(history if history is not None else events(project)) if e.get("content") == content and e["event"] == "finished"), {})


def approved(s, content, history=None):
    """The approval that still holds at the trust level of today, or None. One given by trust ends with that trust, or when a run
    asks for a person."""
    last = decision(s["project"], content, history)
    if not last or last["event"] != "approved":
        return None
    return None if last.get("by") == TRUST and (s["trust"] != "own" or finished(s["project"], content, history).get("ask")) else last


def finish(ident, content, ask=""):
    """The run that made a piece says it is complete. Returns what becomes of it, in words."""
    s = find(ident)
    if (owner(s["project"], content) or {}).get("id") != ident:
        raise Refused(f"{content} is not a piece of {ident}: its folder name must match {', '.join(s['contents']) or 'its contents'}")
    mark = fingerprint(s["project"], content)
    if not mark or not any(p.lower().endswith((".mp4", ".jpg", ".jpeg", ".png", ".webp")) for p in _files(s["project"], content)):
        raise Refused(f"{s['project']}/{content}/rendu holds no finished picture or video")
    last = decision(s["project"], content)
    if last and last["event"] == "rejected" and last.get("shown") == fingerprint(s["project"], content, last.get("render")):
        raise Refused(f"{content} is exactly the version that was rejected{': ' + last['why'] if last.get('why') else ''}. Make it again first")
    if not ask and last and (last["event"] == "rejected" or last.get("by") != TRUST
                             and last.get("hash") != fingerprint(s["project"], content, last.get("render"))):
        ask = "you rejected its last version" if last["event"] == "rejected" else "it changed after your approval"
    log(s["project"], ident, "finished", content=content, hash=mark, ask=" ".join(ask.split())[:200] or None)
    if s["trust"] == "practice":
        return "kept as a sample: this series is in practice, nothing is published"
    note_taken_down(s["project"], content, events(s["project"]), read(s["project"]))
    history = events(s["project"])
    there, gone = registry(s["project"], content)
    left, state = [t["account"] for t in goes_to(s, content, history, there, gone)], states(history, content)
    stuck = ", ".join(a for a, x in state.items() if x == "blocked")
    if last and last["event"] == "approved" and last.get("by") != TRUST and last.get("hash") == fingerprint(s["project"], content, last.get("render")) \
            and (left or "unsure" in state.values() or not (there or state)):
        return "already approved by a person: it goes out as they chose"   # their day and accounts stay
    if not left and (there or state):
        return f"already out, but it stopped halfway on {stuck}: \"Try again\" waits in Today" if stuck else \
               "already published" + (f", then taken down from {', '.join(sorted(gone))}" if gone else "") + ": nothing more goes out"
    if s["trust"] == "asks" or ask:
        return "waits in Today: a person decides, then it is published from there" if left else \
               "waits in Today, but its series has no account for it yet: nothing can go out before one is added"
    if not left:
        return "this series has no account for it: nothing goes out"
    log(s["project"], ident, "approved", content=content, hash=mark, by=TRUST, accounts=left, removals=removals(s["project"], content))
    return f"approved by trust, but it stopped halfway on {stuck}: \"Try again\" waits in Today" if all(state.get(a) == "blocked" for a in left) else \
           "approved by trust: it goes out at the next delivery"


def stranger(project, content, render, files):
    """The first of these files that is not part of the piece a person approves, or None when the series asks nobody."""
    s = owner(project, content)
    if not s or s["trust"] == "own" and not finished(project, content).get("ask"):
        return None
    known = {os.path.realpath(p) for p in [*_files(project, content), *([os.path.join(config.ROOT, render)] if render else [])]}
    return next((p for p in files if p and os.path.realpath(p) not in known), None)


def reject(project, content, why="", by="you", render=None):
    s = owner(project, content)
    return log(project, s["id"] if s else "", "rejected", content=content, why=why or None, by=by, shown=fingerprint(project, content, render) or None, render=render)


def older(project, content, made):
    """True for what no series decides about: nobody's content, or made before the series began."""
    s = owner(project, content)
    return not s or bool(made and s.get("since") and made < s["since"])


def refusal(project, content, made=None):
    """Why this content may not be published, or None. Content that no series owns, or older than the series, is free."""
    if older(project, content, made):
        return None
    s = owner(project, content)
    history = events(project)
    if s["trust"] == "practice":
        return f"the series \"{s['name']}\" is in practice: nothing it makes is published (raise its trust in Content)"
    last, end = decision(project, content, history), finished(project, content, history)
    if last and last["event"] == "rejected":
        return "it was rejected in Today: make it again, then a person approves it"
    last = approved(s, content, history)
    if s["trust"] == "own" and not end.get("ask"):
        agreed = last or end
        if agreed.get("hash") and agreed["hash"] != fingerprint(project, content, agreed.get("render")):
            return "it changed since it was finished: run \"content-board series finish\" again, or approve it in Today"
        return None
    if last and last.get("hash") == fingerprint(project, content, last.get("render")):
        return None
    if last:
        return "it changed since it was approved: approve it again in Today"
    return f"{'this piece of ' if s['trust'] == 'own' else ''}the series \"{s['name']}\" asks first: approve it in Today, then it is published from there"


def brief(s):
    """What a run must know before it starts, as text for a person or an agent."""
    level = {"own": "OWN: a finished piece is published by the board, without a question.",
             "asks": "ASK: a finished piece waits for a person in Today, then the board publishes it.",
             "practice": "PRACTICE: a finished piece is kept as a sample. Nothing is published."}[s["trust"]]
    out = [f"SERIES: {s['id']} ({s['name']})", f"DECISION: {level}"]
    for o in s["orders"]:
        out.append(f"ORDER ({o.get('count', 1)} left): {o['text']}")
    if s["rules"]:
        out += ["RULES LEARNED (each is checked before delivery):", *(f"- {r['text']}" for r in s["rules"])]
    tool = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "content-board")
    out += ["WHEN THE PIECE IS COMPLETE (render and caption in its folder, checks passed), and only then:",
            f"  python3 -I {tool} series finish {s['id']} <name of its folder>"]
    if s.get("draw"):
        out.append('  add --ask "first piece of a new format" when the draw gave a format to try: a person decides, whatever the trust')
    if s["orders"]:
        out.append(f"  python3 -I {tool} series done {s['id']}        when it answers the first ORDER")
    out.append("Never schedule or publish it yourself: the board does it.")
    return "\n".join(out)


def add_rule(ident, text, source=None):
    text = " ".join(str(text or "").split())[:400]
    if len(text) < 4:
        raise Refused("say the rule in a few words")

    def apply(s):
        if not any(r["text"].lower() == text.lower() for r in s["rules"]):
            s["rules"].append({"text": text, "since": f"{datetime.now():%Y-%m-%d}", **({"from": source} if source else {})})
    return change(ident, apply)


def remove_rule(ident, text):
    return change(ident, lambda s: s.update(rules=[r for r in s["rules"] if r["text"] != text]))


def order(ident, text, count=1):
    text = " ".join(str(text or "").split())[:600]
    if not text:
        raise Refused("say what to make")
    s = change(ident, lambda s: s["orders"].append({"text": text, "count": max(1, min(20, int(count))), "at": f"{datetime.now():%Y-%m-%d %H:%M}"}))
    log(s["project"], ident, "ordered", text=text, count=count)
    return s


def order_done(ident):
    def apply(s):
        if not s["orders"]:
            raise Refused("no order is waiting")
        s["orders"][0]["count"] = s["orders"][0].get("count", 1) - 1
        if s["orders"][0]["count"] <= 0:
            s["orders"].pop(0)
    return change(ident, apply)


# ---- formats in the draw ------------------------------------------------------------------------------------------

ON, TO_MAKE, TO_APPROVE, OFF = "actif", "a_produire", "a_valider", "ecarte"


def draw_path(s):
    """The file the draw of this series reads ({"formats": {id: {"statut": ..., "poids": ..., "relance": n}}}), if it has one."""
    if not s.get("draw"):
        return None
    base = os.path.realpath(os.path.join(config.ROOT, s["project"]))
    p = os.path.realpath(os.path.join(base, s["draw"]))
    return p if p.startswith(base + os.sep) and os.path.isfile(p) else None


def draw(s):
    p = draw_path(s)
    if not p:
        return {}
    try:
        with open(p, encoding="utf-8") as f:
            return json.load(f).get("formats", {})
    except (OSError, ValueError):
        return {}


def shares(s):
    """Chance of each format at the next draw, in percent. Formats may be grouped in weighted categories."""
    p = draw_path(s)
    if not p:
        return {}
    with open(p, encoding="utf-8") as f:
        d = json.load(f)
    alive = {k: v for k, v in d.get("formats", {}).items() if v.get("statut", ON) == ON}
    groups = {}
    for k, v in alive.items():
        groups.setdefault(v.get("categorie", ""), {})[k] = float(v.get("poids", 1))
    weight = {g: float(d.get("categories", {}).get(g, 1)) for g in groups}
    total = sum(weight.values()) or 1
    return {k: round(100 * weight[g] / total * w / (sum(fs.values()) or 1)) for g, fs in groups.items() for k, w in fs.items()}


def set_draw(ident, fmt, **values):
    """Changes one format of the draw: statut (actif, ecarte...), relance (made first, n times)."""
    s = find(ident)
    p = draw_path(s)
    if not p:
        raise Refused(f"the series \"{s['name']}\" draws no formats")
    with _locked(s["project"]):
        with open(p, encoding="utf-8") as f:
            d = json.load(f)
        if fmt not in d.get("formats", {}):
            raise Refused(f"{fmt} is not in the draw of \"{s['name']}\"")
        if values.get("statut") == OFF and sum(v.get("statut", ON) == ON for v in d["formats"].values()) <= 1:
            raise Refused("it is the only format left in the draw: add another one first")
        d["formats"][fmt].update(values)
        if values.get("statut") == ON and d.get("publication_auto") is False:
            d["publication_auto"] = True   # the first format a person approved opens the draw
        tmp = f"{p}.{os.getpid()}.tmp"
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump(d, f, ensure_ascii=False, indent=1)
            f.write("\n")
        os.replace(tmp, p)
    log(s["project"], ident, "format", format=fmt, **values)
    return d["formats"][fmt]


# ---- command line -------------------------------------------------------------------------------------------------

def inside_a_run():
    """Started by the scheduler: an agent may not approve its own work nor raise its own trust."""
    return any(os.environ.get(k) for k in ("DRAFTS_DIR", "ROUTINES_PASSAGE", "ROUTINES_RUN"))


def main(argv=None):
    ap = argparse.ArgumentParser(prog="content-board series", description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="verb", required=True)
    p = sub.add_parser("list", help="every series and its trust")
    p.add_argument("--json", action="store_true")
    for name, text in (("brief", "what the next run must know"), ("gate", "may it publish? exit 0 yes, 10 ask first, 20 practice"),
                       ("done", "one piece of the waiting order was made"), ("log", "what happened, newest first")):
        sub.add_parser(name, help=text).add_argument("series")
    p = sub.add_parser("finish", help="a piece is complete: it waits in Today, or goes out by trust")
    p.add_argument("series")
    p.add_argument("content", help="name of its folder in the project")
    p.add_argument("--ask", default="", metavar="WHY", help="a person decides, whatever the trust")
    p = sub.add_parser("trust", help="change the trust level")
    p.add_argument("series")
    p.add_argument("level", choices=LEVELS)
    p.add_argument("--why", default="")
    p = sub.add_parser("rule", help="keep a correction as a rule")
    p.add_argument("series")
    p.add_argument("text")
    p = sub.add_parser("order", help="ask for pieces, made before the usual draw")
    p.add_argument("series")
    p.add_argument("text")
    p.add_argument("--count", type=int, default=1)
    a = ap.parse_args(argv)
    try:
        if a.verb == "list":
            found = every()
            print(json.dumps(found, ensure_ascii=False, indent=1) if a.json else
                  "\n".join(f"{s['id']:<28} {SAYS[s['trust']]:<12} {s['project']:<18} {s['name']}" for s in found) or "no series")
        elif a.verb in ("brief", "gate"):
            s = find(a.series)
            print(brief(s) if a.verb == "brief" else s["trust"])
            return GATE[s["trust"]] if a.verb == "gate" else 0
        elif a.verb == "log":
            s = find(a.series)
            for e in reversed(events(s["project"], s["id"])[-60:]):
                print(e["at"], e["event"], json.dumps({k: v for k, v in e.items() if k not in ("at", "event", "series", "hash")}, ensure_ascii=False))
        elif a.verb == "trust":
            if inside_a_run() and LEVELS.index(a.level) > LEVELS.index(find(a.series)["trust"]):
                raise Refused("a run may not raise its own trust")
            print(SAYS[set_trust(a.series, a.level, a.why, by="a run" if inside_a_run() else "you")["trust"]])
        elif a.verb == "rule":
            print(f"{len(add_rule(a.series, a.text)['rules'])} rules")
        elif a.verb == "order":
            print(f"{len(order(a.series, a.text, a.count)['orders'])} orders waiting")
        elif a.verb == "finish":
            print(finish(a.series, a.content.rstrip("/"), a.ask))
        elif a.verb == "done":
            print(f"{len(order_done(a.series)['orders'])} orders waiting")
    except Refused as error:
        print(f"refused: {error}", file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    sys.exit(main())
