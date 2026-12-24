#!/usr/bin/env python3
"""Optional module, read only: comments and private messages of your TikTok accounts, read through browser-agents in each
account's own logged-in profile (no model), merged into comptes/commentaires/ and comptes/messages/. It never replies,
likes, accepts or deletes anything; it only expands threads and opens conversations to read them.

It reads a French-language TikTok. Needs browser-agents (BOARD_BROWSER_ADMIN), podman and `pip install websockets`.

    python3 board/tiktok_inbox.py <account> ...  |  --all  [--dry-run]  |  --replay <folder> <account>
"""
import argparse, asyncio, glob, hashlib, json, os, re, shutil, subprocess, sys, tempfile, time, urllib.parse, urllib.request
from datetime import datetime, timedelta

ICI = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, ICI)
import cli
import config
import collect as collecte
import accounts as C
import tiktok_read as T
import comments_youtube as Y
import storage  # noqa: E402

RACINE = collecte.RACINE
MESSAGES = os.path.join(RACINE, "comptes", "messages")
CHAMPS_M = ["conversation", "apercu", "heure", "vu_le", "statut", "change_le", "reponse", "handle", "demande", "dernier"]
# French wording first; the English one was written without a live English page to check it against
ENTETE_STUDIO = ("Tous les commentaires", "Publiés par tout le monde", "Nombre de followers", "Date du commentaire",
                 "All comments", "Posted by everyone", "Follower count", "Comment date")
DATE_COLUMN = ("Date du commentaire", "Comment date")
REPLY, DELETE = ("Répondre", "Reply"), ("Supprimer", "Delete")
AGE = re.compile(r"^(?:il y a (\d+) ?(min|h|j|sem\.?|mois|an|ans)|(\d+) ?(m|h|d|w|mo|y) ago)$")
REPONSES = re.compile(r"^(?:Afficher (\d+) réponses?|View (\d+) repl(?:y|ies))$")
NAV_MESSAGES = {"TikTok", "Pour toi", "Explorer", "Suivis", "Amis", "Mini-dramas", "LIVE", "Messages", "Activité",
                "Importer", "Profil", "Plus", "Publier la vidéo", "Demandes de messages",
                "For You", "Explore", "Following", "Friends", "Activity", "Upload", "Profile", "More", "Message requests"}
HEURE = re.compile(r"^(\d{1,2}:\d\d|\d{1,2}/\d{1,2}/\d{4}|hier|Hier|lun\.|mar\.|mer\.|jeu\.|ven\.|sam\.|dim\."
                   r"|Yesterday|Mon|Tue|Wed|Thu|Fri|Sat|Sun)$")
REQUESTS = r"(?:Tu as reçu|You have) (\d+) (?:demandes?|message requests?)"
STUDIO = "https://www.tiktok.com/tiktokstudio/comment"
PAGES_MAX = 20
FILS_MAX = 8
ECART_ALERTE = (5, 0.15)
TROU_MAX = 5
PARAMS_GARDES = ("item_id", "comment_id", "cursor", "count", "aweme_id")
DEFILER = """(()=>{const els=[...document.querySelectorAll('*')].filter(e=>e.scrollHeight>e.clientHeight+50
  &&/(auto|scroll)/.test(getComputedStyle(e).overflowY));els.sort((a,b)=>b.scrollHeight-a.scrollHeight);const e=els[0];
  if(!e){window.scrollTo(0,document.body.scrollHeight);return 'fenêtre'}e.scrollTop=e.scrollHeight;return String(e.scrollHeight)})()"""
DEPLIER = r"""(async (c)=>{const norm=t=>(t||'').replace(/\s+/g,' ').trim(),re=/^(Afficher \d+ réponses?|View \d+ repl(y|ies))$/,
  pause=ms=>new Promise(r=>setTimeout(r,ms));
  const cont=[...document.querySelectorAll('*')].filter(e=>e.scrollHeight>e.clientHeight+50
    &&/(auto|scroll)/.test(getComputedStyle(e).overflowY)).sort((a,b)=>b.scrollHeight-a.scrollHeight)[0]||document.scrollingElement;
  const chercher=()=>{const els=[...document.querySelectorAll('*')].filter(e=>re.test(norm(e.innerText))
      &&![...e.children].some(x=>re.test(norm(x.innerText))));
    for(const e of els){let r=e;for(let i=0;i<12&&r;i++){r=r.parentElement;const t=norm(r&&r.innerText);
      if(t.includes(c.auteur)){if(t.includes(norm(c.extrait))&&t.length<3000)return e;break}}}return null};
  cont.scrollTop=0;await pause(800);let calme=0;
  for(let k=0;k<80;k++){const e=chercher();if(e){e.scrollIntoView({block:'center'});await pause(500);
      (e.closest('button,[role=button]')||e).click();return 'déplié'}
    if(cont.scrollTop+cont.clientHeight>=cont.scrollHeight-5){const h=cont.scrollHeight;await pause(1500);
      if(cont.scrollHeight<=h&&++calme>=2)break;continue}
    calme=0;cont.scrollTop+=Math.max(200,cont.clientHeight*0.7);await pause(700)}
  return 'introuvable'})"""


def empreinte(*parts):
    return "tt-" + hashlib.sha1("\x1f".join(parts).encode()).hexdigest()[:16]


def date_de(age, vu):
    m = AGE.match(age.strip())
    if not m:
        return ""
    n, u = int(m.group(1) or m.group(3)), m.group(2) or {"m": "min", "d": "j", "w": "sem", "mo": "mois", "y": "an"}.get(m.group(4), m.group(4))
    delta = {"min": timedelta(minutes=n), "h": timedelta(hours=n), "j": timedelta(days=n), "mois": timedelta(days=30 * n),
             "an": timedelta(days=365 * n), "ans": timedelta(days=365 * n)}.get(u, timedelta(weeks=n))
    return (vu - delta).strftime("%Y-%m-%d %H:%M")


def lire_commentaires(texte, vu):
    lignes = [l.replace("\xa0", " ").strip() for l in texte.splitlines()]
    try:
        debut = min(i for i, l in enumerate(lignes) if l in DATE_COLUMN) + 1
    except ValueError:
        return None
    lignes = [l for l in lignes[debut:] if l and l not in ENTETE_STUDIO]
    out, i = [], 0
    while i + 3 < len(lignes):
        if lignes[i + 1] != "·" or not AGE.match(lignes[i + 2]):
            i += 1
            continue
        auteur, age, j = lignes[i], lignes[i + 2], i + 3
        corps = []
        while j < len(lignes) and lignes[j] not in REPLY:
            corps.append(lignes[j])
            j += 1
        if j >= len(lignes):
            break
        nb = 0
        if corps and REPONSES.match(corps[-1]):
            nb = int(next(g for g in REPONSES.match(corps.pop()).groups() if g))
        likes = int(corps.pop()) if corps and corps[-1].isdigit() else 0
        j += 1
        if j < len(lignes) and lignes[j] in DELETE:
            j += 1
        legende = lignes[j] if j < len(lignes) else ""
        texte_c = " ".join(corps)
        out.append({"id": empreinte(auteur, texte_c, legende[:80]), "parent": "", "video": legende[:100], "contenu": "",
                    "auteur": auteur, "auteur_chaine": "", "date": date_de(age, vu), "maj": "", "likes": likes,
                    "reponses": nb, "statut": "répondu ?" if nb else "à répondre", "texte": texte_c,
                    "releve": vu.strftime("%Y-%m-%d %H:%M")})
        i = j + 1
    vus, uniques = set(), []
    for c in out:
        if c["id"] not in vus:
            vus.add(c["id"])
            uniques.append(c)
    return uniques


def _une_ligne(t):
    return " ".join(l.replace("\xa0", " ").strip() for l in (t or "").splitlines() if l.strip())


def _legende(desc):
    return next((l.replace("\xa0", " ").strip() for l in (desc or "").splitlines() if l.strip()), "")


