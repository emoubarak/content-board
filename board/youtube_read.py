#!/usr/bin/env python3
"""Optional module, read only: followers and video figures of YouTube channels.

The official API is tried first (youtube_api.py: public, private and scheduled videos at once). Without an
authorization, or when the API is unavailable, yt-dlp reads the public pages (no sign-in), then, for the private videos
of an account that has a browser-agents profile (column `profil_agents` of comptes.tsv), YouTube Studio is read from
that signed-in profile: no click, no model. The Studio reader reads Studio shown in French. A dry run never creates a
browser-agents task. Raw answers are archived under comptes/releves-bruts/<account>/ (<date>-api-<time>,
<date>-ytdlp-<time>, <date>-t<task>) so a changed parser can be replayed with --replay.

Figures are written through ledger.py with the same pace as TikTok: posts of the last 60 days at every pass, older ones
every 4 weeks, unchanged rows not written again. A private video in Studio is found by the id of its link; only the 30
most recent videos of each Studio tab are read, and a row that cannot be matched with certainty fails the whole Studio
pass rather than guess. Opening a watch page plays the video, which may add one view of the owner.
"""
import argparse, gzip, json, os, re, shutil, subprocess, sys, tempfile
from datetime import date, datetime

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import cli  # noqa: E402
import collect as collector  # noqa: E402
import accounts as C  # noqa: E402
import tiktok_read as T  # noqa: E402  (writing, pace and browser-agents calls are shared)
import youtube_api as A  # noqa: E402
import autocommit as V  # noqa: E402

ROOT = collector.ROOT
ID_YT = re.compile(r"(?:youtu\.be/|[?&]v=|/shorts/|/live/|/embed/)([\w-]{11})")
STUDIO = "https://studio.youtube.com"
ID_STUDIO = re.compile(r"studio\.youtube\.com/video/([\w-]{11})/")
VISIBILITIES = ("Publique", "Privée", "Non répertoriée", "Programmée")   # "Visibility" column of Studio, in French
STATE_OF = {"Publique": "publiée", "Privée": "privée"}   # unlisted and scheduled leave the recorded state as it is
MONTHS = {"janv.": 1, "févr.": 2, "mars": 3, "avr.": 4, "mai": 5, "juin": 6, "juil.": 7, "août": 8, "sept.": 9,
          "oct.": 10, "nov.": 11, "déc.": 12}
DURATION = re.compile(r"\d{1,2}(?::\d\d){1,2}")
API_ONLY = False      # --api-only: frequent passes, never yt-dlp nor browser-agents
RECENT_HOURS = None   # --recent: only videos published less than this many hours ago, plus every long video
LONG_SECONDS = 180    # beyond this it is never a Short (YouTube's own limit)


def video_id(url):
    m = ID_YT.search(url or "")
    return m.group(1) if m else None


class Blocked(Exception):
    """YouTube asks to sign in to prove this is not a robot: the channel fails."""


def ytdlp(args, output, timeout=180):
    """yt-dlp -J; the raw answer (or the error) is kept in `output` (gzip if the name ends in .gz). Returns the JSON or
    None; raises Blocked on an anti-robot refusal."""
    r = subprocess.run(["yt-dlp", "-q", "--no-warnings", "--skip-download", "--sleep-requests", "1", "-J", *args],
                       capture_output=True, text=True, timeout=timeout)
    text = r.stdout if r.returncode == 0 else json.dumps({"erreur": r.stderr.strip()[-500:]}, ensure_ascii=False)
    with (gzip.open(output, "wt", encoding="utf-8") if output.endswith(".gz") else open(output, "w", encoding="utf-8")) as f:
        f.write(text)
    if r.returncode and re.search(r"not a bot|confirm you.re not|Sign in to confirm", r.stderr, re.I):
        raise Blocked(r.stderr.strip()[-200:])
    if r.returncode:
        return None
    try:
        return json.loads(r.stdout)
    except ValueError:
        return None


def read_archive(file_path, with_error=False):
    try:
        with (gzip.open(file_path, "rt", encoding="utf-8") if file_path.endswith(".gz") else open(file_path, encoding="utf-8")) as f:
            d = json.load(f)
    except (OSError, ValueError):
        return None
    if not isinstance(d, dict):
        return None
    return d if with_error or not d.get("erreur") else None


def empty_tab(d):
    """"This channel does not have a videos tab": the tab does not exist, that is 0 videos, not an error."""
    return bool(d and d.get("erreur") and re.search(r"does not have an? \w+ tab", d["erreur"]))


def channel_url(account):
    url = account.get("url") or ""
    m = re.search(r"youtube\.com/(channel/[\w-]+|@[\w.-]+)", url)
    if m:
        return f"https://www.youtube.com/{m.group(1)}"
    ident = (account.get("identifiant") or "").lstrip("@")
    return f"https://www.youtube.com/@{ident}" if ident else None


