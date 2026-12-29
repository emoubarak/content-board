#!/usr/bin/env python3
"""Send the replies you approved in your drafting tool, then mark them as published. Nothing goes out without that
approval.

    python3 board/send_replies.py                  # every approved draft not sent yet
    python3 board/send_replies.py --dry-run        # what would go out; sends nothing
    python3 board/send_replies.py --resume <ref>   # after a fix: forget the failed attempts (never an attempted send)

BOARD_REPLY_ROUTINES is your script: `<script> valides|attente contenu-reponses` prints JSON drafts, `publie`,
`rejeter` and `aime contenu-reponses <passage> <id>` record what happened. A draft has `passage`, `id`, `ref`
(`<account>|<yt|fbc|igc|ttc|ttm>|<comment id or conversation>`), `texte`, and optionally `aimer`, `aime`,
`sans_reponse` (like only) and `nature`. The per-account limits come from the reply settings (`replies.py`).

- YouTube: Data API `comments.insert` under the top comment, "@author" in front of a reply to a reply.
- Facebook and Instagram: Graph API, `POST /<comment>/comments` or `/replies`; Facebook also takes a like.
- TikTok comments and messages have no official API: they go out only through a sender of your own, named by
  BOARD_TIKTOK_SENDER (see docs/modules.md). Without one those drafts are left as they are.

Guards: one run at a time; `comptes/commentaires/envois.jsonl` gets "tente" BEFORE the send and "envoye" after, so an
unconfirmed attempt is never sent again by itself (Facebook and Instagram attempts are checked through the Graph API
first: found means sent, absent after 1 h means failed and allowed again); 3 attempts at most when nothing was sent; no
new send after 20 minutes of a run; a draft whose comment disappeared from the registry is rejected, not tried. TikTok
pacing (hourly cap, random gaps per account and per address) holds across runs.
"""
import argparse, fcntl, importlib.util, json, os, random, re, subprocess, sys, time, urllib.error, urllib.request
from datetime import datetime

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import config  # noqa: E402
import accounts as C  # noqa: E402
import cli  # noqa: E402
import collect as collector  # noqa: E402
import comments_youtube as Y  # noqa: E402
import meta_api as M  # noqa: E402
import tiktok_inbox as I  # noqa: E402
import tiktok_read as T  # noqa: E402
import youtube_api as A  # noqa: E402

TASK = "contenu-reponses"
JOURNAL = os.path.join(Y.FOLDER, "envois.jsonl")   # keep it out of git
LOCK = os.path.join(Y.FOLDER, "envois.lock")       # not the lock of the drafting tool, which may be our parent
MAX_RUN_SECONDS = 20 * 60
MAX_TRIES = 3
LIKE = "♥"   # text of the journal lines of a like (reference of the draft + "#like")
SENT_STATUS = "réponse envoyée"
TIKTOK_KINDS = ("ttc", "ttm")
KINDS = ("yt", "fbc", "igc", *TIKTOK_KINDS)
READINGS_GONE = 2   # readings without seeing it before its draft is rejected: a badly loaded page recovers at the next


class Outdated(Exception):
    """The draft no longer holds (the person wrote again, or we already answered): nothing is sent, it is not a
    failure; the draft is rejected in the drafting tool."""


class Postponed(Exception):
    """The sender asks to wait: nothing was clicked, neither a failure nor an attempt."""


def one_line(text_value):
    return " ".join((text_value or "").split())


def routines(*args):
    script = os.path.expanduser(config.get("BOARD_REPLY_ROUTINES"))
    r = subprocess.run([sys.executable, "-I", script, *args], capture_output=True, text=True, timeout=120)
    if r.returncode:
        raise RuntimeError(f"routines {args[0]} : {(r.stderr or r.stdout).strip()[-300:]}")
    return r.stdout


def settings_of(account_id):
    """Reply settings of an account: limite, limite_messages, max_envois_heure, ecart_envoi_s, ecart_ip_s."""
    import replies
    return replies.settings(account_id)


# ---------- journal ----------

def journal():
    try:
        with open(JOURNAL, encoding="utf-8") as f:
            return [json.loads(line) for line in f if line.strip()]
    except OSError:
        return []


