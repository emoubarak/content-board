#!/usr/bin/env python3
"""Optional (BOARD_AUTOCOMMIT): commit and push the registries that scripts append to, inside the content repository.
Only files of a fixed list whose old lines are intact are committed; never pull, rebase or force."""
import glob, json, os, subprocess, sys, time

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import config
import collect as collector  # noqa: E402
import storage  # noqa: E402
import former_names  # noqa: E402

ROOT = collector.ROOT
BRANCH = "main"
AUTHOR = (config.get("BOARD_COMMIT_AUTHOR", "Content board readings"), config.get("BOARD_COMMIT_EMAIL", "readings@content-board.invalid"))
BOARD_AUTHOR = ("Content board", config.get("BOARD_PAGE_COMMIT_EMAIL", "board@content-board.invalid"))   # commits of scripts edited from the page are pushed like the others
FIXED = ["comptes/releves.tsv", "comptes/comptes.tsv", "comptes/alertes-ignorees.tsv", "comptes/projets-masques.tsv", "comptes/projets-commentaires.tsv"]
PER_PROJECT = ["publications.tsv", "contenus.tsv", "importes.tsv", "essais-da.tsv", "projet.json"]
PENDING_STATES = ["MERGE_HEAD", "CHERRY_PICK_HEAD", "REVERT_HEAD", "rebase-merge", "rebase-apply"]
PUSH_DELAY = int(os.environ.get("CONTENU_PUSH_DELAI") or 120)       # seconds (only changed by tests)
GH = os.environ.get("CONTENU_GH") or "gh"                           # a fake `gh` in tests
GH_REPO = config.get("BOARD_GH_REPO") or config.get("CONTENU_GH_REPO")
STATE_FILE = os.path.join(ROOT, "comptes", ".commit-etat.json")         # ignored by git: refused passes and open issues
PASSES_BEFORE_TICKET = 3
PASS_GAP = float(os.environ.get("CONTENU_ECART_PASSAGES") or 600)   # two scripts of one routine count as one pass


def git(*args, timeout=60, bytes_count=False):
    # literal paths: [ ] * ? are part of a name
    env = {**os.environ, "GIT_TERMINAL_PROMPT": "0", "LC_ALL": "C", "GIT_LITERAL_PATHSPECS": "1"}
    return subprocess.run(["git", "-C", ROOT, *args], capture_output=True, text=not bytes_count, timeout=timeout, env=env)


def candidates():
    """Listed paths that exist on disk."""
    projects = sorted(os.path.basename(os.path.dirname(f)) for f in glob.glob(os.path.join(glob.escape(ROOT), "*", "projet.json")))
    paths = FIXED + [f"{p}/{f}" for p in projects for f in PER_PROJECT]
    return [c for c in paths if os.path.isfile(os.path.join(ROOT, c))]


def states(paths):
    """{path: 'XY'} of modified or new paths."""
    r = git("status", "--porcelain=v1", "-z", "--untracked-files=all", "--", *paths, bytes_count=True)
    if r.returncode:
        raise RuntimeError("git status: " + r.stderr.decode("utf-8", "replace").strip()[-200:])
    out = {}
    for e in r.stdout.split(b"\0"):
        if len(e) > 3:
            out[e[3:].decode("utf-8")] = e[:2].decode()
    return out


def added_tsv_rows(former, new_one):
    """(lines added, reason of refusal): previous lines must be intact and in order."""
    if b"\r" in new_one or b"\0" in new_one:
        return None, "carriage return or NUL in the file"
    try:
        new_items = new_one.decode("utf-8").split("\n")
    except UnicodeDecodeError:
        return None, "the file is not UTF-8"
    if new_items[-1] != "":
        return None, "the file does not end with a newline"
    new_items.pop()
    previous_ones = former.decode("utf-8").split("\n") if former else []
    if previous_ones and previous_ones[-1] == "":
        previous_ones.pop()
    rows_list, i = [], 0
    for l in new_items:
        if i < len(previous_ones) and l == previous_ones[i]:
            i += 1
        else:
            rows_list.append(l)
    if i < len(previous_ones):
        return None, "an existing line was changed or removed (not an append)"
    if not previous_ones:            # new or empty file: the first line is the header
        if not rows_list:
            return None, "empty new file"
        header, rows_list = rows_list[0], rows_list[1:]
    else:
        header = previous_ones[0]
    cols = header.lstrip("\ufeff").split("\t")
    if len(cols) < 2:
        return None, "the header has no tab-separated columns"
    i_source = cols.index("source") if "source" in cols else None   # same word in both header languages
    for n, l in enumerate(rows_list, 1):
        field_list = l.split("\t")
        if len(field_list) != len(cols):
            return None, f"added line {n} has {len(field_list)} columns, the header has {len(cols)}"
        if i_source is not None and not field_list[i_source].strip():
            return None, f"added line {n} has no source"
    return rows_list, None


