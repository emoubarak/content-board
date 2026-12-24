#!/usr/bin/env python3
"""Optional module, read only: followers and post figures of Instagram accounts, through the Graph API (meta_api.py) and
otherwise from the public pages, with no login. It stops as soon as Instagram refuses that. Nothing is ever posted.

    python3 board/instagram_read.py <account> ...  |  --all  [--dry-run]  |  --replay <folder> <account>
"""
import argparse, gzip, html, json, os, random, re, shutil, subprocess, sys, tempfile, time, urllib.error, urllib.request
from datetime import date, datetime, timedelta

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import cli
import config
import collect as collector
import accounts as C
import tiktok_read as T
import meta_api as M
import autocommit as V
import former_names  # noqa: E402

ROOT = collector.ROOT
BASE = "https://www.instagram.com"
HEADERS = {
    "User-Agent": "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/130.0.0.0 Safari/537.36",
    "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
    "Accept-Language": "en-US,en;q=0.9", "Accept-Encoding": "gzip", "Upgrade-Insecure-Requests": "1",
    "Sec-Fetch-Mode": "navigate", "Sec-Fetch-Dest": "document", "Sec-Fetch-Site": "none", "Sec-Fetch-User": "?1",
}
PAUSE_SECONDS = (6, 11)
ID_IG = re.compile(r"instagram\.com/(?!share/)(?:[\w.]+/)?(?:p|reels?|tv)/(?!audio/)([\w-]+)")
HANDLE_IG = re.compile(r"instagram\.com/([\w.]+)/?(?:reels/?)?(?:$|[?#])")
BLOCKAGE = re.compile(r"instagram\.com/(?:accounts/login|challenge|accounts/suspended)(?:[/?#]|$)")
NON_PROFILES = {"p", "reel", "reels", "tv", "stories", "explore", "accounts", "share", "direct"}
ALPHABET = "ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789-_"


class Blocked(Exception):
    pass


def code_of(url):
    m = ID_IG.search(url or "")
    if not m:
        return None
    c = m.group(1)
    return c[:-28] if len(c) > 28 else c


def code_of_pk(pk):
    n, s = int(pk), ""
    while n:
        n, r = divmod(n, 64)
        s = ALPHABET[r] + s
    return s


def handle_from_link(account):
    m = HANDLE_IG.search(account.get("url") or "")
    return m.group(1) if m and m.group(1).lower() not in NON_PROFILES else None


def handle_of(account):
    return handle_from_link(account) or (account.get("identifiant") or "").lstrip("@").strip() or None


def mismatch(account):
    link, ident = handle_from_link(account), (account.get("identifiant") or "").lstrip("@").strip()
    if link and ident and link.lower() != ident.lower():
        return (f"a link and a handle that match (link @{link}, handle @{ident}: ledger.py modifier {account['id']} "
                f"--url https://www.instagram.com/<the right handle>/ --identifiant @<the right handle>)")
    return None


def previous_pk(account_id_value, raw_value):
    folder = os.path.join(ROOT, "comptes", "releves-bruts", account_id_value)
    for d in sorted(os.listdir(folder), reverse=True) if os.path.isdir(folder) else []:
        if os.path.abspath(os.path.join(folder, d)) == os.path.abspath(raw_value):
            continue
        try:
            m = json.load(open(os.path.join(folder, d, "meta.json"), encoding="utf-8"))
        except (OSError, ValueError):
            continue
        if m.get("pk"):
            return m["pk"], m.get("moment") or d
    return None, None



def read_page(raw_value, name_value):
    try:
        with gzip.open(os.path.join(raw_value, f"{name_value}.html.gz"), "rt", encoding="utf-8") as f:
            return f.read()
    except OSError:
        return None


