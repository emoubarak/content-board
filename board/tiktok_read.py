#!/usr/bin/env python3
"""Optional module, read only: followers, likes and post figures of TikTok accounts.

The official Display API is tried first (tiktok_api.py). Without it, browser-agents reads the public profile and TikTok
Studio of the account's own logged-in profile (column `profil_agents` of comptes.tsv): no click, no model. TikTok may be
shown in French or in English; the English wording was written without a live English page to check it against. Raw pages are archived under comptes/releves-bruts/ so a changed parser can be replayed.
Figures are written through ledger.py. Nothing is ever posted.
"""
import argparse, json, os, re, shutil, subprocess, sys, tempfile
from datetime import date, datetime, timedelta

ICI = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, ICI)
import browser
import cli
import collect as collecte
import accounts as C
import tiktok_api as A
import autocommit as V

RACINE = collecte.RACINE
ADMIN = browser.ADMIN
INACTIFS = {"arrêté", "banni", "suspendu", "en pause"}
RECENTS_JOURS = 60
ANCIENS_JOURS = 28
ID_POST = re.compile(r"/(?:video|photo)/(\d{15,22})")
POSTS = r"\n(?:Publications|Posts)\s+(\d+)\n"
FIVE_LINES = r"\n([^\n]+)\n([^\n]+)\n([^\n]+)\n([^\n]+)\n([^\n]+)\n"



def lire_jsonl(chemin):
    if not os.path.exists(chemin):
        return []
    out = []
    for l in open(chemin, encoding="utf-8"):
        l = l.strip()
        if l.startswith("{"):
            try:
                out.append(json.loads(l))
            except ValueError:
                pass
    return out


def lire_profil(page):
    t = page.get("text") or ""
    ab = re.search(r"\n([\d.,]+[KkMm]?)\nFollowers\b", t) or re.search(r"\n([\d.,\s]+[KkMm]?)\n(?:abonnés|Abonnés)\b", t)
    li = re.search(r"\n([\d.,]+[KkMm]?)\n(?:J'aime|Likes)\b", t)
    liens = [x.get("u", "") for x in page.get("links") or [] if ID_POST.search(x.get("u", ""))]
    return {"abonnes": collecte.nombre(ab.group(1)) if ab else None, "likes": collecte.nombre(li.group(1)) if li else None,
            "posts_vus": liens, "arrondi": any(re.search(r"[KkMm]$", g.group(1).strip()) for g in (ab, li) if g)}


def lire_studio_liste(page):
    t = page.get("text") or ""
    m = re.search(POSTS, t)
    liens = [x.get("u", "") for x in page.get("links") or [] if ID_POST.search(x.get("u", ""))]
    n = int(m.group(1)) if m else None
    if n == 0 and liens:
        n = None
    elif n == 0 and not liens:
        n = None
    if m is None and C.studio_vide(t, liens):
        n = 0
    return {"nb_posts": n, "posts_vus": liens}


def lire_analytique(page):
    t = page.get("text") or ""
    french = re.search(r"\nPublié le (\d\d)/(\d\d)/(\d{4})" + FIVE_LINES, t)
    m = french or re.search(r"\nPosted on (\d\d)/(\d\d)/(\d{4})" + FIVE_LINES, t)
    if not m:
        return None
    vals = [collecte.nombre(m.group(k)) for k in range(4, 9)]
    if any(v is None for v in vals):
        return None
    arrondi = any(re.search(r"[KkMm]$", m.group(k).strip()) for k in range(4, 9))
    nf = re.search(r"\n(?:Nouveaux followers|New followers)\n([^\n]+)\n", t)
    ident = ID_POST.search(page.get("url") or "") or re.search(r"/analytics/(\d{15,22})", page.get("url") or "")
    # the "set your post to public" banner is only known in French: elsewhere the visibility is left unknown
    public = "définis le statut de ton message sur public" not in t if french else None
    return {"id": ident.group(1) if ident else None, # day/month order is certain in French only
            "date_pub": f"{m.group(3)}-{m.group(2)}-{m.group(1)}" if french else None,
            "vues": vals[0], "likes": vals[1], "commentaires": vals[2], "partages": vals[3], "favoris": vals[4],
            "abonnes": collecte.nombre(nf.group(1)) if nf else None, "arrondi": arrondi, "public": public}