def json_addition(former, new_one, base):
    """projet.json: accepted only if one entry is added to "registres"."""
    try:
        a = json.loads(former.decode("utf-8")) if former is not None else None
        n = json.loads(new_one.decode("utf-8"))
    except ValueError:
        return None, "unreadable JSON"
    if a is None:
        return None, "new project.json (create it by hand)"
    if not isinstance(a, dict) or not isinstance(n, dict):
        return None, "projet.json is not a JSON object"
    a, n = storage.keys(a), storage.keys(n)
    reg_a, reg_n = a.get("registres") or [], n.get("registres") or []
    if reg_n[:len(reg_a)] != reg_a or len(reg_n) <= len(reg_a):
        return None, "projet.json changed beyond a new « registres » entry"
    if {k: v for k, v in n.items() if k != "registres"} != {k: v for k, v in a.items() if k != "registres"}:
        return None, "projet.json changed beyond a new « registres » entry"
    for e in reg_n[len(reg_a):]:
        if not isinstance(e, dict) or not os.path.isfile(os.path.join(base, str(e.get("fichier") or "/"))):
            return None, "the new « registres » entry points at a missing file"
    return [f"+{len(reg_n) - len(reg_a)} registre"], None


def examine(file_path, xy):
    """(number of added lines | None, reason | None) for a listed file."""
    if "U" in xy or "D" in xy or xy in ("AA", "DD"):
        return None, f"state « {xy.strip()} » (conflict or deletion)"
    if xy[0] not in " ?" and xy[1] != " ":
        return None, "partly staged by another session (index and working tree differ)"
    full = os.path.join(ROOT, file_path)
    with_old = git("cat-file", "-e", f"HEAD:{file_path}").returncode == 0
    former = git("show", f"HEAD:{file_path}", bytes_count=True).stdout if with_old else None
    with open(full, "rb") as f:
        new_one = f.read()
    if file_path.endswith(".json"):
        rows_list, reason = json_addition(former, new_one, os.path.dirname(full))
    else:
        rows_list, reason = added_tsv_rows(former, new_one)
    return (len(rows_list) if rows_list is not None else None), reason


def message(account_rows, source, when_at):
    total = sum(n for n in account_rows.values())
    files_list = len(account_rows)
    title_text = (f"Board readings: {total} line{'s' if total > 1 else ''} in {files_list} "
             f"file{'s' if files_list > 1 else ''} ({when_at})")
    body = "\n".join(f"- {c} : +{n}" for c, n in sorted(account_rows.items()))
    return f"{title_text}\n\n{source}\n{body}\n"


def repo_state_ok():
    """None if committing is possible, else the reason."""
    if git("rev-parse", "--is-inside-work-tree").stdout.strip() != "true":
        raise RuntimeError(f"{ROOT} is not a git working tree")
    b = git("symbolic-ref", "--short", "-q", "HEAD").stdout.strip()
    if b != BRANCH:
        return f"the current branch is « {b or 'detached HEAD'} », not {BRANCH}"
    gitdir = git("rev-parse", "--absolute-git-dir").stdout.strip()
    for e in PENDING_STATES:
        if os.path.exists(os.path.join(gitdir, e)):
            return f"a git operation is in progress ({e})"
    return None


def push_advice():
    return (f"By hand: commit or stash what is in progress, then cd {ROOT} && git pull --rebase && git push "
            "(nothing is pulled, rebased or stashed by the script).")


