#!/usr/bin/env python3
"""Optional module, read only: followers, likes and post figures of TikTok accounts.

The official Display API is tried first (tiktok_api.py). Without it, browsie reads the public profile and TikTok
Studio of the account's own logged-in profile (column `profil_agents` of comptes.tsv): no click, no model. TikTok may be
shown in French or in English; the English wording was written without a live English page to check it against. Raw pages are archived under comptes/releves-bruts/ so a changed parser can be replayed.
Figures are written through ledger.py. Nothing is ever posted.
"""
import argparse, json, os, re, shutil, subprocess, sys, tempfile
from datetime import date, datetime, timedelta

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import browser
import cli
import collect as collector
import accounts as C
import tiktok_api as A
import autocommit as V
import former_names  # noqa: E402

ROOT = collector.ROOT
ADMIN = browser.ADMIN
INACTIFS = {"arrêté", "banni", "suspendu", "en pause"}
RECENT_DAYS = 60
OLD_DAYS = 28
ID_POST = re.compile(r"/(?:video|photo)/(\d{15,22})")
POSTS = r"\n(?:Publications|Posts)\s+(\d+)\n"
FIVE_LINES = r"\n([^\n]+)\n([^\n]+)\n([^\n]+)\n([^\n]+)\n([^\n]+)\n"



def read_jsonl(file_path):
    if not os.path.exists(file_path):
        return []
    out = []
    for l in open(file_path, encoding="utf-8"):
        l = l.strip()
        if l.startswith("{"):
            try:
                out.append(json.loads(l))
            except ValueError:
                pass
    return out


def read_profile(page):
    t = page.get("text") or ""
    ab = re.search(r"\n([\d.,]+[KkMm]?)\nFollowers\b", t) or re.search(r"\n([\d.,\s]+[KkMm]?)\n(?:abonnés|Abonnés)\b", t)
    li = re.search(r"\n([\d.,]+[KkMm]?)\n(?:J'aime|Likes)\b", t)
    links = [x.get("u", "") for x in page.get("links") or [] if ID_POST.search(x.get("u", ""))]
    return {"abonnes": collector.number(ab.group(1)) if ab else None, "likes": collector.number(li.group(1)) if li else None,
            "posts_vus": links, "arrondi": any(re.search(r"[KkMm]$", g.group(1).strip()) for g in (ab, li) if g)}


def read_studio_list(page):
    t = page.get("text") or ""
    m = re.search(POSTS, t)
    links = [x.get("u", "") for x in page.get("links") or [] if ID_POST.search(x.get("u", ""))]
    ids = {id_of(u) for u in links if id_of(u)}
    n = int(m.group(1)) if m else None
    if n == 0:
        n = None
    if m is None and C.studio_empty(t, links):
        n = 0
    elif n is None and ids:
        # accounts with posts do not show the "Publications N" counter: count the listed rows instead
        n = len(ids)
    return {"nb_posts": n, "posts_vus": links}


def read_analytics(page):
    t = page.get("text") or ""
    french = re.search(r"\nPublié le (\d\d)/(\d\d)/(\d{4})" + FIVE_LINES, t)
    m = french or re.search(r"\nPosted on (\d\d)/(\d\d)/(\d{4})" + FIVE_LINES, t)
    if not m:
        return None
    vals = [collector.number(m.group(k)) for k in range(4, 9)]
    if any(v is None for v in vals):
        return None
    rounded = any(re.search(r"[KkMm]$", m.group(k).strip()) for k in range(4, 9))
    nf = re.search(r"\n(?:Nouveaux followers|New followers)\n([^\n]+)\n", t)
    ident = ID_POST.search(page.get("url") or "") or re.search(r"/analytics/(\d{15,22})", page.get("url") or "")
    # the "set your post to public" banner is only known in French: elsewhere the visibility is left unknown
    public = "définis le statut de ton message sur public" not in t if french else None
    return {"id": ident.group(1) if ident else None, # day/month order is certain in French only
            "date_pub": f"{m.group(3)}-{m.group(2)}-{m.group(1)}" if french else None,
            "vues": vals[0], "likes": vals[1], "commentaires": vals[2], "partages": vals[3], "favoris": vals[4],
            "abonnes": collector.number(nf.group(1)) if nf else None, "arrondi": rounded, "public": public}


