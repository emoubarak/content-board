#!/usr/bin/env python3
"""Read only: comments on the Reels of your Facebook Pages and Instagram accounts through the Graph API (meta_api.py),
merged into comptes/commentaires/<account>.tsv. Nothing is ever posted.

    python3 board/comments_meta.py <account> ...  |  --all  [--dry-run]  |  --replay <folder> <account>
"""
import argparse, json, os, re, shutil, subprocess, sys, tempfile
from datetime import datetime

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import cli
import config
import collect as collector
import accounts as C
import comments_youtube as Y
import meta_api as M
import tiktok_read as T
import former_names  # noqa: E402

ROOT = collector.ROOT
PAGE = 50
MAX_PAGES = 40
FB_FIELDS = "id,from,message,created_time,like_count,comment_count,parent{id}"
IG_REPLY_FIELDS = "id,username,text,timestamp,like_count"
IG_FIELDS = f"id,username,text,timestamp,like_count,replies.limit({PAGE}){{{IG_REPLY_FIELDS}}}"


def reel_id(url):
    m = re.search(r"/(?:reel|videos)/(\d+)", url or "")
    return m.group(1) if m else None


def latest_by_url(posts_list):
    """The registry appends a line per change: the last line of each link wins."""
    d = {}
    for p in posts_list:
        if p.get("url"):
            d[p["url"]] = p
    return list(d.values())


def live_link(p):
    """False for the old link of a scheduled Reel that was deleted."""
    return bool(p.get("url")) and not p.get("lien_supprime")


def shortcode(url):
    m = re.search(r"instagram\.com/(?:[\w.]+/)?(?:reel|reels|p|tv)/([\w-]+)", url or "")
    return m.group(1) if m else None


def post_id_re(account, url):
    return (reel_id(url) if account["plateforme"] == "facebook" else shortcode(url)) or ""


def pages(file_path, token_value, **params):
    out, after_item = [], None
    for _ in range(MAX_PAGES):
        p = dict(params, limit=PAGE)
        if after_item:
            p["after"] = after_item
        r = M.get(file_path, token_value, **p)
        out += r.get("data") or []
        pg = r.get("paging") or {}
        after_item = (pg.get("cursors") or {}).get("after")
        if not pg.get("next") or not after_item:
            break
    return out


def register_posts(account):
    out, now_time = [], datetime.now().strftime("%Y-%m-%d %H:%M")
    for p in latest_by_url(T.account_posts(account["id"])):
        online = p.get("etat") == "publiée" or (p.get("etat") == "programmée" and (p.get("date_pub") or "9") <= now_time)
        if online and live_link(p) and post_id_re(account, p.get("url")):
            out.append({"id": post_id_re(account, p["url"]), "contenu": p["contenu"], "url": p["url"]})
    return out


def read_api(account):
    sort_kind, ident, token_value = M.target(account["id"])
    posts = register_posts(account)
    archive_path = {"proprio": {"sorte": sort_kind, "id": ident}, "posts": posts, "commentaires": {}, "erreurs": {}}
    if sort_kind == "ig":
        archive_path["proprio"]["username"] = (M.get(ident, token_value, fields="username").get("username") or "")
        if posts:
            ids = {shortcode(m.get("permalink")): m["id"] for m in pages(f"{ident}/media", token_value, fields="id,permalink")}
            for p in posts:
                p["media"] = ids.get(p["id"], "")
    for p in posts:
        try:
            if sort_kind == "fb":
                archive_path["commentaires"][p["id"]] = pages(f"{p['id']}/comments", token_value, filter="stream", order="chronological",
                                                      fields=FB_FIELDS)
            elif not p["media"]:
                archive_path["erreurs"][p["id"]] = "media not found in /media (deleted or not yet listed)"
            else:
                tops = pages(f"{p['media']}/comments", token_value, fields=IG_FIELDS)
                for c in tops:
                    rep = c.get("replies") or {}
                    if (rep.get("paging") or {}).get("next"):
                        c["replies"] = {"data": pages(f"{c['id']}/replies", token_value, fields=IG_REPLY_FIELDS)}
                archive_path["commentaires"][p["id"]] = tops
        except RuntimeError as e:
            archive_path["erreurs"][p["id"]] = str(e)[:200]
    return archive_path