def analyze(account, raw, posts_list=None):
    """Read the archived yt-dlp answers and return what will be written (no side effect)."""
    meta = {}
    try:
        with open(os.path.join(raw, "meta.json"), encoding="utf-8") as f:
            meta = json.load(f)
    except (OSError, ValueError):
        m = re.match(r"(\d{4}-\d\d-\d\d)(?:-ytdlp-(\d\d)(\d\d))?", os.path.basename(os.path.normpath(raw)))
        meta = {"moment": (m.group(1) + (f" {m.group(2)}:{m.group(3)}" if m.group(2) else "")) if m else None}
    tabs_raw = [read_archive(os.path.join(raw, f"{o}.json"), with_error=True) for o in ("videos", "shorts")]
    tabs = [d for d in tabs_raw if d and not d.get("erreur")]
    public, followers, channel_read = {}, None, None
    for d in tabs:
        channel_read = d.get("channel_id") or channel_read
        if d.get("channel_follower_count") is not None:
            followers = d["channel_follower_count"]
        for e in d.get("entries") or []:
            if e.get("id"):
                public[e["id"]] = e
    # the number of videos is known only if both tabs answered (list read, or missing tab = 0)
    readable = all(d is not None and (not d.get("erreur") or empty_tab(d)) for d in tabs_raw)
    nb = len(public) if readable else None
    expected = re.search(r"channel/([\w-]+)", account.get("url") or "")
    needs = []
    if expected and channel_read and channel_read != expected.group(1):
        needs.append(f"the right channel (read {channel_read}, expected {expected.group(1)})")
    posts_list = posts_list if posts_list is not None else T.account_posts(account["id"])
    known = {video_id(p["url"]): p for p in posts_list if video_id(p.get("url"))}
    posts = []
    for f in sorted(os.listdir(raw)):
        if not f.startswith("video-"):
            continue
        d = read_archive(os.path.join(raw, f))
        if not d or d.get("id") not in known:
            continue
        if expected and d.get("channel_id") and d["channel_id"] != expected.group(1):
            continue  # a video of another channel: neither its figures nor its followers belong to this account
        if followers is None and d.get("channel_follower_count") is not None:
            followers = d["channel_follower_count"]
        posts.append({"id": d["id"], "publication": known[d["id"]], "vues": d.get("view_count"), "likes": d.get("like_count"),
                      "commentaires": d.get("comment_count"), "partages": None, "favoris": None, "abonnes": None,
                      "arrondi": False})
    # beyond 1,000, YouTube only shows a rounded number of followers (rule of 2019)
    return {"moment": meta.get("moment"), "attendus": meta.get("attendus"), "arrondi": bool(followers and followers >= 1000),
            "arrondi_par": "YouTube",
            "besoins": needs,
            "abonnes": followers, "likes": None, "nb_posts": nb, "posts": posts,
            "non_suivis": sorted(f"https://www.youtube.com/watch?v={i}" for i in public if i not in known)}


def due(p, today):
    """Pace of the readings: recent posts at every pass, older ones every few weeks."""
    recent = not C.day_value(p.get("date_pub")) or (today - C.day_value(p["date_pub"])).days <= T.RECENT_DAYS
    stale = not C.day_value(p.get("date_releve")) or (today - C.day_value(p["date_releve"])).days >= T.OLD_DAYS
    return recent or stale


def to_reread(posts_list, today):
    # a private video cannot be read without signing in: no point asking again
    return sorted({i for p in posts_list if (i := video_id(p.get("url"))) and p["etat"] == "publiée" and due(p, today)})


# ---------- YouTube Studio (private videos): reading the pages, pure functions ----------

def studio_channel(account):
    return A.channel_id(account)


def french_day(v):
    """"15 oct. 2026" (date of the Studio list) as YYYY-MM-DD; unreadable = None."""
    m = re.fullmatch(r"(\d{1,2}) (\S+) (\d{4})", (v or "").strip())
    if not m or m.group(2) not in MONTHS:
        return None
    try:
        return date(int(m.group(3)), MONTHS[m.group(2)], int(m.group(1))).isoformat()
    except ValueError:
        return None


