#!/usr/bin/env python3
"""Optional module, read only: followers and post figures of Instagram accounts, through the Graph API (meta_api.py) and
otherwise from the public pages, with no login. It stops as soon as Instagram refuses that. Nothing is ever posted.

    python3 board/instagram_read.py <account> ...  |  --all  [--dry-run]  |  --replay <folder> <account>
"""
import argparse, gzip, html, json, os, random, re, shutil, subprocess, sys, tempfile, time, urllib.error, urllib.request
from datetime import date, datetime, timedelta

ICI = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, ICI)
import cli
import config
import collect as collecte
import accounts as C
import tiktok_read as T
import meta_api as M
import autocommit as V

RACINE = collecte.RACINE
BASE = "https://www.instagram.com"
ENTETES = {
    "User-Agent": "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/130.0.0.0 Safari/537.36",
    "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
    "Accept-Language": "en-US,en;q=0.9", "Accept-Encoding": "gzip", "Upgrade-Insecure-Requests": "1",
    "Sec-Fetch-Mode": "navigate", "Sec-Fetch-Dest": "document", "Sec-Fetch-Site": "none", "Sec-Fetch-User": "?1",
}
PAUSE_S = (6, 11)
ID_IG = re.compile(r"instagram\.com/(?!share/)(?:[\w.]+/)?(?:p|reels?|tv)/(?!audio/)([\w-]+)")
HANDLE_IG = re.compile(r"instagram\.com/([\w.]+)/?(?:reels/?)?(?:$|[?#])")
BLOCAGE = re.compile(r"instagram\.com/(?:accounts/login|challenge|accounts/suspended)(?:[/?#]|$)")
NON_PROFILS = {"p", "reel", "reels", "tv", "stories", "explore", "accounts", "share", "direct"}
ALPHABET = "ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789-_"


class Bloque(Exception):
    pass


def code_de(url):
    m = ID_IG.search(url or "")
    if not m:
        return None
    c = m.group(1)
    return c[:-28] if len(c) > 28 else c


def code_de_pk(pk):
    n, s = int(pk), ""
    while n:
        n, r = divmod(n, 64)
        s = ALPHABET[r] + s
    return s


def handle_du_lien(compte):
    m = HANDLE_IG.search(compte.get("url") or "")
    return m.group(1) if m and m.group(1).lower() not in NON_PROFILS else None


def handle_de(compte):
    return handle_du_lien(compte) or (compte.get("identifiant") or "").lstrip("@").strip() or None


def discordance(compte):
    lien, ident = handle_du_lien(compte), (compte.get("identifiant") or "").lstrip("@").strip()
    if lien and ident and lien.lower() != ident.lower():
        return (f"a link and a handle that match (link @{lien}, handle @{ident}: ledger.py modifier {compte['id']} "
                f"--url https://www.instagram.com/<the right handle>/ --identifiant @<the right handle>)")
    return None


def pk_precedent(compte_id, brut):
    dossier = os.path.join(RACINE, "comptes", "releves-bruts", compte_id)
    for d in sorted(os.listdir(dossier), reverse=True) if os.path.isdir(dossier) else []:
        if os.path.abspath(os.path.join(dossier, d)) == os.path.abspath(brut):
            continue
        try:
            m = json.load(open(os.path.join(dossier, d, "meta.json"), encoding="utf-8"))
        except (OSError, ValueError):
            continue
        if m.get("pk"):
            return m["pk"], m.get("moment") or d
    return None, None



def lire_page(brut, nom):
    try:
        with gzip.open(os.path.join(brut, f"{nom}.html.gz"), "rt", encoding="utf-8") as f:
            return f.read()
    except OSError:
        return None