def prefetch(page):
    out = {}

    def search(o):
        if isinstance(o, list):
            if len(o) >= 4 and o[0] == "RelayPrefetchedStreamCache" and isinstance(o[3], list) and len(o[3]) >= 2:
                yield o[3]
            for x in o:
                yield from search(x)
        elif isinstance(o, dict):
            for v in o.values():
                yield from search(v)
    for block in re.findall(r'<script type="application/json"[^>]*data-sjs>(.*?)</script>', page or "", re.S):
        try:
            d = json.loads(block)
        except ValueError:
            continue
        for name_value, r in search(d):
            res = (r.get("__bbox") or {}).get("result") if isinstance(r, dict) else None
            if isinstance(res, dict) and isinstance(res.get("data"), dict):
                out[re.sub(r"^adp_|RelayPreloader_.*$", "", str(name_value))] = res["data"]
    return out


def objs(o, test):
    if isinstance(o, dict):
        if test(o):
            yield o
        for v in o.values():
            yield from objs(v, test)
    elif isinstance(o, list):
        for v in o:
            yield from objs(v, test)


def error_page(page):
    return bool(page) and '"pageID":"httpErrorPage"' in page


def read_profile(page):
    pre = prefetch(page)
    u = next(objs(pre, lambda d: "follower_count" in d and "username" in d), {})
    og = re.search(r'<meta property="og:description" content="([^"]*)"', page or "")
    og = html.unescape(og.group(1)) if og else ""
    m = re.search(r"(\d[\d.,\s\u00a0\u202f]*?[KkMm]?)\s+(?:Posts?|publications?)\b", og)
    grid = [n for c in objs(pre, lambda d: isinstance(d.get("edges"), list) and d is not u) for n in
              (e.get("node") for e in c["edges"] if isinstance(e, dict)) if isinstance(n, dict) and n.get("pk")]
    return {"username": u.get("username"), "pk": str(u["pk"]) if u.get("pk") else None, "prive": u.get("is_private"),
            "a_des_reels": u.get("has_any_clips"),
            "abonnes": u.get("follower_count") if isinstance(u.get("follower_count"), int) else None,
            "nb_posts": collector.number(m.group(1)) if m else None,
            "arrondi": bool(m and re.search(r"[KkMm]$", m.group(1).strip())),
            "grille": [{"code": n.get("code") or code_of_pk(n["pk"]), "type": n.get("product_type"),
                        "auteur": (n.get("user") or {}).get("username")} for n in grid],
            "erreur": error_page(page) or not pre}


def read_reels(page):
    out = {}
    for n in objs(prefetch(page), lambda d: "play_count" in d and (d.get("code") or d.get("pk"))):
        cache = bool(n.get("like_and_view_counts_disabled"))
        code = n.get("code") or code_of_pk(n["pk"])
        out[code] = {"code": code, "vues": None if cache else n.get("play_count"), "likes": None if cache else n.get("like_count"),
                     "commentaires": n.get("comment_count")}
    return out


def read_post(page):
    m = next(objs(prefetch(page), lambda d: isinstance(d.get("xig_polaris_media"), dict)), None)
    p = (m or {}).get("xig_polaris_media", {}).get("if_not_gated_logged_out")
    if not isinstance(p, dict) or not p.get("code"):
        return None
    cache = bool(p.get("like_and_view_counts_disabled"))
    u = p.get("user") or {}
    authors = [u] + [c for c in p.get("coauthor_producers") or [] if isinstance(c, dict)]
    return {"code": p["code"], "auteurs": {str(a.get("pk")) for a in authors if a.get("pk")}
                                          | {str(a.get("username")).lower() for a in authors if a.get("username")},
            "date_pub": datetime.fromtimestamp(p["taken_at"]).strftime("%Y-%m-%d %H:%M") if p.get("taken_at") else None,
            "vues": None, "likes": None if cache else p.get("like_count"), "commentaires": p.get("comment_count")}