def read_studio_list(page, cid):
    """One tab (Videos or Shorts) of the "Content" list of Studio. Per video the text holds: duration ("1:12", also the
    text of its /video/<id>/edit link), title, description if any, "—" (restrictions), visibility, date, "Mise en ligne"
    or "Publiée", views, comments; at the bottom "1 à 6 sur 6". Each row is paired in order with a /video/<id>/edit
    link, the pairing checked by the duration and by the comments (text of the /video/<id>/comments link). Returns
    {"lisible": False, "pourquoi": …} rather than guess."""
    url, t = page.get("final_url") or page.get("url") or "", page.get("text") or ""
    if page.get("error"):
        return {"lisible": False, "pourquoi": f"page in error: {str(page['error'])[:200]}"}
    if page.get("needs"):
        return {"lisible": False, "pourquoi": f"the page asks for {page['needs']}"}
    if f"studio.youtube.com/channel/{cid}/videos" not in url:
        if "Sélectionner une chaîne" in t:
            what = "YouTube asks to choose the channel (\"Sélectionner une chaîne\")"
        elif "accounts.google.com" in url or "signin" in url:
            what = "YouTube asks to sign in"
        elif "studio.youtube.com/channel/" in url:
            what = "Studio opened on another channel"
        else:
            what = "another page"
        return {"lisible": False, "pourquoi": f"{what}: {url[:150] or 'empty page'} instead of the channel's Studio list"}
    edits, comments = [], {}
    for x in page.get("links") or []:
        m = ID_STUDIO.search(x.get("u") or "")
        if not m:
            continue
        if re.search(r"/edit/?(?:\?|$)", x["u"]) and m.group(1) not in [e[0] for e in edits]:
            edits.append((m.group(1), (x.get("t") or "").strip()))
        elif re.search(r"/comments/?(?:\?|$)", x["u"]):
            comments[m.group(1)] = collector.number(x.get("t"))
    rows = [line.strip() for line in t.split("\n")]
    # a draft: duration, title, description, "—", "Brouillon", "Modifier le brouillon", no /edit link nor figures;
    # counted apart so that "1 à N sur N" adds up
    videos, drafts, start = [], 0, None
    for i, line in enumerate(rows):
        if DURATION.fullmatch(line):
            start = i
        elif line == "Brouillon" and start is not None and i + 1 < len(rows) and rows[i + 1] == "Modifier le brouillon":
            drafts += 1
            start = None
        elif line in VISIBILITIES and start is not None:
            rest = (rows[i + 1:i + 5] + ["", "", "", ""])[:4]
            if not french_day(rest[0]):
                return {"lisible": False, "pourquoi": f"list row unreadable after \"{line}\": {' | '.join(rest)}"}
            videos.append({"duree": rows[start], "titre": rows[start + 1] if start + 1 < i else "", "visibilite": line,
                           "date": french_day(rest[0]), "vues": collector.number(rest[2]),
                           "commentaires": collector.number(rest[3])})
            start = None
    # 0 rows: only if Studio says so (headers without rows = list not displayed yet)
    if not videos and not drafts and not re.search(r"\bAucun(?:e)? (?:contenu|vidéo)", t):
        return {"lisible": False, "pourquoi": "Studio list empty or not displayed yet"}
    if len(videos) != len(edits):
        return {"lisible": False, "pourquoi": f"{len(videos)} rows read for {len(edits)} video links"}
    for v, (i, duration) in zip(videos, edits):
        if duration and duration != v["duree"] or i in comments and comments[i] is not None and comments[i] != v["commentaires"]:
            return {"lisible": False, "pourquoi": f"doubtful match for {i} ({v['titre'][:40]})"}
        v["id"] = i
    m = re.search(r"\n(\d+)\s+à\s+(\d+)\s+sur\s+(\d+)(?:\n|$)", t)
    if m and int(m.group(2)) - int(m.group(1)) + 1 != len(videos) + drafts:
        return {"lisible": False, "pourquoi": f"{len(videos)} videos and {drafts} drafts read, Studio announces "
                                              f"\"{m.group(0).strip()}\""}
    return {"lisible": True, "videos": videos, "brouillons": drafts,
            "complet": not m or int(m.group(2)) >= int(m.group(3))}


def read_watch_page(page):
    """Watch page of a video opened by its owner (a private one reads there too): the schema.org data (VideoObject,
    interactionStatistic WatchAction = views, LikeAction = likes). As a last resort, the number under "S'abonner"."""
    vid = video_id(page.get("url"))
    if not vid or page.get("needs"):
        return None
    data = page.get("data")
    try:
        objs = json.loads(data) if isinstance(data, str) else (data or [])
    except ValueError:
        objs = []
    for o in objs if isinstance(objs, list) else [objs]:
        if not isinstance(o, dict) or o.get("@type") != "VideoObject" or vid not in f"{o.get('@id')} {o.get('embedUrl')}":
            continue
        stats = {(s.get("interactionType") or "").rsplit("/", 1)[-1]: collector.number(str(s.get("userInteractionCount", "")))
                 for s in o.get("interactionStatistic") or [] if isinstance(s, dict)}
        if stats.get("LikeAction") is not None:
            return {"id": vid, "vues": stats.get("WatchAction"), "likes": stats["LikeAction"], "lu": "données", "arrondi": False}
    m = re.search(r"\nS[’']abonner\n([\d  .,]+\s?[kKM]?)\n[^\n]*\bvues\b", page.get("text") or "")
    if m and collector.number(m.group(1)) is not None:
        return {"id": vid, "vues": None, "likes": collector.number(m.group(1)), "lu": "texte",
                "arrondi": bool(re.search(r"[kKM]$", m.group(1).strip()))}
    return None


def read_meta(raw):
    try:
        with open(os.path.join(raw, "meta.json"), encoding="utf-8") as f:
            return json.load(f)
    except (OSError, ValueError):
        m = re.match(r"(\d{4}-\d\d-\d\d)", os.path.basename(os.path.normpath(raw)))
        return {"moment": m.group(1) if m else None}


def is_studio(raw):
    return os.path.exists(os.path.join(raw, "studio-liste.jsonl"))