def _champ(d, *noms):
    for n in noms:
        if isinstance(d, dict) and d.get(n) not in (None, ""):
            return d[n]
    return None


def _auteur(c):
    u = c.get("user") or {}
    return _champ(u, "uniqueId", "unique_id", "uniqueID") or _champ(c, "uniqueId", "unique_id", "uniqueID") or ""


def _liste(j):
    if isinstance(j, dict):
        for k in ("comments", "reply_comments", "replyComments", "data"):
            v = j.get(k)
            if isinstance(v, list):
                return v
            if isinstance(v, dict):
                sous = _liste(v)
                if sous:
                    return sous
    return []


def ids_par_cid(registre):
    return {r["cid"]: r["id"] for r in registre or [] if r.get("cid")}


def lire_studio(pages, vu, handle, registre=None):
    par_cid = ids_par_cid(registre)
    releve = vu.strftime("%Y-%m-%d %H:%M")
    date = lambda ts: datetime.fromtimestamp(int(ts)).strftime("%Y-%m-%d %H:%M") if str(ts or "").isdigit() else ""
    principaux, vus_cid, fils, incomplets = [], {}, {}, set()
    for p in pages:
        try:
            j = json.loads(p.get("body") or "")
        except ValueError:
            continue
        if "commentsV2" in p.get("url", ""):
            for c in _liste(j):
                item = c.get("item") or {}
                legende = _legende(item.get("desc"))
                l = {"id": empreinte(_auteur(c), _une_ligne(c.get("text")), legende[:80]), "parent": "",
                     "video": legende[:100], "contenu": "", "auteur": _auteur(c), "auteur_chaine": "",
                     "date": date(c.get("createTime")), "maj": "", "likes": int(c.get("likeCount") or 0),
                     "reponses": int(c.get("replyCount") or 0), "texte": _une_ligne(c.get("text")), "releve": releve,
                     "cid": str(c.get("commentId") or ""), "_cid": str(c.get("commentId") or ""), "_video_id": str(item.get("itemId") or ""),
                     "_ts": int(c.get("createTime") or 0), "_n_studio": int(item.get("commentCount") or 0)}
                l["statut"] = "de la chaîne" if l["auteur"] == handle else ("répondu ?" if l["reponses"] else "à répondre")
                if l["_cid"] not in vus_cid:
                    vus_cid[l["_cid"]] = l
                    principaux.append(l)
        else:
            q = urllib.parse.parse_qs(urllib.parse.urlparse(p.get("url", "")).query)
            parent = (q.get("comment_id") or [""])[0]
            if parent:
                fils.setdefault(parent, []).extend(_liste(j))
                if isinstance(j, dict) and j.get("has_more"):
                    incomplets.add(parent)
    pris = {p["id"] for p in principaux}
    for p in principaux:
        connu = par_cid.get(p["cid"])
        if connu and connu != p["id"] and connu not in pris:
            pris.discard(p["id"])
            pris.add(connu)
            p["id"] = connu
    reponses, ids_principaux = [], {p["id"] for p in principaux}
    for cid, rs in fils.items():
        pere = vus_cid.get(cid)
        if not pere:
            continue
        pere["_fil_incomplet"] = cid in incomplets
        rs = sorted({str(_champ(r, "cid", "commentId") or id(r)): r for r in rs}.values(),
                    key=lambda r: int(_champ(r, "create_time", "createTime") or 0))
        nos_cids = {str(_champ(r, "cid", "commentId")) for r in rs if _auteur(r) == handle}
        premiere = min((int(_champ(r, "create_time", "createTime") or 0) for r in rs if _auteur(r) == handle), default=0)
        for r in rs:
            a = _auteur(r)
            if not a:
                continue
            ts = int(_champ(r, "create_time", "createTime") or 0)
            texte = _une_ligne(_champ(r, "text") or "")
            vise = str(_champ(r, "reply_to_reply_id", "replyToReplyId") or "0")
            if a == handle:
                statut = "de la chaîne"
            elif vise in nos_cids or (vise == "0" and a == pere["auteur"] and premiere and ts > premiere):
                statut = "à répondre"
            else:
                statut = "dans le fil"
            ident = empreinte(a, texte, pere["video"][:80])
            if ident in ids_principaux:
                ident = empreinte(a, texte, pere["video"][:80], pere["id"])
            cid_r = str(_champ(r, "cid", "commentId") or "")
            if par_cid.get(cid_r) and par_cid[cid_r] != ident and par_cid[cid_r] not in ids_principaux:
                ident = par_cid[cid_r]
            reponses.append({"id": ident, "cid": cid_r, "parent": pere["id"], "video": pere["video"], "contenu": "", "auteur": a,
                             "auteur_chaine": "", "date": date(ts), "maj": "",
                             "likes": int(_champ(r, "digg_count", "likeCount") or 0), "reponses": 0, "statut": statut,
                             "texte": texte, "releve": releve})
    return principaux + reponses


def cle_couverture(url):
    """Stable key of a TikTok post image (file name before "~"): the signed URL changes at every read."""
    m = re.search(r"/([A-Za-z0-9_-]{16,})~", url or "")
    return m.group(1) if m else ""


# where browser-agents workers publish their debugging port (`podman ps`)
CDP = config.get("BOARD_BROWSER_CDP", "127.0.0.1:93")


def _ws_page(tache, ouvrir=None):
    sortie = subprocess.run(["podman", "ps", "--format", "{{.Names}} {{.Ports}}"], capture_output=True, text=True).stdout
    ligne = next((l for l in sortie.splitlines() if l.split() and f"-t{tache}_" in l.split()[0]), "")
    port = next((p.split(":")[1].split("-")[0] for p in ligne.split() if p.startswith(CDP)), None)
    if not port:
        raise RuntimeError(f"navigateur du worker de la tâche {tache} introuvable")
    pages = [x for x in json.load(urllib.request.urlopen(f"http://127.0.0.1:{port}/json", timeout=10))
             if x.get("type") == "page" and "tiktok.com" in x.get("url", "")]
    if not pages and ouvrir:
        req = urllib.request.Request(f"http://127.0.0.1:{port}/json/new?{ouvrir}", method="PUT")
        pages = [json.load(urllib.request.urlopen(req, timeout=20))]
    if not pages:
        raise RuntimeError("page TikTok introuvable dans le worker")
    return pages[0]["webSocketDebuggerUrl"]


def _url_archivee(url):
    u = urllib.parse.urlparse(url)
    q = {k: v for k, v in urllib.parse.parse_qs(u.query).items() if k in PARAMS_GARDES}
    return u._replace(query=urllib.parse.urlencode(q, doseq=True)).geturl()