def analyze(account, raw_value, posts_list=None):
    try:
        meta = json.load(open(os.path.join(raw_value, "meta.json"), encoding="utf-8"))
    except (OSError, ValueError):
        m = re.match(r"(\d{4}-\d\d-\d\d)(?:-web-(\d\d)(\d\d))?", os.path.basename(os.path.normpath(raw_value)))
        meta = {"moment": (m.group(1) + (f" {m.group(2)}:{m.group(3)}" if m.group(2) else "")) if m else None}
    other = meta.get("compte") and meta["compte"] != account["id"]
    expected_one = ((meta.get("handle") if not other else None) or handle_of(account) or "").lower()
    pr = read_profile(read_page(raw_value, "profil"))
    page_reels = read_page(raw_value, "reels")
    reels = read_reels(page_reels)
    unreadable_reels = not pr["prive"] and (error_page(page_reels) or (not reels and pr["a_des_reels"] is not False))
    needs = [f"an archive of this account (this one is from {meta['compte']})"] if other else []
    if mismatch(account) and not other:
        needs.append(mismatch(account))
    if pr["username"] is None or pr["abonnes"] is None:
        needs.append("a readable profile page (Instagram error page: account not found, renamed, or request "
                       "refused)" if pr["erreur"] else "a readable profile page (followers not found in its data)")
    elif expected_one and pr["username"].lower() != expected_one:
        needs.append(f"the right account (read @{pr['username']}, expected @{expected_one})")
    posts_list = posts_list if posts_list is not None else T.account_posts(account["id"])
    known_ones = {code_of(p["url"]): p for p in posts_list if code_of(p.get("url"))}
    read_items = dict(reels)
    for f in sorted(os.listdir(raw_value)):
        if f.startswith("post-") and f.endswith(".html.gz"):
            x = read_post(read_page(raw_value, f[:-len(".html.gz")]))
            if x and x["code"] not in read_items and (not pr["pk"] or {pr["pk"], (pr["username"] or "").lower()} & x["auteurs"]):
                read_items[x["code"]] = x
    expected_ones = meta.get("attendus")
    posts = [{"id": c, "publication": known_ones[c], "vues": x["vues"], "likes": x["likes"], "commentaires": x["commentaires"],
              "partages": None, "favoris": None, "abonnes": None, "arrondi": False} for c, x in read_items.items()
             if c in known_ones and (expected_ones is None or c in expected_ones)]
    to_others = {g["code"] for g in pr["grille"] if g["auteur"] and pr["username"] and g["auteur"].lower() != pr["username"].lower()}
    seen = {g["code"]: g["type"] for g in pr["grille"]} | {c: "clips" for c in reels}
    return {"moment": meta.get("moment"), "attendus": expected_ones, "arrondi": pr["arrondi"],
            "arrondi_par": "Instagram (nombre de publications)", "besoins": needs, "compte_lu": pr["username"],
            "pk": pr["pk"], "prive": pr["prive"], "reels_illisibles": unreadable_reels, "abonnes": pr["abonnes"],
            "likes": None, "nb_posts": pr["nb_posts"], "posts": posts,
            "non_suivis": sorted(f"{BASE}/{'reel' if t == 'clips' else 'p'}/{c}/" for c, t in seen.items()
                                 if c not in known_ones and c not in to_others)}



_latest = [0.0]


def download(url, raw_value, name_value):
    waiting = _latest[0] + random.uniform(*PAUSE_SECONDS) - time.monotonic()
    if waiting > 0:
        time.sleep(waiting)
    try:
        r = urllib.request.urlopen(urllib.request.Request(url, headers=HEADERS), timeout=45)
        status, body, enc, final = r.status, r.read(), r.headers.get("Content-Encoding"), r.url
    except urllib.error.HTTPError as e:
        status, body, enc, final = e.code, e.read(), e.headers.get("Content-Encoding"), getattr(e, "url", url)
    finally:
        _latest[0] = time.monotonic()
    page = (gzip.decompress(body) if enc == "gzip" else body).decode("utf-8", "replace")
    with gzip.open(os.path.join(raw_value, f"{name_value}.html.gz"), "wt", encoding="utf-8") as f:
        f.write(page)
    with open(os.path.join(raw_value, "pages.jsonl"), "a", encoding="utf-8") as f:
        f.write(json.dumps({"nom": name_value, "url": url, "final": final, "statut": status,
                            "moment": datetime.now().strftime("%Y-%m-%d %H:%M:%S")}, ensure_ascii=False) + "\n")
    if status == 429 or BLOCKAGE.search(final or ""):
        raise Blocked(f"{url}: status {status}, redirected to {final}")
    return page