def log(ref, text_value, state, **more):
    os.makedirs(os.path.dirname(JOURNAL), exist_ok=True)
    with open(JOURNAL, "a", encoding="utf-8") as f:
        f.write(json.dumps({"ref": ref, "texte": text_value, "etat": state, "le": time.time(), **more}, ensure_ascii=False) + "\n")
        f.flush()
        os.fsync(f.fileno())


def state_of(ref, text_value, j):
    """(state, failed attempts). By reference only (another text approved for the same comment does not go out again):
    "envoye" if one was, else "tente" while an attempt has no answer (it blocks: a click may have left). An "echec" or
    "reporte" (refused before the click) only cancels the "tente" written just before it: two "tente" in a row then a
    refusal leave the first one blocking. Failures are counted after the last "reprise" (--resume)."""
    lines = [x for x in j if x.get("ref") == ref
             and ("|ttm|" not in ref or x.get("texte") == text_value)]   # a conversation goes on: per precise reply
    if any(x["etat"] == "envoye" for x in lines):
        return "envoye", 0
    open_attempts, previous = 0, None
    for x in lines:
        if x["etat"] == "tente":
            open_attempts += 1
        elif x["etat"] in ("echec", "reporte") and previous == "tente":
            open_attempts -= 1
        previous = x["etat"]
    since = max((i for i, x in enumerate(lines) if x["etat"] == "reprise"), default=-1)
    return ("tente" if open_attempts > 0 else None), sum(1 for x in lines[since + 1:] if x["etat"] == "echec")


def resume(refs):
    """Forget the failed attempts made before the send (nothing left); refuses an attempted or done send."""
    j, code = journal(), 0
    for ref in refs:
        lines = [x for x in j if x.get("ref") == ref]
        state, n = state_of(ref, lines[-1]["texte"] if lines else "", j)
        if not lines or state or not n:
            print(f"{ref}: nothing to resume ({state or ('no failed attempt' if lines else 'unknown in the journal')})")
            code = 1
            continue
        log(ref, lines[-1]["texte"], "reprise")
        print(f"{ref}: {C.pl(n, 'failed attempt')} forgotten, will be retried on the next run")
    return code


def _real_sends(j):
    """The "tente" and "envoye" lines, without a "tente" cancelled by a "reporte" right after (no click: counts neither
    in the cap nor in the gaps)."""
    cancelled, latest = set(), {}
    for i, x in enumerate(j):
        key = (x.get("ref"), x.get("texte"))
        if x["etat"] == "reporte" and latest.get(key, (None, None))[1] == "tente":
            cancelled.add(latest[key][0])
        latest[key] = (i, x["etat"])
    return [x for i, x in enumerate(j) if x["etat"] in ("tente", "envoye") and i not in cancelled]


def tiktok_sends(j, account_id=None):
    """Times of the TikTok sends (attempted or done) of one account, or of all (same address) without account_id."""
    return [x["le"] for x in _real_sends(j) if "|tt" in x.get("ref", "")
            and (account_id is None or x["ref"].startswith(f"{account_id}|tt"))]


def last_tiktok_send(account_id, j):
    return max(tiktok_sends(j, account_id), default=0)


def tiktok_send_count(j, account_id, since):
    """Distinct replies of an account since then: one reply leaves "tente" then "envoye", counted once."""
    return len({(x["ref"], x.get("texte")) for x in _real_sends(j) if x["le"] > since
                and x.get("ref", "").startswith(f"{account_id}|tt")})


# ---------- registries ----------

def comment_row(account_id, cid):
    if not os.path.exists(Y.file_path(account_id)):
        return None
    return next((r for r in C.read_tsv(Y.file_path(account_id)) if r["id"] == cid), None)


def set_comment_status(account_id, ident, status):
    with Y.lock_path():
        rows = C.read_tsv(Y.file_path(account_id))
        for r in rows:
            if r["id"] == ident:
                r["statut"] = status
        Y.write(account_id, rows)


def set_message_status(account_id, conversation, text_value):
    path = os.path.join(I.MESSAGES, f"{account_id}.tsv")
    with Y.lock_path():
        rows = C.read_tsv(path)
        for r in rows:
            if r["conversation"] == conversation:
                r["statut"], r["reponse"], r["demande"] = SENT_STATUS, text_value[:200], ""   # a request is accepted
        I.write_messages(account_id, rows)


