"""Publishes what was approved in Today, and applies the trust rules. Run it from a timer every few minutes.

    content-board deliver [--dry-run]

Every approved piece that is not on its accounts yet is scheduled at the day asked for, else the first free one, through the
publisher of each platform. The accounts come from the approval or from the "publish" list of its series (docs/series.md):

    "publish": [{"account": "tt-me", "time": "19:00", "args": ["--ai"], "click": "Programmer", "words": "..."},
                {"account": "yt-me", "time": "19:00"}, {"account": "ig-me", "time": "19:05", "with": "phone"}]

TikTok: the form is filled and read back, then the final click is made only when the entry holds `click` (the button) and
`words` (the owner's own words allowing it); without them the click waits for the person. A piece that could not go out is
written in the series log and shown in Today; it is never retried until the person asks.
Exit status: 0 nothing wrong, 1 something needs a person.
"""
import argparse
import fcntl
import os
import re
import subprocess
import sys
from datetime import datetime, timedelta

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import collect as collector  # noqa: E402
import config  # noqa: E402
import scheduler  # noqa: E402
import series as series_mod  # noqa: E402

LEAD = timedelta(minutes=25)
DAYS_AHEAD = 45
LATER = re.compile(r"déjà une tâche en cours|one-at-a-time|COUPURE INTERNET|offline", re.I)   # not a failure: the next pass takes it


class Blocked(Exception):
    """Needs a person."""


class Later(Exception):
    """Busy or offline: the next pass tries again."""


def python(script, *args, timeout=2400):
    r = subprocess.run([sys.executable, "-I", os.path.join(HERE, script), *args], capture_output=True, text=True, timeout=timeout,
                       env={**os.environ, "PUBLIER_SANS_NOTIF": "1"})
    return r.returncode, (r.stdout + "\n" + r.stderr).strip()


def tail(text, n=300):
    lines = [x.strip() for x in text.splitlines() if x.strip()]
    return " / ".join(lines[-3:])[-n:]


def checked(code, out):
    if code == 75 or code and LATER.search(out):
        raise Later(tail(out))
    if code:
        raise Blocked(tail(out))
    return out


def tiktok(target, project, content, when, caption):
    account = target["account"]
    out = checked(*python("tiktok_prepare.py", project, content, "--account", account, "--when", when, *caption, *target.get("args", [])))
    task = re.search(r"#(\d+)", out)
    if not task:
        raise Blocked("TikTok form filled, but its task number was not read")
    if not (target.get("click") and target.get("words")):
        raise Blocked(f"the TikTok form is ready: the final click is yours (browsie task #{task[1]})")
    admin = os.path.expanduser(config.get("BOARD_BROWSER_ADMIN"))
    r = subprocess.run([admin, "click", task[1], target["click"], "--final", target["words"]], capture_output=True, text=True, timeout=300)
    if r.returncode:
        raise Blocked(f"final click refused on task #{task[1]}: {tail(r.stdout + r.stderr)}")
    checked(*python("tiktok_prepare.py", "--verify", project, content, "--account", account))


def youtube(target, project, content, when, caption):
    checked(*python("publish_youtube.py", project, content, "--account", target["account"], "--when", when, *caption, *target.get("args", [])))


def meta(target, project, content, when, caption):
    checked(*python("publish_meta.py", project, content, "--account", target["account"], "--when", when, *caption, *target.get("args", [])))


def phone(target, project, content, when, caption):
    checked(*python("phone_instagram.py", project, content, "--account", target["account"], "--when", when, *target.get("args", [])))


def publisher(target, platform):
    if target.get("with") == "phone":
        return phone
    found = {"tiktok": tiktok, "youtube": youtube, "instagram": meta, "facebook": meta}.get(platform)
    if not found:
        raise Blocked(f"no publisher for {platform or target['account']}")
    return found


def busy_days(d, accounts, content=None):
    """Days when one of these accounts already has something else than this piece."""
    return {p["date_pub"] for p in d["publications"] if p.get("compte_id") in accounts and p.get("contenu") != content
            and p.get("etat") != "supprimée" and p.get("date_pub")}


def time_of(target):
    return target.get("time") or "19:00"


def free_day(d, targets, now, content=None, wanted=""):
    """First day, from the one asked for, when none of the accounts has another post, far enough ahead for the earliest time."""
    taken = busy_days(d, {t["account"] for t in targets}, content)
    first = min(map(time_of, targets))
    start = max(now, datetime.fromisoformat(wanted)) if wanted else now
    for k in range(DAYS_AHEAD):
        day = (start + timedelta(days=k)).strftime("%Y-%m-%d")
        if day not in taken and datetime.fromisoformat(f"{day} {first}") > now + LEAD:
            return day
    raise Blocked(f"no free day in the next {DAYS_AHEAD} days")