def id_of(url):
    m = ID_POST.search(url or "") or re.search(r"/analytics/(\d{15,22})", url or "")
    return m.group(1) if m else None



DRY_RUN = False
ADMIN_READS = (["task", "list"], ["task", "show"], ["task", "log"], ["profile", "list"])


def admin(*args, timeout=600):
    args, entry_item = list(args), None
    if DRY_RUN and not any(args[:len(l)] == l for l in ADMIN_READS):
        raise RuntimeError(f"dry run (--essai): browsie call refused (admin {' '.join(map(str, args[:2]))})")
    if args[:2] == ["task", "result"] and len(args) >= 4:
        entry_item, args[3] = args[3], "-"
    browser.require()
    r = subprocess.run([ADMIN, *args], capture_output=True, text=True, timeout=timeout, input=entry_item)
    if r.returncode:
        raise RuntimeError(f"admin {' '.join(args[:2])} : {r.stderr.strip()[-400:]}")
    return r.stdout


def read_it(task, urls, output, *opts):
    if os.path.exists(output):
        os.remove(output)
    scrolled = int(opts[opts.index("--scroll") + 1]) if "--scroll" in opts else 0
    admin("read", str(task), *urls, *opts, "--out", output, timeout=60 + (25 + 4 * scrolled) * len(urls))
    return read_jsonl(output)



def account_posts(account_id_value):
    d = collector.collect_all()
    return [p for p in d["publications"] if p.get("compte_id") == account_id_value]


def analyze(account, raw_value):
    meta = {}
    try:
        meta = json.load(open(os.path.join(raw_value, "meta.json"), encoding="utf-8"))
    except (OSError, ValueError):
        m = re.match(r"(\d{4}-\d\d-\d\d)", os.path.basename(os.path.normpath(raw_value)))
        meta = {"moment": m.group(1) if m else None}
    profile = next(iter(read_jsonl(os.path.join(raw_value, "profil.jsonl"))), {})
    studio = max(read_jsonl(os.path.join(raw_value, "studio.jsonl")), key=lambda p: len(p.get("links") or []), default={})
    needs = [p.get("needs") for p in (profile, studio) if p.get("needs")]
    fresh_one = C.studio_empty(studio.get("text"), studio.get("links") or []) and not account_posts(account["id"])
    studio_rows = [x.get("u", "") for x in studio.get("links") or [] if id_of(x.get("u", ""))]
    if not studio or studio.get("error") or not (fresh_one or re.search(POSTS, studio.get("text") or "") or studio_rows):
        needs.append("the TikTok Studio list (page missing, in error or without posts)")
    pr, st = read_profile(profile), read_studio_list(studio)
    handle = (account.get("identifiant") or "").lstrip("@").lower()
    if handle:
        others = [u for u in st["posts_vus"] if f"/@{handle}/" not in u.lower()]
        if others:
            needs.append(f"the Studio list of @{handle} (link of another account: {others[0]})")
        st["posts_vus"] = [u for u in st["posts_vus"] if f"/@{handle}/" in u.lower()]
        pr["posts_vus"] = [u for u in pr["posts_vus"] if f"/@{handle}/" in u.lower()]
    posts = [x for x in (read_analytics(p) for p in read_jsonl(os.path.join(raw_value, "analytique.jsonl"))) if x]
    known_ones = {id_of(p["url"]): p for p in account_posts(account["id"]) if id_of(p.get("url"))}
    seen = {id_of(u): u for u in pr["posts_vus"] + st["posts_vus"] if id_of(u)}
    nb = st["nb_posts"]
    list_count = len({id_of(u) for u in st["posts_vus"] if id_of(u)})
    complete = nb is not None and list_count >= nb and studio.get("scroll_end") == "bas" and not studio.get("scroll_error")
    return {"moment": meta.get("moment"), "attendus": meta.get("attendus"), "arrondi": pr["arrondi"],
            "besoins": needs, "abonnes": pr["abonnes"], "likes": pr["likes"], "nb_posts": nb,
            "absents": sorted({id_of(u) for u in st["posts_vus"] if id_of(u) and id_of(u) not in known_ones}) if complete else None,
            "posts": [dict(x, publication=known_ones.get(x["id"])) for x in posts if known_ones.get(x["id"])],
            "non_suivis": sorted(u for i, u in seen.items() if i not in known_ones)}