def capter_studio(tache, a_deplier, journal=print):
    import websockets

    async def session():
        n, suivis, attente, gardees, resultats = 0, {}, {}, [], {}
        async with websockets.connect(_ws_page(tache, STUDIO), max_size=None) as ws:
            async def appel(methode, params=None, corps_de=None):
                nonlocal n
                n += 1
                if corps_de:
                    suivis[n] = corps_de
                await ws.send(json.dumps({"id": n, "method": methode, "params": params or {}}))
                return n

            async def pomper(duree, fini=lambda: False):
                fin = time.time() + duree
                while time.time() < fin and not fini():
                    try:
                        m = json.loads(await asyncio.wait_for(ws.recv(), timeout=0.5))
                    except asyncio.TimeoutError:
                        continue
                    if m.get("method") == "Network.responseReceived":
                        url = m["params"]["response"]["url"]
                        if "tiktok.com" in url and "comment" in url.lower() and ("/api/" in url):
                            attente[m["params"]["requestId"]] = url
                    elif m.get("method") == "Network.loadingFinished" and m["params"]["requestId"] in attente:
                        url = attente.pop(m["params"]["requestId"])
                        await appel("Network.getResponseBody", {"requestId": m["params"]["requestId"]}, corps_de=url)
                    elif "id" in m and m["id"] in suivis:
                        gardees.append({"url": _url_archivee(suivis.pop(m["id"])), "body": (m.get("result") or {}).get("body", "")})
                    elif "id" in m:
                        resultats[m["id"]] = (m.get("result") or {}).get("result", {}).get("value")

            def pages_v2():
                out = []
                for g in gardees:
                    if "commentsV2" in g["url"]:
                        try:
                            out.append(json.loads(g["body"]))
                        except ValueError:
                            pass
                return out

            def assez():
                ps = pages_v2()
                return bool(ps) and ps[-1].get("hasMore") is False

            await appel("Network.enable")
            await appel("Page.navigate", {"url": STUDIO})
            await pomper(15, lambda: bool(pages_v2()))
            await pomper(5)
            for _ in range(PAGES_MAX):
                if assez():
                    break
                avant = len(pages_v2())
                for essai in range(3):
                    await appel("Runtime.evaluate", {"expression": DEFILER, "returnByValue": True})
                    await pomper(7, lambda: len(pages_v2()) > avant)
                    if len(pages_v2()) > avant:
                        break
                if len(pages_v2()) == avant:
                    journal(f"the list stops loading after {C.pl(avant, 'page')}, without reaching the end")
                    break
                await pomper(2)
            principaux = [c for p in pages_v2() for c in _liste(p)]
            for c in a_deplier(principaux)[:FILS_MAX]:
                rid = await appel("Runtime.evaluate", {"expression": f"{DEPLIER}({json.dumps(c, ensure_ascii=False)})",
                                                       "returnByValue": True, "awaitPromise": True})
                await pomper(90, lambda: rid in resultats)
                await pomper(8)
                journal(f"thread of {c['auteur']}: {resultats.get(rid) or 'no response from the page'}")
            await pomper(2)
        return gardees

    return asyncio.run(session())


A_REPONDRE = ("à répondre", "réponse proposée")


def fils_a_deplier(principaux, ancien, suivis):
    par_cid = ids_par_cid(ancien.values())
    enfants, attend = {}, set()
    for l in ancien.values():
        if l.get("parent") and l.get("statut") != STATUT_DISPARU:
            enfants[l["parent"]] = enfants.get(l["parent"], 0) + 1
            if l.get("statut") in A_REPONDRE:
                attend.add(l["parent"])
    out = []
    for c in principaux:
        ident = par_cid.get(str(c.get("commentId") or "")) or empreinte(
            _auteur(c), _une_ligne(c.get("text")), _legende((c.get("item") or {}).get("desc"))[:80])
        n = int(c.get("replyCount") or 0)
        if ident in suivis and (n > enfants.get(ident, 0) or (0 < n < enfants.get(ident, 0) and ident in attend)):
            out.append({"auteur": _auteur(c), "extrait": _une_ligne(c.get("text"))[:30], "cid": str(c.get("commentId"))})
    return out


def releves_json_depuis(compte_id, moment):
    n = 0
    for s in glob.glob(os.path.join(RACINE, "comptes", "releves-bruts", compte_id, "*-interactions-t*", "studio.jsonl")):
        try:
            n += json.load(open(os.path.join(os.path.dirname(s), "meta.json"), encoding="utf-8"))["moment"] > (moment or "")
        except (OSError, ValueError, KeyError):
            pass
    return n


def _debut_json(compte_id):
    metas = glob.glob(os.path.join(RACINE, "comptes", "releves-bruts", compte_id, "*-interactions-t*", "studio.jsonl"))
    moments = []
    for s in metas:
        try:
            moments.append(json.load(open(os.path.join(os.path.dirname(s), "meta.json"), encoding="utf-8"))["moment"])
        except (OSError, ValueError, KeyError):
            pass
    return min(moments, default="")


def disparus(principaux, registre, vu, debut_json):
    ts = [p["_ts"] for p in principaux if p.get("_ts")]
    if not ts or not debut_json:
        return {}
    lus, bas = {p["id"] for p in principaux}, datetime.fromtimestamp(min(ts)).strftime("%Y-%m-%d %H:%M")
    suite = sorted((r for r in registre if not r.get("parent") and r.get("releve", "") >= debut_json
                    and bas <= r.get("date", "") <= vu), key=lambda r: (r["date"], r["id"]))
    out, trou = {}, []
    for r in suite + [None]:
        if r is not None and r["id"] not in lus:
            trou.append(r)
            continue
        if len(trou) <= TROU_MAX:
            for x in trou:
                out.setdefault(" ".join(x.get("video", "").split())[:60], []).append(x)
        trou = []
    return out


def controle(compte, principaux, brut, videos=None, registre=None, vu=None, debut_json=None):
    if videos is None:
        try:
            import tiktok_api as A
            if not A.disponible(compte["id"]):
                return "API check: account not authorized", 0
            videos = A.lire(compte)["videos"]
        except Exception as e:
            return f"API check failed ({str(e)[-120:]})", 0
    if registre is None:
        registre = C.lire_tsv(Y.chemin(compte["id"])) if os.path.exists(Y.chemin(compte["id"])) else []
    partis = disparus(principaux, registre, vu or datetime.now().strftime("%Y-%m-%d %H:%M"),
                      _debut_json(compte["id"]) if debut_json is None else debut_json)
    plus_vieux = min((p["_ts"] for p in principaux if p.get("_ts")), default=0)
    lignes, ecart_max, auteurs = [], 0, []
    for v in videos:
        if not plus_vieux or int(v.get("create_time") or 0) < plus_vieux:
            continue
        vus = [p for p in principaux if p.get("_video_id") == str(v["id"])]
        n_vus = len(vus) + sum(p["reponses"] for p in vus)
        n_api = int(v.get("comment_count") or 0)
        titre = _legende(v.get("title"))[:60]
        partis_v = partis.get(" ".join(_legende(v.get("title")).split())[:60], []) if titre else []
        n_partis = sum(1 + int(r.get("reponses") or 0) for r in partis_v)
        n_studio = max((p.get("_n_studio") or 0 for p in vus), default=0)
        n_partis = min(n_partis, max(0, n_api - n_vus), max(0, n_studio - n_vus) if n_studio else n_partis)
        lignes.append({"video": str(v["id"]), "titre": titre, "api": n_api, "studio": n_vus, "disparus": n_partis})
        if n_partis:
            auteurs += [r.get("auteur", "?") for r in partis_v]
        if n_api - n_vus - n_partis > max(ECART_ALERTE[0], ECART_ALERTE[1] * n_api):
            ecart_max = max(ecart_max, n_api - n_vus - n_partis)
    with open(os.path.join(brut, "controle.json"), "w", encoding="utf-8") as f:
        json.dump({"lecture_depuis": plus_vieux, "videos": lignes}, f, ensure_ascii=False, indent=1)
    ecarts = [l for l in lignes if l["api"] > l["studio"] + l["disparus"]]
    n_partis = sum(l["disparus"] for l in lignes)
    texte = (f"API check: {C.pl(sum(l['api'] for l in lignes), 'comment')} reported on {C.pl(len(lignes), 'covered video')}, "
             f"{sum(l['studio'] for l in lignes)} seen in Studio"
             + (f", {n_partis} gone from Studio (deleted or hidden: {', '.join(sorted(set(auteurs))[:4])})"
                if n_partis else "")
             + ("" if not ecarts else "; gap: " + ", ".join(
                 f"\"{l['titre'][:30]}\" {l['api'] - l['studio'] - l['disparus']}" for l in ecarts[:4])))
    return texte, ecart_max