def target_gone(account_id, row):
    """The targeted comment (or the top comment of its thread) is gone from the registry. Returns (reason or "", sure):
    sure when none of the last READINGS_GONE readings saw it, else the draft waits for the next one."""
    parent = (comment_row(account_id, row["parent"]) or {}) if row.get("parent") else {}
    for x, reason in ((row, "comment gone from Studio (deleted or hidden)"),
                      (parent, "main comment of its thread gone from Studio (deleted or hidden)")):
        if x.get("statut") == I.GONE_STATUS:
            return reason, I.json_readings_since(account_id, x.get("releve")) >= READINGS_GONE
    return "", False


# ---------- official APIs ----------

def send_meta(account, cid, text_value):
    """Reply to a comment of a Facebook (fbc) or Instagram (igc) Reel. A reply to a reply goes to the top comment of the
    thread, naming the author (both have two levels only). Returns the link; MetaDown or RuntimeError "Meta 4xx":
    refused, nothing left."""
    kind, _, token = M.target(account["id"])
    row = comment_row(account["id"], cid) or {}
    parent = row.get("parent") or cid
    if row.get("parent") and row.get("auteur") not in (None, "", "Facebook user"):   # masked visitor: no name in front
        name = row["auteur"] if kind == "fb" else "@" + row["auteur"].lstrip("@")
        if not text_value.startswith(name):
            text_value = f"{name} {text_value}"
    r = M.post(f"{parent}/{'comments' if kind == 'fb' else 'replies'}", token, message=text_value)
    if not r.get("id"):
        raise RuntimeError(f"Meta did not confirm the reply: {str(r)[:200]}")
    video = row.get("video")
    if not video:
        return ""
    return (f"https://www.facebook.com/reel/{video}?comment_id={r['id']}" if kind == "fb"
            else f"https://www.instagram.com/reel/{video}/")


def server_refused(e):
    """True when Meta refused the request (4xx, token refused): nothing left; false for a 5xx or a cut connection."""
    if isinstance(e, M.MetaDown):
        return True
    m = re.match(r"Meta (\d+)", str(e))
    return bool(m) and int(m.group(1)) < 500


META_CHECK_SECONDS = 3600


def open_attempt_at(ref, j):
    """Time of the "tente" line that still blocks `ref` (the one state_of counts), 0 if unknown."""
    open_attempts, previous = [], None
    for x in j:
        if x.get("ref") != ref:
            continue
        if x.get("etat") == "tente":
            open_attempts.append(x)
        elif x.get("etat") in ("echec", "reporte") and previous == "tente" and open_attempts:
            open_attempts.pop()
        previous = x.get("etat")
    return open_attempts[0].get("le", 0) if open_attempts else 0


def published_meta_reply(account, ident, text_value, row):
    """Look for our reply of the same text under the comment through the Graph API. Returns (found, link, error):
    error is non-empty when the API could not be read (network, token, server); found is then False."""
    try:
        kind, own_id, token = M.target(account["id"])
        parent = row.get("parent") or ident
        fields = ("id,from,message,created_time" if kind == "fb" else "id,username,text,timestamp")
        r = M.get(f"{parent}/{'comments' if kind == 'fb' else 'replies'}", token, fields=fields, limit=100)
    except Exception as e:  # noqa: BLE001 (network or Meta outage: the attempt stays unconfirmed)
        return False, "", f"{type(e).__name__}: {one_line(str(e))[:160]}"
    kind = kind or ("fb" if account["id"].startswith("fb-") else "ig")
    expected = {text_value}
    if row.get("parent") and row.get("auteur") not in (None, "", "Facebook user"):
        name = row["auteur"] if kind == "fb" else "@" + row["auteur"].lstrip("@")
        if not text_value.startswith(name):
            expected.add(f"{name} {text_value}")
    own_name = (account.get("identifiant") or "").lstrip("@").lower()
    for c in r.get("data") or []:
        msg = one_line(c.get("message") or c.get("text"))
        if msg not in expected:
            continue
        from_item = c.get("from") or {}
        username = (c.get("username") or "").lstrip("@").lower()
        if kind == "fb":
            if from_item.get("id") and from_item.get("id") != own_id:
                continue
            if not from_item.get("id") and from_item.get("name") and account.get("identifiant") \
                    and from_item["name"].lower() != account["identifiant"].lower():
                continue
        else:
            if username:
                if username != own_name:
                    continue
            elif from_item.get("id") and from_item.get("id") != own_id:
                continue
            elif not from_item.get("id") and from_item.get("name") and own_name \
                    and from_item["name"].lower() != own_name:
                continue
        video = row.get("video")
        link = "" if not video else (
            f"https://www.facebook.com/reel/{video}?comment_id={c.get('id', '')}"
            if kind == "fb" else f"https://www.instagram.com/reel/{video}/")
        return True, link, ""
    return False, "", ""