def read_state(x, p):
    if x.get("public") is False and p.get("etat") == "publiée":
        return "privée"
    if x.get("public") is True and p.get("etat") in ("privée", "supprimée"):
        return "publiée"
    return None


def write(account, res, source, trial, replay=False):
    cmds = []
    moment = res.get("moment") or date.today().isoformat()
    reading_day = moment[:10]
    note = ""
    if res.get("absents") is not None:
        note = "posts absents des registres : " + (" ".join(res["absents"]) if res["absents"] else "aucun")
    of_today = [r for r in C.read_tsv(os.path.join(ROOT, "comptes", "releves.tsv"))
               if r.get("compte") == account["id"] and (r.get("date") or "")[:10] == reading_day]
    same = lambda r: all(res[k] is None or collector.number(r.get(col)) == res[k]
                         for k, col in (("abonnes", "abonnes"), ("likes", "likes"), ("nb_posts", "nb_posts"))) \
        and (r.get("note") or "") == note
    latest = max(of_today, key=lambda r: r.get("date") or "", default=None)
    alike = any(r.get("date") == moment and same(r) for r in of_today) or (latest is not None and same(latest))
    if any(res[k] is not None for k in ("abonnes", "likes", "nb_posts")) and not alike:
        c = ["compte", account["id"], "--date", moment, "--source", source + (f" ; arrondi par {res.get('arrondi_par', 'TikTok')}" if res.get("arrondi") else "")]
        for k, opt in (("abonnes", "--abonnes"), ("likes", "--likes"), ("nb_posts", "--posts")):
            if res[k] is not None:
                c += [opt, str(res[k])]
        if note:
            c += ["--note", note]
        cmds.append(c)
    for x in res["posts"]:
        p = x["publication"]
        state = None if replay or (p.get("date_releve") or "") > reading_day else read_state(x, p)
        if not state and all(x[k] == p.get(k) for k in ("vues", "likes", "commentaires", "partages", "favoris", "abonnes")) \
                and (p.get("date_releve") or "") >= reading_day:
            continue
        src = source + (f" ; arrondi par {res.get('arrondi_par', 'TikTok')}" if x.get("arrondi") else "")
        if state == "privée":
            src += " ; Studio : « définis le statut de ton message sur public » (passé en privé, ou retiré par TikTok)"
        elif state == "publiée":
            src += " ; Studio : chiffres publics, plus de bannière « statut sur public »"
        c = ["publication", p["projet"], p["contenu"], "--compte", account["id"], "--source", src, "--date-releve", reading_day]
        for k in ("vues", "likes", "commentaires", "partages", "favoris", "abonnes"):
            if x[k] is not None:
                c += [f"--{k}", str(x[k])]
        if state:
            c += ["--etat", state]
            print(f"  {p['contenu']}: {p.get('etat')} → {state}")
        cmds.append(c)
    for c in cmds:
        if trial:
            print("  (dry run) ledger.py " + " ".join(c))
        else:
            r = subprocess.run([sys.executable, "-I", os.path.join(HERE, "ledger.py"), *c], capture_output=True, text=True)
            if r.returncode:
                print(f"  refused: ledger.py {' '.join(c[:3])}: {r.stderr.strip()[-300:]}")
    return len(cmds)



def is_api(raw_value):
    return os.path.exists(os.path.join(raw_value, "videos.json")) and os.path.exists(os.path.join(raw_value, "user.json"))


def analyze_api(account, raw_value, posts_list=None):
    try:
        meta = json.load(open(os.path.join(raw_value, "meta.json"), encoding="utf-8"))
    except (OSError, ValueError):
        m = re.match(r"(\d{4}-\d\d-\d\d)", os.path.basename(os.path.normpath(raw_value)))
        meta = {"moment": m.group(1) if m else None}
    user = ((json.load(open(os.path.join(raw_value, "user.json"), encoding="utf-8")).get("data") or {}).get("user")) or {}
    videos = json.load(open(os.path.join(raw_value, "videos.json"), encoding="utf-8"))
    posts_list = posts_list if posts_list is not None else account_posts(account["id"])
    known_ones = {id_of(p.get("url")): p for p in posts_list if id_of(p.get("url"))}
    handle = (account.get("identifiant") or "").lstrip("@")
    posts = [{"id": v["id"], "publication": known_ones[v["id"]], "vues": v.get("view_count"), "likes": v.get("like_count"),
              "commentaires": v.get("comment_count"), "partages": v.get("share_count"), "favoris": None, "abonnes": None,
              "arrondi": False, "public": True} for v in videos if v.get("id") in known_ones]
    return {"moment": meta.get("moment"), "attendus": meta.get("attendus"), "arrondi": False, "besoins": [],
            "abonnes": user.get("follower_count"), "likes": user.get("likes_count"), "nb_posts": user.get("video_count"),
            "posts": posts, "absents": None,
            "non_suivis": sorted(f"https://www.tiktok.com/@{handle}/video/{v['id']}" for v in videos if v.get("id") not in known_ones)}