def lire_messages(texte):
    lignes = [l.replace("\xa0", " ").strip() for l in texte.splitlines() if l.strip()]
    demandes = next((int(m.group(1)) for l in lignes for m in [re.search(REQUESTS, l)] if m), 0)
    try:
        debut = [i for i, l in enumerate(lignes) if l == "Messages"][-1] + 1
    except IndexError:
        return None, demandes
    lignes = [l for l in lignes[debut:] if l not in NAV_MESSAGES and not re.match(REQUESTS, l)]
    convs, k = [], 0
    while k + 2 < len(lignes):
        if HEURE.match(lignes[k + 2]) and not HEURE.match(lignes[k]):
            convs.append({"conversation": lignes[k], "apercu": lignes[k + 1], "heure": lignes[k + 2]})
            k += 3
        else:
            k += 1
    return convs, demandes


def cle_conversation(ligne):
    h = (ligne.get("handle") or "").strip()
    if not h:
        return ligne.get("conversation", "")
    return h if h.startswith("@") else "@" + h


def fusionner_messages(compte_id, convs, vu):
    p = os.path.join(MESSAGES, f"{compte_id}.tsv")
    ancien = {r["conversation"]: r for r in C.lire_tsv(p)} if os.path.exists(p) else {}
    nouveaux = []
    for c in convs:
        a = ancien.get(c["conversation"])
        if a and a.get("apercu") == c["apercu"] and a.get("heure") == c["heure"]:
            continue
        statut = "à lire"
        if a and a.get("statut") in ("réponse envoyée",) and a.get("reponse", "")[:60] == c["apercu"][:60]:
            statut = "répondu"
        ancien[c["conversation"]] = {**(a or {}), **c, "vu_le": vu, "statut": statut, "change_le": vu}
        nouveaux.append(c["conversation"])
    return sorted(ancien.values(), key=lambda r: r.get("change_le", ""), reverse=True), nouveaux


def ecrire_messages(compte_id, lignes):
    os.makedirs(MESSAGES, exist_ok=True)
    p = os.path.join(MESSAGES, f"{compte_id}.tsv")
    tmp = p + f".{os.getpid()}.tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        f.write("\t".join(storage.header_for(p, CHAMPS_M)) + "\n")
        for r in lignes:
            f.write("\t".join(" ".join(str(r.get(k, "")).split()) for k in CHAMPS_M) + "\n")
    os.replace(tmp, p)


MESSAGES_URL = "https://www.tiktok.com/messages?lang=" + config.get("BOARD_TIKTOK_LANG", "fr")
OUVERTURES_MAX = 10
AGE_OUVERTURE_JOURS = 14
DEMANDES_MAX = 5
FILS_GARDES = 30
LISTE_JS = r"""(()=>{const t=e=>((e&&e.innerText)||'').trim();
  const items=[...document.querySelectorAll('[data-e2e="dm-new-conversation-item"]')].map(e=>({
    nom:t(e.querySelector('[data-e2e="dm-new-conversation-nickname"]')),
    lignes:(e.innerText||'').split('\n').map(x=>x.trim()).filter(Boolean),
    non_lu:t(e.querySelector('[data-e2e="dm-new-conversation-unread"]'))}));
  const l=document.querySelector('[data-e2e="dm-new-conversation-list"]');
  const m=/(?:Tu as reçu|You have) (\d+) (?:demandes?|message requests?)/.exec((l&&l.innerText)||'');
  return JSON.stringify({items,demandes:m?+m[1]:0,url:location.href})})()"""
OUVRIR_JS = r"""(async (nom)=>{const pause=ms=>new Promise(r=>setTimeout(r,ms)),plat=t=>(t||'').replace(/\s+/g,' ').trim();
  nom=plat(nom);
  const trouver=()=>[...document.querySelectorAll('[data-e2e="dm-new-conversation-item"]')].find(e=>{
    const n=e.querySelector('[data-e2e="dm-new-conversation-nickname"]');return n&&plat(n.innerText)===nom});
  for(let k=0;k<30&&!document.querySelector('[data-e2e="dm-new-conversation-item"]');k++)await pause(500);
  const sansNom=()=>[...document.querySelectorAll('[data-e2e="dm-new-conversation-item"]')].some(e=>{
    const n=e.querySelector('[data-e2e="dm-new-conversation-nickname"]');return !n||!plat(n.innerText)});
  for(let k=0;k<20&&!trouver()&&sansNom();k++)await pause(500);
  let it=trouver();
  if(!it){const p=document.querySelector('[data-e2e="dm-new-conversation-item"]');let c=p&&p.parentElement;
    while(c&&!(c.scrollHeight>c.clientHeight+20&&/(auto|scroll)/.test(getComputedStyle(c).overflowY)))c=c.parentElement;
    if(c){c.scrollTop=0;await pause(1200);for(let k=0;k<60&&!(it=trouver());k++){
      if(c.scrollTop+c.clientHeight>=c.scrollHeight-5){await pause(1500);if(c.scrollTop+c.clientHeight>=c.scrollHeight-5)break}
      c.scrollTop+=Math.max(120,c.clientHeight*0.5);await pause(1200)}}}
  if(!it)return 'introuvable';it.scrollIntoView({block:'center'});
  setTimeout(()=>it.click(),150);return 'ouvert'})"""
CONV_JS = r"""(()=>{const t=e=>((e&&e.innerText)||'').trim();
  const liste=document.querySelector('[data-e2e="dm-new-message-list"]');
  const out={nom:t(document.querySelector('[data-e2e="dm-new-chat-nickname"]')),
    handle:t(document.querySelector('[data-e2e="chat-uniqueid"]')),
    demande:!!document.querySelector('[data-e2e="dm-new-stranger-accept"]'),items:[]};
  if(!liste)return JSON.stringify(out);
  const lr=liste.getBoundingClientRect(),milieu=lr.left+lr.width/2;
  for(const e of liste.querySelectorAll('[data-e2e="dm-new-time-separator"],[data-e2e="dm-new-chat-item"],[data-e2e="chat-item"]')){
    const k=e.getAttribute('data-e2e');
    if(k==='dm-new-time-separator'){out.items.push({k:'date',texte:t(e)});continue}
    if(k==='chat-item'){out.items.push({k:'systeme',texte:t(e)});continue}
    const txt=e.querySelector('[data-e2e="dm-new-message-text"]'),vid=e.querySelector('[data-e2e="dm-new-shared-video"]');
    const av=e.querySelector('[data-e2e="chat-avatar"]');
    const corps=txt||vid||(av&&av.nextElementSibling)||e;const r=(av||corps).getBoundingClientRect();
    out.items.push({k:'message',qui:(r.left+r.width/2)<milieu?'eux':'nous',type:txt?'texte':(vid?'video':'autre'),
      texte:t(txt||vid||corps),couverture:vid?(vid.style.backgroundImage||''):''})}
  return JSON.stringify(out)})()"""
DEFILER_LISTE_JS = r"""((haut)=>{const it=document.querySelector('[data-e2e="dm-new-conversation-item"]');if(!it)return 'vide';
  let e=it.parentElement;while(e&&!(e.scrollHeight>e.clientHeight+20&&/(auto|scroll)/.test(getComputedStyle(e).overflowY)))e=e.parentElement;
  if(!e)return 'fin';if(haut){e.scrollTop=0;return 'haut'}
  if(e.scrollTop+e.clientHeight>=e.scrollHeight-5)return 'fin';e.scrollTop+=Math.max(150,e.clientHeight*0.8);return 'ok'})"""
DEMANDES_JS = r"""(async ()=>{const pause=ms=>new Promise(r=>setTimeout(r,ms));
  const cherche=()=>{const l=document.querySelector('[data-e2e="dm-new-conversation-list"]')||document.body;
    return [...l.querySelectorAll('*')].find(x=>!x.children.length&&['Demandes de messages','Message requests'].includes((x.innerText||'').trim()))};
  let e=cherche();for(let k=0;k<30&&!e;k++){await pause(500);e=cherche()}
  if(!e)return 'absent';(e.closest('a,button,[role=button]')||e.parentElement||e).click();return 'ouvert'})()"""