def analyze_studio(account, raw, posts_list=None):
    """Read an archived Studio pass and return what will be written (no side effect). A video of the registry is read
    there if it is "privée" in the registry or if Studio does not show it public; a video public in both stays with the
    public pass."""
    meta, cid = read_meta(raw), studio_channel(account)
    pages = T.read_jsonl(os.path.join(raw, "studio-liste.jsonl"))
    lists = [read_studio_list(p, cid) for p in pages]
    needs = [x["pourquoi"] for x in lists if not x["lisible"]]
    if len(pages) < 2 and not needs:
        needs.append(f"both the Videos and Shorts tabs of Studio ({C.pl(len(pages), 'page')} read)")
    videos = {v["id"]: v for x in lists if x["lisible"] for v in x["videos"]}
    watched = {x["id"]: x for x in (read_watch_page(p) for p in T.read_jsonl(os.path.join(raw, "studio-videos.jsonl"))) if x}
    posts_list = posts_list if posts_list is not None else T.account_posts(account["id"])
    known = {video_id(p["url"]): p for p in posts_list if video_id(p.get("url"))}
    posts = []
    for i, v in videos.items():
        p = known.get(i)
        if not p or (v["visibilite"] == "Publique" and p["etat"] == "publiée"):
            continue
        w = watched.get(i) or {}
        posts.append({"id": i, "publication": p, "visibilite": v["visibilite"], "titre": v["titre"], "vues": v["vues"],
                      "likes": w.get("likes"), "commentaires": v["commentaires"], "partages": None, "favoris": None,
                      "abonnes": None, "arrondi": w.get("arrondi", False), "likes_lus": w.get("lu")})
    complete = bool(lists) and all(x["lisible"] and x["complet"] for x in lists)
    return {"moment": meta.get("moment"), "attendus": meta.get("attendus"), "besoins": needs, "posts": posts,
            "non_suivies": [dict(v, url=f"https://www.youtube.com/watch?v={v['id']}") for v in videos.values()
                            if v["id"] not in known and v["visibilite"] != "Publique"],
            "absentes": sorted(p["contenu"] for i, p in known.items() if p["etat"] == "privée" and i not in videos)
            if complete and not needs else [], "complet": complete}


def write_private(account, res, source, trial, replay=False, origin="YouTube Studio"):
    """One row per video whose figure or state changed (nothing new the same day: nothing written)."""
    day = (res.get("moment") or date.today().isoformat())[:10]
    cmds = []
    for x in res["posts"]:
        p = x["publication"]
        state = STATE_OF.get(x["visibilite"])
        state = state if state and state != p.get("etat") else None
        if replay or (p.get("date_releve") or "") > day:
            state = None  # replaying an archive: its figures count (dated), not its state, maybe outdated since
        stats = {k: x[k] for k in ("vues", "likes", "commentaires") if x[k] is not None}
        if not stats and not state:
            continue
        if not state and all(v == p.get(k) for k, v in stats.items()) and (p.get("date_releve") or "") >= day:
            continue
        src = (source + f" ; visibilité dans {origin} : {x['visibilite']}"
               + (" ; J'aime lus dans le texte de la page" if x.get("likes_lus") == "texte" else "")
               + (" ; arrondi par YouTube" if x.get("arrondi") else ""))
        c = ["publication", p["projet"], p["contenu"], "--compte", account["id"], "--source", src]
        if stats:
            c += ["--date-releve", day]
            for k, v in stats.items():
                c += [f"--{k}", str(v)]
        if state:
            c += ["--etat", state]
        cmds.append(c)
    for c in cmds:
        if trial:
            print("  (dry run) ledger.py " + " ".join(c))
        else:
            r = subprocess.run([sys.executable, "-I", os.path.join(HERE, "ledger.py"), *c], capture_output=True, text=True)
            if r.returncode:
                print(f"  refused: ledger.py {' '.join(c[:3])}: {r.stderr.strip()[-300:]}")
    return len(cmds)


def to_reread_private(posts_list, today, unreadable=()):
    """The "privée" videos of the registry, at the same pace as the public ones, and the "publiée" ones yt-dlp could not
    read today (made private since?)."""
    ids = set(unreadable)
    ids.update(i for p in posts_list if (i := video_id(p.get("url"))) and p["etat"] == "privée" and due(p, today))
    return sorted(ids)


# ---------- official API: replaces both yt-dlp and Studio ----------

def read_list(file_path):
    try:
        with open(file_path, encoding="utf-8") as f:
            d = json.load(f)
    except (OSError, ValueError):
        return []
    return d if isinstance(d, list) else []


def is_api(raw):
    return os.path.exists(os.path.join(raw, "videos.json")) and read_meta(raw).get("passage") == "api"


def waiting_release():
    """Ids of the private videos that `publish_youtube.py --release-due` will make public."""
    try:
        import publish_youtube
        return {x["id"] for x in publish_youtube.read_queue(publish_youtube.OUTPUTS)}
    except Exception:  # noqa: BLE001 (queue missing or unreadable: none)
        return set()


def studio_visibility(v):
    """Words of YouTube Studio: a private video with a release date is "Programmée"."""
    st = v.get("status") or {}
    if st.get("privacyStatus") == "private" and (st.get("publishAt") or v.get("id") in waiting_release()):
        return "Programmée"   # date held by YouTube, or released on time by publish_youtube.py --release-due
    return A.STUDIO_WORDS.get(st.get("privacyStatus"), st.get("privacyStatus") or "?")