def to_reread(posts_list, today_date):
    codes = set()
    for p in posts_list:
        c = code_of(p.get("url"))
        if not c or p["etat"] != "publiée":
            continue
        recent = not C.day_value(p.get("date_pub")) or (today_date - C.day_value(p["date_pub"])).days <= T.RECENT_DAYS
        stale = not C.day_value(p.get("date_releve")) or (today_date - C.day_value(p["date_releve"])).days >= T.OLD_DAYS
        if recent or stale:
            codes.add(c)
    return sorted(codes)


def fake_posts(account, raw_value, urls):
    if not urls:
        reels = list(read_reels(read_page(raw_value, "reels")))[:2]
        others = [g["code"] for g in read_profile(read_page(raw_value, "profil"))["grille"] if g["type"] != "clips"][:2]
        urls = [f"{BASE}/reel/{c}/" for c in reels] + [f"{BASE}/p/{c}/" for c in others]
    return [{"projet": "essai", "contenu": f"post-{code_of(u)}", "url": u, "etat": "publiée", "compte_id": account["id"],
             "plateforme": "instagram"} for u in urls if code_of(u)]


SCHEDULE_TOLERANCE = timedelta(minutes=30)


def attach_scheduled(account, trial=False):
    try:
        _kind, ident, token_value = M.target(account["id"])
        media_files = M.get(f"{ident}/media", token_value, fields="permalink,timestamp,media_product_type", limit=50).get("data") or []
    except (M.MetaDown, RuntimeError) as e:
        print(f"{account['id']}: scheduled Reels not linked ({str(e)[:120]})")
        return 0
    posts_list = T.account_posts(account["id"])
    taken = {code_of(p.get("url")) for p in posts_list if p.get("url")}
    free_ones = [(datetime.fromisoformat(m["timestamp"]).astimezone().replace(tzinfo=None), m["permalink"]) for m in media_files
              if m.get("permalink") and code_of(m["permalink"]) not in taken and m.get("timestamp")]
    without_link = [p for p in posts_list if not p.get("url") and p.get("etat") in ("programmée", "publiée") and p.get("date_pub")
                 and p.get("heure_pub")]
    n = 0
    for p in sorted(without_link, key=lambda p: (p["date_pub"], p["heure_pub"])):
        planned = datetime.strptime(f"{p['date_pub']} {p['heure_pub']}", "%Y-%m-%d %H:%M")
        near_ones = sorted((abs(t - planned), t, link) for t, link in free_ones if abs(t - planned) <= SCHEDULE_TOLERANCE)
        if not near_ones:
            continue
        _gap, t, link = near_ones[0]
        free_ones.remove((t, link))
        cmd = ["publication", p["projet"], p["contenu"], "--compte", account["id"], "--url", link, "--etat", "publiée",
               "--date-pub", t.strftime("%Y-%m-%d %H:%M"), "--source", "relevé auto API Graph (Reel programmé sorti)"]
        if trial:
            print("  (dry run) ledger.py " + " ".join(cmd))
        else:
            r = subprocess.run([sys.executable, "-I", os.path.join(HERE, "ledger.py"), *cmd], capture_output=True, text=True)
            if r.returncode:
                print(f"  {p['contenu']}: link not written ({(r.stderr or r.stdout)[-150:].strip()})")
                continue
        print(f"  {p['contenu']}: scheduled Reel now linked to {link}")
        n += 1
    return n



MEDIA_FIELDS = "shortcode,permalink,like_count,comments_count,media_product_type,timestamp"