DATE_FR_LISTE = re.compile(r"^(\d{1,2})/(\d{1,2})/(\d{4})$")
MOIS = {m: i for i, m in enumerate(("janvier", "février", "mars", "avril", "mai", "juin", "juillet", "août", "septembre",
                                    "octobre", "novembre", "décembre"), 1)}
MOIS.update({m: i for i, m in enumerate(("january", "february", "march", "april", "may", "june", "july", "august",
                                        "september", "october", "november", "december"), 1)})
JOURS = {"lundi": 0, "mardi": 1, "mercredi": 2, "jeudi": 3, "vendredi": 4, "samedi": 5, "dimanche": 6, "monday": 0, "tuesday": 1, "wednesday": 2, "thursday": 3, "friday": 4,
         "saturday": 5, "sunday": 6, "mon": 0, "tue": 1, "wed": 2, "thu": 3, "fri": 4, "sat": 5, "sun": 6}


def date_fr(texte, vu):
    t = " ".join((texte or "").replace("\xa0", " ").lower().split())
    h = re.search(r"(\d{1,2}):(\d\d)", t)
    hh, mm = (int(h.group(1)), int(h.group(2))) if h else (0, 0)
    m = re.match(r"(\d{1,2}) (\w+) (\d{4})", t)
    try:
        if m and m.group(2) in MOIS:
            d = datetime(int(m.group(3)), MOIS[m.group(2)], int(m.group(1)), hh, mm)
        elif t.startswith(("hier", "yesterday")):
            d = (vu - timedelta(days=1)).replace(hour=hh, minute=mm)
        elif t.split()[0].rstrip(".") in JOURS:
            ecart = (vu.weekday() - JOURS[t.split()[0].rstrip(".")]) % 7 or 7
            d = (vu - timedelta(days=ecart)).replace(hour=hh, minute=mm)
        elif h and re.fullmatch(r"\d{1,2}:\d\d", t):
            d = vu.replace(hour=hh, minute=mm)
        else:
            return ""
    except (ValueError, IndexError):
        return ""
    return d.strftime("%Y-%m-%d %H:%M")


def ancienne(heure, vu=None):
    m = DATE_FR_LISTE.match(heure or "")
    if not m:
        return False
    try:
        return datetime(int(m.group(3)), int(m.group(2)), int(m.group(1))) < (vu or datetime.now()) - timedelta(days=AGE_OUVERTURE_JOURS)
    except ValueError:
        return False


def capter_messages(tache, a_ouvrir, journal=print):
    import random
    import websockets

    async def session():
        n, res = 0, {}
        async with websockets.connect(_ws_page(tache, MESSAGES_URL), max_size=None) as ws:
            async def ev(js, attente=0.0, promesse=False):
                nonlocal n
                n += 1
                i = n
                await ws.send(json.dumps({"id": i, "method": "Runtime.evaluate",
                                          "params": {"expression": js, "returnByValue": True, "awaitPromise": promesse}}))
                fin = time.time() + 90
                while time.time() < fin and i not in res:
                    try:
                        m = json.loads(await asyncio.wait_for(ws.recv(), timeout=1))
                    except asyncio.TimeoutError:
                        continue
                    if m.get("id"):
                        r = m.get("result") or {}
                        exc = r.get("exceptionDetails") or m.get("error")
                        res[m["id"]] = (f"erreur JS : {json.dumps(exc, ensure_ascii=False)[:200]}" if exc
                                        else r.get("result", {}).get("value"))
                if attente:
                    await asyncio.sleep(attente)
                return res.get(i)

            async def liste(attente_max=15):
                fin = time.time() + attente_max
                while True:
                    l = json.loads(await ev(LISTE_JS) or "{}")
                    if l.get("items") or time.time() > fin:
                        break
                    await asyncio.sleep(1)
                vus = {i["nom"]: i for i in l.get("items") or [] if i.get("nom")}
                demandes = l.get("demandes", 0)
                fins = 0
                for _ in range(30):
                    etat = await ev(f"{DEFILER_LISTE_JS}(false)", 1.2)
                    lu = json.loads(await ev(LISTE_JS) or "{}")
                    demandes = max(demandes, lu.get("demandes", 0))
                    for i in lu.get("items") or []:
                        if i.get("nom") and i["nom"] not in vus:
                            vus[i["nom"]] = i
                    fins = fins + 1 if etat in ("fin", "vide") else 0
                    if fins >= 3:
                        break
                    if fins:
                        await asyncio.sleep(1.5)
                await ev(f"{DEFILER_LISTE_JS}(true)", 1)
                l["items"], l["demandes"] = list(vus.values()), max(demandes, json.loads(await ev(LISTE_JS) or "{}").get("demandes", 0))
                return l

            async def lire(nom):
                vu = await ev(f"{OUVRIR_JS}({json.dumps(nom, ensure_ascii=False)})", promesse=True)
                if vu != "ouvert":
                    return {"nom": nom, "erreur": f"pas ouverte : {vu}"}
                for _ in range(12):
                    await asyncio.sleep(0.7)
                    c = json.loads(await ev(CONV_JS) or "{}")
                    if c.get("nom") == nom and c.get("items"):
                        await asyncio.sleep(0.8)
                        return json.loads(await ev(CONV_JS) or "{}")
                return {"nom": nom, "erreur": "conversation pas affichée"}

            n += 1
            await ws.send(json.dumps({"id": n, "method": "Page.navigate", "params": {"url": MESSAGES_URL}}))
            await asyncio.sleep(4)
            brut = {"liste": await liste(), "ouvertes": [], "demandes_liste": None, "demandes": []}
            for nom in a_ouvrir(brut["liste"].get("items") or [], False)[:OUVERTURES_MAX]:
                brut["ouvertes"].append(await lire(nom))
                await asyncio.sleep(random.uniform(2.5, 5.5))
            await ev(f"{DEFILER_LISTE_JS}(true)", 1.5)
            if await ev(DEMANDES_JS, 3, True) == "ouvert":
                brut["demandes_liste"] = await liste(10)
                for nom in a_ouvrir(brut["demandes_liste"].get("items") or [], True)[:DEMANDES_MAX]:
                    brut["demandes"].append(await lire(nom))
                    await asyncio.sleep(random.uniform(2.5, 5.5))
            elif brut["liste"].get("demandes"):
                journal("message requests announced but the \"Demandes de messages\" entry was not found")
        return brut

    return asyncio.run(session())


def _item_liste(it):
    lignes = [l for l in it.get("lignes") or [] if l != it.get("nom") and l != it.get("non_lu")]
    heure = lignes[-1] if lignes and HEURE.match(lignes[-1]) else ""
    apercu = (lignes[:-1] if heure else lignes)
    return {"conversation": it.get("nom", ""), "apercu": " ".join(" ".join(apercu).split())[:300].strip(), "heure": heure,
            "non_lu": bool(it.get("non_lu"))}


def lire_messages_dom(brut, vu):
    convs = [_item_liste(i) for i in (brut.get("liste") or {}).get("items") or [] if i.get("nom")]
    dem = [_item_liste(i) | {"demande": "oui"} for i in (brut.get("demandes_liste") or {}).get("items") or [] if i.get("nom")]
    fils = {"_echecs": {}}
    for c in (brut.get("ouvertes") or []) + (brut.get("demandes") or []):
        if c.get("erreur") and c.get("nom"):
            fils["_echecs"][c["nom"]] = c["erreur"]
        if c.get("erreur") or not c.get("nom"):
            continue
        items, quand = [], ""
        for x in c.get("items") or []:
            if x.get("k") == "date":
                quand = date_fr(x.get("texte"), vu)
                continue
            items.append({"qui": x.get("qui") or "systeme", "type": x.get("type") or x.get("k"),
                          "texte": " ".join((x.get("texte") or "").split())[:1500], "date": quand})
            if x.get("couverture"):
                items[-1]["couverture"] = cle_couverture(x["couverture"])
        fils[c["nom"]] = {"handle": c.get("handle", ""), "demande": bool(c.get("demande")), "messages": items[-FILS_GARDES:],
                          "lu_le": vu.strftime("%Y-%m-%d %H:%M")}
    return convs + dem, len(dem) or (brut.get("liste") or {}).get("demandes", 0), fils