def id_de(url):
    m = ID_POST.search(url or "") or re.search(r"/analytics/(\d{15,22})", url or "")
    return m.group(1) if m else None



A_BLANC = False
LECTURES_ADMIN = (["task", "list"], ["task", "show"], ["task", "log"], ["profile", "list"])


def admin(*args, timeout=600):
    args, entree = list(args), None
    if A_BLANC and not any(args[:len(l)] == l for l in LECTURES_ADMIN):
        raise RuntimeError(f"dry run (--essai): browser-agents call refused (admin {' '.join(map(str, args[:2]))})")
    if args[:2] == ["task", "result"] and len(args) >= 4:
        entree, args[3] = args[3], "-"
    browser.require()
    r = subprocess.run([ADMIN, *args], capture_output=True, text=True, timeout=timeout, input=entree)
    if r.returncode:
        raise RuntimeError(f"admin {' '.join(args[:2])} : {r.stderr.strip()[-400:]}")
    return r.stdout


def lire(task, urls, sortie, *opts):
    if os.path.exists(sortie):
        os.remove(sortie)
    defile = int(opts[opts.index("--scroll") + 1]) if "--scroll" in opts else 0
    admin("read", str(task), *urls, *opts, "--out", sortie, timeout=60 + (25 + 4 * defile) * len(urls))
    return lire_jsonl(sortie)



def pubs_du_compte(compte_id):
    d = collecte.collecter()
    return [p for p in d["publications"] if p.get("compte_id") == compte_id]


def analyser(compte, brut):
    meta = {}
    try:
        meta = json.load(open(os.path.join(brut, "meta.json"), encoding="utf-8"))
    except (OSError, ValueError):
        m = re.match(r"(\d{4}-\d\d-\d\d)", os.path.basename(os.path.normpath(brut)))
        meta = {"moment": m.group(1) if m else None}
    profil = next(iter(lire_jsonl(os.path.join(brut, "profil.jsonl"))), {})
    studio = max(lire_jsonl(os.path.join(brut, "studio.jsonl")), key=lambda p: len(p.get("links") or []), default={})
    besoins = [p.get("needs") for p in (profil, studio) if p.get("needs")]
    neuf = C.studio_vide(studio.get("text"), studio.get("links") or []) and not pubs_du_compte(compte["id"])
    if not studio or studio.get("error") or not (neuf or re.search(POSTS, studio.get("text") or "")):
        besoins.append("the TikTok Studio list (page missing, in error or without \"Publications N\" / \"Posts N\")")
    pr, st = lire_profil(profil), lire_studio_liste(studio)
    handle = (compte.get("identifiant") or "").lstrip("@").lower()
    if handle:
        autres = [u for u in st["posts_vus"] if f"/@{handle}/" not in u.lower()]
        if autres:
            besoins.append(f"the Studio list of @{handle} (link of another account: {autres[0]})")
        st["posts_vus"] = [u for u in st["posts_vus"] if f"/@{handle}/" in u.lower()]
        pr["posts_vus"] = [u for u in pr["posts_vus"] if f"/@{handle}/" in u.lower()]
    posts = [x for x in (lire_analytique(p) for p in lire_jsonl(os.path.join(brut, "analytique.jsonl"))) if x]
    connus = {id_de(p["url"]): p for p in pubs_du_compte(compte["id"]) if id_de(p.get("url"))}
    vus = {id_de(u): u for u in pr["posts_vus"] + st["posts_vus"] if id_de(u)}
    nb = st["nb_posts"]
    nb_liste = len({id_de(u) for u in st["posts_vus"] if id_de(u)})
    complete = nb is not None and nb_liste >= nb and studio.get("scroll_end") == "bas" and not studio.get("scroll_error")
    return {"moment": meta.get("moment"), "attendus": meta.get("attendus"), "arrondi": pr["arrondi"],
            "besoins": besoins, "abonnes": pr["abonnes"], "likes": pr["likes"], "nb_posts": nb,
            "absents": sorted({id_de(u) for u in st["posts_vus"] if id_de(u) and id_de(u) not in connus}) if complete else None,
            "posts": [dict(x, publication=connus.get(x["id"])) for x in posts if connus.get(x["id"])],
            "non_suivis": sorted(u for i, u in vus.items() if i not in connus)}