def prefetch(page):
    out = {}

    def chercher(o):
        if isinstance(o, list):
            if len(o) >= 4 and o[0] == "RelayPrefetchedStreamCache" and isinstance(o[3], list) and len(o[3]) >= 2:
                yield o[3]
            for x in o:
                yield from chercher(x)
        elif isinstance(o, dict):
            for v in o.values():
                yield from chercher(v)
    for bloc in re.findall(r'<script type="application/json"[^>]*data-sjs>(.*?)</script>', page or "", re.S):
        try:
            d = json.loads(bloc)
        except ValueError:
            continue
        for nom, r in chercher(d):
            res = (r.get("__bbox") or {}).get("result") if isinstance(r, dict) else None
            if isinstance(res, dict) and isinstance(res.get("data"), dict):
                out[re.sub(r"^adp_|RelayPreloader_.*$", "", str(nom))] = res["data"]
    return out


def objets(o, test):
    if isinstance(o, dict):
        if test(o):
            yield o
        for v in o.values():
            yield from objets(v, test)
    elif isinstance(o, list):
        for v in o:
            yield from objets(v, test)


def page_erreur(page):
    return bool(page) and '"pageID":"httpErrorPage"' in page


def lire_profil(page):
    pre = prefetch(page)
    u = next(objets(pre, lambda d: "follower_count" in d and "username" in d), {})
    og = re.search(r'<meta property="og:description" content="([^"]*)"', page or "")
    og = html.unescape(og.group(1)) if og else ""
    m = re.search(r"(\d[\d.,\s\u00a0\u202f]*?[KkMm]?)\s+(?:Posts?|publications?)\b", og)
    grille = [n for c in objets(pre, lambda d: isinstance(d.get("edges"), list) and d is not u) for n in
              (e.get("node") for e in c["edges"] if isinstance(e, dict)) if isinstance(n, dict) and n.get("pk")]
    return {"username": u.get("username"), "pk": str(u["pk"]) if u.get("pk") else None, "prive": u.get("is_private"),
            "a_des_reels": u.get("has_any_clips"),
            "abonnes": u.get("follower_count") if isinstance(u.get("follower_count"), int) else None,
            "nb_posts": collecte.nombre(m.group(1)) if m else None,
            "arrondi": bool(m and re.search(r"[KkMm]$", m.group(1).strip())),
            "grille": [{"code": n.get("code") or code_de_pk(n["pk"]), "type": n.get("product_type"),
                        "auteur": (n.get("user") or {}).get("username")} for n in grille],
            "erreur": page_erreur(page) or not pre}


def lire_reels(page):
    out = {}
    for n in objets(prefetch(page), lambda d: "play_count" in d and (d.get("code") or d.get("pk"))):
        cache = bool(n.get("like_and_view_counts_disabled"))
        code = n.get("code") or code_de_pk(n["pk"])
        out[code] = {"code": code, "vues": None if cache else n.get("play_count"), "likes": None if cache else n.get("like_count"),
                     "commentaires": n.get("comment_count")}
    return out


def lire_post(page):
    m = next(objets(prefetch(page), lambda d: isinstance(d.get("xig_polaris_media"), dict)), None)
    p = (m or {}).get("xig_polaris_media", {}).get("if_not_gated_logged_out")
    if not isinstance(p, dict) or not p.get("code"):
        return None
    cache = bool(p.get("like_and_view_counts_disabled"))
    u = p.get("user") or {}
    auteurs = [u] + [c for c in p.get("coauthor_producers") or [] if isinstance(c, dict)]
    return {"code": p["code"], "auteurs": {str(a.get("pk")) for a in auteurs if a.get("pk")}
                                          | {str(a.get("username")).lower() for a in auteurs if a.get("username")},
            "date_pub": datetime.fromtimestamp(p["taken_at"]).strftime("%Y-%m-%d %H:%M") if p.get("taken_at") else None,
            "vues": None, "likes": None if cache else p.get("like_count"), "commentaires": p.get("comment_count")}