def date(t):
    return (t or "")[:16].replace("T", " ")


def fb_sent():
    try:
        txt = open(os.path.join(Y.FOLDER, "envois.jsonl"), encoding="utf-8").read()
    except OSError:
        return set()
    return set(re.findall(r"facebook\.com/reel/[^\s\"?]*\?comment_id=([\w-]+)", txt))


def analyze(account, raw_value):
    meta = json.load(open(os.path.join(raw_value, "meta.json"), encoding="utf-8"))
    posts = {p["id"]: p for p in json.load(open(os.path.join(raw_value, "posts.json"), encoding="utf-8"))}
    coms = json.load(open(os.path.join(raw_value, "commentaires.json"), encoding="utf-8"))
    owner_name = meta.get("proprio") or {}
    fb = owner_name.get("sorte") == "fb"
    own_ig_id = (owner_name.get("username") or (account.get("identifiant") or "")).lstrip("@").lower()
    moment = meta.get("moment") or ""
    rows_list = []
    ours_list = fb_sent() if fb else set()

    def row(c, parent, post, nb):
        if fb:
            de = c.get("from") or {}
            author, ident = de.get("name") or "Facebook user", de.get("id") or ""
            own_id, text_value, when_at, likes = ident == owner_name.get("id") or c["id"] in ours_list, c.get("message"), c.get("created_time"), c.get("like_count", 0)
        else:
            author = ident = c.get("username") or ""
            own_id, text_value, when_at, likes = ident.lower() == own_ig_id, c.get("text"), c.get("timestamp"), c.get("like_count", 0)
        return {"id": c["id"], "parent": parent or "", "video": post["id"], "contenu": post.get("contenu", ""), "auteur": author,
                "auteur_chaine": ident, "date": date(when_at), "maj": date(when_at), "likes": likes, "reponses": nb,
                "statut": "de la chaîne" if own_id else "", "texte": " ".join((text_value or "").split()), "releve": moment}

    for pid, items_list in coms.items():
        post = posts.get(pid) or {"id": pid}
        if fb:
            children_of = {}
            for c in items_list:
                children_of.setdefault((c.get("parent") or {}).get("id") or "", []).append(c)
            tops = children_of.get("", [])
            seen = {c["id"] for c in tops}
            orphans = [p_ for p_ in children_of if p_ and p_ not in seen]
            groups = [(c, c.get("comment_count", 0), children_of.get(c["id"], [])) for c in tops] \
                + [(None, 0, children_of[p_]) for p_ in orphans]
            read_items = [(h, nb, [(e, h["id"] if h else (e.get("parent") or {}).get("id")) for e in reply_list]) for h, nb, reply_list in groups]
        else:
            read_items = [(c, len((c.get("replies") or {}).get("data") or []), [(r, c["id"]) for r in (c.get("replies") or {}).get("data") or []])
                   for c in items_list]
        for h, nb, reply_list in read_items:
            upper = row(h, None, post, nb) if h else None
            children = [row(e, group_by, post, 0) for e, group_by in reply_list]
            if upper and not upper["statut"]:
                upper["statut"] = "répondu" if any(e["statut"] == "de la chaîne" for e in children) else "à répondre"
            for e in children:
                if not e["statut"]:
                    after_item = [x for x in children if x["statut"] == "de la chaîne" and x["date"] > e["date"]]
                    e["statut"] = "répondu" if after_item else "à répondre"
            rows_list += ([upper] if upper else []) + children
    return rows_list