def push_it():
    """Push main only if every commit ahead comes from the board. Returns (status, message).
    A repository without any remote is complete once committed: nothing to push, nothing to report."""
    remotes = git("remote")
    if not remotes.returncode and not remotes.stdout.strip():
        return "ok", ""
    ahead = git("log", "--format=%h %ae", f"origin/{BRANCH}..{BRANCH}")
    if ahead.returncode:
        return "failed", f"PUSH SKIPPED: cannot compare {BRANCH} with origin/{BRANCH} ({(ahead.stderr or '').strip()[-120:]}). The commit stays local."
    commits = [l.split(" ", 1) for l in ahead.stdout.strip().splitlines() if l.strip()]
    if not commits:
        return "ok", ""
    others = [h for h, mail in commits if mail not in (AUTHOR[1], BOARD_AUTHOR[1])]
    if others:
        return "skipped", (f"PUSH SKIPPED: {len(others)} local commit(s) of another session are waiting ({', '.join(others[:5])}); pushing "
                           f"{BRANCH} would publish them. The registers commit stays local until they are pushed (their push carries it).")
    try:
        r = git("push", "origin", BRANCH, timeout=PUSH_DELAY)
    except subprocess.TimeoutExpired:
        return "failed", (f"PUSH FAILED (no answer after {PUSH_DELAY} s). The commit is made and stays local ({len(commits)} waiting); "
                          f"the next pass tries again. {push_advice()}")
    if r.returncode == 0:
        return "ok", f"pushed to origin/{BRANCH}"
    output = (r.stderr or r.stdout).strip().splitlines()
    useful = [l.strip() for l in output if not l.startswith("hint:") and ("rejected" in l or l.startswith(("error:", "fatal:", "remote:")))]
    detail = " ".join(useful or output[-2:])[:300]
    return "refused", (f"PUSH REFUSED ({detail}). The commit is made and stays local ({len(commits)} waiting); "
                       f"the next pass tries again. {push_advice()}")


def auto(argv, trial=False):
    """End of a reading script: commit then push."""
    return True if trial else commit(argv)


def commit(argv=None, dry_run_flag=False, pushed=True):
    """Commit then push. Never raises; True if all is pushed."""
    if not dry_run_flag and not config.flag("BOARD_AUTOCOMMIT"):
        return True
    if os.environ.get("CONTENU_SANS_COMMIT_AUTO") == "1":
        return True
    try:
        return _auto(argv, dry_run_flag, pushed)
    except Exception as e:      # the reading succeeded: a failure here must not fail it
        print(f"ALERT (auto-commit): the pass itself failed ({type(e).__name__}: {str(e)[:300]}); look at `git status` and the commits of {ROOT}.")
        return False


def _phase_commit(source, trial, paths, problems):
    """Under the lock: judge each listed file and commit the safe ones."""
    refusals = repo_state_ok()
    if refusals:
        print(f"Auto-commit: skipped, {refusals}.")
        problems["repo"] = refusals
        return False
    to_commit, to_add = {}, []
    for c, xy in sorted(states(paths).items()):
        n, reason = examine(c, xy)
        if reason:
            print(f"Auto-commit: left alone, {c}: {reason}.")
            problems[c] = reason
        else:
            to_commit[c] = n
            if xy == "??":
                to_add.append(c)
    if not to_commit:
        print("Auto-commit: nothing to commit." if not problems else "Auto-commit: nothing safe to commit.")
    elif trial:
        for c, n in to_commit.items():
            print(f"Auto-commit (dry run): would commit {c} (+{n}).")
    else:
        if to_add:
            r = git("add", "--", *to_add)
            if r.returncode:
                raise RuntimeError("git add: " + r.stderr.strip()[-200:])
        msg = message(to_commit, source, time.strftime("%d/%m/%Y %H:%M"))
        r = git("-c", f"user.name={AUTHOR[0]}", "-c", f"user.email={AUTHOR[1]}", "commit", "-q", "-m", msg, "--", *to_commit)
        if r.returncode:
            raise RuntimeError("git commit: " + (r.stderr or r.stdout).strip()[-300:])
        sha = git("rev-parse", "--short", "HEAD").stdout.strip()
        print(f"Auto-commit {sha}: {sum(to_commit.values())} lines in " + ", ".join(f"{c} (+{n})" for c, n in sorted(to_commit.items())) + ".")
    return True