def read_api(account, raw_value):
    _kind, ig, token_value = M.target(account["id"])
    now_time = datetime.now()
    archive_item = {"compte": account["id"], "handle": handle_of(account), "moment": now_time.strftime("%Y-%m-%d %H:%M"),
               "source": "api", "ig_id": ig, "profil": None, "medias": [], "insights": {}}

    def write():
        with open(os.path.join(raw_value, "meta.json"), "w", encoding="utf-8") as f:
            json.dump(archive_item, f, ensure_ascii=False, indent=1)
    archive_item["profil"] = M.get(ig, token_value, fields="username,followers_count,media_count")
    write()
    page = M.get(f"{ig}/media", token_value, fields=MEDIA_FIELDS, limit=50)
    while True:
        archive_item["medias"] += page.get("data") or []
        rest_part = (page.get("paging") or {}).get("next")
        if not rest_part or len(archive_item["medias"]) >= 500:
            break
        page = M.call_item("GET", "", token_value, url=rest_part)
    write()
    known_ones = {code_of(p.get("url")) for p in T.account_posts(account["id"])}
    for m in archive_item["medias"]:
        if m.get("shortcode") in known_ones:
            try:
                archive_item["insights"][m["id"]] = M.get(f"{m['id']}/insights", token_value, metric="views,shares,saved").get("data")
            except M.MetaDown as e:
                if re.search(r"\b(190|102)\b|OAuth|token", str(e), re.I):
                    raise
                archive_item["insights"][m["id"]] = {"erreur": str(e)[:200]}
            except (RuntimeError, OSError) as e:
                archive_item["insights"][m["id"]] = {"erreur": f"{type(e).__name__} {str(e)[:200]}"}
    write()
    return archive_item


def analyze_api(account, raw_value, posts_list=None):
    meta = json.load(open(os.path.join(raw_value, "meta.json"), encoding="utf-8"))
    pr = meta.get("profil") or {}
    expected_one = ((meta.get("handle") if meta.get("compte") == account["id"] else None) or handle_of(account) or "").lower()
    needs = []
    if meta.get("compte") and meta["compte"] != account["id"]:
        needs.append(f"an archive of this account (this one is from {meta['compte']})")
    if not isinstance(pr.get("followers_count"), int):
        needs.append("an API profile with followers")
    elif expected_one and (pr.get("username") or "").lower() != expected_one:
        needs.append(f"the right account (read @{pr.get('username')}, expected @{expected_one})")
    posts_list = posts_list if posts_list is not None else T.account_posts(account["id"])
    known_ones = {code_of(p["url"]): p for p in posts_list if code_of(p.get("url"))}

    def metric(data, name_value):
        return next(((x.get("values") or [{}])[0].get("value") for x in data if isinstance(data, list) and x.get("name") == name_value), None)
    posts, untracked = [], []
    for m in meta.get("medias") or []:
        c = m.get("shortcode")
        if c not in known_ones:
            if m.get("permalink"):
                untracked.append(m["permalink"])
            continue
        ins = meta.get("insights", {}).get(m["id"])
        ins = ins if isinstance(ins, list) else []
        posts.append({"id": c, "publication": known_ones[c], "vues": metric(ins, "views"), "likes": m.get("like_count"),
                      "commentaires": m.get("comments_count"), "partages": metric(ins, "shares"),
                      "favoris": metric(ins, "saved"), "abonnes": None, "arrondi": False})
    read_items = {x["id"] for x in posts}
    without_insights = sorted(m.get("shortcode") for m in meta.get("medias") or []
                           if isinstance(meta.get("insights", {}).get(m.get("id")), dict))
    missing_ones = sorted(c for c, p in known_ones.items() if c not in read_items and p.get("etat") == "publiée")
    return {"moment": meta.get("moment"), "attendus": None, "arrondi": False, "besoins": needs,
            "compte_lu": pr.get("username"), "prive": False, "reels_illisibles": False, "abonnes": pr.get("followers_count"),
            "likes": None, "nb_posts": pr.get("media_count"), "posts": posts, "absents_api": missing_ones, "sans_insights": without_insights,
            "non_suivis": sorted(untracked)}