def analyze_api(account, raw, posts_list=None):
    """Read an archived API pass (videos.json, uploads.json, analytics.json, channel.json) and return what will be
    written (no side effect). Same rules as analyze_studio for the videos that are not public; res["public"] has the
    shape of analyze()."""
    meta = read_meta(raw)
    videos = {v["id"]: v for v in read_list(os.path.join(raw, "videos.json"))}
    uploads = read_list(os.path.join(raw, "uploads.json"))
    listed = {u["contentDetails"]["videoId"]: u for u in uploads}
    posts_list = posts_list if posts_list is not None else T.account_posts(account["id"])
    known = {video_id(p["url"]): p for p in posts_list if video_id(p.get("url"))}
    # shares from YouTube Analytics, read by column name (older archives have none); a video missing from the rows
    # (Analytics lags by a day or two) gets no shares, not 0
    an = read_archive(os.path.join(raw, "analytics.json"), with_error=True) or {}
    cols = [c.get("name") for c in an.get("columnHeaders") or []] if isinstance(an, dict) else []
    shares = {r[cols.index("video")]: r[cols.index("shares")] for r in an.get("rows") or []} \
        if "video" in cols and "shares" in cols else {}

    def figures(v):
        st = v.get("statistics") or {}
        return {k: int(st[name]) if st.get(name) is not None else None
                for k, name in (("vues", "viewCount"), ("likes", "likeCount"), ("commentaires", "commentCount"))}

    posts = []
    for i, v in videos.items():
        p = known.get(i)
        vis = studio_visibility(v)
        if not p or (vis == "Publique" and p["etat"] == "publiée"):
            continue
        posts.append({"id": i, "publication": p, "visibilite": vis, "titre": (v.get("snippet") or {}).get("title", ""),
                      **figures(v), "partages": shares.get(i), "favoris": None, "abonnes": None, "arrondi": False})
    complete = len(uploads) < 500
    # public pass (instead of yt-dlp): same fields as analyze(), written by tiktok_read.write
    stats = ((read_archive(os.path.join(raw, "channel.json"), with_error=True) or {}).get("items") or [{}])[0].get("statistics") or {}
    followers = None if stats.get("hiddenSubscriberCount") or stats.get("subscriberCount") is None else int(stats["subscriberCount"])
    public_posts = [x for x in posts if x["visibilite"] == "Publique"]
    for i, v in videos.items():
        p = known.get(i)
        if p and studio_visibility(v) == "Publique" and p["etat"] == "publiée":
            public_posts.append({"id": i, "publication": p, **figures(v), "partages": shares.get(i), "favoris": None,
                                 "abonnes": None, "arrondi": False})
    public_ids = {i for i, u in listed.items() if u["status"]["privacyStatus"] == "public"}
    public = {"moment": meta.get("moment"), "arrondi": bool(followers and followers >= 1000), "arrondi_par": "YouTube",
              "besoins": [], "abonnes": followers, "likes": None, "nb_posts": len(public_ids) if complete else None,
              "posts": [x for x in public_posts if x["publication"]["etat"] == "publiée"],
              "non_suivis": sorted(f"https://www.youtube.com/watch?v={i}" for i in public_ids if i not in known),
              # whole list of public videos read: their ids go to the note of the reading, from which the board counts
              # the videos missing from the registries
              "absents": sorted(i for i in public_ids if i not in known) if complete else None}
    return {"public": public, "moment": meta.get("moment"), "attendus": meta.get("attendus"), "besoins": [], "posts": posts,
            "non_suivies": [{"id": i, "titre": u["snippet"]["title"],
                             "visibilite": A.STUDIO_WORDS.get(u["status"]["privacyStatus"], "?"),
                             "date": (u["snippet"].get("publishedAt") or "")[:10], "url": f"https://www.youtube.com/watch?v={i}"}
                            for i, u in listed.items() if i not in known and u["status"]["privacyStatus"] != "public"],
            "absentes": sorted(p["contenu"] for i, p in known.items() if p["etat"] == "privée" and i not in listed and i not in videos)
            if complete else [], "complet": complete}


def long_videos(videos):
    """Ids of the videos longer than LONG_SECONDS (contentDetails.duration, ISO 8601: "PT12M36S")."""
    out = set()
    for v in videos:
        m = re.fullmatch(r"P(?:(\d+)D)?T?(?:(\d+)H)?(?:(\d+)M)?(?:(\d+)S)?", (v.get("contentDetails") or {}).get("duration") or "")
        if m:
            d, h, mn, s = (int(x or 0) for x in m.groups())
            if d * 86400 + h * 3600 + mn * 60 + s > LONG_SECONDS:
                out.add(v["id"])
    return out