def chemin_fils(compte_id):
    return os.path.join(MESSAGES, f"{compte_id}.fils.json")


def lire_fils(compte_id):
    try:
        return json.load(open(chemin_fils(compte_id), encoding="utf-8"))
    except (OSError, ValueError):
        return {}


def signature(fil):
    m = next((x for x in reversed(fil.get("messages") or []) if x["qui"] in ("eux", "nous")), None)
    return " ".join(f"{m['qui']}|{m['date']}|{m['texte']}".split())[:100].strip() if m else ""


def fusionner_messages_dom(compte_id, convs, fils, vu):
    p = os.path.join(MESSAGES, f"{compte_id}.tsv")
    ancien = {}
    for r in C.lire_tsv(p) if os.path.exists(p) else []:
        ancien.setdefault(cle_conversation(r), r)
    nouveaux = []
    for c in convs:
        nom = c["conversation"]
        if nom == "_echecs":
            continue
        f = fils.get(nom)
        if f and f.get("handle") and any(r.get("conversation") == nom and r.get("apercu") == c["apercu"]
                                         and r.get("heure") == c["heure"] and r.get("handle") and r["handle"] != f["handle"]
                                         for r in ancien.values()):
            f = None
        cle = cle_conversation(f) if f else nom
        a = ancien.get(cle)
        if a is None and cle != nom:
            a = ancien.pop(nom, None)
        if a is None:
            a = next((r for r in ancien.values() if r.get("conversation") == nom
                      and r.get("apercu") == c["apercu"] and r.get("heure") == c["heure"]), None)
            if a is not None:
                cle = cle_conversation(a)
        base = {**(a or {}), "conversation": nom, "apercu": c["apercu"], "heure": c["heure"],
                "demande": c.get("demande") or (a or {}).get("demande", "")}
        if f:
            sig = signature(f)
            base["handle"], base["demande"] = f["handle"], "oui" if f["demande"] else ""
            if a and a.get("dernier") == sig:
                ancien[cle] = base
                continue
            dernier = sig.split("|", 1)[0]
            base.update({"statut": "à lire" if dernier == "eux" else "répondu", "dernier": sig, "vu_le": vu, "change_le": vu})
        elif a and a.get("apercu") == c["apercu"] and a.get("heure") == c["heure"] and not c.get("non_lu"):
            ancien[cle] = base
            continue
        elif not c.get("non_lu") and ancienne(c["heure"], datetime.strptime(vu, "%Y-%m-%d %H:%M")):
            base.update({"statut": "ancienne", "vu_le": vu, "change_le": (a or {}).get("change_le") or vu})
            ancien[cle] = base
            continue
        else:
            base.update({"statut": "à lire", "vu_le": vu, "change_le": vu})
        ancien[cle] = base
        nouveaux.append(nom)
    return sorted(ancien.values(), key=lambda r: r.get("change_le", ""), reverse=True), nouveaux


def a_ouvrir_messages(compte_id, arretees=()):
    p = os.path.join(MESSAGES, f"{compte_id}.tsv")
    lignes = C.lire_tsv(p) if os.path.exists(p) else []
    fils = lire_fils(compte_id)
    echecs = fils.get("_echecs", {})

    def choisir(items, demandes):
        out = []
        for it in items:
            c = _item_liste(it)
            if not c["conversation"] or c["conversation"] in arretees:
                continue
            if not c["non_lu"] and not demandes and ancienne(c["heure"]):
                continue
            if int((echecs.get(c["conversation"]) or {}).get("n", 0)) >= 3 and not c["non_lu"]:
                continue
            a = next((r for r in lignes if r.get("conversation") == c["conversation"]
                      and r.get("apercu") == c["apercu"] and r.get("heure") == c["heure"]), None)
            f = fils.get(cle_conversation(a) if a else c["conversation"]) or fils.get(c["conversation"]) or {}
            if a is None or c["non_lu"] or (demandes and not a.get("dernier")) \
                    or (a.get("statut") == "à lire" and f.get("lu_le", "") < a.get("change_le", "")):
                out.append(c["conversation"])
        return out
    return choisir


def _registre(compte_id):
    return C.lire_tsv(Y.chemin(compte_id)) if os.path.exists(Y.chemin(compte_id)) else []


def analyser(compte, brut):
    meta = {}
    try:
        meta = json.load(open(os.path.join(brut, "meta.json"), encoding="utf-8"))
    except (OSError, ValueError):
        pass
    vu = datetime.strptime(meta.get("moment") or datetime.now().strftime("%Y-%m-%d %H:%M"), "%Y-%m-%d %H:%M")
    pm = next(iter(T.lire_jsonl(os.path.join(brut, "messages.jsonl"))), {})
    if os.path.exists(os.path.join(brut, "studio.jsonl")):
        pages = T.lire_jsonl(os.path.join(brut, "studio.jsonl"))
        com = lire_studio(pages, vu, (compte.get("identifiant") or "").lstrip("@"), _registre(compte["id"])) \
            if any("commentsV2" in p.get("url", "") for p in pages) else None
    else:
        pc = next(iter(T.lire_jsonl(os.path.join(brut, "commentaires.jsonl"))), {})
        com = lire_commentaires(pc.get("text") or "", vu) if pc else None
    fils = {}
    if os.path.exists(os.path.join(brut, "messages-dom.json")):
        bm = json.load(open(os.path.join(brut, "messages-dom.json"), encoding="utf-8"))
        msg, demandes, fils = lire_messages_dom(bm, vu) if (bm.get("liste") or {}).get("items") is not None else (None, 0, {})
        if msg == [] and not (bm.get("liste") or {}).get("url", "").startswith("https://www.tiktok.com/messages"):
            msg = None
    else:
        msg, demandes = lire_messages(pm.get("text") or "") if pm else (None, 0)
    urls = [p.get("final_url") or "" for p in T.lire_jsonl(os.path.join(brut, "ouverture.jsonl"))] \
        if os.path.exists(os.path.join(brut, "ouverture.jsonl")) else []
    if os.path.exists(os.path.join(brut, "messages-dom.json")):
        urls.append(((json.load(open(os.path.join(brut, "messages-dom.json"), encoding="utf-8")).get("liste") or {}).get("url") or ""))
    deconnecte = any("tiktok.com/login" in u for u in urls)
    return {"vu": vu.strftime("%Y-%m-%d %H:%M"), "commentaires": com, "messages": msg, "demandes": demandes, "fils": fils,
            "deconnecte": deconnecte}


STATUT_DISPARU = "disparu"
PROTEGES_DISPARU = Y.MANUELS - {"réponse proposée"}


def reponses_disparues(commentaires, registre, vu, debut_json):
    if not debut_json:
        return set()
    lues = {}
    for c in commentaires:
        if c.get("parent"):
            lues.setdefault(c["parent"], set()).add(c["id"])
    complets = {c["id"] for c in commentaires if not c.get("parent") and c["id"] in lues and not c.get("_fil_incomplet")
                and len(lues[c["id"]]) >= int(c.get("reponses") or 0)}
    complets |= {c["id"] for c in commentaires if not c.get("parent") and c["id"] not in lues and not int(c.get("reponses") or 0)}
    return {r["id"] for r in registre if r.get("parent") in complets and r["id"] not in lues.get(r["parent"], ())
            and r.get("releve", "") >= debut_json and r.get("date", "") <= vu}