def read_via_api(account, trial=False):
    if mismatch(account):
        print(f"{account['id']}: update stopped, needs {mismatch(account)}")
        return False
    M.target(account["id"])
    now_time = datetime.now()
    raw_value = (tempfile.mkdtemp(prefix=f"releve-{account['id']}-") if trial else
            os.path.join(ROOT, "comptes", "releves-bruts", account["id"], f"{now_time:%Y-%m-%d}-api-{now_time:%H%M%S}"))
    os.makedirs(raw_value, exist_ok=True)
    try:
        attach_scheduled(account, trial)
        read_api(account, raw_value)
        res = analyze_api(account, raw_value)
        if res["besoins"]:
            print(f"{account['id']}: update stopped, needs {', '.join(res['besoins'])}")
            return False
        source = f"relevé auto API Graph ({os.path.relpath(raw_value, ROOT) if not trial else 'essai'})"
        n = T.write(account, res, source, trial)
        outside_of = res["absents_api"]
        print(f"{account['id']}: API @{res['compte_lu']} {C.pl(res['abonnes'], 'follower')}, {C.pl(res['nb_posts'], 'post')}; "
              f"{len(res['posts'])} tracked posts updated"
              + (f"; {len(outside_of)} tracked posts not among the account's media (collaboration owned by another account, "
                 f"archived or deleted): {', '.join(outside_of)}" if outside_of else "")
              + f"; {C.pl(len(res['non_suivis']), 'recent post')} missing from the records"
              + (": " + ", ".join(res["non_suivis"]) if res["non_suivis"] else "")
              + (f"; {C.pl(n, 'row')} written" if not trial else " (dry run: nothing written)")
              + (f"; views, shares and saves unreadable for {', '.join(res['sans_insights'])} (see the archive)"
                 if res["sans_insights"] else ""))
        return not res["sans_insights"]
    except M.MetaDown:
        if not trial and not os.path.exists(os.path.join(raw_value, "meta.json")):
            shutil.rmtree(raw_value, ignore_errors=True)
        raise
    except Exception as e:
        if not trial and not os.path.exists(os.path.join(raw_value, "meta.json")):
            shutil.rmtree(raw_value, ignore_errors=True)
        print(f"{account['id']}: update interrupted: {type(e).__name__} {str(e)[-300:]}")
        return False
    finally:
        if trial:
            shutil.rmtree(raw_value, ignore_errors=True)