def analyser(compte, brut, pubs=None):
    try:
        meta = json.load(open(os.path.join(brut, "meta.json"), encoding="utf-8"))
    except (OSError, ValueError):
        m = re.match(r"(\d{4}-\d\d-\d\d)(?:-web-(\d\d)(\d\d))?", os.path.basename(os.path.normpath(brut)))
        meta = {"moment": (m.group(1) + (f" {m.group(2)}:{m.group(3)}" if m.group(2) else "")) if m else None}
    autre = meta.get("compte") and meta["compte"] != compte["id"]
    attendu = ((meta.get("handle") if not autre else None) or handle_de(compte) or "").lower()
    pr = lire_profil(lire_page(brut, "profil"))
    page_reels = lire_page(brut, "reels")
    reels = lire_reels(page_reels)
    reels_illisibles = not pr["prive"] and (page_erreur(page_reels) or (not reels and pr["a_des_reels"] is not False))
    besoins = [f"an archive of this account (this one is from {meta['compte']})"] if autre else []
    if discordance(compte) and not autre:
        besoins.append(discordance(compte))
    if pr["username"] is None or pr["abonnes"] is None:
        besoins.append("a readable profile page (Instagram error page: account not found, renamed, or request "
                       "refused)" if pr["erreur"] else "a readable profile page (followers not found in its data)")
    elif attendu and pr["username"].lower() != attendu:
        besoins.append(f"the right account (read @{pr['username']}, expected @{attendu})")
    pubs = pubs if pubs is not None else T.pubs_du_compte(compte["id"])
    connus = {code_de(p["url"]): p for p in pubs if code_de(p.get("url"))}
    lus = dict(reels)
    for f in sorted(os.listdir(brut)):
        if f.startswith("post-") and f.endswith(".html.gz"):
            x = lire_post(lire_page(brut, f[:-len(".html.gz")]))
            if x and x["code"] not in lus and (not pr["pk"] or {pr["pk"], (pr["username"] or "").lower()} & x["auteurs"]):
                lus[x["code"]] = x
    attendus = meta.get("attendus")
    posts = [{"id": c, "publication": connus[c], "vues": x["vues"], "likes": x["likes"], "commentaires": x["commentaires"],
              "partages": None, "favoris": None, "abonnes": None, "arrondi": False} for c, x in lus.items()
             if c in connus and (attendus is None or c in attendus)]
    a_autrui = {g["code"] for g in pr["grille"] if g["auteur"] and pr["username"] and g["auteur"].lower() != pr["username"].lower()}
    vus = {g["code"]: g["type"] for g in pr["grille"]} | {c: "clips" for c in reels}
    return {"moment": meta.get("moment"), "attendus": attendus, "arrondi": pr["arrondi"],
            "arrondi_par": "Instagram (nombre de publications)", "besoins": besoins, "compte_lu": pr["username"],
            "pk": pr["pk"], "prive": pr["prive"], "reels_illisibles": reels_illisibles, "abonnes": pr["abonnes"],
            "likes": None, "nb_posts": pr["nb_posts"], "posts": posts,
            "non_suivis": sorted(f"{BASE}/{'reel' if t == 'clips' else 'p'}/{c}/" for c, t in vus.items()
                                 if c not in connus and c not in a_autrui)}



_derniere = [0.0]


def telecharger(url, brut, nom):
    attente = _derniere[0] + random.uniform(*PAUSE_S) - time.monotonic()
    if attente > 0:
        time.sleep(attente)
    try:
        r = urllib.request.urlopen(urllib.request.Request(url, headers=ENTETES), timeout=45)
        statut, corps, enc, final = r.status, r.read(), r.headers.get("Content-Encoding"), r.url
    except urllib.error.HTTPError as e:
        statut, corps, enc, final = e.code, e.read(), e.headers.get("Content-Encoding"), getattr(e, "url", url)
    finally:
        _derniere[0] = time.monotonic()
    page = (gzip.decompress(corps) if enc == "gzip" else corps).decode("utf-8", "replace")
    with gzip.open(os.path.join(brut, f"{nom}.html.gz"), "wt", encoding="utf-8") as f:
        f.write(page)
    with open(os.path.join(brut, "pages.jsonl"), "a", encoding="utf-8") as f:
        f.write(json.dumps({"nom": nom, "url": url, "final": final, "statut": statut,
                            "moment": datetime.now().strftime("%Y-%m-%d %H:%M:%S")}, ensure_ascii=False) + "\n")
    if statut == 429 or BLOCAGE.search(final or ""):
        raise Bloque(f"{url}: status {statut}, redirected to {final}")
    return page



