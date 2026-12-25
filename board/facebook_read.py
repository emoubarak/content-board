#!/usr/bin/env python3
"""Optional module, read only: followers of Facebook Pages and figures of their Reels, by Meta's Graph API (tokens:
see meta_api.py). Figures are written through ledger.py.

GET /<page>?fields=followers_count,fan_count; GET /<reel>?fields=published,likes.summary(true),comments.summary(true);
GET /<reel>/video_insights (blue_reels_play_count = plays of the Reel, post_video_social_actions SHARE = shares; the API
does not give saves). A scheduled Reel that Meta published moves from "programmée" to "publiée" in the registry, and a
Reel scheduled in Meta Business Suite gets its link once it is out. A link whose last row says "supprimée" (a scheduling
replaced by another one) is never read. Raw answers are archived under comptes/releves-bruts/<account>/<date>-api-<time>/.
"""
import argparse, json, os, re, shutil, subprocess, sys
from datetime import datetime, timedelta

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import cli  # noqa: E402
import collect as collector  # noqa: E402
import accounts as C  # noqa: E402
import meta_api as M  # noqa: E402
import tiktok_read as T  # noqa: E402  (write, account_posts, INACTIFS)
from comments_meta import latest_by_url, live_link  # noqa: E402

ROOT = collector.ROOT
SCHEDULE_TOLERANCE = timedelta(minutes=30)


def reel_id(url):
    m = re.search(r"/(?:reel|videos)/(\d+)", url or "")
    return m.group(1) if m else None


def insight(data, name):
    for x in data or []:
        if x.get("name") == name:
            v = (x.get("values") or [{}])[0].get("value")
            if isinstance(v, dict):
                return sum(n for n in v.values() if isinstance(n, (int, float)))
            return v
    return None


def shares(data):
    """post_video_social_actions = {"SHARE": n, "COMMENT": n}, empty when nothing happened; without the metric, None
    (nothing written)."""
    for x in data or []:
        if x.get("name") == "post_video_social_actions":
            v = (x.get("values") or [{}])[0].get("value")
            return v.get("SHARE", 0) if isinstance(v, dict) else None
    return None


def ledger(args):
    return subprocess.run([sys.executable, "-I", os.path.join(HERE, "ledger.py"), *args], capture_output=True, text=True)


def attach_scheduled(account, trial=False):
    """A Reel scheduled in Meta Business Suite is invisible to the API until it is out: the registry has no link (or
    keeps the one of an older, deleted scheduling). Once out, each Reel without a live link, planned close to the time of
    a published Reel of the Page (/video_reels), takes that link and becomes "publiée"."""
    try:
        _kind, page, token = M.target(account["id"])
        out_reels = M.get(f"{page}/video_reels", token, fields="permalink_url,created_time,published", limit=50).get("data") or []
        alive = {x["id"] for x in M.get(f"{page}/videos", token, fields="id", limit=100).get("data") or []}
    except (M.MetaDown, RuntimeError) as e:
        print(f"{account['id']}: scheduled Reels not linked ({str(e)[:120]})")
        return 0
    posts_list = T.account_posts(account["id"])
    taken = {reel_id(p["url"]) for p in posts_list if reel_id(p.get("url")) in alive}
    free = [(datetime.fromisoformat(m["created_time"]).astimezone().replace(tzinfo=None),
             "https://www.facebook.com" + m["permalink_url"]) for m in out_reels
            if m.get("published") and m.get("permalink_url") and reel_id(m["permalink_url"]) not in taken]
    without_link = [p for p in posts_list if reel_id(p.get("url")) not in alive and p.get("etat") in ("programmée", "publiée")
                    and p.get("date_pub") and p.get("heure_pub")]
    n = 0
    for p in sorted(without_link, key=lambda p: (p["date_pub"], p["heure_pub"])):
        planned = datetime.strptime(f"{p['date_pub']} {p['heure_pub']}", "%Y-%m-%d %H:%M")
        close = sorted((abs(t - planned), t, link) for t, link in free if abs(t - planned) <= SCHEDULE_TOLERANCE)
        if not close:
            continue
        _gap, t, link = close[0]
        free.remove((t, link))
        cmd = ["publication", p["projet"], p["contenu"], "--compte", account["id"], "--url", link, "--etat", "publiée",
               "--date-pub", t.strftime("%Y-%m-%d %H:%M"), "--source", "relevé auto API Graph (Reel programmé sorti)"]
        if trial:
            print("  (dry run) ledger.py " + " ".join(cmd))
        else:
            r = ledger(cmd)
            if r.returncode:
                print(f"  {p['contenu']}: link not written ({(r.stderr or r.stdout)[-150:].strip()})")
                continue
        print(f"  {p['contenu']}: scheduled Reel now linked to {link}")
        n += 1
    return n