def fusionner_commentaires(compte_id, commentaires, vu, registre=None):
    ancien = _registre(compte_id) if registre is None else registre
    principaux = [c for c in commentaires if not c.get("parent")]
    debut = _debut_json(compte_id)
    partis = {x["id"] for xs in disparus(principaux, ancien, vu, debut).values() for x in xs}
    partis |= reponses_disparues(commentaires, ancien, vu, debut)
    revus = {r["id"] for r in ancien if (r.get("releve") or "") > vu}
    partis -= revus
    lignes, nouveaux = Y.fusionner(compte_id, [{k: v for k, v in c.items() if not k.startswith("_")} for c in commentaires])
    n = 0
    for r in lignes:
        if r["id"] in partis and r.get("statut") not in PROTEGES_DISPARU and r.get("statut") != STATUT_DISPARU:
            r["statut"] = STATUT_DISPARU
            n += 1
    return lignes, nouveaux, n


PRIORITE_STATUT = ("réponse envoyée", "réponse proposée", "ignoré")


def migrer_cid(compte, essai=True, journal=print, attente=()):
    handle = (compte.get("identifiant") or "").lstrip("@")
    id_cid, cid_ids = {}, {}
    archives = []
    for s in glob.glob(os.path.join(RACINE, "comptes", "releves-bruts", compte["id"], "*-interactions-t*", "studio.jsonl")):
        try:
            archives.append((json.load(open(os.path.join(os.path.dirname(s), "meta.json"), encoding="utf-8"))["moment"], s))
        except (OSError, ValueError, KeyError):
            pass
    for moment, s in sorted(archives):
        pages = T.lire_jsonl(s)
        if any("commentsV2" in p.get("url", "") for p in pages):
            for l in lire_studio(pages, datetime.strptime(moment, "%Y-%m-%d %H:%M"), handle):
                if l.get("cid"):
                    id_cid.setdefault(l["id"], set()).add(l["cid"])
                    cid_ids.setdefault(l["cid"], set()).add(l["id"])
    avant = _registre(compte["id"])
    lignes = [dict(r) for r in avant]
    rapport = []
    for r in lignes:
        cs = id_cid.get(r["id"], set())
        if len(cs) == 1 and not r.get("cid"):
            r["cid"] = next(iter(cs))
        elif len(cs) > 1:
            rapport.append(f"{r['id']} ({r.get('auteur')}): same fingerprint for {len(cs)} comments, no cid written")
    envoyes = {e["ref"].split("|", 2)[2] for e in T.lire_jsonl(os.path.join(Y.DOSSIER, "envois.jsonl"))
               if e.get("ref", "").startswith(f"{compte['id']}|ttc|")}
    groupes = {}
    for r in lignes:
        if r.get("cid"):
            groupes.setdefault(r["cid"], []).append(r)
    partis, parent_de = set(), {}
    for cid, g in groupes.items():
        if len(g) < 2:
            continue
        refs = [r["id"] for r in g if r["id"] in envoyes or r["id"] in attente]
        if len(refs) > 1:
            rapport.append(f"cid {cid}: {len(refs)} rows referenced by a sent reply (envois.jsonl) or a pending draft "
                           f"(Routines) ({', '.join(refs)}): NOT merged")
            continue
        g.sort(key=lambda r: (r.get("releve", ""), r.get("date", "")))
        recent = g[-1]
        garde = next((r for r in g if r["id"] in envoyes), None) or next(
            (r for r in g if r["id"] in attente), None) or next(
            (r for r in reversed(g) if r.get("statut") in Y.MANUELS), None) or recent
        statut = next((x for x in PRIORITE_STATUT if any(r.get("statut") == x for r in g)), recent.get("statut"))
        rapport.append(f"cid {cid}: " + " + ".join(f"{r['id']} {r.get('auteur')} [{r.get('statut')}]" for r in g)
                       + f" -> {garde['id']} {recent.get('auteur')} [{statut}]")
        for k in Y.CHAMPS:
            if k != "id":
                garde[k] = recent.get(k, "")
        garde["statut"] = statut
        for r in g:
            if r is not garde:
                partis.add(r["id"])
                parent_de[r["id"]] = garde["id"]
    for r in lignes:
        if r.get("parent") in parent_de:
            rapport.append(f"reply {r['id']}: parent {r['parent']} -> {parent_de[r['parent']]}")
            r["parent"] = parent_de[r["parent"]]
    apres = sorted((r for r in lignes if r["id"] not in partis), key=lambda r: (r["date"], r["id"]), reverse=True)
    if not essai and (apres != avant):
        sauve = os.path.join(Y.DOSSIER, "sauvegardes", f"{compte['id']}-{datetime.now().strftime('%Y%m%d-%H%M')}-avant-cid.tsv")
        os.makedirs(os.path.dirname(sauve), exist_ok=True)
        shutil.copy2(Y.chemin(compte["id"]), sauve)
        journal(f"{compte['id']}: backup {sauve}")
        Y.ecrire(compte["id"], apres)
    return avant, apres, rapport


def ecrire(compte, res, essai):
    bilan = [f"{compte['id']}:"]
    if res.get("deconnecte"):
        bilan.append(f"logged out of TikTok in browser-agents profile {compte.get('profil_agents') or '?'}"
                     " (pages redirected to the login): reconnect it (« Se reconnecter », you type the password);")
    if res["commentaires"] is None:
        bilan.append("Comments page unreadable (login? language?)")
    else:
        with Y.verrou():
            lignes, nouveaux, partis = fusionner_commentaires(compte["id"], res["commentaires"], res["vu"])
            if not essai:
                Y.ecrire(compte["id"], lignes)
        att = [r for r in lignes if r["statut"] == "à répondre"]
        n_rep = sum(1 for c in res["commentaires"] if c.get("parent"))
        bilan.append(f"{C.pl(len(res['commentaires']) - n_rep, 'comment')} read"
                     + (f" and {C.pl(n_rep, 'reply', 'replies')} in the threads" if n_rep else "")
                     + f", {nouveaux} new, {len(att)} to answer"
                     + (f", {partis} gone from Studio" if partis else "") + ";")
        if res.get("controle"):
            bilan.append(res["controle"] + ";")
    if res["messages"] is None:
        bilan.append("message inbox unreadable")
    else:
        with Y.verrou():
            if res.get("fils") is not None and (res["fils"] or any("non_lu" in m for m in res["messages"])):
                lignes, nouveaux = fusionner_messages_dom(compte["id"], res["messages"], res["fils"], res["vu"])
                if not essai:
                    tous = lire_fils(compte["id"])
                    ech = tous.get("_echecs", {})
                    for nom, err in res["fils"].get("_echecs", {}).items():
                        ech[nom] = {"n": int((ech.get(nom) or {}).get("n", 0)) + 1, "erreur": err, "le": res["vu"]}
                    for nom, f in res["fils"].items():
                        if nom == "_echecs":
                            continue
                        cle = cle_conversation(f)
                        if f.get("lu_le", "") >= (tous.get(cle) or {}).get("lu_le", ""):
                            tous[cle] = f
                            vieux = tous.get(nom)
                            if cle != nom and vieux is not None and cle_conversation(vieux) == cle:
                                del tous[nom]
                            ech.pop(nom, None)
                    tous["_echecs"] = ech
                    tmp = chemin_fils(compte["id"]) + f".{os.getpid()}.tmp"
                    with open(tmp, "w", encoding="utf-8") as f:
                        json.dump(tous, f, ensure_ascii=False, indent=1)
                    os.replace(tmp, chemin_fils(compte["id"]))
            else:
                lignes, nouveaux = fusionner_messages(compte["id"], res["messages"], res["vu"])
            if not essai:
                ecrire_messages(compte["id"], lignes)
        n_dem = sum(1 for m in res["messages"] if m.get("demande"))
        lues = [n for n in (res.get("fils") or {}) if n != "_echecs"]
        rates = list(((res.get("fils") or {}).get("_echecs") or {}))
        bilan.append((f"{C.pl(len(lues), 'conversation')} opened and read, " if lues else "")
                     + (f"{len(rates)} could not be opened ({', '.join(rates[:4])}), " if rates else "")
                     + f"{C.pl(len(res['messages']) - n_dem, 'conversation')}, {len(nouveaux)} with news"
                     + (f" ({', '.join(nouveaux[:6])})" if nouveaux else "")
                     + (f", {C.pl(res['demandes'], 'message request')} pending" if res["demandes"] else ""))
    print(" ".join(bilan) + (" (dry run: nothing written)" if essai else ""))
    return res["commentaires"] is not None and res["messages"] is not None