def send_youtube(account, cid, text_value):
    row = comment_row(account["id"], cid) or {}
    parent = row.get("parent") or cid   # the API refuses a reply to a reply: answer the thread, naming the author
    if row.get("parent") and row.get("auteur") and not text_value.startswith("@"):
        text_value = f"{row['auteur']} {text_value}" if row["auteur"].startswith("@") else f"@{row['auteur']} {text_value}"
    token = A.access_token(account["id"])
    req = urllib.request.Request(f"{A.DATA}/comments?part=snippet", method="POST",
                                 data=json.dumps({"snippet": {"parentId": parent, "textOriginal": text_value}}).encode(),
                                 headers={"Authorization": f"Bearer {token}", "Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=60) as answer:
        r = json.load(answer)
    return f"https://www.youtube.com/watch?v={row.get('video', '')}&lc={r.get('id', cid)}" if row.get("video") else ""


def like_meta(account, cid):
    """Like of the Page on a Facebook comment (pages_manage_engagement). Instagram needs
    instagram_manage_engagement, not handled here."""
    kind, _, token = M.target(account["id"])
    if kind != "fb":
        raise RuntimeError("Instagram likes need the instagram_manage_engagement permission, not granted to the token")
    r = M.post(f"{cid}/likes", token)
    if r.get("success") is not True:
        raise RuntimeError(f"Meta did not confirm the like: {str(r)[:200]}")


# ---------- TikTok sender of the installation ----------

def load_tiktok_sender():
    """(module or None, why there is none). The module defines comment(account, ident, text, ref),
    message(account, conversation, text, ref, handle, since, follow_up) and like(account, ident, ref)."""
    path = config.get("BOARD_TIKTOK_SENDER")
    if not path:
        return None, "no TikTok sender (BOARD_TIKTOK_SENDER)"
    try:
        spec = importlib.util.spec_from_file_location("board_tiktok_sender", os.path.expanduser(path))
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
        return module, ""
    except Exception as e:  # noqa: BLE001 (the other platforms still go out)
        return None, f"TikTok sender not loaded ({type(e).__name__}: {one_line(str(e))[:160]})"


# ---------- run ----------

def reject_draft(b, what, reason, dry_run):
    """Draft whose target is gone or out of date: nothing sent nor counted, rejected in the drafting tool."""
    if dry_run:
        return f"- (dry run) would be skipped and rejected in Routines, {reason}: {what}"
    try:
        routines("rejeter", TASK, b["passage"], str(b["id"]))
    except Exception as e:  # noqa: BLE001
        return f"- skipped, {reason}: {what}; the draft could not be rejected in Routines ({one_line(str(e))[-160:]})"
    return f"- skipped, {reason}: {what}; draft rejected in Routines"


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--dry-run", action="store_true")
    ap.add_argument("--resume", nargs="+", metavar="REF", help="forget the failed attempts before the send of these references")
    a = ap.parse_args(cli.translate(argv, {"--essai": "--dry-run", "--reprendre": "--resume"}))
    T.DRY_RUN = a.dry_run   # a dry run never creates or changes a browser task
    if a.resume:
        return resume(a.resume)
    if not config.get("BOARD_REPLY_ROUTINES"):
        sys.exit("Set BOARD_REPLY_ROUTINES: the script that holds the approved drafts.")
    os.makedirs(os.path.dirname(LOCK), exist_ok=True)
    lock = open(LOCK, "w")
    try:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except BlockingIOError:
        print("Another send run is in progress: nothing done.")
        return 0
    with lock:
        return _run(a.dry_run)


def _run(dry_run):
    start = time.time()
    approved = json.loads(routines("valides", TASK) or "[]")
    reg = C.Register(collector.ROOT, collector.number)
    sender, no_sender = load_tiktok_sender()
    report, sent, failed, to_check, postponed, skipped, liked = [], 0, 0, 0, 0, 0, 0
    broken = bool(config.get("BOARD_TIKTOK_SENDER")) and sender is None
    busy = ""   # the sender asked to wait: no more TikTok page in this run
    for b in sorted(approved, key=lambda x: (x["passage"], int(x["id"]))):
        text_value = one_line(b["texte"])
        try:
            account_id, kind, ident = b.get("ref", "").split("|", 2)
        except ValueError:
            report.append(f"- draft {b['passage']}#{b['id']} has no reference: skipped")
            continue
        account = reg.per_id.get(account_id)
        what = f"{account_id} {kind}: \"{text_value[:70]}\""
        if not account or kind not in KINDS:
            report.append(f"- {what}: unknown account or type, skipped")
            continue
        if account.get("hors_service"):   # neither attempt nor failure: goes out when the account comes back
            postponed += 1
            report.append(f"- postponed, account down ({account['hors_service']}): {what}")
            continue
        j = journal()
        state, failures = state_of(b["ref"], text_value, j)   # read again: a duplicate sees the earlier send
        row = (comment_row(account_id, ident) or {}) if kind != "ttm" else {}
        if state == "tente":
            if kind in ("fbc", "igc"):
                found, link, error = published_meta_reply(account, ident, text_value, row)
                if found:
                    log(b["ref"], text_value, "envoye", lien=link)
                    routines("publie", TASK, b["passage"], b["id"], *(["--lien", link] if link else []))
                    set_comment_status(account_id, ident, SENT_STATUS)
                    sent += 1
                    report.append(f"- sent (found published on Meta): {what}")
                    continue
                if not error and time.time() - open_attempt_at(b["ref"], j) >= META_CHECK_SECONDS:
                    log(b["ref"], text_value, "echec", raison="reply not found on Meta after 1 h")
                    failed += 1
                    report.append(f"- FAILED: {what}: no reply found on Meta after 1 h, it will be tried again next run")
                    continue
            to_check += 1
            report.append(f"- TO CHECK by hand (send attempted, not confirmed): {what}")
            continue
        if state is None and row.get("statut") == SENT_STATUS and not b.get("sans_reponse"):
            report.append(f"- already answered (records): {what}; draft left as is")
            continue
        reason, sure = target_gone(account_id, row) if state is None and kind != "ttm" else ("", False)
        if reason and sure:
            skipped += 1
            report.append(reject_draft(b, what, reason, dry_run))
            continue
        if reason:
            postponed += 1
            report.append(f"- postponed, {reason} at the last reading (rejected if still gone at the next one): {what}")
            continue
        # the like (approved with the reply, or alone): before the reply, its own journal (reference + "#like")
        if b.get("aimer") and not b.get("aime"):
            like_ref = b["ref"] + "#like"
            like_state, like_failures = state_of(like_ref, LIKE, journal())
            if like_state == "envoye":
                if not dry_run:
                    routines("aime", TASK, b["passage"], b["id"])
                b["aime"] = True
            elif like_state == "tente":
                to_check += 1
                report.append(f"- TO CHECK by hand (like attempted, not confirmed): {what}")
            elif like_failures >= MAX_TRIES:
                to_check += 1
                report.append(f"- TO CHECK: {MAX_TRIES} failed like attempts (nothing clicked), no more automatic attempts: {what}; "
                              f"after fixing: `python3 -I {os.path.abspath(__file__)} --resume '{like_ref}'`")
            elif kind not in ("fbc", "ttc"):
                report.append(f"- like not possible on this platform yet ({kind}): {what}")
            elif kind == "ttc" and not sender:
                report.append(f"- like left aside, {no_sender}: {what}")
            elif dry_run:
                report.append(f"- (dry run) would be liked: {what}")
            elif kind == "ttc" and busy:
                postponed += 1
                report.append(f"- like postponed (browsie asks to wait: {busy}): {what}")
            else:
                try:
                    if kind == "fbc":
                        log(like_ref, LIKE, "tente")
                        try:
                            like_meta(account, ident)
                        except (urllib.error.HTTPError, RuntimeError, M.MetaDown) as e:
                            if isinstance(e, urllib.error.HTTPError) or server_refused(e):   # refused: nothing left
                                log(like_ref, LIKE, "echec", raison=str(e)[:200])
                            raise
                        log(like_ref, LIKE, "envoye")
                    else:
                        sender.like(account, ident, like_ref)
                    routines("aime", TASK, b["passage"], b["id"])
                    b["aime"] = True
                    liked += 1
                    report.append(f"- liked: {what}")
                except Postponed as e:
                    busy = str(e)
                    postponed += 1
                    report.append(f"- like postponed (browsie asks to wait: {e}): {what}")
                except Exception as e:  # noqa: BLE001
                    if state_of(like_ref, LIKE, journal())[0] is None:
                        log(like_ref, LIKE, "echec", raison=str(e)[:300])
                    failed += 1
                    report.append(f"- like FAILED: {what}: {str(e)[:250]}")
        if b.get("sans_reponse"):   # "Like only": nothing else goes out; published once the like is there
            if b.get("aime") and not dry_run:
                routines("publie", TASK, b["passage"], b["id"])
                report.append(f"- like only, done: {what}")
            continue
        if state is None and failures >= MAX_TRIES:
            to_check += 1
            report.append(f"- TO CHECK: {MAX_TRIES} failed attempts before sending (nothing was sent), no more automatic attempts: "
                          f"{what}; after fixing: `python3 -I {os.path.abspath(__file__)} --resume '{b['ref']}'`")
            continue
        if state is None and kind in TIKTOK_KINDS and not sender:   # before the reply settings, which may not exist
            postponed += 1
            report.append(f"- postponed, {no_sender}: {what}")
            continue
        if state is None and kind in TIKTOK_KINDS:
            # TikTok cuts the field at its limit: the read back text would differ after a page was opened. Refused
            # here, with no browser and no attempt counted: shorten it and approve it again.
            settings = settings_of(account_id)
            limit = int(settings["limite_messages"] if kind == "ttm" else settings.get("limite", 150))
            if len(text_value) > limit:
                to_check += 1
                report.append(f"- TO FIX: text too long for TikTok ({len(text_value)} characters, limit {limit}), nothing sent: "
                              f"{what}; shorten it in Routines and approve it again")
                continue
        if dry_run:
            report.append(f"- (dry run) would be sent: {what}" + (" (already sent, only the marking is missing)" if state == "envoye" else ""))
            continue
        if state is None and time.time() - start > MAX_RUN_SECONDS:
            report.append(f"- postponed to the next run (20 min reached): {what}")
            continue
        refused_logged = False
        try:
            link = ""
            if state is None and kind in ("yt", "fbc", "igc"):
                log(b["ref"], text_value, "tente")
                try:
                    link = send_youtube(account, ident, text_value) if kind == "yt" else send_meta(account, ident, text_value)
                except urllib.error.HTTPError as e:   # refused by the server: nothing left
                    log(b["ref"], text_value, "echec", raison=f"HTTP {e.code}")
                    refused_logged = True
                    raise
                except (RuntimeError, M.MetaDown) as e:
                    if server_refused(e):   # Meta refused (4xx); a 5xx stays "tente"
                        log(b["ref"], text_value, "echec", raison=str(e)[:200])
                        refused_logged = True
                    raise
                log(b["ref"], text_value, "envoye", lien=link)
            elif state is None and busy:
                postponed += 1
                report.append(f"- postponed (browsie asks to wait: {busy}): {what}")
                continue
            elif state is None:
                settings = settings_of(account_id)
                j = journal()
                cap = int(settings.get("max_envois_heure", 10))
                if tiktok_send_count(j, account_id, time.time() - 3600) >= cap:
                    postponed += 1
                    report.append(f"- postponed (limit of {cap} TikTok replies per hour for this account): {what}")
                    continue
                not_before = max(last_tiktok_send(account_id, j) + random.uniform(*settings.get("ecart_envoi_s", [40, 70])),
                                 max(tiktok_sends(j), default=0) + random.uniform(*settings.get("ecart_ip_s", [20, 45])))
                if max(time.time(), not_before) - start > MAX_RUN_SECONDS:   # waiting would pass the run limit
                    report.append(f"- postponed to the next run (20 min reached): {what}")
                    continue
                if not_before > time.time():
                    time.sleep(not_before - time.time())
                if kind == "ttc":
                    sender.comment(account, ident, text_value, b["ref"])
                else:
                    name, _, handle = ident.partition("|@")   # the reference of a message draft carries the @
                    since = datetime.strptime(b["passage"], "%Y%m%d-%H%M%S").strftime("%Y-%m-%d %H:%M")
                    sender.message(account, name, text_value, b["ref"], "@" + handle if handle else "", since,
                                   b.get("nature") == "Message de suite")
            routines("publie", TASK, b["passage"], b["id"], *(["--lien", link] if link else []))
            if kind == "ttm":
                set_message_status(account_id, ident.partition("|@")[0], text_value)
            else:
                set_comment_status(account_id, ident, SENT_STATUS)
            sent += 1
            report.append(f"- sent: {what}")
        except Outdated as e:
            skipped += 1
            report.append(reject_draft(b, what, str(e), dry_run))
        except Postponed as e:
            busy = str(e)
            postponed += 1
            report.append(f"- postponed (browsie asks to wait: {e}): {what}")
        except Exception as e:  # noqa: BLE001
            already = state_of(b["ref"], text_value, journal())[0]
            if already is None and not refused_logged:
                log(b["ref"], text_value, "echec", raison=str(e)[:300])   # before the send: one more attempt allowed
            failed += 1
            report.append(f"- FAILED: {what}: {str(e)[:250]}" + (" (send attempted: to check, no second send)" if already else ""))
    # drafts still to review whose comment is gone are rejected too (best effort: the sends above are done anyway)
    try:
        pending = [x for x in json.loads(routines("attente", TASK) or "[]") if x.get("statut") == "a_valider"]
    except Exception as e:  # noqa: BLE001
        pending = []
        report.append(f"- drafts to review unreadable in Routines ({one_line(str(e))[-160:]}): none checked for a deleted comment")
    for b in sorted(pending, key=lambda x: (x["passage"], int(x["id"]))):
        account_id, kind, ident = (b.get("ref", "").split("|", 2) + ["", ""])[:3]
        if kind not in ("yt", "ttc", "fbc", "igc") or account_id not in reg.per_id:
            continue
        text_value = one_line(b.get("texte"))
        reason, sure = target_gone(account_id, comment_row(account_id, ident) or {})
        if reason and sure and state_of(b["ref"], text_value, journal())[0] is None:
            skipped += 1
            report.append(reject_draft(b, f"{account_id} {kind}: \"{text_value[:70]}\" (not approved yet)", reason, dry_run))
    if broken:
        report.append(f"- ALERT: {no_sender}")
    if os.environ.get("ROUTINES_PASSAGE"):   # a run that leaves sends to check does not settle earlier failures
        with open(os.path.join(os.environ["ROUTINES_PASSAGE"], "bilan.json"), "w", encoding="utf-8") as f:
            json.dump({"a_verifier": to_check, "envoyes": sent, "echecs": failed}, f)
    now = datetime.now()
    print(f"# Sends of {now.day} {now:%B %Y}, {now:%H:%M}\n\n{len(approved)} approved, {sent} sent, {liked} liked, {failed} failed, "
          f"{to_check} to check" + (f", {postponed} postponed" if postponed else "")
          + (f", {skipped} skipped (comment gone, or message out of date)" if skipped else "") + ".\n\n" + "\n".join(report))
    return 1 if failed or broken else 0


if __name__ == "__main__":
    import send_replies   # one module object: the sender imports these exceptions and this journal by name
    sys.exit(send_replies.main())