def read_via_api(account, trial=False):
    """API pass of a channel. None: nothing to read there (no authorization, no channel link). Raises A.ApiUnavailable
    (quota, revoked access, API disabled): the caller falls back."""
    cid = studio_channel(account)
    if not cid or not A.available(account["id"]):
        return None
    posts_list = T.account_posts(account["id"])
    ids = sorted({video_id(p["url"]) for p in posts_list if video_id(p.get("url"))})
    now = datetime.now()
    moment = now.strftime("%Y-%m-%d %H:%M")
    raw = tempfile.mkdtemp(prefix=f"releve-{account['id']}-") if trial else os.path.join(
        ROOT, "comptes", "releves-bruts", account["id"], f"{moment[:10]}-api-{now.strftime('%H%M%S')}")
    os.makedirs(raw, exist_ok=True)
    try:
        r = A.read_channel(account, ids)
        for name, val in (("videos", r["videos"]), ("uploads", r["uploads"]), ("analytics", r["analytics"]), ("channel", r["channel"])):
            with open(os.path.join(raw, f"{name}.json"), "w", encoding="utf-8") as f:
                json.dump(val, f, ensure_ascii=False)
        with open(os.path.join(raw, "meta.json"), "w", encoding="utf-8") as f:
            json.dump({"compte": account["id"], "moment": moment, "passage": "api", "chaine": cid, "attendus": ids}, f,
                      ensure_ascii=False)
        res = analyze_api(account, raw, posts_list)
        if RECENT_HOURS:
            # a long video keeps rising for weeks: read at every pass, whatever its age
            longer = long_videos(r["videos"])
            keep = lambda x: x["id"] in longer or T.recent(x["publication"], RECENT_HOURS)  # noqa: E731
            res["posts"] = [x for x in res["posts"] if keep(x)]
            res["public"]["posts"] = [x for x in res["public"]["posts"] if keep(x)]
        source = f"relevé auto API YouTube ({os.path.relpath(raw, ROOT) if not trial else 'essai'})"
        n = write_private(account, res, source, trial, origin="l'API YouTube")
        pub = res["public"]
        written = T.write(account, pub, source, trial)
        print(f"{account['id']}: YouTube API: {C.pl(pub['abonnes'], 'follower')}, {C.pl(pub['nb_posts'], 'public video')}; "
              f"{C.pl(len(pub['posts']), 'tracked public video')} updated; {C.pl(len(pub['non_suivis']), 'public video')} "
              f"missing from the records" + (": " + ", ".join(pub["non_suivis"]) if pub["non_suivis"] else "")
              + (f"; {C.pl(written, 'row')} written" if not trial else " (dry run: nothing written)"))
        print(f"{account['id']}: YouTube API: {C.pl(len(res['posts']), 'non-public video')} from the records updated"
              + (f"; {C.pl(len(res['non_suivies']), 'non-public video')} missing from the records: "
                 + ", ".join(f"\"{v['titre'][:60]}\" ({v['visibilite']}, {v['date']}, {v['url']})" for v in res["non_suivies"])
                 if res["non_suivies"] else "")
              + (f"; private in the records but missing from the channel: {', '.join(res['absentes'])}" if res["absentes"] else "")
              + (f"; {C.pl(n, 'row')} written" if not trial else " (dry run: nothing written)"))
        return True
    finally:
        if trial:
            shutil.rmtree(raw, ignore_errors=True)


# ---------- YouTube Studio: the pass ----------

def read_pages(task, urls, output, *opts):
    """tiktok_read.read_it with more time: on a loaded machine Studio took a minute to render a page, and a read cut by
    the timeout leaves `admin read` running alone with the worker's lock."""
    if os.path.exists(output):
        os.remove(output)
    T.admin("read", str(task), *urls, *opts, "--out", output, timeout=300 + 60 * len(urls))
    return T.read_jsonl(output)


def read_studio(account, trial=False, unreadable=()):
    """Studio pass of a channel. None: nothing to read there (no browser-agents profile, no private video due)."""
    cid = studio_channel(account)
    if not account.get("profil_agents") or not cid:
        return None
    posts_list = T.account_posts(account["id"])
    ids = to_reread_private(posts_list, date.today(), unreadable)
    if not ids:
        return None
    name = account.get("identifiant") or cid
    if trial:   # a dry run creates no browser-agents task
        print(f"{account['id']}: Studio: dry run: a browser-agents task (profile {account['profil_agents']}, YouTube Studio) would read "
              f"{len(ids)} video(s); none created, nothing read")
        return None
    try:
        task = T.admin("task", "add", account["profil_agents"],
                       f"[relevé auto] YouTube Studio {name} : vues, J'aime, commentaires et visibilité des vidéos privées, "
                       "lecture seule (tableau du contenu)",
                       "--sites", "youtube.com", "--egress", "home", "--quiet").strip().splitlines()[-1].strip()
    except Exception as e:  # noqa: BLE001 (unknown profile, browser-agents down…: the public pass is already written)
        print(f"{account['id']}: Studio: browser-agents task could not be created ({str(e)[-200:]})")
        return False
    print(f"{account['id']}: Studio: browser-agents task #{task}")
    moment = datetime.now().strftime("%Y-%m-%d %H:%M")
    raw = os.path.join(ROOT, "comptes", "releves-bruts", account["id"], f"{moment[:10]}-t{task}")
    os.makedirs(raw, exist_ok=True)
    try:
        return _read_studio(account, cid, task, ids, posts_list, moment, raw)
    except Exception as e:  # noqa: BLE001
        msg = f"Studio update interrupted: {type(e).__name__} {str(e)[-300:]}"
        print("  " + msg)
        try:
            T.admin("task", "set", task, "echec", "--detail", msg)
        except Exception:  # noqa: BLE001
            pass
        return False