def take_reading(account, trial=False, fake_one=None):
    handle = handle_of(account)
    if not handle:
        print(f"{account['id']}: no profile link or handle, skipped")
        return False
    if mismatch(account):
        print(f"{account['id']}: update stopped, needs {mismatch(account)}")
        return False
    now_time = datetime.now()
    moment = now_time.strftime("%Y-%m-%d %H:%M")
    without_writing = trial or fake_one is not None
    if without_writing:
        raw_value = tempfile.mkdtemp(prefix=f"releve-{account['id']}-")
    else:
        raw_value = os.path.join(ROOT, "comptes", "releves-bruts", account["id"], f"{moment[:10]}-web-{now_time.strftime('%H%M%S')}")
        os.makedirs(raw_value, exist_ok=True)
    meta = {"compte": account["id"], "handle": handle, "moment": moment}

    def write_meta():
        with open(os.path.join(raw_value, "meta.json"), "w", encoding="utf-8") as f:
            json.dump(meta, f, ensure_ascii=False, indent=1)
    try:
        if fake_one is None:
            attach_scheduled(account, trial)
        posts_list = [] if fake_one is not None else T.account_posts(account["id"])
        meta["attendus"] = to_reread(posts_list, date.today())
        write_meta()
        download(f"{BASE}/{handle}/", raw_value, "profil")
        pr = read_profile(read_page(raw_value, "profil"))
        if pr["username"] and pr["username"].lower() != handle.lower():
            print(f"{account['id']}: update stopped, needs the right account (read @{pr['username']}, expected @{handle})")
            return False
        if pr["erreur"]:
            print(f"{account['id']}: Instagram error page for @{handle} (account not found, renamed, or request refused)")
            return False
        before, when_at = previous_pk(account["id"], raw_value)
        if before and pr["pk"] and before != pr["pk"]:
            print(f"{account['id']}: update stopped, @{handle} is no longer the same Instagram account as at the update of {when_at} "
                  f"(number {before}, today {pr['pk']}): account renamed and its handle taken by another one?")
            return False
        meta["pk"] = pr["pk"]
        write_meta()
        if not pr["prive"]:
            download(f"{BASE}/{handle}/reels/", raw_value, "reels")
        if fake_one is not None:
            posts_list = fake_posts(account, raw_value, fake_one)
            meta.update(attendus=to_reread(posts_list, date.today()), factice={"compte": account, "pubs": posts_list})
            write_meta()
        in_reels, blocked = read_reels(read_page(raw_value, "reels")), None
        for c in ([] if pr["prive"] else meta["attendus"]):
            if c not in in_reels:
                try:
                    download(f"{BASE}/p/{c}/", raw_value, f"post-{c}")
                except Blocked as e:
                    blocked = e
                    break
        res = analyze(account, raw_value, posts_list)
        if res["besoins"]:
            print(f"{account['id']}: update stopped, needs {', '.join(res['besoins'])}")
            return False
        source = f"relevé auto pages publiques ({os.path.relpath(raw_value, ROOT) if not without_writing else 'essai'})"
        n = T.write(account, res, source, without_writing)
        lacking = len(meta["attendus"]) - len(res["posts"])
        without_views = sum(1 for x in res["posts"] if x["vues"] is None)
        print(f"{account['id']}: @{res['compte_lu']} {C.pl(res['abonnes'], 'follower')}, {C.pl(res['nb_posts'], 'post')}"
              + (" (rounded by Instagram)" if res["arrondi"] else "") + ("; private account, posts unreadable" if res["prive"] else "")
              + f"; {len(res['posts'])}/{len(meta['attendus'])} tracked posts updated"
              + (f" ({lacking} not found without a login)" if lacking else "")
              + (f", of which {without_views} without views (" + ("Reels tab unreadable" if res["reels_illisibles"]
                                                      else "photo, carousel or Reel outside the last 12") + ")" if without_views else "")
              + ("; Reels tab unreadable" if res["reels_illisibles"] and not without_views else "")
              + f"; {C.pl(len(res['non_suivis']), 'recent post')} missing from the records"
              + (": " + ", ".join(res["non_suivis"]) if res["non_suivis"] else "")
              + (f"; {C.pl(n, 'row')} written" if not without_writing else " (dry run: nothing written)"))
        if blocked:
            print(f"  reading of the posts interrupted by Instagram: {blocked}")
            raise blocked
        return True
    except Blocked:
        raise
    except Exception as e:
        print(f"{account['id']}: update interrupted: {type(e).__name__} {str(e)[-300:]}")
        return False
    finally:
        if fake_one is not None:
            print(f"  trial archive kept (outside the repo, delete it afterwards): {raw_value}")
        elif trial:
            shutil.rmtree(raw_value, ignore_errors=True)


def fake_account(url):
    h = handle_of({"url": url})
    if not h:
        sys.exit(f"--essai-url : {url} n'est pas un lien de profil Instagram")
    return {"id": f"essai-ig-{h.lower()}", "plateforme": "instagram", "identifiant": f"@{h}", "url": url}


