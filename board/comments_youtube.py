#!/usr/bin/env python3
"""Read only: comments of your YouTube channels through the official Data API, merged into
comptes/commentaires/<account>.tsv (the registry also used by the Meta and TikTok readers). Nothing is ever posted.

    python3 board/comments_youtube.py <account> ...  |  --all  [--dry-run]  |  --replay <folder> <account>
"""
import argparse, contextlib, fcntl, json, os, re, shutil, subprocess, sys, tempfile
from datetime import datetime

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import cli
import config
import collect as collector
import accounts as C
import tiktok_read
import youtube_api as A
import storage  # noqa: E402
import former_names  # noqa: E402

ROOT = collector.ROOT
FOLDER = os.path.join(ROOT, "comptes", "commentaires")
FIELDS = ["id", "parent", "video", "contenu", "auteur", "auteur_chaine", "date", "maj", "likes", "reponses", "statut",
          "texte", "releve"]
CID_FIELD = "cid"
MANUAL = {"ignoré", "réponse proposée", "réponse envoyée"}


def id_yt(url):
    m = ID_YT.search(url or "")
    return m.group(1) if m else None


def read_meta(raw_value):
    try:
        return json.load(open(os.path.join(raw_value, "meta.json"), encoding="utf-8"))
    except (OSError, ValueError):
        m = re.match(r"(\d{4}-\d\d-\d\d)", os.path.basename(os.path.normpath(raw_value)))
        return {"moment": m.group(1) if m else None}


def targeted_accounts(names_list, all_of):
    reg = C.Register(ROOT, collector.number)
    yt = [x for x in reg.accounts_list if x.get("plateforme") == "youtube"]
    if all_of:
        last = {}
        for r in reg.releves:
            if r.get("compte"):
                last[r["compte"]] = max(last.get(r["compte"], ""), r.get("date") or "")
        aimed_ones = [c for c in yt if c.get("statut") not in tiktok_read.INACTIFS and not C.hidden_flag(c)]
        return sorted(aimed_ones, key=lambda c: last.get(c["id"], ""))
    out = []
    for n in names_list:
        c = reg.per_id.get(n) or next((x for x in yt if C.key_name(x.get("identifiant", "")) == C.key_name(n)
                                       or C.key_name(n) in [C.key_name(a) for a in (x.get("alias") or "").split(";")]), None)
        if not c:
            sys.exit(f"Unknown YouTube channel: {n}")
        if c.get("plateforme") != "youtube":
            sys.exit(f"{n} is not a YouTube channel")
        out.append(c)
    return out


def read_api(account, max_pages=20):
    token_value = A.access_token(account["id"])
    with open(A.token_path(account["id"]), encoding="utf-8") as f:
        t = json.load(f)
    cid = A.channel_id(account)
    if t.get("chaine") != cid:
        raise A.ApiUnavailable(f"token of another channel ({t.get('chaine')}, expected {cid})")
    threads, page = [], None
    for _ in range(max_pages):
        p = {"part": "snippet,replies", "allThreadsRelatedToChannelId": cid, "maxResults": 100, "textFormat": "plainText",
             "order": "time"}
        if page:
            p["pageToken"] = page
        r = A.call(f"{A.DATA}/commentThreads", p, token_value)
        threads += r.get("items") or []
        page = r.get("nextPageToken")
        if not page:
            break
    replies = {}
    for f in threads:
        n = (f.get("snippet") or {}).get("totalReplyCount") or 0
        if n > len((f.get("replies") or {}).get("comments") or []):
            items, page = [], None
            while True:
                p = {"part": "snippet", "parentId": f["id"], "maxResults": 100, "textFormat": "plainText"}
                if page:
                    p["pageToken"] = page
                r = A.call(f"{A.DATA}/comments", p, token_value)
                items += r.get("items") or []
                page = r.get("nextPageToken")
                if not page:
                    break
            replies[f["id"]] = items
    return {"threads": threads, "replies": replies}