def _read_studio(account, cid, task, ids, posts_list, moment, raw):
    with open(os.path.join(raw, "meta.json"), "w", encoding="utf-8") as f:
        json.dump({"compte": account["id"], "tache": task, "moment": moment, "passage": "studio", "chaine": cid,
                   "attendus": ids}, f, ensure_ascii=False)
    tabs = [f"{STUDIO}/channel/{cid}/videos/upload", f"{STUDIO}/channel/{cid}/videos/short"]
    output = os.path.join(raw, "studio-liste.jsonl")
    opts = ["--links", "/video/", "--scroll", "2", "--text-chars", "40000"]   # long descriptions: 6,000 cut the list
    # The first page of a copy of the profile may land on the channel chooser and the next read be in Studio without any
    # click; a loaded machine may also render nothing. Up to 3 reads, each failed try kept (studio-liste-essaiN.jsonl).
    for n in range(1, 4):
        pages = read_pages(task, tabs, output, *opts)
        if any(p.get("needs") for p in pages) or (len(pages) == len(tabs)
                                                   and all(read_studio_list(p, cid)["lisible"] for p in pages)):
            break
        if n < 3:
            os.replace(output, os.path.join(raw, f"studio-liste-essai{n}.jsonl"))
    res = analyze_studio(account, raw, posts_list)
    if res["besoins"]:
        msg = (f"Studio update stopped: {'; '.join(res['besoins'])}. Open YouTube Studio on the channel in the "
               f"browser-agents profile {account['profil_agents']}, then run again: youtube_read.py {account['id']}")
        print("  " + msg)
        T.admin("task", "set", task, "echec", "--detail", msg)
        return False
    to_open = [x["id"] for x in res["posts"] if x["id"] in ids or x["publication"]["etat"] == "publiée"]
    if to_open:
        read_pages(task, [f"https://www.youtube.com/watch?v={i}" for i in to_open], os.path.join(raw, "studio-videos.jsonl"),
                   "--page-data", "--text-chars", "3000")
        res = analyze_studio(account, raw, posts_list)
    without_likes = [x["publication"]["contenu"] for x in res["posts"] if x["id"] in to_open and x["likes"] is None]
    source = f"relevé auto browser-agents #{task} YouTube Studio ({os.path.relpath(raw, ROOT)})"
    n = write_private(account, res, source, False)
    summary = (f"{account.get('identifiant') or cid} in YouTube Studio: {C.pl(len(res['posts']), 'non-public video')} from the "
               f"records updated, likes read for {len(to_open) - len(without_likes)}/{len(to_open)}"
               + (f" (unreadable: {', '.join(without_likes)})" if without_likes else "")
               + (f"; {C.pl(len(res['non_suivies']), 'non-public video')} missing from the records: "
                  + ", ".join(f"\"{v['titre'][:60]}\" ({v['visibilite']}, {v['date']}, {v['url']})" for v in res["non_suivies"])
                  if res["non_suivies"] else "")
               + (f"; private in the records but missing from Studio: {', '.join(res['absentes'])}" if res["absentes"] else "")
               + ("" if res["complet"] else "; Studio list incomplete (more than 30 videos in a tab)"))
    print("  " + summary + f"; {C.pl(n, 'row')} written")
    T.admin("task", "result", task, summary)
    T.admin("task", "set", task, "termine")
    return not without_likes


def take_reading(account, trial=False):
    """Official API first. Without a token, or if it is unavailable (quota, revoked access): yt-dlp for the public
    figures, then Studio through browser-agents for the private videos, neither stopping the other."""
    try:
        if read_via_api(account, trial):
            return True
    except A.ApiUnavailable as e:
        print(f"{account['id']}: YouTube API unavailable ({str(e)[:200]})"
              + ("" if API_ONLY else ", falling back to yt-dlp and YouTube Studio (browser-agents)"))
        if API_ONLY:
            return False
    except Exception as e:  # noqa: BLE001 (one failing account does not stop the next ones)
        print(f"{account['id']}: YouTube API: update interrupted: {type(e).__name__} {str(e)[-300:]}")
        if API_ONLY:
            return False
    if API_ONLY:
        print(f"{account['id']}: no API authorization, skipped (--api-only)")
        return False
    unreadable = []
    public = read_public(account, trial, unreadable)
    try:
        studio = read_studio(account, trial, unreadable)
    except Exception as e:  # noqa: BLE001 (the public pass is already written)
        print(f"{account['id']}: Studio: update interrupted: {type(e).__name__} {str(e)[-300:]}")
        studio = False
    return public and studio is not False