def etat_lu(x, p):
    if x.get("public") is False and p.get("etat") == "publiée":
        return "privée"
    if x.get("public") is True and p.get("etat") in ("privée", "supprimée"):
        return "publiée"
    return None


def ecrire(compte, res, source, essai, rejeu=False):
    cmds = []
    moment = res.get("moment") or date.today().isoformat()
    jour_releve = moment[:10]
    note = ""
    if res.get("absents") is not None:
        note = "posts absents des registres : " + (" ".join(res["absents"]) if res["absents"] else "aucun")
    du_jour = [r for r in C.lire_tsv(os.path.join(RACINE, "comptes", "releves.tsv"))
               if r.get("compte") == compte["id"] and (r.get("date") or "")[:10] == jour_releve]
    meme = lambda r: all(res[k] is None or collecte.nombre(r.get(col)) == res[k]
                         for k, col in (("abonnes", "abonnes"), ("likes", "likes"), ("nb_posts", "nb_posts"))) \
        and (r.get("note") or "") == note
    recente = max(du_jour, key=lambda r: r.get("date") or "", default=None)
    pareil = any(r.get("date") == moment and meme(r) for r in du_jour) or (recente is not None and meme(recente))
    if any(res[k] is not None for k in ("abonnes", "likes", "nb_posts")) and not pareil:
        c = ["compte", compte["id"], "--date", moment, "--source", source + (f" ; arrondi par {res.get('arrondi_par', 'TikTok')}" if res.get("arrondi") else "")]
        for k, opt in (("abonnes", "--abonnes"), ("likes", "--likes"), ("nb_posts", "--posts")):
            if res[k] is not None:
                c += [opt, str(res[k])]
        if note:
            c += ["--note", note]
        cmds.append(c)
    for x in res["posts"]:
        p = x["publication"]
        etat = None if rejeu or (p.get("date_releve") or "") > jour_releve else etat_lu(x, p)
        if not etat and all(x[k] == p.get(k) for k in ("vues", "likes", "commentaires", "partages", "favoris", "abonnes")) \
                and (p.get("date_releve") or "") >= jour_releve:
            continue
        src = source + (f" ; arrondi par {res.get('arrondi_par', 'TikTok')}" if x.get("arrondi") else "")
        if etat == "privée":
            src += " ; Studio : « définis le statut de ton message sur public » (passé en privé, ou retiré par TikTok)"
        elif etat == "publiée":
            src += " ; Studio : chiffres publics, plus de bannière « statut sur public »"
        c = ["publication", p["projet"], p["contenu"], "--compte", compte["id"], "--source", src, "--date-releve", jour_releve]
        for k in ("vues", "likes", "commentaires", "partages", "favoris", "abonnes"):
            if x[k] is not None:
                c += [f"--{k}", str(x[k])]
        if etat:
            c += ["--etat", etat]
            print(f"  {p['contenu']}: {p.get('etat')} → {etat}")
        cmds.append(c)
    for c in cmds:
        if essai:
            print("  (dry run) ledger.py " + " ".join(c))
        else:
            r = subprocess.run([sys.executable, "-I", os.path.join(ICI, "ledger.py"), *c], capture_output=True, text=True)
            if r.returncode:
                print(f"  refused: ledger.py {' '.join(c[:3])}: {r.stderr.strip()[-300:]}")
    return len(cmds)



def est_api(brut):
    return os.path.exists(os.path.join(brut, "videos.json")) and os.path.exists(os.path.join(brut, "user.json"))