def analyze(account, raw_value):
    meta = read_meta(raw_value)
    threads = json.load(open(os.path.join(raw_value, "threads.json"), encoding="utf-8"))
    extra = json.load(open(os.path.join(raw_value, "replies.json"), encoding="utf-8"))
    cid = A.channel_id(account)
    posts_list = tiktok_read.account_posts(account["id"])
    content_item = {id_yt(p["url"]): p["contenu"] for p in posts_list if id_yt(p.get("url"))}
    rows_list = []

    def row(c, parent, video, nb):
        s = c["snippet"]
        own_id = (s.get("authorChannelId") or {}).get("value") == cid
        return {"id": c["id"], "parent": parent or "", "video": video, "contenu": content_item.get(video, ""),
                "auteur": s.get("authorDisplayName", ""), "auteur_chaine": (s.get("authorChannelId") or {}).get("value", ""),
                "date": (s.get("publishedAt") or "")[:16].replace("T", " "),
                "maj": (s.get("updatedAt") or "")[:16].replace("T", " "), "likes": s.get("likeCount", 0),
                "reponses": nb, "statut": "de la chaîne" if own_id else "", "texte": " ".join((s.get("textDisplay") or "").split()),
                "releve": meta.get("moment") or ""}
    for f in threads:
        sn = f["snippet"]
        top = sn["topLevelComment"]
        video = sn.get("videoId", "")
        reply_list = extra.get(f["id"]) or (f.get("replies") or {}).get("comments") or []
        upper = row(top, None, video, sn.get("totalReplyCount", 0))
        children = [row(r, f["id"], video, 0) for r in reply_list]
        if not upper["statut"]:
            upper["statut"] = "répondu" if any(e["statut"] == "de la chaîne" for e in children) else "à répondre"
        for e in children:
            if not e["statut"]:
                after_item = [x for x in children if x["statut"] == "de la chaîne" and x["date"] > e["date"]]
                e["statut"] = "répondu" if after_item else "à répondre"
        rows_list += [upper] + children
    return rows_list


def file_path(account_id_value):
    return os.path.join(FOLDER, f"{account_id_value}.tsv")


@contextlib.contextmanager
def lock_path():
    os.makedirs(FOLDER, exist_ok=True)
    with open(os.path.join(FOLDER, ".verrou"), "w") as f:
        fcntl.flock(f, fcntl.LOCK_EX)
        yield


# optional reply-drafting tool of yours: `<command> arretes|attente contenu-reponses` prints a JSON list
REPLIES = os.path.expanduser(config.get("BOARD_REPLY_ROUTINES"))
ID_YT = re.compile(r"(?:youtu\.be/|[?&]v=|/shorts/|/live/|/embed/)([\w-]{11})")


def stopped_tracking(account_id_value):
    if not REPLIES:
        return {"fils": set(), "conversations": set()}
    r = subprocess.run([sys.executable, "-I", REPLIES, "arretes", "contenu-reponses"], capture_output=True, text=True,
                       timeout=60)
    if r.returncode:
        raise RuntimeError(f"routines arretes : {(r.stderr or r.stdout).strip()[-200:]}")
    rows_list = {l["id"]: l for l in C.read_tsv(file_path(account_id_value))} if os.path.exists(file_path(account_id_value)) else {}
    threads, convs = set(), set()
    for ref in json.loads(r.stdout or "[]"):
        c, kind, ident = (ref.split("|", 2) + ["", ""])[:3]
        if c != account_id_value:
            continue
        if kind == "ttm":
            convs.add(ident.split("|@")[0])
        else:
            threads.add((rows_list.get(ident) or {}).get("parent") or ident)
    return {"fils": threads, "conversations": convs}


def pending_drafts():
    if not REPLIES:
        return []
    r = subprocess.run([sys.executable, "-I", REPLIES, "attente", "contenu-reponses"], capture_output=True, text=True,
                       timeout=60)
    if r.returncode:
        raise RuntimeError(f"routines attente : {(r.stderr or r.stdout).strip()[-200:]}")
    return [b for b in json.loads(r.stdout or "[]") if b.get("ref")]


def merge_in(account_id_value, rows_list):
    former = {r["id"]: r for r in C.read_tsv(file_path(account_id_value))} if os.path.exists(file_path(account_id_value)) else {}
    new_ones = 0
    for l in rows_list:
        a = former.get(l["id"])
        if a is None:
            new_ones += 1
        else:
            if a.get("statut") in MANUAL and l["statut"] != "répondu":
                l["statut"] = a["statut"]
            if a.get(CID_FIELD) and not l.get(CID_FIELD):
                l[CID_FIELD] = a[CID_FIELD]
        former[l["id"]] = l
    return sorted(former.values(), key=lambda r: (r["date"], r["id"]), reverse=True), new_ones