def read_public(account, trial=False, unreadable=None):
    channel = channel_url(account)
    if not channel:
        print(f"{account['id']}: no channel link or handle, skipped")
        return False
    now = datetime.now()
    moment = now.strftime("%Y-%m-%d %H:%M")
    raw = tempfile.mkdtemp(prefix=f"releve-{account['id']}-") if trial else os.path.join(
        ROOT, "comptes", "releves-bruts", account["id"], f"{moment[:10]}-ytdlp-{now.strftime('%H%M%S')}")
    os.makedirs(raw, exist_ok=True)
    try:
        posts_list = T.account_posts(account["id"])
        ids = to_reread(posts_list, date.today())
        with open(os.path.join(raw, "meta.json"), "w", encoding="utf-8") as f:
            json.dump({"compte": account["id"], "chaine": channel, "moment": moment, "attendus": ids}, f, ensure_ascii=False)
        for tab in ("videos", "shorts"):
            ytdlp(["--flat-playlist", f"{channel}/{tab}"], os.path.join(raw, f"{tab}.json"))
        for i in ids:
            ytdlp([f"https://www.youtube.com/watch?v={i}"], os.path.join(raw, f"video-{i}.json.gz"))
        res = analyze(account, raw, posts_list)
        if res["besoins"]:
            print(f"{account['id']}: update stopped, needs {', '.join(res['besoins'])}")
            return False
        hidden = len(ids) - len(res["posts"])
        if unreadable is not None:
            read = {x["id"] for x in res["posts"]}
            unreadable.extend(i for i in ids if i not in read)
        source = f"relevé auto yt-dlp ({os.path.relpath(raw, ROOT) if not trial else 'essai'})"
        if res["nb_posts"] is None and not res["posts"]:
            print(f"{account['id']}: nothing readable on {channel} (channel not found, or everything is private)")
            return False
        n = T.write(account, res, source, trial)
        print(f"{account['id']}: {C.pl(res['abonnes'], 'follower')}, {C.pl(res['nb_posts'], 'public video')}; {len(res['posts'])}/{len(ids)} "
              f"tracked videos updated" + (f" ({hidden} private or not found)" if hidden else "")
              + f"; {C.pl(len(res['non_suivis']), 'public video')} missing from the records"
              + (": " + ", ".join(res["non_suivis"]) if res["non_suivis"] else "")
              + (f"; {C.pl(n, 'row')} written" if not trial else " (dry run: nothing written)"))
        return True
    except Blocked as e:
        print(f"{account['id']}: YouTube asks for a sign-in (anti-bot), update stopped: {e}")
        return False
    except Exception as e:  # noqa: BLE001 (one failing account does not stop the next ones)
        print(f"{account['id']}: update interrupted: {type(e).__name__} {str(e)[-300:]}")
        return False
    finally:
        if trial:
            shutil.rmtree(raw, ignore_errors=True)


def targeted_accounts(names_list, all_of):
    reg = C.Register(ROOT, collector.number)
    youtube = [x for x in reg.accounts_list if x.get("plateforme") == "youtube"]
    if all_of:
        last = {}
        for r in reg.releves:
            if r.get("compte"):
                last[r["compte"]] = max(last.get(r["compte"], ""), r.get("date") or "")
        aimed = [c for c in youtube if c.get("statut") not in T.INACTIFS and not C.hidden_flag(c)]
        return sorted(aimed, key=lambda c: last.get(c["id"], ""))
    out = []
    for n in names_list:
        c = reg.per_id.get(n) or next((x for x in youtube if C.key_name(x.get("identifiant", "")) == C.key_name(n)
                                       or C.key_name(n) in [C.key_name(a) for a in (x.get("alias") or "").split(";")]), None)
        if not c:
            sys.exit(f"Unknown YouTube channel: {n}")
        if c.get("plateforme") != "youtube":
            sys.exit(f"{n} is not a YouTube channel")
        out.append(c)
    return out


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("comptes", nargs="*", metavar="account", help="id, @handle or former name")
    ap.add_argument("--all", dest="tous", action="store_true", help="every YouTube channel that is not hidden or stopped")
    ap.add_argument("--dry-run", dest="essai", action="store_true",
                    help="API and public pages only: nothing written, no browser task")
    ap.add_argument("--replay", dest="rejouer", metavar="FOLDER", help="read an archived pass again, no network")
    ap.add_argument("--api-only", dest="api_seulement", action="store_true", help="never fall back to yt-dlp or the browser")
    ap.add_argument("--recent", dest="recents", type=float, metavar="HOURS",
                    help="only videos published less than HOURS ago, plus every video longer than 3 minutes")
    a = ap.parse_args(cli.translate(None, {"--tous": "--all", "--essai": "--dry-run", "--rejouer": "--replay",
                                           "--api-seulement": "--api-only", "--recents": "--recent"}))
    global API_ONLY, RECENT_HOURS
    API_ONLY, RECENT_HOURS = a.api_seulement, a.recents
    T.DRY_RUN = a.essai   # no browser-agents call that creates a task (tiktok_read.admin refuses it)
    if a.rejouer:
        (c,) = targeted_accounts(a.comptes, False)
        api = is_api(a.rejouer)
        studio = is_studio(a.rejouer) or api
        res = (analyze_api if api else analyze_studio if studio else analyze)(c, a.rejouer)
        print(json.dumps({k: (v if k != "posts" else [dict(x, publication=x["publication"]["contenu"]) for x in v])
                          for k, v in res.items()}, ensure_ascii=False, indent=1))
        if res["besoins"]:
            print(f"Nothing to write: {'; '.join(res['besoins'])}")
        else:  # --dry-run shows the rows that would be written
            src = f"relevé rejoué depuis {os.path.relpath(a.rejouer, ROOT)}"
            if studio:
                write_private(c, res, src, a.essai, replay=True, origin="l'API YouTube" if api else "YouTube Studio")
            else:
                T.write(c, res, src, a.essai)
            V.auto(sys.argv, a.essai)
        return
    cs = targeted_accounts(a.comptes, a.tous)
    if API_ONLY:
        cs = [c for c in cs if A.available(c["id"])]
    if not cs:
        sys.exit("No YouTube channel to check.")
    ok = sum(1 for c in cs if take_reading(c, a.essai))
    print(f"{ok}/{len(cs)} channels updated")
    V.auto(sys.argv, a.essai)   # commit and push of the written registries; never changes the exit code
    sys.exit(0 if ok == len(cs) else 1)


if __name__ == "__main__":
    main()