def analyser_api(compte, brut, pubs=None):
    try:
        meta = json.load(open(os.path.join(brut, "meta.json"), encoding="utf-8"))
    except (OSError, ValueError):
        m = re.match(r"(\d{4}-\d\d-\d\d)", os.path.basename(os.path.normpath(brut)))
        meta = {"moment": m.group(1) if m else None}
    user = ((json.load(open(os.path.join(brut, "user.json"), encoding="utf-8")).get("data") or {}).get("user")) or {}
    videos = json.load(open(os.path.join(brut, "videos.json"), encoding="utf-8"))
    pubs = pubs if pubs is not None else pubs_du_compte(compte["id"])
    connus = {id_de(p.get("url")): p for p in pubs if id_de(p.get("url"))}
    handle = (compte.get("identifiant") or "").lstrip("@")
    posts = [{"id": v["id"], "publication": connus[v["id"]], "vues": v.get("view_count"), "likes": v.get("like_count"),
              "commentaires": v.get("comment_count"), "partages": v.get("share_count"), "favoris": None, "abonnes": None,
              "arrondi": False, "public": True} for v in videos if v.get("id") in connus]
    return {"moment": meta.get("moment"), "attendus": meta.get("attendus"), "arrondi": False, "besoins": [],
            "abonnes": user.get("follower_count"), "likes": user.get("likes_count"), "nb_posts": user.get("video_count"),
            "posts": posts, "absents": None,
            "non_suivis": sorted(f"https://www.tiktok.com/@{handle}/video/{v['id']}" for v in videos if v.get("id") not in connus)}


API_SEULEMENT = False
NAVIGATEUR = False
PROFIL_SEUL = False
RECENTS_H = None


def recent(p, heures):
    d = (p.get("date_pub") or "")[:16]
    try:
        quand = datetime.strptime(d, "%Y-%m-%d %H:%M") if len(d) == 16 else datetime.strptime(d[:10], "%Y-%m-%d")
    except ValueError:
        return False
    return (datetime.now() - quand).total_seconds() <= heures * 3600


def relever_api(compte, essai=False):
    if not A.disponible(compte["id"]):
        return None
    r = A.lire(compte)
    maintenant = datetime.now()
    moment = maintenant.strftime("%Y-%m-%d %H:%M")
    brut = tempfile.mkdtemp(prefix=f"releve-{compte['id']}-") if essai else os.path.join(
        RACINE, "comptes", "releves-bruts", compte["id"], f"{moment[:10]}-api-{maintenant.strftime('%H%M%S')}")
    os.makedirs(brut, exist_ok=True)
    try:
        for nom, val in (("user", r["user"]), ("videos", r["videos"])):
            with open(os.path.join(brut, f"{nom}.json"), "w", encoding="utf-8") as f:
                json.dump(val, f, ensure_ascii=False)
        with open(os.path.join(brut, "meta.json"), "w", encoding="utf-8") as f:
            json.dump({"compte": compte["id"], "moment": moment, "passage": "api"}, f, ensure_ascii=False)
        res = analyser_api(compte, brut)
        if RECENTS_H:
            res["posts"] = [x for x in res["posts"] if recent(x["publication"], RECENTS_H)]
        if res["abonnes"] is None and not res["posts"] and not RECENTS_H:
            raise A.ApiIndisponible("empty response (followers and posts not found)")
        source = f"relevé auto API TikTok ({os.path.relpath(brut, RACINE) if not essai else 'essai'})"
        n = ecrire(compte, res, source, essai)
        print(f"{compte['id']}: TikTok API: {C.pl(res['abonnes'], 'follower')}, {C.pl(res['likes'], 'like')}, {C.pl(res['nb_posts'], 'post')}; "
              f"{C.pl(len(res['posts']), 'tracked post')} updated; {C.pl(len(res['non_suivis']), 'public post')} missing from the records"
              + (f"; {C.pl(n, 'row')} written" if not essai else " (dry run: nothing written)"))
        return True
    finally:
        if essai:
            shutil.rmtree(brut, ignore_errors=True)