def a_relire(pubs, aujourd_hui):
    codes = set()
    for p in pubs:
        c = code_de(p.get("url"))
        if not c or p["etat"] != "publiée":
            continue
        recent = not C.jour(p.get("date_pub")) or (aujourd_hui - C.jour(p["date_pub"])).days <= T.RECENTS_JOURS
        vieux = not C.jour(p.get("date_releve")) or (aujourd_hui - C.jour(p["date_releve"])).days >= T.ANCIENS_JOURS
        if recent or vieux:
            codes.add(c)
    return sorted(codes)


def faux_posts(compte, brut, urls):
    if not urls:
        reels = list(lire_reels(lire_page(brut, "reels")))[:2]
        autres = [g["code"] for g in lire_profil(lire_page(brut, "profil"))["grille"] if g["type"] != "clips"][:2]
        urls = [f"{BASE}/reel/{c}/" for c in reels] + [f"{BASE}/p/{c}/" for c in autres]
    return [{"projet": "essai", "contenu": f"post-{code_de(u)}", "url": u, "etat": "publiée", "compte_id": compte["id"],
             "plateforme": "instagram"} for u in urls if code_de(u)]


TOLERANCE_PROGRAMME = timedelta(minutes=30)


def rattacher_programmes(compte, essai=False):
    try:
        _sorte, ident, jeton = M.cible(compte["id"])
        medias = M.get(f"{ident}/media", jeton, fields="permalink,timestamp,media_product_type", limit=50).get("data") or []
    except (M.MetaIndisponible, RuntimeError) as e:
        print(f"{compte['id']}: scheduled Reels not linked ({str(e)[:120]})")
        return 0
    pubs = T.pubs_du_compte(compte["id"])
    pris = {code_de(p.get("url")) for p in pubs if p.get("url")}
    libres = [(datetime.fromisoformat(m["timestamp"]).astimezone().replace(tzinfo=None), m["permalink"]) for m in medias
              if m.get("permalink") and code_de(m["permalink"]) not in pris and m.get("timestamp")]
    sans_lien = [p for p in pubs if not p.get("url") and p.get("etat") in ("programmée", "publiée") and p.get("date_pub")
                 and p.get("heure_pub")]
    n = 0
    for p in sorted(sans_lien, key=lambda p: (p["date_pub"], p["heure_pub"])):
        prevu = datetime.strptime(f"{p['date_pub']} {p['heure_pub']}", "%Y-%m-%d %H:%M")
        proches = sorted((abs(t - prevu), t, lien) for t, lien in libres if abs(t - prevu) <= TOLERANCE_PROGRAMME)
        if not proches:
            continue
        _ecart, t, lien = proches[0]
        libres.remove((t, lien))
        cmd = ["publication", p["projet"], p["contenu"], "--compte", compte["id"], "--url", lien, "--etat", "publiée",
               "--date-pub", t.strftime("%Y-%m-%d %H:%M"), "--source", "relevé auto API Graph (Reel programmé sorti)"]
        if essai:
            print("  (dry run) ledger.py " + " ".join(cmd))
        else:
            r = subprocess.run([sys.executable, "-I", os.path.join(ICI, "ledger.py"), *cmd], capture_output=True, text=True)
            if r.returncode:
                print(f"  {p['contenu']}: link not written ({(r.stderr or r.stdout)[-150:].strip()})")
                continue
        print(f"  {p['contenu']}: scheduled Reel now linked to {lien}")
        n += 1
    return n