def _auto(argv, trial, pushed):
    from ledger import lock_path   # late import: ledger.py imports this module
    source = " ".join([os.path.basename(argv[0])] + argv[1:]) if argv else "ledger.py commit"
    paths = candidates()
    problems = {}              # key to reason, for this pass
    can_push = True
    with lock_path():
        try:
            can_push = _phase_commit(source, trial, paths, problems)
        except Exception as e:  # git add or commit failed: nothing new is committed
            problems["commit"] = f"{type(e).__name__}: {str(e)[:200]}"
            print(f"Auto-commit: the commit step failed ({problems['commit']}); nothing new was committed by this pass, "
                  "the next pass tries again.")
    if pushed and not trial and can_push:
        try:
            status, info = push_it()
        except Exception as e:
            status, info = "failed", f"PUSH FAILED ({type(e).__name__}: {str(e)[:200]}). The commit is made and stays local. {push_advice()}"
        if info:
            print(f"Auto-commit: {info}")
        if status != "ok":
            problems["push"] = info
    if not trial:
        follow(problems, evaluate_push=pushed and can_push)
    return not problems


# ---------- follow refusals: ALERT line each pass, issue at the third refused pass ----------

def read_state():
    try:
        with open(STATE_FILE, encoding="utf-8") as f:
            d = json.load(f)
        return d if isinstance(d, dict) else {}
    except (OSError, ValueError):
        return {}


def write_state(state):
    os.makedirs(os.path.dirname(STATE_FILE), exist_ok=True)
    tmp = STATE_FILE + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(state, f, ensure_ascii=False, indent=1)
    os.replace(tmp, STATE_FILE)


def ticket_title(key_name, since):
    if key_name == "push":
        return f"Follow-up: readings committed but not pushed since {since}"
    if key_name in ("commit", "repo"):
        return f"Follow-up: auto-commit of readings blocked ({key_name}) since {since}"
    return f"Follow-up: registry {key_name} not committed since {since}"


def ticket_advice(key_name):
    if key_name == "push":
        return f"commit or tidy what is in progress in {ROOT}, then `git pull --rebase && git push` (the board never does)."
    if key_name in ("commit", "repo"):
        return f"check `git status` and `git log origin/{BRANCH}..{BRANCH}` in {ROOT}, then run `ledger.py commit`."
    return f"check `git diff -- {key_name}` in {ROOT}. If its lines are right: `git add {key_name} && git commit`."


def gh(*args):
    env = {**os.environ, "GH_PROMPT_DISABLED": "1", "NO_COLOR": "1"}
    return subprocess.run([GH, *args], capture_output=True, text=True, timeout=45, env=env)


def open_or_comment(key_name, e, run_pass):
    """Create the follow-up issue for this refusal, or comment on it once a day."""
    title_text = ticket_title(key_name, e["depuis"])
    prefix_text = title_text.split(" since ")[0]
    today_day = time.strftime("%d/%m/%Y")
    body = (f"The auto-commit of the board (`autocommit.py`) could not handle `{key_name}` {e['passages']} passes in a row, "
             f"since {e['depuis']}.\n\nLast reason: {e.get('raison', '')}\n\nTo do: {ticket_advice(key_name)}\n\n"
             "This issue closes itself when a pass succeeds.")
    serial_no = e.get("ticket")
    if not serial_no:
        r = gh("issue", "list", "--repo", GH_REPO, "--state", "open", "--search", f"\"{prefix_text}\" in:title", "--json", "number,title", "--limit", "20")
        if r.returncode:
            print(f"ALERT (auto-commit): could not look for the ticket about {key_name} ({(r.stderr or '').strip()[-150:]}).")
            return
        found_ones = [x["number"] for x in json.loads(r.stdout or "[]") if str(x.get("title", "")).startswith(prefix_text)]
        serial_no = found_ones[0] if found_ones else None
    if not serial_no:
        r = gh("issue", "create", "--repo", GH_REPO, "--title", title_text, "--body", body)
        if r.returncode:
            print(f"ALERT (auto-commit): could not create the ticket about {key_name} ({(r.stderr or '').strip()[-150:]}).")
            return
        tail = (r.stdout.strip().splitlines() or [""])[-1].rstrip("/").rsplit("/", 1)[-1]
        e["ticket"], e["commente"] = int(tail) if tail.isdigit() else tail, today_day
        print(f"ALERT (auto-commit): ticket {GH_REPO}#{e['ticket']} opened for {key_name} ({e['passages']} passes in a row).")
        return
    e["ticket"] = serial_no
    if e.get("commente") != today_day:
        r = gh("issue", "comment", str(serial_no), "--repo", GH_REPO, "--body",
               f"Still blocked at the pass of {time.strftime('%d/%m/%Y %H:%M')} ({e['passages']} passes): {e.get('raison', '')}")
        if r.returncode == 0:
            e["commente"] = today_day
            print(f"ALERT (auto-commit): ticket {GH_REPO}#{serial_no} commented for {key_name}.")