def write(account_id_value, rows_list):
    os.makedirs(FOLDER, exist_ok=True)
    tmp = file_path(account_id_value) + f".{os.getpid()}.tmp"
    field_list = FIELDS + ([CID_FIELD] if any(r.get(CID_FIELD) for r in rows_list) else [])
    with open(tmp, "w", encoding="utf-8") as f:
        f.write("\t".join(storage.header_for(file_path(account_id_value), field_list)) + "\n")
        for r in rows_list:
            f.write("\t".join(" ".join(str(r.get(k, "")).split()) for k in field_list) + "\n")
    os.replace(tmp, file_path(account_id_value))


def resume_text(account, rows_list, new_ones, trial):
    att = [r for r in rows_list if r["statut"] == "à répondre"]
    print(f"{account['id']}: {C.pl(len(rows_list), 'comment or reply', 'comments and replies')}, {new_ones} new, {len(att)} to answer"
          + (" (dry run: nothing written)" if trial else ""))
    for r in att[:10]:
        print(f"  - {r['date']} {r['auteur']} on {r['contenu'] or r['video']}: {r['texte'][:110]}")


def take_reading(account, trial=False):
    if not A.available(account["id"]):
        print(f"{account['id']}: no API authorization (python3 board/youtube_api.py authorize {account['id']})")
        return False
    now_time = datetime.now()
    moment = now_time.strftime("%Y-%m-%d %H:%M")
    raw_value = tempfile.mkdtemp(prefix=f"commentaires-{account['id']}-") if trial else os.path.join(
        ROOT, "comptes", "releves-bruts", account["id"], f"{moment[:10]}-commentaires-{now_time.strftime('%H%M%S')}")
    os.makedirs(raw_value, exist_ok=True)
    try:
        r = read_api(account)
        for name_value, val in (("threads", r["threads"]), ("replies", r["replies"])):
            with open(os.path.join(raw_value, f"{name_value}.json"), "w", encoding="utf-8") as f:
                json.dump(val, f, ensure_ascii=False)
        with open(os.path.join(raw_value, "meta.json"), "w", encoding="utf-8") as f:
            json.dump({"compte": account["id"], "moment": moment, "passage": "commentaires"}, f, ensure_ascii=False)
        with lock_path():
            rows_list, new_ones = merge_in(account["id"], analyze(account, raw_value))
            if not trial:
                write(account["id"], rows_list)
        resume_text(account, rows_list, new_ones, trial)
        return True
    except A.ApiUnavailable as e:
        print(f"{account['id']}: YouTube API unavailable: {str(e)[:300]}")
        return False
    finally:
        if trial:
            shutil.rmtree(raw_value, ignore_errors=True)


def without_cuts(cs):
    projects = C.projects_without_comments(ROOT)
    out = []
    for c in cs:
        reason = C.cut_comments(c, ROOT, projects)
        if reason:
            print(f"{c['id']}: skipped ({reason})")
        else:
            out.append(c)
    return out


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("comptes", nargs="*", metavar="account")
    ap.add_argument("--all", dest="tous", action="store_true", help="every authorized channel that is not hidden or stopped")
    ap.add_argument("--dry-run", dest="essai", action="store_true", help="read, write nothing")
    ap.add_argument("--replay", dest="rejouer", metavar="FOLDER")
    a = ap.parse_args(cli.translate(None, {"--tous": "--all", "--essai": "--dry-run", "--rejouer": "--replay"}))
    if a.rejouer:
        (c,) = targeted_accounts(a.comptes, False)
        rows_list, new_ones = merge_in(c["id"], analyze(c, a.rejouer))
        if not a.essai:
            write(c["id"], rows_list)
        resume_text(c, rows_list, new_ones, a.essai)
        return
    aimed_ones = targeted_accounts(a.comptes, a.tous)
    active_ones = without_cuts(aimed_ones)
    if aimed_ones and not active_ones:
        return
    cs = [c for c in active_ones if not a.tous or A.available(c["id"])]
    if not cs:
        sys.exit("No authorized YouTube channel to check.")
    ok = sum(1 for c in cs if take_reading(c, a.essai))
    sys.exit(0 if ok == len(cs) else 1)


former_names.install(__name__)

if __name__ == "__main__":
    main()