CHAMPS_MEDIA = "shortcode,permalink,like_count,comments_count,media_product_type,timestamp"


def lire_api(compte, brut):
    _sorte, ig, jeton = M.cible(compte["id"])
    maintenant = datetime.now()
    archive = {"compte": compte["id"], "handle": handle_de(compte), "moment": maintenant.strftime("%Y-%m-%d %H:%M"),
               "source": "api", "ig_id": ig, "profil": None, "medias": [], "insights": {}}

    def ecrire():
        with open(os.path.join(brut, "meta.json"), "w", encoding="utf-8") as f:
            json.dump(archive, f, ensure_ascii=False, indent=1)
    archive["profil"] = M.get(ig, jeton, fields="username,followers_count,media_count")
    ecrire()
    page = M.get(f"{ig}/media", jeton, fields=CHAMPS_MEDIA, limit=50)
    while True:
        archive["medias"] += page.get("data") or []
        suite = (page.get("paging") or {}).get("next")
        if not suite or len(archive["medias"]) >= 500:
            break
        page = M.appel("GET", "", jeton, url=suite)
    ecrire()
    connus = {code_de(p.get("url")) for p in T.pubs_du_compte(compte["id"])}
    for m in archive["medias"]:
        if m.get("shortcode") in connus:
            try:
                archive["insights"][m["id"]] = M.get(f"{m['id']}/insights", jeton, metric="views,shares,saved").get("data")
            except M.MetaIndisponible as e:
                if re.search(r"\b(190|102)\b|OAuth|token", str(e), re.I):
                    raise
                archive["insights"][m["id"]] = {"erreur": str(e)[:200]}
            except (RuntimeError, OSError) as e:
                archive["insights"][m["id"]] = {"erreur": f"{type(e).__name__} {str(e)[:200]}"}
    ecrire()
    return archive


def analyser_api(compte, brut, pubs=None):
    meta = json.load(open(os.path.join(brut, "meta.json"), encoding="utf-8"))
    pr = meta.get("profil") or {}
    attendu = ((meta.get("handle") if meta.get("compte") == compte["id"] else None) or handle_de(compte) or "").lower()
    besoins = []
    if meta.get("compte") and meta["compte"] != compte["id"]:
        besoins.append(f"an archive of this account (this one is from {meta['compte']})")
    if not isinstance(pr.get("followers_count"), int):
        besoins.append("an API profile with followers")
    elif attendu and (pr.get("username") or "").lower() != attendu:
        besoins.append(f"the right account (read @{pr.get('username')}, expected @{attendu})")
    pubs = pubs if pubs is not None else T.pubs_du_compte(compte["id"])
    connus = {code_de(p["url"]): p for p in pubs if code_de(p.get("url"))}

    def metrique(data, nom):
        return next(((x.get("values") or [{}])[0].get("value") for x in data if isinstance(data, list) and x.get("name") == nom), None)
    posts, non_suivis = [], []
    for m in meta.get("medias") or []:
        c = m.get("shortcode")
        if c not in connus:
            if m.get("permalink"):
                non_suivis.append(m["permalink"])
            continue
        ins = meta.get("insights", {}).get(m["id"])
        ins = ins if isinstance(ins, list) else []
        posts.append({"id": c, "publication": connus[c], "vues": metrique(ins, "views"), "likes": m.get("like_count"),
                      "commentaires": m.get("comments_count"), "partages": metrique(ins, "shares"),
                      "favoris": metrique(ins, "saved"), "abonnes": None, "arrondi": False})
    lus = {x["id"] for x in posts}
    sans_insights = sorted(m.get("shortcode") for m in meta.get("medias") or []
                           if isinstance(meta.get("insights", {}).get(m.get("id")), dict))
    absents = sorted(c for c, p in connus.items() if c not in lus and p.get("etat") == "publiée")
    return {"moment": meta.get("moment"), "attendus": None, "arrondi": False, "besoins": besoins,
            "compte_lu": pr.get("username"), "prive": False, "reels_illisibles": False, "abonnes": pr.get("followers_count"),
            "likes": None, "nb_posts": pr.get("media_count"), "posts": posts, "absents_api": absents, "sans_insights": sans_insights,
            "non_suivis": sorted(non_suivis)}