def waiting(d, project, series, history):
    """[(content, approval event, all its targets, targets left)] of one project, oldest first."""
    out, seen, owners = [], set(), {s["id"]: s for s in series}
    online = {(p["contenu"], p.get("compte_id")) for p in d["publications"] if p["projet"] == project and p.get("etat") != "supprimée"}
    made = {c["id"]: c.get("date") for c in d["contenus"] if c["projet"] == project}
    for e in reversed(history):
        content = e.get("content")
        if e["event"] not in ("approved", "rejected") or content in seen:
            continue
        seen.add(content)
        if e["event"] != "approved" or content not in made:   # a written post is scheduled by the posts engine
            continue
        if e.get("by") == series_mod.TRUST and not series_mod.approved(owners.get(e.get("series"), {"project": project, "trust": "asks"}), content, history):
            continue   # trust went down since
        if series_mod.owner(project, content, series) and series_mod.refusal(project, content, made[content]):
            continue   # it changed since: Today shows it again
        state = series_mod.states(history, content)
        targets = series_mod.agreed(e, series, state)
        had = series_mod.taken_down(project, content, history, series)   # a dry run has not noted them
        left = [t for t in targets if (content, t["account"]) not in online and t["account"] not in had and state.get(t["account"], "retry") == "retry"]
        if left:
            out.append((content, e, targets, left))
    return out[::-1]


def remember(d, project, series):
    """An agreed piece that reached an account by another way counts as delivered there: taken down later, it does not go again.
    So does one that may have been out, once a reading found the link of its post, and one published and taken down between two
    passes: the registry has one more removal than at the yes."""
    history = series_mod.events(project)
    for content, account in sorted({(p["contenu"], p.get("compte_id") or "") for p in d["publications"] if p["projet"] == project and p.get("etat") != "supprimée"}):
        last, state = series_mod.decision(project, content, history), series_mod.states(history, content)
        if state.get(account) == "unsure" and series_mod.link(project, content, account):
            series_mod.log(project, (series_mod.owner(project, content, series) or {}).get("id", ""), "delivered", content=content, account=account, by="registry")
        elif last and last["event"] == "approved" and account not in state \
                and account in {t["account"] for t in series_mod.targets_of(last, series)}:
            series_mod.log(project, last.get("series", ""), "delivered", content=content, account=account, by="registry")
    history = series_mod.events(project)
    for content in sorted({e["content"] for e in history if e["event"] == "approved" and e.get("content")}):
        series_mod.note_taken_down(project, content, history, series)


def deliver(project, series, d, now, dry_run, say):
    """One project. Returns True when something needs a person."""
    if not dry_run:
        remember(d, project, series)
    wrong = False
    platforms = {a["id"]: a["plateforme"] for a in d["comptes"]}
    levels = {s["id"]: s["trust"] for s in series}
    for content, event, targets, left in waiting(d, project, series, series_mod.events(project)):
        if levels.get(event.get("series")) == "practice":
            continue
        folder = os.path.join(config.ROOT, project, content)
        caption = next((["--caption", p] for p in (os.path.join(folder, n) for n in ("legende.txt", "caption.txt")) if os.path.isfile(p)), [])
        try:
            day = free_day(d, left, now, content, (event.get("when") or "")[:10])
        except (Blocked, ValueError) as error:
            say(f"{content}: {error}")
            wrong = True
            continue
        for t in left:
            when = f"{day} {time_of(t)}"
            d["publications"].append({"projet": project, "contenu": content, "compte_id": t["account"], "etat": "programmée", "date_pub": day})   # the next piece takes another day
            if dry_run:
                say(f"(dry run) {content} -> {t['account']} {when}")
                continue
            try:
                publisher(t, platforms.get(t["account"]))(t, project, content, when, caption)
                series_mod.log(project, event.get("series", ""), "delivered", content=content, account=t["account"], when=when)
                say(f"{content} -> {t['account']} {when}")
            except Later as error:
                say(f"{content} -> {t['account']}: waits for the next pass ({error})")
            except (Blocked, subprocess.TimeoutExpired, OSError) as error:
                reason = str(error) if isinstance(error, Blocked) else f"{type(error).__name__} while publishing"
                series_mod.log(project, event.get("series", ""), "blocked", content=content, account=t["account"], why=reason)
                say(f"{content} -> {t['account']}: BLOCKED: {reason}")
                wrong = True
    return wrong


def run(dry_run=False, now=None, say=print):
    now = now or datetime.now()
    wrong, every = False, series_mod.every()
    if not dry_run and scheduler.enabled() and scheduler.state() and not scheduler.error():
        for s in every:
            e = series_mod.settle(s, scheduler.runs(s["task"]) if s.get("task") else [], scheduler.failed)
            if e:
                say(f"{s['name']}: {series_mod.SAYS[e['level']]} ({e.get('why', '')})")
                s["trust"] = e["level"]
    d = None
    for project in series_mod.projects():
        if any(e["event"] in ("approved", "unsure") for e in series_mod.events(project)):
            d = d or (lambda found: {**found, "publications": list(found["publications"])})(collector.collect_all())
            wrong = deliver(project, [s for s in every if s["project"] == project], d, now, dry_run, say) or wrong
    return wrong


def main(argv=None):
    ap = argparse.ArgumentParser(prog="content-board deliver", description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--dry-run", action="store_true")
    a = ap.parse_args(argv)
    os.makedirs(config.STATE, exist_ok=True)
    lines = []

    def say(text):
        lines.append(text)
        print(text, flush=True)

    with open(os.path.join(config.STATE, "deliver.lock"), "w") as lock:
        try:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError:
            print("a delivery is already running")
            return 0
        wrong = run(a.dry_run, say=say)
    if not lines:
        say("Nothing to publish.")
    if os.environ.get("DRAFTS_DIR"):
        with open(os.path.join(os.environ["DRAFTS_DIR"], "result.md"), "w", encoding="utf-8") as f:
            f.write("\n".join(lines))
    return 1 if wrong else 0


if __name__ == "__main__":
    sys.exit(main())