API_ONLY = False
BROWSER = False
PROFILE_ONLY = False
RECENT_HOURS = None


def recent(p, hours):
    d = (p.get("date_pub") or "")[:16]
    try:
        when_at = datetime.strptime(d, "%Y-%m-%d %H:%M") if len(d) == 16 else datetime.strptime(d[:10], "%Y-%m-%d")
    except ValueError:
        return False
    return (datetime.now() - when_at).total_seconds() <= hours * 3600


def read_via_api(account, trial=False):
    if not A.available_flag(account["id"]):
        return None
    r = A.read_it(account)
    now_time = datetime.now()
    moment = now_time.strftime("%Y-%m-%d %H:%M")
    raw_value = tempfile.mkdtemp(prefix=f"releve-{account['id']}-") if trial else os.path.join(
        ROOT, "comptes", "releves-bruts", account["id"], f"{moment[:10]}-api-{now_time.strftime('%H%M%S')}")
    os.makedirs(raw_value, exist_ok=True)
    try:
        for name_value, val in (("user", r["user"]), ("videos", r["videos"])):
            with open(os.path.join(raw_value, f"{name_value}.json"), "w", encoding="utf-8") as f:
                json.dump(val, f, ensure_ascii=False)
        with open(os.path.join(raw_value, "meta.json"), "w", encoding="utf-8") as f:
            json.dump({"compte": account["id"], "moment": moment, "passage": "api"}, f, ensure_ascii=False)
        res = analyze_api(account, raw_value)
        if RECENT_HOURS:
            res["posts"] = [x for x in res["posts"] if recent(x["publication"], RECENT_HOURS)]
        if res["abonnes"] is None and not res["posts"] and not RECENT_HOURS:
            raise A.ApiDown("empty response (followers and posts not found)")
        source = f"relevé auto API TikTok ({os.path.relpath(raw_value, ROOT) if not trial else 'essai'})"
        n = write(account, res, source, trial)
        print(f"{account['id']}: TikTok API: {C.pl(res['abonnes'], 'follower')}, {C.pl(res['likes'], 'like')}, {C.pl(res['nb_posts'], 'post')}; "
              f"{C.pl(len(res['posts']), 'tracked post')} updated; {C.pl(len(res['non_suivis']), 'public post')} missing from the records"
              + (f"; {C.pl(n, 'row')} written" if not trial else " (dry run: nothing written)"))
        return True
    finally:
        if trial:
            shutil.rmtree(raw_value, ignore_errors=True)


def take_reading(account, trial=False):
    try:
        ok = None if BROWSER or PROFILE_ONLY else read_via_api(account, trial)
        if ok is not None:
            return ok
    except A.ApiDown as e:
        print(f"{account['id']}: TikTok API unavailable ({str(e)[:200]})" + ("" if API_ONLY else ", falling back to TikTok Studio through browsie"))
        if API_ONLY:
            return False
    except Exception as e:
        print(f"{account['id']}: TikTok API: update interrupted: {type(e).__name__} {str(e)[-300:]}")
        if API_ONLY:
            return False
    if API_ONLY:
        print(f"{account['id']}: no API authorization, skipped (--api-seulement)")
        return False
    if not ADMIN:
        print(f"{account['id']}: {browser.OFF}")
        return False
    handle = (account.get("identifiant") or "").lstrip("@")
    if not handle or not account.get("profil_agents"):
        print(f"{account['id']}: no handle or no browsie profile, skipped")
        return False
    if trial:
        print(f"{account['id']}: dry run: a browsie task (profile {account['profil_agents']}, TikTok Studio) would read "
              f"@{handle}; none created, nothing read")
        return True
    try:
        task_item = admin("task", "add", account["profil_agents"],
                      f"[relevé auto] @{handle} : abonnés, J'aime, posts et chiffres de chaque post suivi (tableau du contenu)",
                      "--sites", "tiktok.com", "--egress", "home", "--quiet").strip().splitlines()[-1].strip()
    except Exception as e:
        print(f"{account['id']}: browsie task could not be created ({str(e)[-200:]})")
        return False
    print(f"{account['id']}: browsie task #{task_item}")
    try:
        return _read_figures(account, handle, task_item, trial)
    except Exception as e:
        msg = f"Update interrupted: {type(e).__name__} {str(e)[-300:]}"
        print("  " + msg)
        try:
            admin("task", "set", task_item, "echec", "--detail", msg)
        except Exception:
            pass
        return False