def take_reading(account, trial=False, recent=None):
    try:
        _kind, page, token = M.target(account["id"])
    except M.MetaDown as e:
        print(f"{account['id']}: no Meta token ({e})")
        return False
    now = datetime.now()
    moment = now.strftime("%Y-%m-%d %H:%M")
    raw = os.path.join(ROOT, "comptes", "releves-bruts", account["id"], f"{moment[:10]}-api-{now.strftime('%H%M%S')}")
    os.makedirs(raw, exist_ok=True)
    archive = {"compte": account["id"], "moment": moment, "page": None, "reels": {}}
    try:
        attach_scheduled(account, trial)
        archive["page"] = M.get(page, token, fields="followers_count,fan_count,name")
        posts_list = [p for p in latest_by_url(T.account_posts(account["id"]))
                      if reel_id(p.get("url")) and p.get("etat") in ("publiée", "programmée") and live_link(p)]
        if recent:
            limit = (now - timedelta(hours=recent)).strftime("%Y-%m-%d %H:%M")
            posts_list = [p for p in posts_list if (p.get("date_pub") or "") >= limit]
        posts, released = [], []
        for p in posts_list:
            rid = reel_id(p["url"])
            try:
                info = M.get(rid, token, fields="published,scheduled_publish_time,likes.summary(true).limit(0),"
                                                "comments.summary(true).limit(0)")
                ins = M.get(f"{rid}/video_insights", token).get("data")
            except RuntimeError as e:
                print(f"  {p['contenu']}: unreadable ({str(e)[:150]})")
                continue
            archive["reels"][rid] = {"info": info, "insights": ins}
            if not info.get("published"):
                continue   # still scheduled: nothing to read
            if p.get("etat") == "programmée":
                released.append(p)
            posts.append({"publication": p, "vues": insight(ins, "blue_reels_play_count"),
                          "likes": (info.get("likes") or {}).get("summary", {}).get("total_count"),
                          "commentaires": (info.get("comments") or {}).get("summary", {}).get("total_count"),
                          "partages": shares(ins), "favoris": None, "abonnes": None, "public": True})
        with open(os.path.join(raw, "meta.json"), "w", encoding="utf-8") as f:
            json.dump(archive, f, ensure_ascii=False, indent=1)
        pg = archive["page"]
        res = {"moment": moment, "abonnes": pg.get("followers_count"), "likes": pg.get("fan_count"), "nb_posts": None,
               "posts": posts}
        source = f"relevé auto API Graph ({os.path.relpath(raw, ROOT)})"
        for p in released:   # scheduled at Meta, published since: the state follows
            c = ["publication", p["projet"], p["contenu"], "--compte", account["id"], "--url", p["url"], "--etat", "publiée",
                 "--source", source]
            if p.get("date_pub"):
                c += ["--date-pub", p["date_pub"]]
            if trial:
                print("  (dry run) ledger.py " + " ".join(c))
            else:
                ledger(c)
            print(f"  {p['contenu']}: programmée → publiée")
        n = T.write(account, res, source, trial)
        print(f"{account['id']}: {pg.get('name')} {C.pl(res['abonnes'] or 0, 'follower')}; {len(posts)}/{len(posts_list)} tracked "
              f"Reels published and updated" + (f"; {C.pl(n, 'row')} written" if not trial else " (dry run: nothing written)"))
        return True
    except Exception as e:  # noqa: BLE001 (one failing Page does not stop the next ones)
        print(f"{account['id']}: update interrupted: {type(e).__name__} {str(e)[-300:]}")
        return False
    finally:
        if trial:
            shutil.rmtree(raw, ignore_errors=True)


def targeted_accounts(names_list, all_of):
    reg = C.Register(ROOT, collector.number)
    pages = [x for x in reg.accounts_list if x.get("plateforme") == "facebook"]
    if all_of:
        return [c for c in pages if c.get("statut") not in T.INACTIFS and not C.hidden_flag(c) and M.branch(c["id"])]
    out = []
    for n in names_list:
        c = reg.per_id.get(n)
        if not c or c.get("plateforme") != "facebook":
            sys.exit(f"Unknown Facebook Page: {n}")
        out.append(c)
    return out


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("comptes", nargs="*", metavar="account", help="registry id of a Facebook Page")
    ap.add_argument("--all", dest="tous", action="store_true", help="every Facebook Page that is not hidden or stopped")
    ap.add_argument("--dry-run", dest="essai", action="store_true", help="read the API, write nothing")
    ap.add_argument("--recent", dest="recents", type=int, metavar="HOURS", help="only Reels published less than HOURS ago")
    a = ap.parse_args(cli.translate(None, {"--tous": "--all", "--essai": "--dry-run", "--recents": "--recent"}))
    if not a.comptes and not a.tous:
        ap.error("give accounts or --all")
    chosen = targeted_accounts(a.comptes, a.tous)
    ok = sum(take_reading(c, a.essai, a.recents) for c in chosen)
    print(f"{ok}/{len(chosen)} pages updated")
    sys.exit(0 if ok == len(chosen) else 1)


if __name__ == "__main__":
    main()