def targeted_accounts(names_list, all_of):
    reg = C.Register(ROOT, collector.number)
    ig = [x for x in reg.accounts_list if x.get("plateforme") == "instagram"]
    if all_of:
        last = {}
        for r in reg.releves:
            if r.get("compte"):
                last[r["compte"]] = max(last.get(r["compte"], ""), r.get("date") or "")
        aimed_ones = [c for c in ig if c.get("statut") not in T.INACTIFS and not C.hidden_flag(c)]
        return sorted(aimed_ones, key=lambda c: last.get(c["id"], ""))
    out = []
    for n in names_list:
        c = reg.per_id.get(n) or next((x for x in ig if C.key_name(x.get("identifiant", "")) == C.key_name(n)
                                       or C.key_name(n) in [C.key_name(a) for a in (x.get("alias") or "").split(";")]), None)
        if not c:
            sys.exit(f"Compte Instagram inconnu : {n}")
        if c.get("plateforme") != "instagram":
            sys.exit(f"{n} n'est pas un compte Instagram")
        out.append(c)
    return out


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("comptes", nargs="*", metavar="account")
    ap.add_argument("--all", dest="tous", action="store_true", help="every Instagram account that is not hidden or stopped")
    ap.add_argument("--dry-run", dest="essai", action="store_true", help="read, write nothing")
    ap.add_argument("--replay", dest="rejouer", metavar="FOLDER")
    ap.add_argument("--test-url", dest="essai_url", nargs="+", metavar="LINK", help="profile link, then post links (optional)")
    a = ap.parse_args(cli.translate(None, {"--tous": "--all", "--essai": "--dry-run", "--rejouer": "--replay",
                                           "--essai-url": "--test-url"}))
    if a.rejouer:
        try:
            meta = json.load(open(os.path.join(a.rejouer, "meta.json"), encoding="utf-8"))
        except (OSError, ValueError):
            meta = {}
        fake_one = meta.get("factice")
        if fake_one and not a.comptes:
            c, posts_list, trial = fake_one["compte"], fake_one["pubs"], True
        else:
            if not a.comptes and meta.get("compte"):
                a.comptes = [meta["compte"]]
            if len(a.comptes) != 1:
                sys.exit("--replay: give one account (or an archive whose meta.json names it)")
            (c,) = targeted_accounts(a.comptes, False)
            posts_list, trial = None, a.essai
        res = (analyze_api if meta.get("source") == "api" else analyze)(c, a.rejouer, posts_list)
        print(json.dumps({k: (v if k != "posts" else [dict(x, publication=x["publication"]["contenu"]) for x in v])
                          for k, v in res.items()}, ensure_ascii=False, indent=1))
        if res["besoins"]:
            sys.exit(f"Nothing written: needs {', '.join(res['besoins'])}")
        folder = os.path.abspath(a.rejouer)
        T.write(c, res, f"relevé rejoué depuis {os.path.relpath(folder, ROOT) if folder.startswith(ROOT + os.sep) else folder}", trial,
                 replay=True)
        V.auto(sys.argv, trial)
        return
    if a.essai_url:
        try:
            ok = take_reading(fake_account(a.essai_url[0]), True, a.essai_url[1:])
        except Blocked as e:
            sys.exit(f"Instagram refuses reading without a login (update stopped): {e}")
        sys.exit(0 if ok else 1)
    if a.tous and not a.essai:
        control_item = config.get("BOARD_OFFLINE_CHECK")   # your command marking accounts the platform took down
        if control_item:
            subprocess.run([os.path.expanduser(x) for x in control_item.split()], timeout=600)
    cs = targeted_accounts(a.comptes, a.tous)
    if not cs:
        print("No Instagram account to check (not hidden, and not stopped, banned, suspended or paused).")
        V.auto(sys.argv, a.essai)
        return
    ok, blocked = 0, None
    for i, c in enumerate(cs):
        try:
            ok += read_via_api(c, a.essai)
            continue
        except M.MetaDown as e:
            print(f"{c['id']}: Meta API unavailable ({str(e)[:150]}), public pages instead")
        if blocked:
            print(f"{c['id']}: not updated, Instagram refused the public pages earlier in this run")
            continue
        try:
            ok += take_reading(c, a.essai)
        except Blocked as e:
            blocked = e
            print(f"{c['id']}: Instagram refuses reading without a login ({e}); update stopped, public pages stopped for the rest of "
                  f"this run (same IP address); accounts with a Meta token still go through the API")
    print(f"{ok}/{len(cs)} accounts updated")
    V.auto(sys.argv, a.essai)
    sys.exit(0 if ok == len(cs) else 1)


former_names.install(__name__)

if __name__ == "__main__":
    main()