def to_reread(posts_list, today_date):
    ids = set()
    for p in posts_list:
        i = id_of(p.get("url"))
        if not i or p["etat"] not in ("publiée", "privée"):
            continue
        recent = not C.day_value(p.get("date_pub")) or (today_date - C.day_value(p["date_pub"])).days <= RECENT_DAYS
        stale_reading = not C.day_value(p.get("date_releve")) or (today_date - C.day_value(p["date_releve"])).days >= OLD_DAYS
        if recent or stale_reading:
            ids.add(i)
    return sorted(ids)


def _read_figures(account, handle, task_item, trial):
    moment = datetime.now().strftime("%Y-%m-%d %H:%M")
    if trial:
        raw_value = tempfile.mkdtemp(prefix=f"releve-{account['id']}-")
        try:
            return _read_in(account, handle, task_item, trial, moment, raw_value)
        finally:
            shutil.rmtree(raw_value, ignore_errors=True)
    raw_value = os.path.join(ROOT, "comptes", "releves-bruts", account["id"], f"{moment[:10]}-t{task_item}")
    os.makedirs(raw_value, exist_ok=True)
    return _read_in(account, handle, task_item, trial, moment, raw_value)


def _read_in(account, handle, task_item, trial, moment, raw_value):
    read_it(task_item, [f"https://www.tiktok.com/@{handle}"], os.path.join(raw_value, "profil.jsonl"), "--links", "/(video|photo)/")
    if PROFILE_ONLY:
        pr = read_profile(next(iter(read_jsonl(os.path.join(raw_value, "profil.jsonl"))), {}))
        ok = pr["abonnes"] is not None
        resume_text = (f"@{handle}: {C.pl(pr['abonnes'], 'follower')}, {C.pl(pr['likes'], 'like')} on the public profile "
                  "(profile only, nothing recorded)" if ok else f"@{handle}: followers not found on the profile page")
        print("  " + resume_text)
        admin("task", "result", task_item, resume_text)
        admin("task", "set", task_item, "termine" if ok else "echec")
        return ok
    read_it(task_item, ["https://www.tiktok.com/tiktokstudio/content"], os.path.join(raw_value, "studio.jsonl"), "--links", "/(video|photo)/",
         "--scroll", "20", "--text-chars", "40000")
    ids = to_reread(account_posts(account["id"]), date.today())
    with open(os.path.join(raw_value, "meta.json"), "w", encoding="utf-8") as f:
        json.dump({"compte": account["id"], "tache": task_item, "moment": moment, "attendus": ids}, f, ensure_ascii=False)
    if ids:
        read_it(task_item, [f"https://www.tiktok.com/tiktokstudio/analytics/{i}" for i in ids], os.path.join(raw_value, "analytique.jsonl"),
             "--scroll", "3", "--text-chars", "6000")
    res = analyze(account, raw_value)
    source = f"relevé auto browsie #{task_item} ({os.path.relpath(raw_value, ROOT) if not trial else 'essai'})"
    if not res["besoins"] and (res["abonnes"] is None or (ids and not res["posts"])
                               or (res["likes"] is None and res["nb_posts"] is None)):
        res["besoins"] = ["a readable page (followers or post numbers not found: TikTok language other than French or English?)"]
    if res["besoins"]:
        msg = f"Update stopped, needs {', '.join(res['besoins'])} (profile {account['profil_agents']})"
        print("  " + msg)
        admin("task", "set", task_item, "echec", "--detail", msg)
        return False
    n = write(account, res, source, trial)
    resume_text = (f"@{handle}: {C.pl(res['abonnes'], 'follower')}, {C.pl(res['likes'], 'like')}, {C.pl(res['nb_posts'], 'post')} on TikTok; "
              f"{len(res['posts'])}/{len(ids)} tracked posts updated; {C.pl(len(res['non_suivis']), 'post')} missing from the records"
              + (": " + ", ".join(res["non_suivis"]) if res["non_suivis"] else ""))
    print("  " + resume_text + (f"; {C.pl(n, 'row')} written" if not trial else " (dry run: nothing written)"))
    admin("task", "result", task_item, resume_text)
    admin("task", "set", task_item, "termine")
    return True


