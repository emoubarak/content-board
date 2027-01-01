#!/usr/bin/env python3
"""Optional module, read only: comments and private messages of your TikTok accounts, read through browsie in each
account's own logged-in profile (no model), merged into comptes/commentaires/ and comptes/messages/. It never replies,
likes, accepts or deletes anything; it only expands threads and opens conversations to read them.

It reads a French-language TikTok. Needs browsie (BOARD_BROWSER_ADMIN), podman and `pip install websockets`.

    python3 board/tiktok_inbox.py <account> ...  |  --all  [--dry-run | --needed]  |  --replay <folder> <account>
"""
import argparse, asyncio, glob, hashlib, json, os, re, shutil, subprocess, sys, tempfile, time, urllib.parse, urllib.request
from datetime import datetime, timedelta

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import cli
import config
import collect as collector
import accounts as C
import tiktok_read as T
import comments_youtube as Y
import storage  # noqa: E402
import former_names  # noqa: E402

ROOT = collector.ROOT
MESSAGES = os.path.join(ROOT, "comptes", "messages")
MESSAGE_FIELDS = ["conversation", "apercu", "heure", "vu_le", "statut", "change_le", "reponse", "handle", "demande", "dernier"]
# French wording first; the English one was written without a live English page to check it against
STUDIO_HEADER = ("Tous les commentaires", "Publiés par tout le monde", "Nombre de followers", "Date du commentaire",
                 "All comments", "Posted by everyone", "Follower count", "Comment date")
DATE_COLUMN = ("Date du commentaire", "Comment date")
REPLY, DELETE = ("Répondre", "Reply"), ("Supprimer", "Delete")
AGE = re.compile(r"^(?:il y a (\d+) ?(min|h|j|sem\.?|mois|an|ans)|(\d+) ?(m|h|d|w|mo|y) ago)$")
ANSWERS = re.compile(r"^(?:Afficher (\d+) réponses?|View (\d+) repl(?:y|ies))$")
NAV_MESSAGES = {"TikTok", "Pour toi", "Explorer", "Suivis", "Amis", "Mini-dramas", "LIVE", "Messages", "Activité",
                "Importer", "Profil", "Plus", "Publier la vidéo", "Demandes de messages",
                "For You", "Explore", "Following", "Friends", "Activity", "Upload", "Profile", "More", "Message requests"}
TIME_RE = re.compile(r"^(\d{1,2}:\d\d|\d{1,2}/\d{1,2}/\d{4}|hier|Hier|lun\.|mar\.|mer\.|jeu\.|ven\.|sam\.|dim\."
                   r"|Yesterday|Mon|Tue|Wed|Thu|Fri|Sat|Sun)$")
REQUESTS = r"(?:Tu as reçu|You have) (\d+) (?:demandes?|message requests?)"
STUDIO = "https://www.tiktok.com/tiktokstudio/comment"
NOTHING_TO_READ = 3   # the exit code a Routines task (`needed`) reads as "sleep until there is something to do"
PAGE_LIMIT = 20
MAX_THREADS = 8
ALERT_GAP = (5, 0.15)
MAX_HOLE = 5
KEPT_PARAMS = ("item_id", "comment_id", "cursor", "count", "aweme_id")
SCROLL = """(()=>{const els=[...document.querySelectorAll('*')].filter(e=>e.scrollHeight>e.clientHeight+50
  &&/(auto|scroll)/.test(getComputedStyle(e).overflowY));els.sort((a,b)=>b.scrollHeight-a.scrollHeight);const e=els[0];
  if(!e){window.scrollTo(0,document.body.scrollHeight);return 'fenêtre'}e.scrollTop=e.scrollHeight;return String(e.scrollHeight)})()"""