def take_reading(account, trial=False):
    now_time = datetime.now()
    moment = now_time.strftime("%Y-%m-%d %H:%M")
    raw_value = tempfile.mkdtemp(prefix=f"commentaires-{account['id']}-") if trial else os.path.join(
        ROOT, "comptes", "releves-bruts", account["id"], f"{moment[:10]}-commentaires-{now_time.strftime('%H%M%S')}")
    os.makedirs(raw_value, exist_ok=True)
    try:
        archive_path = read_api(account)
        for name_value, val in (("posts", archive_path["posts"]), ("commentaires", archive_path["commentaires"])):
            with open(os.path.join(raw_value, f"{name_value}.json"), "w", encoding="utf-8") as f:
                json.dump(val, f, ensure_ascii=False)
        with open(os.path.join(raw_value, "meta.json"), "w", encoding="utf-8") as f:
            json.dump({"compte": account["id"], "moment": moment, "passage": "commentaires", "proprio": archive_path["proprio"],
                       "erreurs": archive_path["erreurs"]}, f, ensure_ascii=False)
        with Y.lock_path():
            rows_list, new_ones = Y.merge_in(account["id"], analyze(account, raw_value))
            if not trial:
                Y.write(account["id"], rows_list)
        Y.resume_text(account, rows_list, new_ones, trial)
        print(f"  {C.pl(len(archive_path['posts']), 'published Reel')} read" + "".join(
            f"\n  ! {pid}: {e}" for pid, e in archive_path["erreurs"].items()))
        return True
    except M.MetaDown as e:
        print(f"{account['id']}: Meta API unavailable: {str(e)[:300]}")
        return False
    except Exception as e:
        print(f"{account['id']}: comments reading interrupted: {type(e).__name__} {str(e)[-300:]}")
        return False
    finally:
        if trial:
            shutil.rmtree(raw_value, ignore_errors=True)


def targeted_accounts(names_list, all_of):
    reg = C.Register(ROOT, collector.number)
    meta = [x for x in reg.accounts_list if x["id"] in M.KEYS]
    if all_of:
        return [c for c in meta if c.get("statut") not in T.INACTIFS and not C.hidden_flag(c) and M.branch(c["id"])]
    out = []
    for n in names_list:
        c = reg.per_id.get(n)
        if not c or c["id"] not in M.KEYS:
            sys.exit(f"Unknown Facebook or Instagram account: {n}")
        out.append(c)
    return out


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("comptes", nargs="*", metavar="account")
    ap.add_argument("--all", dest="tous", action="store_true", help="every connected account that is not hidden or stopped")
    ap.add_argument("--dry-run", dest="essai", action="store_true", help="read, write nothing")
    ap.add_argument("--replay", dest="rejouer", metavar="FOLDER")
    a = ap.parse_args(cli.translate(None, {"--tous": "--all", "--essai": "--dry-run", "--rejouer": "--replay"}))
    if a.rejouer:
        (c,) = targeted_accounts(a.comptes, False)
        rows_list, new_ones = Y.merge_in(c["id"], analyze(c, a.rejouer))
        if not a.essai:
            Y.write(c["id"], rows_list)
        Y.resume_text(c, rows_list, new_ones, a.essai)
        return
    if not a.comptes and not a.tous:
        ap.error("give accounts or --all")
    if a.tous and not a.essai:
        control_item = config.get("BOARD_OFFLINE_CHECK")   # your command marking accounts the platform took down
        if control_item:
            subprocess.run([os.path.expanduser(x) for x in control_item.split()], timeout=600)
    aimed_ones = targeted_accounts(a.comptes, a.tous)
    cs = Y.without_cuts(aimed_ones)
    if aimed_ones and not cs:
        return
    ok = sum(1 for c in cs if take_reading(c, a.essai))
    sys.exit(0 if ok == len(cs) else 1)


former_names.install(__name__)

if __name__ == "__main__":
    main()