def relever_api(compte, essai=False):
    if discordance(compte):
        print(f"{compte['id']}: update stopped, needs {discordance(compte)}")
        return False
    M.cible(compte["id"])
    maintenant = datetime.now()
    brut = (tempfile.mkdtemp(prefix=f"releve-{compte['id']}-") if essai else
            os.path.join(RACINE, "comptes", "releves-bruts", compte["id"], f"{maintenant:%Y-%m-%d}-api-{maintenant:%H%M%S}"))
    os.makedirs(brut, exist_ok=True)
    try:
        rattacher_programmes(compte, essai)
        lire_api(compte, brut)
        res = analyser_api(compte, brut)
        if res["besoins"]:
            print(f"{compte['id']}: update stopped, needs {', '.join(res['besoins'])}")
            return False
        source = f"relevé auto API Graph ({os.path.relpath(brut, RACINE) if not essai else 'essai'})"
        n = T.ecrire(compte, res, source, essai)
        hors = res["absents_api"]
        print(f"{compte['id']}: API @{res['compte_lu']} {C.pl(res['abonnes'], 'follower')}, {C.pl(res['nb_posts'], 'post')}; "
              f"{len(res['posts'])} tracked posts updated"
              + (f"; {len(hors)} tracked posts not among the account's media (collaboration owned by another account, "
                 f"archived or deleted): {', '.join(hors)}" if hors else "")
              + f"; {C.pl(len(res['non_suivis']), 'recent post')} missing from the records"
              + (": " + ", ".join(res["non_suivis"]) if res["non_suivis"] else "")
              + (f"; {C.pl(n, 'row')} written" if not essai else " (dry run: nothing written)")
              + (f"; views, shares and saves unreadable for {', '.join(res['sans_insights'])} (see the archive)"
                 if res["sans_insights"] else ""))
        return not res["sans_insights"]
    except M.MetaIndisponible:
        if not essai and not os.path.exists(os.path.join(brut, "meta.json")):
            shutil.rmtree(brut, ignore_errors=True)
        raise
    except Exception as e:
        if not essai and not os.path.exists(os.path.join(brut, "meta.json")):
            shutil.rmtree(brut, ignore_errors=True)
        print(f"{compte['id']}: update interrupted: {type(e).__name__} {str(e)[-300:]}")
        return False
    finally:
        if essai:
            shutil.rmtree(brut, ignore_errors=True)