def follow(problems, evaluate_push=True):
    """Count refused passes; open an issue at the third, close it when the problem is gone."""
    from ledger import lock_path
    now_time, today_day = time.time(), time.strftime("%d/%m/%Y")
    with lock_path():
        former = read_state()
        new_one, resolved = {}, []
        for key_name, e in former.items():
            if key_name in problems:
                continue
            if key_name == "push" and not evaluate_push:   # nothing to say about the push
                new_one[key_name] = e
            else:
                resolved.append((key_name, e))
        for key_name, reason in problems.items():
            e = former.get(key_name) or {"depuis": today_day, "passages": 0, "dernier": 0, "ticket": None, "commente": ""}
            if now_time - e.get("dernier", 0) >= PASS_GAP:
                e["passages"], e["dernier"] = e.get("passages", 0) + 1, now_time
            e["raison"] = str(reason)[:300]
            new_one[key_name] = e
        write_state(new_one)
    for key_name, e in new_one.items():
        if key_name not in problems:
            continue
        what = {"push": "the registers commit is NOT pushed", "commit": "the commit step is FAILING",
                "repo": "committing is BLOCKED"}.get(key_name, f"{key_name} is NOT committed")
        print(f"ALERT (auto-commit): {what}, since {e['depuis']} (pass {e['passages']}"
              + (f", ticket #{e['ticket']}" if e.get("ticket") else f", a ticket opens at pass {PASSES_BEFORE_TICKET}") + f"): {e['raison'][:160]}")
        if config.flag("BOARD_TICKETS") and e["passages"] >= PASSES_BEFORE_TICKET:
            try:
                open_or_comment(key_name, e, e["passages"])
            except Exception as err:   # gh missing or failing: retried next pass
                print(f"ALERT (auto-commit): ticket step failed for {key_name} ({type(err).__name__}: {str(err)[:150]}).")
    for key_name, e in resolved:
        if config.flag("BOARD_TICKETS") and e.get("ticket") and e.get("passages", 0) >= PASSES_BEFORE_TICKET:
            try:
                r = gh("issue", "close", str(e["ticket"]), "--repo", GH_REPO, "--comment",
                       f"Solved: the pass of {time.strftime('%d/%m/%Y %H:%M')} committed/pushed again `{key_name}`.")
                print(f"Auto-commit: {key_name} is fine again, ticket {GH_REPO}#{e['ticket']} closed." if r.returncode == 0
                      else f"ALERT (auto-commit): {key_name} is fine again but ticket #{e['ticket']} could not be closed.")
            except Exception as err:
                print(f"ALERT (auto-commit): {key_name} is fine again but closing ticket #{e['ticket']} failed ({type(err).__name__}).")
    with lock_path():   # issue numbers noted earlier
        current_one = read_state()
        for key_name, e in new_one.items():
            if key_name in problems and key_name in current_one:
                current_one[key_name].update({k: e[k] for k in ("ticket", "commente") if k in e})
        write_state(current_one)


former_names.install(__name__)