EXPAND = r"""(async (c)=>{const norm=t=>(t||'').replace(/\s+/g,' ').trim(),re=/^(Afficher \d+ réponses?|View \d+ repl(y|ies))$/,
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


def fingerprint(*parts):
    return "tt-" + hashlib.sha1("\x1f".join(parts).encode()).hexdigest()[:16]


def date_of(age, vu):
    m = AGE.match(age.strip())
    if not m:
        return ""
    n, u = int(m.group(1) or m.group(3)), m.group(2) or {"m": "min", "d": "j", "w": "sem", "mo": "mois", "y": "an"}.get(m.group(4), m.group(4))
    delta = {"min": timedelta(minutes=n), "h": timedelta(hours=n), "j": timedelta(days=n), "mois": timedelta(days=30 * n),
             "an": timedelta(days=365 * n), "ans": timedelta(days=365 * n)}.get(u, timedelta(weeks=n))
    return (vu - delta).strftime("%Y-%m-%d %H:%M")


def read_comments(text_value, vu):
    rows_list = [l.replace("\xa0", " ").strip() for l in text_value.splitlines()]
    try:
        start_at = min(i for i, l in enumerate(rows_list) if l in DATE_COLUMN) + 1
    except ValueError:
        return None
    rows_list = [l for l in rows_list[start_at:] if l and l not in STUDIO_HEADER]
    out, i = [], 0
    while i + 3 < len(rows_list):
        if rows_list[i + 1] != "·" or not AGE.match(rows_list[i + 2]):
            i += 1
            continue
        author, age, j = rows_list[i], rows_list[i + 2], i + 3
        body = []
        while j < len(rows_list) and rows_list[j] not in REPLY:
            body.append(rows_list[j])
            j += 1
        if j >= len(rows_list):
            break
        nb = 0
        if body and ANSWERS.match(body[-1]):
            nb = int(next(g for g in ANSWERS.match(body.pop()).groups() if g))
        likes = int(body.pop()) if body and body[-1].isdigit() else 0
        j += 1
        if j < len(rows_list) and rows_list[j] in DELETE:
            j += 1
        caption = rows_list[j] if j < len(rows_list) else ""
        c_text = " ".join(body)
        out.append({"id": fingerprint(author, c_text, caption[:80]), "parent": "", "video": caption[:100], "contenu": "",
                    "auteur": author, "auteur_chaine": "", "date": date_of(age, vu), "maj": "", "likes": likes,
                    "reponses": nb, "statut": "répondu ?" if nb else "à répondre", "texte": c_text,
                    "releve": vu.strftime("%Y-%m-%d %H:%M")})
        i = j + 1
    seen, uniques = set(), []
    for c in out:
        if c["id"] not in seen:
            seen.add(c["id"])
            uniques.append(c)
    return uniques


def _one_line(t):
    return " ".join(l.replace("\xa0", " ").strip() for l in (t or "").splitlines() if l.strip())


def _caption_text(desc):
    return next((l.replace("\xa0", " ").strip() for l in (desc or "").splitlines() if l.strip()), "")


def _field(d, *names_list):
    for n in names_list:
        if isinstance(d, dict) and d.get(n) not in (None, ""):
            return d[n]
    return None


def _author(c):
    u = c.get("user") or {}
    return _field(u, "uniqueId", "unique_id", "uniqueID") or _field(c, "uniqueId", "unique_id", "uniqueID") or ""


def _list(j):
    if isinstance(j, dict):
        for k in ("comments", "reply_comments", "replyComments", "data"):
            v = j.get(k)
            if isinstance(v, list):
                return v
            if isinstance(v, dict):
                under = _list(v)
                if under:
                    return under
    return []


def ids_by_cid(register):
    return {r["cid"]: r["id"] for r in register or [] if r.get("cid")}


def read_studio(pages, vu, handle, register=None):
    per_cid = ids_by_cid(register)
    reading = vu.strftime("%Y-%m-%d %H:%M")
    date = lambda ts: datetime.fromtimestamp(int(ts)).strftime("%Y-%m-%d %H:%M") if str(ts or "").isdigit() else ""
    main_ones, seen_cids, threads, incomplete = [], {}, {}, set()
    for p in pages:
        try:
            j = json.loads(p.get("body") or "")
        except ValueError:
            continue
        if "commentsV2" in p.get("url", ""):
            for c in _list(j):
                item = c.get("item") or {}
                caption = _caption_text(item.get("desc"))
                l = {"id": fingerprint(_author(c), _one_line(c.get("text")), caption[:80]), "parent": "",
                     "video": caption[:100], "contenu": "", "auteur": _author(c), "auteur_chaine": "",
                     "date": date(c.get("createTime")), "maj": "", "likes": int(c.get("likeCount") or 0),
                     "reponses": int(c.get("replyCount") or 0), "texte": _one_line(c.get("text")), "releve": reading,
                     "cid": str(c.get("commentId") or ""), "_cid": str(c.get("commentId") or ""), "_video_id": str(item.get("itemId") or ""),
                     "_ts": int(c.get("createTime") or 0), "_n_studio": int(item.get("commentCount") or 0)}
                l["statut"] = "de la chaîne" if l["auteur"] == handle else ("répondu ?" if l["reponses"] else "à répondre")
                if l["_cid"] not in seen_cids:
                    seen_cids[l["_cid"]] = l
                    main_ones.append(l)
        else:
            q = urllib.parse.parse_qs(urllib.parse.urlparse(p.get("url", "")).query)
            parent = (q.get("comment_id") or [""])[0]
            if parent:
                threads.setdefault(parent, []).extend(_list(j))
                if isinstance(j, dict) and j.get("has_more"):
                    incomplete.add(parent)
    taken = {p["id"] for p in main_ones}
    for p in main_ones:
        known = per_cid.get(p["cid"])
        if known and known != p["id"] and known not in taken:
            taken.discard(p["id"])
            taken.add(known)
            p["id"] = known
    replies, main_ids = [], {p["id"] for p in main_ones}
    for cid, rs in threads.items():
        father = seen_cids.get(cid)
        if not father:
            continue
        father["_fil_incomplet"] = cid in incomplete
        rs = sorted({str(_field(r, "cid", "commentId") or id(r)): r for r in rs}.values(),
                    key=lambda r: int(_field(r, "create_time", "createTime") or 0))
        our_cids = {str(_field(r, "cid", "commentId")) for r in rs if _author(r) == handle}
        first_one = min((int(_field(r, "create_time", "createTime") or 0) for r in rs if _author(r) == handle), default=0)
        for r in rs:
            a = _author(r)
            if not a:
                continue
            ts = int(_field(r, "create_time", "createTime") or 0)
            text_value = _one_line(_field(r, "text") or "")
            aimed = str(_field(r, "reply_to_reply_id", "replyToReplyId") or "0")
            if a == handle:
                status = "de la chaîne"
            elif aimed in our_cids or (aimed == "0" and a == father["auteur"] and first_one and ts > first_one):
                status = "à répondre"
            else:
                status = "dans le fil"
            ident = fingerprint(a, text_value, father["video"][:80])
            if ident in main_ids:
                ident = fingerprint(a, text_value, father["video"][:80], father["id"])
            cid_r = str(_field(r, "cid", "commentId") or "")
            if per_cid.get(cid_r) and per_cid[cid_r] != ident and per_cid[cid_r] not in main_ids:
                ident = per_cid[cid_r]
            replies.append({"id": ident, "cid": cid_r, "parent": father["id"], "video": father["video"], "contenu": "", "auteur": a,
                             "auteur_chaine": "", "date": date(ts), "maj": "",
                             "likes": int(_field(r, "digg_count", "likeCount") or 0), "reponses": 0, "statut": status,
                             "texte": text_value, "releve": reading})
    return main_ones + replies


def cover_key(url):
    """Stable key of a TikTok post image (file name before "~"): the signed URL changes at every read."""
    m = re.search(r"/([A-Za-z0-9_-]{16,})~", url or "")
    return m.group(1) if m else ""


# where browsie workers publish their debugging port (`podman ps`)
CDP = config.get("BOARD_BROWSER_CDP", "127.0.0.1:93")


def _ws_page(task_item, open_it=None):
    output = subprocess.run(["podman", "ps", "--format", "{{.Names}} {{.Ports}}"], capture_output=True, text=True).stdout
    row = next((l for l in output.splitlines() if l.split() and f"-t{task_item}_" in l.split()[0]), "")
    port = next((p.split(":")[1].split("-")[0] for p in row.split() if p.startswith(CDP)), None)
    if not port:
        raise RuntimeError(f"navigateur du worker de la tâche {task_item} introuvable")
    pages = [x for x in json.load(urllib.request.urlopen(f"http://127.0.0.1:{port}/json", timeout=10))
             if x.get("type") == "page" and "tiktok.com" in x.get("url", "")]
    if not pages and open_it:
        req = urllib.request.Request(f"http://127.0.0.1:{port}/json/new?{open_it}", method="PUT")
        pages = [json.load(urllib.request.urlopen(req, timeout=20))]
    if not pages:
        raise RuntimeError("page TikTok introuvable dans le worker")
    return pages[0]["webSocketDebuggerUrl"]


def _archived_url(url):
    u = urllib.parse.urlparse(url)
    q = {k: v for k, v in urllib.parse.parse_qs(u.query).items() if k in KEPT_PARAMS}
    return u._replace(query=urllib.parse.urlencode(q, doseq=True)).geturl()


def capture_studio(task_item, to_expand, journal=print):
    import websockets

    async def session():
        n, tracked, waiting, kept_ones, results = 0, {}, {}, [], {}
        async with websockets.connect(_ws_page(task_item, STUDIO), max_size=None) as ws:
            async def call_item(method_name, params=None, body_of=None):
                nonlocal n
                n += 1
                if body_of:
                    tracked[n] = body_of
                await ws.send(json.dumps({"id": n, "method": method_name, "params": params or {}}))
                return n

            async def pomper(duree, is_done=lambda: False):
                end_value = time.time() + duree
                while time.time() < end_value and not is_done():
                    try:
                        m = json.loads(await asyncio.wait_for(ws.recv(), timeout=0.5))
                    except asyncio.TimeoutError:
                        continue
                    if m.get("method") == "Network.responseReceived":
                        url = m["params"]["response"]["url"]
                        if "tiktok.com" in url and "comment" in url.lower() and ("/api/" in url):
                            waiting[m["params"]["requestId"]] = url
                    elif m.get("method") == "Network.loadingFinished" and m["params"]["requestId"] in waiting:
                        url = waiting.pop(m["params"]["requestId"])
                        await call_item("Network.getResponseBody", {"requestId": m["params"]["requestId"]}, body_of=url)
                    elif "id" in m and m["id"] in tracked:
                        kept_ones.append({"url": _archived_url(tracked.pop(m["id"])), "body": (m.get("result") or {}).get("body", "")})
                    elif "id" in m:
                        results[m["id"]] = (m.get("result") or {}).get("result", {}).get("value")

            def pages_v2():
                out = []
                for g in kept_ones:
                    if "commentsV2" in g["url"]:
                        try:
                            out.append(json.loads(g["body"]))
                        except ValueError:
                            pass
                return out

            def enough():
                ps = pages_v2()
                return bool(ps) and ps[-1].get("hasMore") is False

            await call_item("Network.enable")
            await call_item("Page.navigate", {"url": STUDIO})
            await pomper(15, lambda: bool(pages_v2()))
            await pomper(5)
            for _ in range(PAGE_LIMIT):
                if enough():
                    break
                before = len(pages_v2())
                for trial in range(3):
                    await call_item("Runtime.evaluate", {"expression": SCROLL, "returnByValue": True})
                    await pomper(7, lambda: len(pages_v2()) > before)
                    if len(pages_v2()) > before:
                        break
                if len(pages_v2()) == before:
                    journal(f"the list stops loading after {C.pl(before, 'page')}, without reaching the end")
                    break
                await pomper(2)
            main_ones = [c for p in pages_v2() for c in _list(p)]
            for c in to_expand(main_ones)[:MAX_THREADS]:
                rid = await call_item("Runtime.evaluate", {"expression": f"{EXPAND}({json.dumps(c, ensure_ascii=False)})",
                                                       "returnByValue": True, "awaitPromise": True})
                await pomper(90, lambda: rid in results)
                await pomper(8)
                journal(f"thread of {c['auteur']}: {results.get(rid) or 'no response from the page'}")
            await pomper(2)
        return kept_ones

    return asyncio.run(session())


TO_ANSWER = ("à répondre", "réponse proposée")


def threads_to_expand(main_ones, former, tracked):
    per_cid = ids_by_cid(former.values())
    children, waits = {}, set()
    for l in former.values():
        if l.get("parent") and l.get("statut") != GONE_STATUS:
            children[l["parent"]] = children.get(l["parent"], 0) + 1
            if l.get("statut") in TO_ANSWER:
                waits.add(l["parent"])
    out = []
    for c in main_ones:
        ident = per_cid.get(str(c.get("commentId") or "")) or fingerprint(
            _author(c), _one_line(c.get("text")), _caption_text((c.get("item") or {}).get("desc"))[:80])
        n = int(c.get("replyCount") or 0)
        if ident in tracked and (n > children.get(ident, 0) or (0 < n < children.get(ident, 0) and ident in waits)):
            out.append({"auteur": _author(c), "extrait": _one_line(c.get("text"))[:30], "cid": str(c.get("commentId"))})
    return out


def json_readings_since(account_id_value, moment):
    n = 0
    for s in glob.glob(os.path.join(ROOT, "comptes", "releves-bruts", account_id_value, "*-interactions-t*", "studio.jsonl")):
        try:
            n += json.load(open(os.path.join(os.path.dirname(s), "meta.json"), encoding="utf-8"))["moment"] > (moment or "")
        except (OSError, ValueError, KeyError):
            pass
    return n


def _json_start(account_id_value):
    meta_list = glob.glob(os.path.join(ROOT, "comptes", "releves-bruts", account_id_value, "*-interactions-t*", "studio.jsonl"))
    moments = []
    for s in meta_list:
        try:
            moments.append(json.load(open(os.path.join(os.path.dirname(s), "meta.json"), encoding="utf-8"))["moment"])
        except (OSError, ValueError, KeyError):
            pass
    return min(moments, default="")


def gone(main_ones, register, vu, json_start):
    ts = [p["_ts"] for p in main_ones if p.get("_ts")]
    if not ts or not json_start:
        return {}
    read_items, bottom = {p["id"] for p in main_ones}, datetime.fromtimestamp(min(ts)).strftime("%Y-%m-%d %H:%M")
    rest_part = sorted((r for r in register if not r.get("parent") and r.get("releve", "") >= json_start
                    and bottom <= r.get("date", "") <= vu), key=lambda r: (r["date"], r["id"]))
    out, hole = {}, []
    for r in rest_part + [None]:
        if r is not None and r["id"] not in read_items:
            hole.append(r)
            continue
        if len(hole) <= MAX_HOLE:
            for x in hole:
                out.setdefault(" ".join(x.get("video", "").split())[:60], []).append(x)
        hole = []
    return out


def control_item(account, main_ones, raw_value, videos=None, register=None, vu=None, json_start=None):
    if videos is None:
        try:
            import tiktok_api as A
            if not A.available_flag(account["id"]):
                return "API check: account not authorized", 0
            videos = A.read_it(account)["videos"]
        except Exception as e:
            return f"API check failed ({str(e)[-120:]})", 0
    if register is None:
        register = C.read_tsv(Y.file_path(account["id"])) if os.path.exists(Y.file_path(account["id"])) else []
    sent_items = gone(main_ones, register, vu or datetime.now().strftime("%Y-%m-%d %H:%M"),
                      _json_start(account["id"]) if json_start is None else json_start)
    oldest = min((p["_ts"] for p in main_ones if p.get("_ts")), default=0)
    rows_list, max_gap, authors = [], 0, []
    for v in videos:
        if not oldest or int(v.get("create_time") or 0) < oldest:
            continue
        seen = [p for p in main_ones if p.get("_video_id") == str(v["id"])]
        n_seen = len(seen) + sum(p["reponses"] for p in seen)
        n_api = int(v.get("comment_count") or 0)
        title_text = _caption_text(v.get("title"))[:60]
        v_sent = sent_items.get(" ".join(_caption_text(v.get("title")).split())[:60], []) if title_text else []
        n_sent = sum(1 + int(r.get("reponses") or 0) for r in v_sent)
        n_studio = max((p.get("_n_studio") or 0 for p in seen), default=0)
        n_sent = min(n_sent, max(0, n_api - n_seen), max(0, n_studio - n_seen) if n_studio else n_sent)
        rows_list.append({"video": str(v["id"]), "titre": title_text, "api": n_api, "studio": n_seen, "disparus": n_sent})
        if n_sent:
            authors += [r.get("auteur", "?") for r in v_sent]
        if n_api - n_seen - n_sent > max(ALERT_GAP[0], ALERT_GAP[1] * n_api):
            max_gap = max(max_gap, n_api - n_seen - n_sent)
    with open(os.path.join(raw_value, "controle.json"), "w", encoding="utf-8") as f:
        json.dump({"lecture_depuis": oldest, "videos": rows_list}, f, ensure_ascii=False, indent=1)
    gaps = [l for l in rows_list if l["api"] > l["studio"] + l["disparus"]]
    n_sent = sum(l["disparus"] for l in rows_list)
    text_value = (f"API check: {C.pl(sum(l['api'] for l in rows_list), 'comment')} reported on {C.pl(len(rows_list), 'covered video')}, "
             f"{sum(l['studio'] for l in rows_list)} seen in Studio"
             + (f", {n_sent} gone from Studio (deleted or hidden: {', '.join(sorted(set(authors))[:4])})"
                if n_sent else "")
             + ("" if not gaps else "; gap: " + ", ".join(
                 f"\"{l['titre'][:30]}\" {l['api'] - l['studio'] - l['disparus']}" for l in gaps[:4])))
    return text_value, max_gap


def read_messages(text_value):
    rows_list = [l.replace("\xa0", " ").strip() for l in text_value.splitlines() if l.strip()]
    requests = next((int(m.group(1)) for l in rows_list for m in [re.search(REQUESTS, l)] if m), 0)
    try:
        start_at = [i for i, l in enumerate(rows_list) if l == "Messages"][-1] + 1
    except IndexError:
        return None, requests
    rows_list = [l for l in rows_list[start_at:] if l not in NAV_MESSAGES and not re.match(REQUESTS, l)]
    convs, k = [], 0
    while k + 2 < len(rows_list):
        if TIME_RE.match(rows_list[k + 2]) and not TIME_RE.match(rows_list[k]):
            convs.append({"conversation": rows_list[k], "apercu": rows_list[k + 1], "heure": rows_list[k + 2]})
            k += 3
        else:
            k += 1
    return convs, requests


def conversation_key(row):
    h = (row.get("handle") or "").strip()
    if not h:
        return row.get("conversation", "")
    return h if h.startswith("@") else "@" + h


def merge_messages(account_id_value, convs, vu):
    p = os.path.join(MESSAGES, f"{account_id_value}.tsv")
    former = {r["conversation"]: r for r in C.read_tsv(p)} if os.path.exists(p) else {}
    new_ones = []
    for c in convs:
        a = former.get(c["conversation"])
        if a and a.get("apercu") == c["apercu"] and a.get("heure") == c["heure"]:
            continue
        status = "à lire"
        if a and a.get("statut") in ("réponse envoyée",) and a.get("reponse", "")[:60] == c["apercu"][:60]:
            status = "répondu"
        former[c["conversation"]] = {**(a or {}), **c, "vu_le": vu, "statut": status, "change_le": vu}
        new_ones.append(c["conversation"])
    return sorted(former.values(), key=lambda r: r.get("change_le", ""), reverse=True), new_ones


def write_messages(account_id_value, rows_list):
    os.makedirs(MESSAGES, exist_ok=True)
    p = os.path.join(MESSAGES, f"{account_id_value}.tsv")
    tmp = p + f".{os.getpid()}.tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        f.write("\t".join(storage.header_for(p, MESSAGE_FIELDS)) + "\n")
        for r in rows_list:
            f.write("\t".join(" ".join(str(r.get(k, "")).split()) for k in MESSAGE_FIELDS) + "\n")
    os.replace(tmp, p)


MESSAGES_URL = "https://www.tiktok.com/messages?lang=" + config.get("BOARD_TIKTOK_LANG", "fr")
MAX_OPENINGS = 10
OPENING_AGE_DAYS = 14
MAX_REQUESTS = 5
KEPT_THREADS = 30
LIST_JS = r"""(()=>{const t=e=>((e&&e.innerText)||'').trim();
  const items=[...document.querySelectorAll('[data-e2e="dm-new-conversation-item"]')].map(e=>({
    nom:t(e.querySelector('[data-e2e="dm-new-conversation-nickname"]')),
    lignes:(e.innerText||'').split('\n').map(x=>x.trim()).filter(Boolean),
    non_lu:t(e.querySelector('[data-e2e="dm-new-conversation-unread"]'))}));
  const l=document.querySelector('[data-e2e="dm-new-conversation-list"]');
  const m=/(?:Tu as reçu|You have) (\d+) (?:demandes?|message requests?)/.exec((l&&l.innerText)||'');
  return JSON.stringify({items,demandes:m?+m[1]:0,url:location.href})})()"""
OPEN_JS = r"""(async (nom)=>{const pause=ms=>new Promise(r=>setTimeout(r,ms)),plat=t=>(t||'').replace(/\s+/g,' ').trim();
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
SCROLL_LIST_JS = r"""((haut)=>{const it=document.querySelector('[data-e2e="dm-new-conversation-item"]');if(!it)return 'vide';
  let e=it.parentElement;while(e&&!(e.scrollHeight>e.clientHeight+20&&/(auto|scroll)/.test(getComputedStyle(e).overflowY)))e=e.parentElement;
  if(!e)return 'fin';if(haut){e.scrollTop=0;return 'haut'}
  if(e.scrollTop+e.clientHeight>=e.scrollHeight-5)return 'fin';e.scrollTop+=Math.max(150,e.clientHeight*0.8);return 'ok'})"""
REQUESTS_JS = r"""(async ()=>{const pause=ms=>new Promise(r=>setTimeout(r,ms));
  const cherche=()=>{const l=document.querySelector('[data-e2e="dm-new-conversation-list"]')||document.body;
    return [...l.querySelectorAll('*')].find(x=>!x.children.length&&['Demandes de messages','Message requests'].includes((x.innerText||'').trim()))};
  let e=cherche();for(let k=0;k<30&&!e;k++){await pause(500);e=cherche()}
  if(!e)return 'absent';(e.closest('a,button,[role=button]')||e.parentElement||e).click();return 'ouvert'})()"""
DATE_FR_LISTE = re.compile(r"^(\d{1,2})/(\d{1,2})/(\d{4})$")
MONTHS = {m: i for i, m in enumerate(("janvier", "février", "mars", "avril", "mai", "juin", "juillet", "août", "septembre",
                                    "octobre", "novembre", "décembre"), 1)}
MONTHS.update({m: i for i, m in enumerate(("january", "february", "march", "april", "may", "june", "july", "august",
                                        "september", "october", "november", "december"), 1)})
DAYS = {"lundi": 0, "mardi": 1, "mercredi": 2, "jeudi": 3, "vendredi": 4, "samedi": 5, "dimanche": 6, "monday": 0, "tuesday": 1, "wednesday": 2, "thursday": 3, "friday": 4,
         "saturday": 5, "sunday": 6, "mon": 0, "tue": 1, "wed": 2, "thu": 3, "fri": 4, "sat": 5, "sun": 6}


def french_date(text_value, vu):
    t = " ".join((text_value or "").replace("\xa0", " ").lower().split())
    h = re.search(r"(\d{1,2}):(\d\d)", t)
    hh, mm = (int(h.group(1)), int(h.group(2))) if h else (0, 0)
    m = re.match(r"(\d{1,2}) (\w+) (\d{4})", t)
    try:
        if m and m.group(2) in MONTHS:
            d = datetime(int(m.group(3)), MONTHS[m.group(2)], int(m.group(1)), hh, mm)
        elif t.startswith(("hier", "yesterday")):
            d = (vu - timedelta(days=1)).replace(hour=hh, minute=mm)
        elif t.split()[0].rstrip(".") in DAYS:
            gap = (vu.weekday() - DAYS[t.split()[0].rstrip(".")]) % 7 or 7
            d = (vu - timedelta(days=gap)).replace(hour=hh, minute=mm)
        elif h and re.fullmatch(r"\d{1,2}:\d\d", t):
            d = vu.replace(hour=hh, minute=mm)
        else:
            return ""
    except (ValueError, IndexError):
        return ""
    return d.strftime("%Y-%m-%d %H:%M")


def previous(time_of_day, vu=None):
    m = DATE_FR_LISTE.match(time_of_day or "")
    if not m:
        return False
    try:
        return datetime(int(m.group(3)), int(m.group(2)), int(m.group(1))) < (vu or datetime.now()) - timedelta(days=OPENING_AGE_DAYS)
    except ValueError:
        return False


def capture_messages(task_item, to_open, journal=print):
    import random
    import websockets

    async def session():
        n, res = 0, {}
        async with websockets.connect(_ws_page(task_item, MESSAGES_URL), max_size=None) as ws:
            async def ev(js, waiting=0.0, pending=False):
                nonlocal n
                n += 1
                i = n
                await ws.send(json.dumps({"id": i, "method": "Runtime.evaluate",
                                          "params": {"expression": js, "returnByValue": True, "awaitPromise": pending}}))
                end_value = time.time() + 90
                while time.time() < end_value and i not in res:
                    try:
                        m = json.loads(await asyncio.wait_for(ws.recv(), timeout=1))
                    except asyncio.TimeoutError:
                        continue
                    if m.get("id"):
                        r = m.get("result") or {}
                        exc = r.get("exceptionDetails") or m.get("error")
                        res[m["id"]] = (f"erreur JS : {json.dumps(exc, ensure_ascii=False)[:200]}" if exc
                                        else r.get("result", {}).get("value"))
                if waiting:
                    await asyncio.sleep(waiting)
                return res.get(i)

            async def items_list(max_wait=15):
                end_value = time.time() + max_wait
                while True:
                    l = json.loads(await ev(LIST_JS) or "{}")
                    if l.get("items") or time.time() > end_value:
                        break
                    await asyncio.sleep(1)
                seen = {i["nom"]: i for i in l.get("items") or [] if i.get("nom")}
                requests = l.get("demandes", 0)
                ends = 0
                for _ in range(30):
                    state = await ev(f"{SCROLL_LIST_JS}(false)", 1.2)
                    read_value = json.loads(await ev(LIST_JS) or "{}")
                    requests = max(requests, read_value.get("demandes", 0))
                    for i in read_value.get("items") or []:
                        if i.get("nom") and i["nom"] not in seen:
                            seen[i["nom"]] = i
                    ends = ends + 1 if state in ("fin", "vide") else 0
                    if ends >= 3:
                        break
                    if ends:
                        await asyncio.sleep(1.5)
                await ev(f"{SCROLL_LIST_JS}(true)", 1)
                l["items"], l["demandes"] = list(seen.values()), max(requests, json.loads(await ev(LIST_JS) or "{}").get("demandes", 0))
                return l

            async def read_it(name_value):
                vu = await ev(f"{OPEN_JS}({json.dumps(name_value, ensure_ascii=False)})", pending=True)
                if vu != "ouvert":
                    return {"nom": name_value, "erreur": f"pas ouverte : {vu}"}
                for _ in range(12):
                    await asyncio.sleep(0.7)
                    c = json.loads(await ev(CONV_JS) or "{}")
                    if c.get("nom") == name_value and c.get("items"):
                        await asyncio.sleep(0.8)
                        return json.loads(await ev(CONV_JS) or "{}")
                return {"nom": name_value, "erreur": "conversation pas affichée"}

            n += 1
            await ws.send(json.dumps({"id": n, "method": "Page.navigate", "params": {"url": MESSAGES_URL}}))
            await asyncio.sleep(4)
            raw_value = {"liste": await items_list(), "ouvertes": [], "demandes_liste": None, "demandes": []}
            for name_value in to_open(raw_value["liste"].get("items") or [], False)[:MAX_OPENINGS]:
                raw_value["ouvertes"].append(await read_it(name_value))
                await asyncio.sleep(random.uniform(2.5, 5.5))
            await ev(f"{SCROLL_LIST_JS}(true)", 1.5)
            if await ev(REQUESTS_JS, 3, True) == "ouvert":
                raw_value["demandes_liste"] = await items_list(10)
                for name_value in to_open(raw_value["demandes_liste"].get("items") or [], True)[:MAX_REQUESTS]:
                    raw_value["demandes"].append(await read_it(name_value))
                    await asyncio.sleep(random.uniform(2.5, 5.5))
            elif raw_value["liste"].get("demandes"):
                journal("message requests announced but the \"Demandes de messages\" entry was not found")
        return raw_value

    return asyncio.run(session())


def _list_item(it):
    rows_list = [l for l in it.get("lignes") or [] if l != it.get("nom") and l != it.get("non_lu")]
    time_of_day = rows_list[-1] if rows_list and TIME_RE.match(rows_list[-1]) else ""
    preview = (rows_list[:-1] if time_of_day else rows_list)
    return {"conversation": it.get("nom", ""), "apercu": " ".join(" ".join(preview).split())[:300].strip(), "heure": time_of_day,
            "non_lu": bool(it.get("non_lu"))}


def read_dom_messages(raw_value, vu):
    convs = [_list_item(i) for i in (raw_value.get("liste") or {}).get("items") or [] if i.get("nom")]
    request_item = [_list_item(i) | {"demande": "oui"} for i in (raw_value.get("demandes_liste") or {}).get("items") or [] if i.get("nom")]
    threads = {"_echecs": {}}
    for c in (raw_value.get("ouvertes") or []) + (raw_value.get("demandes") or []):
        if c.get("erreur") and c.get("nom"):
            threads["_echecs"][c["nom"]] = c["erreur"]
        if c.get("erreur") or not c.get("nom"):
            continue
        items, when_at = [], ""
        for x in c.get("items") or []:
            if x.get("k") == "date":
                when_at = french_date(x.get("texte"), vu)
                continue
            items.append({"qui": x.get("qui") or "systeme", "type": x.get("type") or x.get("k"),
                          "texte": " ".join((x.get("texte") or "").split())[:1500], "date": when_at})
            if x.get("couverture"):
                items[-1]["couverture"] = cover_key(x["couverture"])
        threads[c["nom"]] = {"handle": c.get("handle", ""), "demande": bool(c.get("demande")), "messages": items[-KEPT_THREADS:],
                          "lu_le": vu.strftime("%Y-%m-%d %H:%M")}
    return convs + request_item, len(request_item) or (raw_value.get("liste") or {}).get("demandes", 0), threads


def threads_path(account_id_value):
    return os.path.join(MESSAGES, f"{account_id_value}.fils.json")


def read_threads(account_id_value):
    try:
        return json.load(open(threads_path(account_id_value), encoding="utf-8"))
    except (OSError, ValueError):
        return {}


def signature(thread):
    m = next((x for x in reversed(thread.get("messages") or []) if x["qui"] in ("eux", "nous")), None)
    return " ".join(f"{m['qui']}|{m['date']}|{m['texte']}".split())[:100].strip() if m else ""


def merge_dom_messages(account_id_value, convs, threads, vu):
    p = os.path.join(MESSAGES, f"{account_id_value}.tsv")
    former = {}
    for r in C.read_tsv(p) if os.path.exists(p) else []:
        former.setdefault(conversation_key(r), r)
    new_ones = []
    for c in convs:
        name_value = c["conversation"]
        if name_value == "_echecs":
            continue
        f = threads.get(name_value)
        if f and f.get("handle") and any(r.get("conversation") == name_value and r.get("apercu") == c["apercu"]
                                         and r.get("heure") == c["heure"] and r.get("handle") and r["handle"] != f["handle"]
                                         for r in former.values()):
            f = None
        key_name = conversation_key(f) if f else name_value
        a = former.get(key_name)
        if a is None and key_name != name_value:
            a = former.pop(name_value, None)
        if a is None:
            a = next((r for r in former.values() if r.get("conversation") == name_value
                      and r.get("apercu") == c["apercu"] and r.get("heure") == c["heure"]), None)
            if a is not None:
                key_name = conversation_key(a)
        base = {**(a or {}), "conversation": name_value, "apercu": c["apercu"], "heure": c["heure"],
                "demande": c.get("demande") or (a or {}).get("demande", "")}
        if f:
            sig = signature(f)
            base["handle"], base["demande"] = f["handle"], "oui" if f["demande"] else ""
            if a and a.get("dernier") == sig:
                former[key_name] = base
                continue
            last = sig.split("|", 1)[0]
            base.update({"statut": "à lire" if last == "eux" else "répondu", "dernier": sig, "vu_le": vu, "change_le": vu})
        elif a and a.get("apercu") == c["apercu"] and a.get("heure") == c["heure"] and not c.get("non_lu"):
            former[key_name] = base
            continue
        elif not c.get("non_lu") and previous(c["heure"], datetime.strptime(vu, "%Y-%m-%d %H:%M")):
            base.update({"statut": "ancienne", "vu_le": vu, "change_le": (a or {}).get("change_le") or vu})
            former[key_name] = base
            continue
        else:
            base.update({"statut": "à lire", "vu_le": vu, "change_le": vu})
        former[key_name] = base
        new_ones.append(name_value)
    return sorted(former.values(), key=lambda r: r.get("change_le", ""), reverse=True), new_ones


def messages_to_open(account_id_value, stopped_ones=()):
    p = os.path.join(MESSAGES, f"{account_id_value}.tsv")
    rows_list = C.read_tsv(p) if os.path.exists(p) else []
    threads = read_threads(account_id_value)
    failures = threads.get("_echecs", {})

    def choose(items, requests):
        out = []
        for it in items:
            c = _list_item(it)
            if not c["conversation"] or c["conversation"] in stopped_ones:
                continue
            if not c["non_lu"] and not requests and previous(c["heure"]):
                continue
            if int((failures.get(c["conversation"]) or {}).get("n", 0)) >= 3 and not c["non_lu"]:
                continue
            a = next((r for r in rows_list if r.get("conversation") == c["conversation"]
                      and r.get("apercu") == c["apercu"] and r.get("heure") == c["heure"]), None)
            f = threads.get(conversation_key(a) if a else c["conversation"]) or threads.get(c["conversation"]) or {}
            if a is None or c["non_lu"] or (requests and not a.get("dernier")) \
                    or (a.get("statut") == "à lire" and f.get("lu_le", "") < a.get("change_le", "")):
                out.append(c["conversation"])
        return out
    return choose


def _register(account_id_value):
    return C.read_tsv(Y.file_path(account_id_value)) if os.path.exists(Y.file_path(account_id_value)) else []


def analyze(account, raw_value):
    meta = {}
    try:
        meta = json.load(open(os.path.join(raw_value, "meta.json"), encoding="utf-8"))
    except (OSError, ValueError):
        pass
    vu = datetime.strptime(meta.get("moment") or datetime.now().strftime("%Y-%m-%d %H:%M"), "%Y-%m-%d %H:%M")
    pm = next(iter(T.read_jsonl(os.path.join(raw_value, "messages.jsonl"))), {})
    if os.path.exists(os.path.join(raw_value, "studio.jsonl")):
        pages = T.read_jsonl(os.path.join(raw_value, "studio.jsonl"))
        com = read_studio(pages, vu, (account.get("identifiant") or "").lstrip("@"), _register(account["id"])) \
            if any("commentsV2" in p.get("url", "") for p in pages) else None
    else:
        pc = next(iter(T.read_jsonl(os.path.join(raw_value, "commentaires.jsonl"))), {})
        com = read_comments(pc.get("text") or "", vu) if pc else None
    threads = {}
    if os.path.exists(os.path.join(raw_value, "messages-dom.json")):
        bm = json.load(open(os.path.join(raw_value, "messages-dom.json"), encoding="utf-8"))
        msg, requests, threads = read_dom_messages(bm, vu) if (bm.get("liste") or {}).get("items") is not None else (None, 0, {})
        if msg == [] and not (bm.get("liste") or {}).get("url", "").startswith("https://www.tiktok.com/messages"):
            msg = None
    else:
        msg, requests = read_messages(pm.get("text") or "") if pm else (None, 0)
    urls = [p.get("final_url") or "" for p in T.read_jsonl(os.path.join(raw_value, "ouverture.jsonl"))] \
        if os.path.exists(os.path.join(raw_value, "ouverture.jsonl")) else []
    if os.path.exists(os.path.join(raw_value, "messages-dom.json")):
        urls.append(((json.load(open(os.path.join(raw_value, "messages-dom.json"), encoding="utf-8")).get("liste") or {}).get("url") or ""))
    deconnecte = any("tiktok.com/login" in u for u in urls)
    return {"vu": vu.strftime("%Y-%m-%d %H:%M"), "commentaires": com, "messages": msg, "demandes": requests, "fils": threads,
            "deconnecte": deconnecte}


GONE_STATUS = "disparu"
GONE_PROTECTED = Y.MANUAL - {"réponse proposée"}


def gone_replies(comments_list, register, vu, json_start):
    if not json_start:
        return set()
    read_ones = {}
    for c in comments_list:
        if c.get("parent"):
            read_ones.setdefault(c["parent"], set()).add(c["id"])
    full_ones = {c["id"] for c in comments_list if not c.get("parent") and c["id"] in read_ones and not c.get("_fil_incomplet")
                and len(read_ones[c["id"]]) >= int(c.get("reponses") or 0)}
    full_ones |= {c["id"] for c in comments_list if not c.get("parent") and c["id"] not in read_ones and not int(c.get("reponses") or 0)}
    return {r["id"] for r in register if r.get("parent") in full_ones and r["id"] not in read_ones.get(r["parent"], ())
            and r.get("releve", "") >= json_start and r.get("date", "") <= vu}


def merge_comments(account_id_value, comments_list, vu, register=None):
    former = _register(account_id_value) if register is None else register
    main_ones = [c for c in comments_list if not c.get("parent")]
    start_at = _json_start(account_id_value)
    sent_items = {x["id"] for xs in gone(main_ones, former, vu, start_at).values() for x in xs}
    sent_items |= gone_replies(comments_list, former, vu, start_at)
    seen_again = {r["id"] for r in former if (r.get("releve") or "") > vu}
    sent_items -= seen_again
    rows_list, new_ones = Y.merge_in(account_id_value, [{k: v for k, v in c.items() if not k.startswith("_")} for c in comments_list])
    n = 0
    for r in rows_list:
        if r["id"] in sent_items and r.get("statut") not in GONE_PROTECTED and r.get("statut") != GONE_STATUS:
            r["statut"] = GONE_STATUS
            n += 1
    return rows_list, new_ones, n


STATUS_PRIORITY = ("réponse envoyée", "réponse proposée", "ignoré")


def migrate_cid(account, trial=True, journal=print, waiting=()):
    handle = (account.get("identifiant") or "").lstrip("@")
    cid_id, cid_ids = {}, {}
    archive_list = []
    for s in glob.glob(os.path.join(ROOT, "comptes", "releves-bruts", account["id"], "*-interactions-t*", "studio.jsonl")):
        try:
            archive_list.append((json.load(open(os.path.join(os.path.dirname(s), "meta.json"), encoding="utf-8"))["moment"], s))
        except (OSError, ValueError, KeyError):
            pass
    for moment, s in sorted(archive_list):
        pages = T.read_jsonl(s)
        if any("commentsV2" in p.get("url", "") for p in pages):
            for l in read_studio(pages, datetime.strptime(moment, "%Y-%m-%d %H:%M"), handle):
                if l.get("cid"):
                    cid_id.setdefault(l["id"], set()).add(l["cid"])
                    cid_ids.setdefault(l["cid"], set()).add(l["id"])
    before = _register(account["id"])
    rows_list = [dict(r) for r in before]
    report = []
    for r in rows_list:
        cs = cid_id.get(r["id"], set())
        if len(cs) == 1 and not r.get("cid"):
            r["cid"] = next(iter(cs))
        elif len(cs) > 1:
            report.append(f"{r['id']} ({r.get('auteur')}): same fingerprint for {len(cs)} comments, no cid written")
    sent_ones = {e["ref"].split("|", 2)[2] for e in T.read_jsonl(os.path.join(Y.FOLDER, "envois.jsonl"))
               if e.get("ref", "").startswith(f"{account['id']}|ttc|")}
    groups = {}
    for r in rows_list:
        if r.get("cid"):
            groups.setdefault(r["cid"], []).append(r)
    sent_items, parent_of = set(), {}
    for cid, g in groups.items():
        if len(g) < 2:
            continue
        refs = [r["id"] for r in g if r["id"] in sent_ones or r["id"] in waiting]
        if len(refs) > 1:
            report.append(f"cid {cid}: {len(refs)} rows referenced by a sent reply (envois.jsonl) or a pending draft "
                           f"(Routines) ({', '.join(refs)}): NOT merged")
            continue
        g.sort(key=lambda r: (r.get("releve", ""), r.get("date", "")))
        recent = g[-1]
        keep_it = next((r for r in g if r["id"] in sent_ones), None) or next(
            (r for r in g if r["id"] in waiting), None) or next(
            (r for r in reversed(g) if r.get("statut") in Y.MANUAL), None) or recent
        status = next((x for x in STATUS_PRIORITY if any(r.get("statut") == x for r in g)), recent.get("statut"))
        report.append(f"cid {cid}: " + " + ".join(f"{r['id']} {r.get('auteur')} [{r.get('statut')}]" for r in g)
                       + f" -> {keep_it['id']} {recent.get('auteur')} [{status}]")
        for k in Y.FIELDS:
            if k != "id":
                keep_it[k] = recent.get(k, "")
        keep_it["statut"] = status
        for r in g:
            if r is not keep_it:
                sent_items.add(r["id"])
                parent_of[r["id"]] = keep_it["id"]
    for r in rows_list:
        if r.get("parent") in parent_of:
            report.append(f"reply {r['id']}: parent {r['parent']} -> {parent_of[r['parent']]}")
            r["parent"] = parent_of[r["parent"]]
    after_item = sorted((r for r in rows_list if r["id"] not in sent_items), key=lambda r: (r["date"], r["id"]), reverse=True)
    if not trial and (after_item != before):
        saved = os.path.join(Y.FOLDER, "sauvegardes", f"{account['id']}-{datetime.now().strftime('%Y%m%d-%H%M')}-avant-cid.tsv")
        os.makedirs(os.path.dirname(saved), exist_ok=True)
        shutil.copy2(Y.file_path(account["id"]), saved)
        journal(f"{account['id']}: backup {saved}")
        Y.write(account["id"], after_item)
    return before, after_item, report


def write(account, res, trial):
    summary = [f"{account['id']}:"]
    if res.get("deconnecte"):
        summary.append(f"logged out of TikTok in browsie profile {account.get('profil_agents') or '?'}"
                     " (pages redirected to the login): reconnect it (« Se reconnecter », you type the password);")
    if res["commentaires"] is None:
        summary.append("Comments page unreadable (login? language?)")
    else:
        with Y.lock_path():
            rows_list, new_ones, sent_items = merge_comments(account["id"], res["commentaires"], res["vu"])
            if not trial:
                Y.write(account["id"], rows_list)
        att = [r for r in rows_list if r["statut"] == "à répondre"]
        n_replies = sum(1 for c in res["commentaires"] if c.get("parent"))
        summary.append(f"{C.pl(len(res['commentaires']) - n_replies, 'comment')} read"
                     + (f" and {C.pl(n_replies, 'reply', 'replies')} in the threads" if n_replies else "")
                     + f", {new_ones} new, {len(att)} to answer"
                     + (f", {sent_items} gone from Studio" if sent_items else "") + ";")
        if res.get("controle"):
            summary.append(res["controle"] + ";")
    if res["messages"] is None:
        summary.append("message inbox unreadable")
    else:
        with Y.lock_path():
            if res.get("fils") is not None and (res["fils"] or any("non_lu" in m for m in res["messages"])):
                rows_list, new_ones = merge_dom_messages(account["id"], res["messages"], res["fils"], res["vu"])
                if not trial:
                    all_of = read_threads(account["id"])
                    failure_map = all_of.get("_echecs", {})
                    for name_value, err in res["fils"].get("_echecs", {}).items():
                        failure_map[name_value] = {"n": int((failure_map.get(name_value) or {}).get("n", 0)) + 1, "erreur": err, "le": res["vu"]}
                    for name_value, f in res["fils"].items():
                        if name_value == "_echecs":
                            continue
                        key_name = conversation_key(f)
                        if f.get("lu_le", "") >= (all_of.get(key_name) or {}).get("lu_le", ""):
                            all_of[key_name] = f
                            stale = all_of.get(name_value)
                            if key_name != name_value and stale is not None and conversation_key(stale) == key_name:
                                del all_of[name_value]
                            failure_map.pop(name_value, None)
                    all_of["_echecs"] = failure_map
                    os.makedirs(MESSAGES, exist_ok=True)   # first reading: the folder does not exist yet
                    tmp = threads_path(account["id"]) + f".{os.getpid()}.tmp"
                    with open(tmp, "w", encoding="utf-8") as f:
                        json.dump(all_of, f, ensure_ascii=False, indent=1)
                    os.replace(tmp, threads_path(account["id"]))
            else:
                rows_list, new_ones = merge_messages(account["id"], res["messages"], res["vu"])
            if not trial:
                write_messages(account["id"], rows_list)
        n_requests = sum(1 for m in res["messages"] if m.get("demande"))
        read_ones = [n for n in (res.get("fils") or {}) if n != "_echecs"]
        failed_names = list(((res.get("fils") or {}).get("_echecs") or {}))
        summary.append((f"{C.pl(len(read_ones), 'conversation')} opened and read, " if read_ones else "")
                     + (f"{len(failed_names)} could not be opened ({', '.join(failed_names[:4])}), " if failed_names else "")
                     + f"{C.pl(len(res['messages']) - n_requests, 'conversation')}, {len(new_ones)} with news"
                     + (f" ({', '.join(new_ones[:6])})" if new_ones else "")
                     + (f", {C.pl(res['demandes'], 'message request')} pending" if res["demandes"] else ""))
    print(" ".join(summary) + (" (dry run: nothing written)" if trial else ""))
    return res["commentaires"] is not None and res["messages"] is not None


CUT = None


def _cut(e):
    return isinstance(e, (ConnectionError, TimeoutError)) or type(e).__name__.startswith("ConnectionClosed")


def take_reading(account, trial=False):
    global CUT
    CUT = None
    if not account.get("profil_agents"):
        print(f"{account['id']}: no browsie profile")
        return False
    if trial:
        print(f"{account['id']}: dry run: a browsie task (profile {account['profil_agents']}, TikTok Studio comments and messages) "
              f"would read {account.get('identifiant')}; none created, nothing read")
        return True
    try:
        task_item = T.admin("task", "add", account["profil_agents"],
                        f"[relevé auto] {account.get('identifiant')} : commentaires et messages, lecture seule (tableau du contenu)",
                        "--sites", "tiktok.com", "--egress", "home", "--quiet").strip().splitlines()[-1].strip()
    except Exception as e:
        print(f"{account['id']}: browsie task could not be created ({str(e)[-200:]})")
        return False
    moment = datetime.now().strftime("%Y-%m-%d %H:%M")
    raw_value = tempfile.mkdtemp(prefix=f"interactions-{account['id']}-") if trial else os.path.join(
        ROOT, "comptes", "releves-bruts", account["id"], f"{moment[:10]}-interactions-t{task_item}")
    os.makedirs(raw_value, exist_ok=True)
    try:
        with open(os.path.join(raw_value, "meta.json"), "w", encoding="utf-8") as f:
            json.dump({"compte": account["id"], "tache": task_item, "moment": moment}, f)
        read_value = T.read_it(task_item, [STUDIO], os.path.join(raw_value, "ouverture.jsonl"), "--text-chars", "300")
        if not read_value or read_value[0].get("needs") or "tiktokstudio" not in (read_value[0].get("final_url") or ""):
            raise RuntimeError(f"TikTok Studio pas ouvert (connexion ?) : {(read_value[0] if read_value else {}).get('final_url', 'aucune page')}")
        former = {l["id"]: l for l in C.read_tsv(Y.file_path(account["id"]))} if os.path.exists(Y.file_path(account["id"])) else {}
        handle = (account.get("identifiant") or "").lstrip("@")

        root_dir = lambda i: (former.get(i) or {}).get("parent") or i
        tracked = {root_dir(e["ref"].split("|", 2)[2]) for e in T.read_jsonl(os.path.join(Y.FOLDER, "envois.jsonl"))
                  if e.get("etat") == "envoye" and e.get("ref", "").startswith(f"{account['id']}|ttc|")}
        for l in former.values():
            if l.get("parent") and l.get("statut") == "de la chaîne":
                tracked.add(l["parent"])
        try:
            tracked -= Y.stopped_tracking(account["id"])["fils"]
        except Exception as e:
            print(f"{account['id']}: list of stopped conversations unreadable ({str(e)[-120:]}): no thread expanded")
            tracked = set()

        kept_ones = capture_studio(task_item, lambda main_ones: threads_to_expand(main_ones, former, tracked),
                                lambda m: print(f"{account['id']}: {m}"))
        with open(os.path.join(raw_value, "studio.jsonl"), "w", encoding="utf-8") as f:
            for g in kept_ones:
                f.write(json.dumps(g, ensure_ascii=False) + "\n")
        try:
            stopped_ones = Y.stopped_tracking(account["id"])["conversations"]
        except Exception as e:
            print(f"{account['id']}: list of stopped conversations unreadable ({str(e)[-120:]}): no conversation opened")
            stopped_ones = None
        choice = messages_to_open(account["id"], stopped_ones or ())
        bm = capture_messages(task_item, (lambda items, request_item: []) if stopped_ones is None else choice,
                             lambda m: print(f"{account['id']}: {m}"))
        with open(os.path.join(raw_value, "messages-dom.json"), "w", encoding="utf-8") as f:
            json.dump(bm, f, ensure_ascii=False, indent=1)
        res = analyze(account, raw_value)
        gap = 0
        if res["commentaires"] is not None:
            res["controle"], gap = control_item(account, [c for c in res["commentaires"] if not c["parent"]], raw_value)
        ok = write(account, res, trial)
        if gap:
            print(f"{account['id']}: {C.pl(gap, 'comment')} reported by the TikTok API on one video and missing from Studio: "
                  "reading to check (comptes/releves-bruts/…/controle.json)")
            ok = False
        T.admin("task", "set", task_item, "termine" if ok else "echec")
        return ok
    except Exception as e:
        CUT = e if _cut(e) else None
        print(f"{account['id']}: update interrupted: {type(e).__name__} {str(e)[-300:]}")
        try:
            T.admin("task", "set", task_item, "echec", "--detail", str(e)[-300:])
        except Exception:
            pass
        return False
    finally:
        if trial:
            shutil.rmtree(raw_value, ignore_errors=True)


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("comptes", nargs="*", metavar="account")
    ap.add_argument("--all", dest="tous", action="store_true", help="every TikTok account that is not hidden or stopped")
    ap.add_argument("--dry-run", dest="essai", action="store_true", help="no browser task, nothing written")
    ap.add_argument("--needed", action="store_true",
                    help="only say whether an account is to be read: exit code 0, or 3 when they are all switched off or down")
    ap.add_argument("--replay", dest="rejouer", metavar="FOLDER", help="read an archived pass again, no browser")
    ap.add_argument("--migrate-cid", dest="migrer_cid", action="store_true",
                    help="one-off: add TikTok comment ids to an older registry and merge duplicates (backup first)")
    a = ap.parse_args(cli.translate(None, {"--tous": "--all", "--essai": "--dry-run", "--rejouer": "--replay",
                                           "--migrer-cid": "--migrate-cid"}))
    T.DRY_RUN = a.essai
    if a.migrer_cid:
        try:
            waiting = [b["ref"] for b in Y.pending_drafts()]
        except Exception as e:
            sys.exit(f"pending drafts unreadable in Routines ({str(e)[-160:]}): nothing migrated")
        for c in T.targeted_accounts(a.comptes, a.tous):
            ids = {r.split("|", 2)[2] for r in waiting if r.startswith(f"{c['id']}|ttc|")}
            with Y.lock_path():
                before, after_item, report = migrate_cid(c, a.essai, waiting=ids)
            print(f"{c['id']}: {len(before)} rows -> {len(after_item)}, {sum(1 for r in after_item if r.get('cid'))} with cid"
                  + (" (dry run: nothing written)" if a.essai else ""))
            for l in report:
                print("  " + l)
        return
    if a.rejouer:
        (c,) = T.targeted_accounts(a.comptes, False)
        write(c, analyze(c, a.rejouer), a.essai)
        return
    aimed_ones = T.targeted_accounts(a.comptes, a.tous)
    cut_ids = {c["id"] for c in aimed_ones} - {c["id"] for c in Y.without_cuts(aimed_ones)}
    cs = [c for c in aimed_ones if not c.get("hors_service") and c["id"] not in cut_ids]
    for c in aimed_ones:
        if c.get("hors_service"):
            print(f"{c['id']}: down, skipped ({c['hors_service']})")
    if aimed_ones and not cs:
        if a.needed:
            sys.exit(NOTHING_TO_READ)
        return
    if not cs:
        sys.exit("No TikTok account to check.")
    if a.needed:
        return
    ok = 0
    for c in cs:
        good_one = take_reading(c, a.essai)
        if not good_one and CUT is not None:
            print(f"{c['id']}: connection lost, retrying in 30 s")
            time.sleep(30)
            good_one = take_reading(c, a.essai)
        ok += bool(good_one)
    sys.exit(0 if ok == len(cs) else 1)


former_names.install(__name__)

if __name__ == "__main__":
    main()