COUPURE = None


def _coupure(e):
    return isinstance(e, (ConnectionError, TimeoutError)) or type(e).__name__.startswith("ConnectionClosed")


def relever(compte, essai=False):
    global COUPURE
    COUPURE = None
    if not compte.get("profil_agents"):
        print(f"{compte['id']}: no browser-agents profile")
        return False
    if essai:
        print(f"{compte['id']}: dry run: a browser-agents task (profile {compte['profil_agents']}, TikTok Studio comments and messages) "
              f"would read {compte.get('identifiant')}; none created, nothing read")
        return True
    try:
        tache = T.admin("task", "add", compte["profil_agents"],
                        f"[relevé auto] {compte.get('identifiant')} : commentaires et messages, lecture seule (tableau du contenu)",
                        "--sites", "tiktok.com", "--egress", "home", "--quiet").strip().splitlines()[-1].strip()
    except Exception as e:
        print(f"{compte['id']}: browser-agents task could not be created ({str(e)[-200:]})")
        return False
    moment = datetime.now().strftime("%Y-%m-%d %H:%M")
    brut = tempfile.mkdtemp(prefix=f"interactions-{compte['id']}-") if essai else os.path.join(
        RACINE, "comptes", "releves-bruts", compte["id"], f"{moment[:10]}-interactions-t{tache}")
    os.makedirs(brut, exist_ok=True)
    try:
        with open(os.path.join(brut, "meta.json"), "w", encoding="utf-8") as f:
            json.dump({"compte": compte["id"], "tache": tache, "moment": moment}, f)
        lu = T.lire(tache, [STUDIO], os.path.join(brut, "ouverture.jsonl"), "--text-chars", "300")
        if not lu or lu[0].get("needs") or "tiktokstudio" not in (lu[0].get("final_url") or ""):
            raise RuntimeError(f"TikTok Studio pas ouvert (connexion ?) : {(lu[0] if lu else {}).get('final_url', 'aucune page')}")
        ancien = {l["id"]: l for l in C.lire_tsv(Y.chemin(compte["id"]))} if os.path.exists(Y.chemin(compte["id"])) else {}
        handle = (compte.get("identifiant") or "").lstrip("@")

        racine = lambda i: (ancien.get(i) or {}).get("parent") or i
        suivis = {racine(e["ref"].split("|", 2)[2]) for e in T.lire_jsonl(os.path.join(Y.DOSSIER, "envois.jsonl"))
                  if e.get("etat") == "envoye" and e.get("ref", "").startswith(f"{compte['id']}|ttc|")}
        for l in ancien.values():
            if l.get("parent") and l.get("statut") == "de la chaîne":
                suivis.add(l["parent"])
        try:
            suivis -= Y.suivis_arretes(compte["id"])["fils"]
        except Exception as e:
            print(f"{compte['id']}: list of stopped conversations unreadable ({str(e)[-120:]}): no thread expanded")
            suivis = set()

        gardees = capter_studio(tache, lambda principaux: fils_a_deplier(principaux, ancien, suivis),
                                lambda m: print(f"{compte['id']}: {m}"))
        with open(os.path.join(brut, "studio.jsonl"), "w", encoding="utf-8") as f:
            for g in gardees:
                f.write(json.dumps(g, ensure_ascii=False) + "\n")
        try:
            arretees = Y.suivis_arretes(compte["id"])["conversations"]
        except Exception as e:
            print(f"{compte['id']}: list of stopped conversations unreadable ({str(e)[-120:]}): no conversation opened")
            arretees = None
        choix = a_ouvrir_messages(compte["id"], arretees or ())
        bm = capter_messages(tache, (lambda items, dem: []) if arretees is None else choix,
                             lambda m: print(f"{compte['id']}: {m}"))
        with open(os.path.join(brut, "messages-dom.json"), "w", encoding="utf-8") as f:
            json.dump(bm, f, ensure_ascii=False, indent=1)
        res = analyser(compte, brut)
        ecart = 0
        if res["commentaires"] is not None:
            res["controle"], ecart = controle(compte, [c for c in res["commentaires"] if not c["parent"]], brut)
        ok = ecrire(compte, res, essai)
        if ecart:
            print(f"{compte['id']}: {C.pl(ecart, 'comment')} reported by the TikTok API on one video and missing from Studio: "
                  "reading to check (comptes/releves-bruts/…/controle.json)")
            ok = False
        T.admin("task", "set", tache, "termine" if ok else "echec")
        return ok
    except Exception as e:
        COUPURE = e if _coupure(e) else None
        print(f"{compte['id']}: update interrupted: {type(e).__name__} {str(e)[-300:]}")
        try:
            T.admin("task", "set", tache, "echec", "--detail", str(e)[-300:])
        except Exception:
            pass
        return False
    finally:
        if essai:
            shutil.rmtree(brut, ignore_errors=True)


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("comptes", nargs="*", metavar="account")
    ap.add_argument("--all", dest="tous", action="store_true", help="every TikTok account that is not hidden or stopped")
    ap.add_argument("--dry-run", dest="essai", action="store_true", help="no browser task, nothing written")
    ap.add_argument("--replay", dest="rejouer", metavar="FOLDER", help="read an archived pass again, no browser")
    ap.add_argument("--migrate-cid", dest="migrer_cid", action="store_true",
                    help="one-off: add TikTok comment ids to an older registry and merge duplicates (backup first)")
    a = ap.parse_args(cli.translate(None, {"--tous": "--all", "--essai": "--dry-run", "--rejouer": "--replay",
                                           "--migrer-cid": "--migrate-cid"}))
    T.A_BLANC = a.essai
    if a.migrer_cid:
        try:
            attente = [b["ref"] for b in Y.brouillons_en_attente()]
        except Exception as e:
            sys.exit(f"pending drafts unreadable in Routines ({str(e)[-160:]}): nothing migrated")
        for c in T.comptes_vises(a.comptes, a.tous):
            ids = {r.split("|", 2)[2] for r in attente if r.startswith(f"{c['id']}|ttc|")}
            with Y.verrou():
                avant, apres, rapport = migrer_cid(c, a.essai, attente=ids)
            print(f"{c['id']}: {len(avant)} rows -> {len(apres)}, {sum(1 for r in apres if r.get('cid'))} with cid"
                  + (" (dry run: nothing written)" if a.essai else ""))
            for l in rapport:
                print("  " + l)
        return
    if a.rejouer:
        (c,) = T.comptes_vises(a.comptes, False)
        ecrire(c, analyser(c, a.rejouer), a.essai)
        return
    vises = T.comptes_vises(a.comptes, a.tous)
    coupes_ids = {c["id"] for c in vises} - {c["id"] for c in Y.sans_coupes(vises)}
    cs = [c for c in vises if not c.get("hors_service") and c["id"] not in coupes_ids]
    for c in vises:
        if c.get("hors_service"):
            print(f"{c['id']}: down, skipped ({c['hors_service']})")
    if vises and not cs:
        return
    if not cs:
        sys.exit("No TikTok account to check.")
    ok = 0
    for c in cs:
        bon = relever(c, a.essai)
        if not bon and COUPURE is not None:
            print(f"{c['id']}: connection lost, retrying in 30 s")
            time.sleep(30)
            bon = relever(c, a.essai)
        ok += bool(bon)
    sys.exit(0 if ok == len(cs) else 1)


if __name__ == "__main__":
    main()