def relever(compte, essai=False, factice=None):
    handle = handle_de(compte)
    if not handle:
        print(f"{compte['id']}: no profile link or handle, skipped")
        return False
    if discordance(compte):
        print(f"{compte['id']}: update stopped, needs {discordance(compte)}")
        return False
    maintenant = datetime.now()
    moment = maintenant.strftime("%Y-%m-%d %H:%M")
    sans_ecrire = essai or factice is not None
    if sans_ecrire:
        brut = tempfile.mkdtemp(prefix=f"releve-{compte['id']}-")
    else:
        brut = os.path.join(RACINE, "comptes", "releves-bruts", compte["id"], f"{moment[:10]}-web-{maintenant.strftime('%H%M%S')}")
        os.makedirs(brut, exist_ok=True)
    meta = {"compte": compte["id"], "handle": handle, "moment": moment}

    def ecrire_meta():
        with open(os.path.join(brut, "meta.json"), "w", encoding="utf-8") as f:
            json.dump(meta, f, ensure_ascii=False, indent=1)
    try:
        if factice is None:
            rattacher_programmes(compte, essai)
        pubs = [] if factice is not None else T.pubs_du_compte(compte["id"])
        meta["attendus"] = a_relire(pubs, date.today())
        ecrire_meta()
        telecharger(f"{BASE}/{handle}/", brut, "profil")
        pr = lire_profil(lire_page(brut, "profil"))
        if pr["username"] and pr["username"].lower() != handle.lower():
            print(f"{compte['id']}: update stopped, needs the right account (read @{pr['username']}, expected @{handle})")
            return False
        if pr["erreur"]:
            print(f"{compte['id']}: Instagram error page for @{handle} (account not found, renamed, or request refused)")
            return False
        avant, quand = pk_precedent(compte["id"], brut)
        if avant and pr["pk"] and avant != pr["pk"]:
            print(f"{compte['id']}: update stopped, @{handle} is no longer the same Instagram account as at the update of {quand} "
                  f"(number {avant}, today {pr['pk']}): account renamed and its handle taken by another one?")
            return False
        meta["pk"] = pr["pk"]
        ecrire_meta()
        if not pr["prive"]:
            telecharger(f"{BASE}/{handle}/reels/", brut, "reels")
        if factice is not None:
            pubs = faux_posts(compte, brut, factice)
            meta.update(attendus=a_relire(pubs, date.today()), factice={"compte": compte, "pubs": pubs})
            ecrire_meta()
        dans_reels, bloque = lire_reels(lire_page(brut, "reels")), None
        for c in ([] if pr["prive"] else meta["attendus"]):
            if c not in dans_reels:
                try:
                    telecharger(f"{BASE}/p/{c}/", brut, f"post-{c}")
                except Bloque as e:
                    bloque = e
                    break
        res = analyser(compte, brut, pubs)
        if res["besoins"]:
            print(f"{compte['id']}: update stopped, needs {', '.join(res['besoins'])}")
            return False
        source = f"relevé auto pages publiques ({os.path.relpath(brut, RACINE) if not sans_ecrire else 'essai'})"
        n = T.ecrire(compte, res, source, sans_ecrire)
        manque = len(meta["attendus"]) - len(res["posts"])
        sans_vues = sum(1 for x in res["posts"] if x["vues"] is None)
        print(f"{compte['id']}: @{res['compte_lu']} {C.pl(res['abonnes'], 'follower')}, {C.pl(res['nb_posts'], 'post')}"
              + (" (rounded by Instagram)" if res["arrondi"] else "") + ("; private account, posts unreadable" if res["prive"] else "")
              + f"; {len(res['posts'])}/{len(meta['attendus'])} tracked posts updated"
              + (f" ({manque} not found without a login)" if manque else "")
              + (f", of which {sans_vues} without views (" + ("Reels tab unreadable" if res["reels_illisibles"]
                                                      else "photo, carousel or Reel outside the last 12") + ")" if sans_vues else "")
              + ("; Reels tab unreadable" if res["reels_illisibles"] and not sans_vues else "")
              + f"; {C.pl(len(res['non_suivis']), 'recent post')} missing from the records"
              + (": " + ", ".join(res["non_suivis"]) if res["non_suivis"] else "")
              + (f"; {C.pl(n, 'row')} written" if not sans_ecrire else " (dry run: nothing written)"))
        if bloque:
            print(f"  reading of the posts interrupted by Instagram: {bloque}")
            raise bloque
        return True
    except Bloque:
        raise
    except Exception as e:
        print(f"{compte['id']}: update interrupted: {type(e).__name__} {str(e)[-300:]}")
        return False
    finally:
        if factice is not None:
            print(f"  trial archive kept (outside the repo, delete it afterwards): {brut}")
        elif essai:
            shutil.rmtree(brut, ignore_errors=True)