def targeted_accounts(names_list, all_of):
    reg = C.Register(ROOT, collector.number)
    if all_of:
        last = {}
        for r in reg.releves:
            if r.get("compte"):
                last[r["compte"]] = max(last.get(r["compte"], ""), r.get("date") or "")
        aimed_ones = [c for c in reg.accounts_list if c.get("plateforme") == "tiktok" and c.get("profil_agents")
                 and c.get("statut") not in INACTIFS and not C.hidden_flag(c)]
        return sorted(aimed_ones, key=lambda c: last.get(c["id"], ""))
    out = []
    tiktok = [x for x in reg.accounts_list if x.get("plateforme") == "tiktok"]
    for n in names_list:
        c = reg.per_id.get(n) or next((x for x in tiktok if C.key_name(x.get("identifiant", "")) == C.key_name(n)
                                       or C.key_name(n) in [C.key_name(a) for a in (x.get("alias") or "").split(";")]), None)
        if not c:
            sys.exit(f"Unknown account: {n}")
        if c.get("plateforme") != "tiktok":
            sys.exit(f"{n} is not a TikTok account")
        out.append(c)
    return out


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("comptes", nargs="*", metavar="account", help="id, @handle or former name")
    ap.add_argument("--all", dest="tous", action="store_true", help="every TikTok account that is not hidden or stopped")
    ap.add_argument("--dry-run", dest="essai", action="store_true", help="official API only: nothing written, no browser task")
    ap.add_argument("--replay", dest="rejouer", metavar="FOLDER", help="read an archived pass again, no browser")
    ap.add_argument("--api-only", dest="api_seulement", action="store_true", help="never fall back to the browser")
    ap.add_argument("--browser-only", dest="navigateur", action="store_true", help="skip the official API")
    ap.add_argument("--profile-only", dest="profil_seul", action="store_true",
                    help="browser: load the public profile once (followers, likes), nothing else")
    ap.add_argument("--recent", dest="recents", type=float, metavar="HOURS", help="only posts published less than HOURS ago")
    a = ap.parse_args(cli.translate(None, {"--tous": "--all", "--essai": "--dry-run", "--rejouer": "--replay",
                                           "--api-seulement": "--api-only", "--recents": "--recent"}))
    global API_ONLY, RECENT_HOURS, DRY_RUN
    API_ONLY, RECENT_HOURS, DRY_RUN = a.api_seulement, a.recents, a.essai
    global BROWSER, PROFILE_ONLY
    BROWSER, PROFILE_ONLY = a.navigateur, a.profil_seul
    if a.rejouer:
        (c,) = targeted_accounts(a.comptes, False)
        res = (analyze_api if is_api(a.rejouer) else analyze)(c, a.rejouer)
        print(json.dumps({k: (v if k != "posts" else [dict(x, publication=x["publication"]["contenu"]) for x in v])
                          for k, v in res.items()}, ensure_ascii=False, indent=1))
        if not a.essai:
            write(c, res, f"relevé rejoué depuis {os.path.relpath(a.rejouer, ROOT)}", False, replay=True)
            V.auto(sys.argv)
        return
    cs = targeted_accounts(a.comptes, a.tous)
    if API_ONLY:
        cs = [c for c in cs if A.available_flag(c["id"])]
    if not cs:
        sys.exit("No account to check (TikTok, not hidden, with a browsie profile, not stopped, banned, suspended or paused).")
    ok = sum(1 for c in cs if take_reading(c, a.essai))
    print(f"{ok}/{len(cs)} accounts updated")
    V.auto(sys.argv, a.essai)
    sys.exit(0 if ok == len(cs) else 1)


former_names.install(__name__)

if __name__ == "__main__":
    main()