def relever(compte, essai=False):
    try:
        ok = None if NAVIGATEUR or PROFIL_SEUL else relever_api(compte, essai)
        if ok is not None:
            return ok
    except A.ApiIndisponible as e:
        print(f"{compte['id']}: TikTok API unavailable ({str(e)[:200]})" + ("" if API_SEULEMENT else ", falling back to TikTok Studio through browser-agents"))
        if API_SEULEMENT:
            return False
    except Exception as e:
        print(f"{compte['id']}: TikTok API: update interrupted: {type(e).__name__} {str(e)[-300:]}")
        if API_SEULEMENT:
            return False
    if API_SEULEMENT:
        print(f"{compte['id']}: no API authorization, skipped (--api-seulement)")
        return False
    if not ADMIN:
        print(f"{compte['id']}: {browser.OFF}")
        return False
    handle = (compte.get("identifiant") or "").lstrip("@")
    if not handle or not compte.get("profil_agents"):
        print(f"{compte['id']}: no handle or no browser-agents profile, skipped")
        return False
    if essai:
        print(f"{compte['id']}: dry run: a browser-agents task (profile {compte['profil_agents']}, TikTok Studio) would read "
              f"@{handle}; none created, nothing read")
        return True
    try:
        tache = admin("task", "add", compte["profil_agents"],
                      f"[relevé auto] @{handle} : abonnés, J'aime, posts et chiffres de chaque post suivi (tableau du contenu)",
                      "--sites", "tiktok.com", "--egress", "home", "--quiet").strip().splitlines()[-1].strip()
    except Exception as e:
        print(f"{compte['id']}: browser-agents task could not be created ({str(e)[-200:]})")
        return False
    print(f"{compte['id']}: browser-agents task #{tache}")
    try:
        return _relever(compte, handle, tache, essai)
    except Exception as e:
        msg = f"Update interrupted: {type(e).__name__} {str(e)[-300:]}"
        print("  " + msg)
        try:
            admin("task", "set", tache, "echec", "--detail", msg)
        except Exception:
            pass
        return False


def a_relire(pubs, aujourd_hui):
    ids = set()
    for p in pubs:
        i = id_de(p.get("url"))
        if not i or p["etat"] not in ("publiée", "privée"):
            continue
        recent = not C.jour(p.get("date_pub")) or (aujourd_hui - C.jour(p["date_pub"])).days <= RECENTS_JOURS
        vieux_releve = not C.jour(p.get("date_releve")) or (aujourd_hui - C.jour(p["date_releve"])).days >= ANCIENS_JOURS
        if recent or vieux_releve:
            ids.add(i)
    return sorted(ids)


def _relever(compte, handle, tache, essai):
    moment = datetime.now().strftime("%Y-%m-%d %H:%M")
    if essai:
        brut = tempfile.mkdtemp(prefix=f"releve-{compte['id']}-")
        try:
            return _relever_dans(compte, handle, tache, essai, moment, brut)
        finally:
            shutil.rmtree(brut, ignore_errors=True)
    brut = os.path.join(RACINE, "comptes", "releves-bruts", compte["id"], f"{moment[:10]}-t{tache}")
    os.makedirs(brut, exist_ok=True)
    return _relever_dans(compte, handle, tache, essai, moment, brut)