def compte_factice(url):
    h = handle_de({"url": url})
    if not h:
        sys.exit(f"--essai-url : {url} n'est pas un lien de profil Instagram")
    return {"id": f"essai-ig-{h.lower()}", "plateforme": "instagram", "identifiant": f"@{h}", "url": url}


def comptes_vises(noms, tous):
    reg = C.Registre(RACINE, collecte.nombre)
    ig = [x for x in reg.comptes if x.get("plateforme") == "instagram"]
    if tous:
        dernier = {}
        for r in reg.releves:
            if r.get("compte"):
                dernier[r["compte"]] = max(dernier.get(r["compte"], ""), r.get("date") or "")
        vises = [c for c in ig if c.get("statut") not in T.INACTIFS and not C.masque(c)]
        return sorted(vises, key=lambda c: dernier.get(c["id"], ""))
    out = []
    for n in noms:
        c = reg.par_id.get(n) or next((x for x in ig if C.cle(x.get("identifiant", "")) == C.cle(n)
                                       or C.cle(n) in [C.cle(a) for a in (x.get("alias") or "").split(";")]), None)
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
        factice = meta.get("factice")
        if factice and not a.comptes:
            c, pubs, essai = factice["compte"], factice["pubs"], True
        else:
            if not a.comptes and meta.get("compte"):
                a.comptes = [meta["compte"]]
            if len(a.comptes) != 1:
                sys.exit("--replay: give one account (or an archive whose meta.json names it)")
            (c,) = comptes_vises(a.comptes, False)
            pubs, essai = None, a.essai
        res = (analyser_api if meta.get("source") == "api" else analyser)(c, a.rejouer, pubs)
        print(json.dumps({k: (v if k != "posts" else [dict(x, publication=x["publication"]["contenu"]) for x in v])
                          for k, v in res.items()}, ensure_ascii=False, indent=1))
        if res["besoins"]:
            sys.exit(f"Nothing written: needs {', '.join(res['besoins'])}")
        dossier = os.path.abspath(a.rejouer)
        T.ecrire(c, res, f"relevé rejoué depuis {os.path.relpath(dossier, RACINE) if dossier.startswith(RACINE + os.sep) else dossier}", essai,
                 rejeu=True)
        V.auto(sys.argv, essai)
        return
    if a.essai_url:
        try:
            ok = relever(compte_factice(a.essai_url[0]), True, a.essai_url[1:])
        except Bloque as e:
            sys.exit(f"Instagram refuses reading without a login (update stopped): {e}")
        sys.exit(0 if ok else 1)
    if a.tous and not a.essai:
        controle = config.get("BOARD_OFFLINE_CHECK")   # your command marking accounts the platform took down
        if controle:
            subprocess.run([os.path.expanduser(x) for x in controle.split()], timeout=600)
    cs = comptes_vises(a.comptes, a.tous)
    if not cs:
        print("No Instagram account to check (not hidden, and not stopped, banned, suspended or paused).")
        V.auto(sys.argv, a.essai)
        return
    ok, bloque = 0, None
    for i, c in enumerate(cs):
        try:
            ok += relever_api(c, a.essai)
            continue
        except M.MetaIndisponible as e:
            print(f"{c['id']}: Meta API unavailable ({str(e)[:150]}), public pages instead")
        if bloque:
            print(f"{c['id']}: not updated, Instagram refused the public pages earlier in this run")
            continue
        try:
            ok += relever(c, a.essai)
        except Bloque as e:
            bloque = e
            print(f"{c['id']}: Instagram refuses reading without a login ({e}); update stopped, public pages stopped for the rest of "
                  f"this run (same IP address); accounts with a Meta token still go through the API")
    print(f"{ok}/{len(cs)} accounts updated")
    V.auto(sys.argv, a.essai)
    sys.exit(0 if ok == len(cs) else 1)


if __name__ == "__main__":
    main()