def _relever_dans(compte, handle, tache, essai, moment, brut):
    lire(tache, [f"https://www.tiktok.com/@{handle}"], os.path.join(brut, "profil.jsonl"), "--links", "/(video|photo)/")
    if PROFIL_SEUL:
        pr = lire_profil(next(iter(lire_jsonl(os.path.join(brut, "profil.jsonl"))), {}))
        ok = pr["abonnes"] is not None
        resume = (f"@{handle}: {C.pl(pr['abonnes'], 'follower')}, {C.pl(pr['likes'], 'like')} on the public profile "
                  "(profile only, nothing recorded)" if ok else f"@{handle}: followers not found on the profile page")
        print("  " + resume)
        admin("task", "result", tache, resume)
        admin("task", "set", tache, "termine" if ok else "echec")
        return ok
    lire(tache, ["https://www.tiktok.com/tiktokstudio/content"], os.path.join(brut, "studio.jsonl"), "--links", "/(video|photo)/",
         "--scroll", "20", "--text-chars", "40000")
    ids = a_relire(pubs_du_compte(compte["id"]), date.today())
    with open(os.path.join(brut, "meta.json"), "w", encoding="utf-8") as f:
        json.dump({"compte": compte["id"], "tache": tache, "moment": moment, "attendus": ids}, f, ensure_ascii=False)
    if ids:
        lire(tache, [f"https://www.tiktok.com/tiktokstudio/analytics/{i}" for i in ids], os.path.join(brut, "analytique.jsonl"),
             "--scroll", "3", "--text-chars", "6000")
    res = analyser(compte, brut)
    source = f"relevé auto browser-agents #{tache} ({os.path.relpath(brut, RACINE) if not essai else 'essai'})"
    if not res["besoins"] and (res["abonnes"] is None or (ids and not res["posts"])
                               or (res["likes"] is None and res["nb_posts"] is None)):
        res["besoins"] = ["a readable page (followers or post numbers not found: TikTok language other than French or English?)"]
    if res["besoins"]:
        msg = f"Update stopped, needs {', '.join(res['besoins'])} (profile {compte['profil_agents']})"
        print("  " + msg)
        admin("task", "set", tache, "echec", "--detail", msg)
        return False
    n = ecrire(compte, res, source, essai)
    resume = (f"@{handle}: {C.pl(res['abonnes'], 'follower')}, {C.pl(res['likes'], 'like')}, {C.pl(res['nb_posts'], 'post')} on TikTok; "
              f"{len(res['posts'])}/{len(ids)} tracked posts updated; {C.pl(len(res['non_suivis']), 'post')} missing from the records"
              + (": " + ", ".join(res["non_suivis"]) if res["non_suivis"] else ""))
    print("  " + resume + (f"; {C.pl(n, 'row')} written" if not essai else " (dry run: nothing written)"))
    admin("task", "result", tache, resume)
    admin("task", "set", tache, "termine")
    return True


def comptes_vises(noms, tous):
    reg = C.Registre(RACINE, collecte.nombre)
    if tous:
        dernier = {}
        for r in reg.releves:
            if r.get("compte"):
                dernier[r["compte"]] = max(dernier.get(r["compte"], ""), r.get("date") or "")
        vises = [c for c in reg.comptes if c.get("plateforme") == "tiktok" and c.get("profil_agents")
                 and c.get("statut") not in INACTIFS and not C.masque(c)]
        return sorted(vises, key=lambda c: dernier.get(c["id"], ""))
    out = []
    tiktok = [x for x in reg.comptes if x.get("plateforme") == "tiktok"]
    for n in noms:
        c = reg.par_id.get(n) or next((x for x in tiktok if C.cle(x.get("identifiant", "")) == C.cle(n)
                                       or C.cle(n) in [C.cle(a) for a in (x.get("alias") or "").split(";")]), None)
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
    global API_SEULEMENT, RECENTS_H, A_BLANC
    API_SEULEMENT, RECENTS_H, A_BLANC = a.api_seulement, a.recents, a.essai
    global NAVIGATEUR, PROFIL_SEUL
    NAVIGATEUR, PROFIL_SEUL = a.navigateur, a.profil_seul
    if a.rejouer:
        (c,) = comptes_vises(a.comptes, False)
        res = (analyser_api if est_api(a.rejouer) else analyser)(c, a.rejouer)
        print(json.dumps({k: (v if k != "posts" else [dict(x, publication=x["publication"]["contenu"]) for x in v])
                          for k, v in res.items()}, ensure_ascii=False, indent=1))
        if not a.essai:
            ecrire(c, res, f"relevé rejoué depuis {os.path.relpath(a.rejouer, RACINE)}", False, rejeu=True)
            V.auto(sys.argv)
        return
    cs = comptes_vises(a.comptes, a.tous)
    if API_SEULEMENT:
        cs = [c for c in cs if A.disponible(c["id"])]
    if not cs:
        sys.exit("No account to check (TikTok, not hidden, with a browser-agents profile, not stopped, banned, suspended or paused).")
    ok = sum(1 for c in cs if relever(c, a.essai))
    print(f"{ok}/{len(cs)} accounts updated")
    V.auto(sys.argv, a.essai)
    sys.exit(0 if ok == len(cs) else 1)


if __name__ == "__main__":
    main()
