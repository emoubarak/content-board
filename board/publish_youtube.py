#!/usr/bin/env python3
"""Publish or schedule a video on a YouTube channel of the registry with the official YouTube Data API.

    python3 board/publish_youtube.py <project> <content> --compte <account> --legende caption.txt --fichier video.mp4
            [--titre "..."] [--quand "YYYY-MM-DD HH:MM"] [--natif] [--miniature cover.jpg] [--essai]

- Without --quand the video is public at once. With --quand (BOARD_TIMEZONE, 15 minutes ahead at least) it is uploaded
  private and made public by `--sorties-echues`, to run from a timer every few minutes. --natif uses YouTube's own
  scheduling (publishAt) instead.
- Without --legende or --fichier: <content folder>/legende.txt and the render the board found.
- --essai checks everything and prints what would be sent, without any network call.
- BOARD_PUBLISH_CHECK: a command of yours, run with the account id, project, content and caption file; a non-zero exit
  refuses the upload and its output says why.
- Every upload is recorded in the registry. An upload refused by a channel limit or the project quota is queued.

    --sorties                      list pending releases        --sorties-echues   make the due ones public
    --file                         list queued uploads          --file-reessai     send the queue again
"""
import argparse, json, os, re, shlex, subprocess, sys, tempfile, time, urllib.error, urllib.request
from datetime import datetime, timedelta, timezone
from zoneinfo import ZoneInfo

ICI = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, ICI)
import config  # noqa: E402
import accounts  # noqa: E402
import collect  # noqa: E402
import offline  # noqa: E402
import youtube_api  # noqa: E402

ZONE = ZoneInfo(config.get("BOARD_TIMEZONE", "UTC"))
LEAD_S = 15 * 60
UPLOAD = "https://www.googleapis.com/upload/youtube/v3/videos"
STATE = config.get("BOARD_YOUTUBE_STATE", os.path.join(config.STATE, "youtube"))
FILE = os.path.join(STATE, "file.jsonl")          # queued uploads
SORTIES = os.path.join(STATE, "sorties.jsonl")    # private videos waiting for their release time
LIMITS = ("uploadLimitExceeded", "quotaExceeded", "dailyLimitExceeded", "rateLimitExceeded")


class Limit(RuntimeError):
    """Channel upload limit or project quota: try again later."""


class Refused(Exception):
    pass


def lire_file(path=None):
    try:
        with open(path or FILE, encoding="utf-8") as f:
            return [json.loads(line) for line in f if line.strip()]
    except OSError:
        return []


def ecrire_file(rows, path=None):
    path = path or FILE
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path + ".tmp", "w", encoding="utf-8") as f:
        f.write("".join(json.dumps(x, ensure_ascii=False) + "\n" for x in rows))
    os.replace(path + ".tmp", path)


def instant(when):
    return datetime.strptime(when, "%Y-%m-%d %H:%M").replace(tzinfo=ZONE)


def title_of(caption, title=None):
    t = (title or "").strip()
    if not t:
        body = re.sub(r"#\S+", "", caption).strip()
        m = re.match(r"(.+?[.?!…])(\s|$)", body, re.S)
        t = (m.group(1) if m else body).strip()
    t = re.sub(r"\s+", " ", t).replace("<", "").replace(">", "").rstrip(".")
    return t if len(t) <= 100 else t[:99].rsplit(" ", 1)[0] + "…"


def description_of(caption, link):
    """The caption; "link in bio" becomes the channel's link, which is otherwise appended once."""
    d = caption.strip()
    if link:
        replaced = re.sub(r",?\s*(link in bio|lien en bio)\b\.?", lambda m: f": {link}", d, flags=re.I)
        site = re.sub(r"^https?://(www\.)?", "", link).split("/")[0].lower()
        d = replaced if replaced != d else d if site in d.lower() else d + f"\n\n{link}"
    return d.replace("<", "").replace(">", "")[:4900]


def stopped_accounts():
    registry = accounts.Registre(collect.RACINE, collect.nombre)
    return {c["id"] for c in registry.comptes if c.get("statut") in offline.ARRETES} | set(offline.lire())


def set_visibility(account_id, video_id, public):
    """Make a video public or private and clear its publishing date. Returns (previous, new) privacy status."""
    token = youtube_api.access_token(account_id)
    url = youtube_api.DATA + "/videos"
    items = youtube_api.call(url, {"part": "status", "id": video_id}, token)["items"]
    if not items:
        raise LookupError(f"video {video_id} not found on {account_id}")
    status = items[0]["status"]
    new = {"privacyStatus": "public" if public else "private", "publishAt": None,
           "selfDeclaredMadeForKids": status.get("selfDeclaredMadeForKids", status.get("madeForKids", False))}
    new.update({k: status[k] for k in ("containsSyntheticMedia", "embeddable", "license", "publicStatsViewable") if k in status})
    req = urllib.request.Request(url + "?part=status", method="PUT", data=json.dumps({"id": video_id, "status": new}).encode(),
                                 headers={"Authorization": f"Bearer {token}", "Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=60) as r:
        return status.get("privacyStatus"), json.load(r)["status"].get("privacyStatus")


def release_due(now=None, change=set_visibility):
    """Make the due videos public. True if none failed; failures stay in the queue."""
    now = time.time() if now is None else now
    left, ok, stopped = [], True, stopped_accounts()
    for x in lire_file(SORTIES):
        if instant(x["quand"]).timestamp() > now or x["compte"] in stopped:
            left.append(x)
            continue
        try:
            before, after = change(x["compte"], x["id"], True)
            if after != "public":
                raise RuntimeError(f"still {after}")
            print(f"{x['compte']} {x['contenu']} {x['id']}: {before} -> {after}")
        except LookupError as e:
            print(f"{x['compte']} {x['contenu']}: removed from the queue ({e})")
        except Exception as e:  # noqa: BLE001 (network or token: retried next time)
            print(f"{x['compte']} {x['contenu']} {x['id']}: FAILED {e}")
            left.append(x)
            ok = False
    ecrire_file(left, SORTIES)
    return ok


def upload(account_id, path, meta):
    """Resumable upload sent in one request. Returns the video id."""
    token = youtube_api.access_token(account_id)
    size = os.path.getsize(path)
    req = urllib.request.Request(UPLOAD + "?uploadType=resumable&part=snippet,status", data=json.dumps(meta).encode(), method="POST",
                                 headers={"Authorization": f"Bearer {token}", "Content-Type": "application/json; charset=UTF-8",
                                          "X-Upload-Content-Type": "video/mp4", "X-Upload-Content-Length": str(size)})
    try:
        with urllib.request.urlopen(req, timeout=60) as r:
            session = r.headers["Location"]
    except urllib.error.HTTPError as e:
        body = e.read().decode("utf-8", "replace")
        raise (Limit if any(x in body for x in LIMITS) else RuntimeError)(f"HTTP {e.code}: {body[:300]}") from e
    for attempt in range(3):
        with open(path, "rb") as f:
            req = urllib.request.Request(session, data=f, method="PUT", headers={"Content-Type": "video/mp4", "Content-Length": str(size)})
            try:
                with urllib.request.urlopen(req, timeout=3600) as r:
                    return json.load(r)["id"]
            except urllib.error.HTTPError as e:
                if e.code not in (500, 502, 503, 504) or attempt == 2:
                    raise RuntimeError(f"HTTP {e.code}: {e.read().decode('utf-8', 'replace')[:300]}") from e
        time.sleep(10 * (attempt + 1))


def set_thumbnail(account_id, video_id, image):
    with open(image, "rb") as f:
        req = urllib.request.Request(f"https://www.googleapis.com/upload/youtube/v3/thumbnails/set?videoId={video_id}", data=f.read(), method="POST")
    req.add_header("Authorization", f"Bearer {youtube_api.access_token(account_id)}")
    req.add_header("Content-Type", "image/png" if image.lower().endswith(".png") else "image/jpeg")
    try:
        with urllib.request.urlopen(req, timeout=120):
            return "set"
    except urllib.error.HTTPError as e:
        return f"refused (HTTP {e.code})"


def record(project, content, account, state, url, when, note):
    cmd = [sys.executable, "-I", os.path.join(ICI, "ledger.py"), "publication", project, content, "--compte", account["id"],
           "--plateforme", "youtube", "--etat", state, "--source", "publish_youtube.py", "--note", note, "--url", url, "--date-pub", when]
    r = subprocess.run(cmd, capture_output=True, text=True)
    if r.returncode:
        print(f"  ! not recorded: {r.stderr.strip()[:200]}")


def duration_s(path):
    try:
        return float(subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", path],
                                    capture_output=True, text=True, timeout=60).stdout)
    except (OSError, ValueError, subprocess.SubprocessError):
        return 0.0


def check_registry(project):
    """Refuse before uploading when the upload could not be recorded: a rerun would then upload it twice."""
    path = os.path.join(collect.RACINE, project, "publications.tsv")
    if not os.path.exists(path):
        raise Refused(f"no registry file: {path}")
    if not os.access(path, os.W_OK):
        raise Refused(f"registry not writable: {path}")
    with open(path, encoding="utf-8-sig") as f:
        header = f.readline().rstrip("\r\n").split("\t")
    missing = [c for c in ("contenu", "plateforme", "compte", "url", "date_pub", "etat", "source", "note") if c not in header]
    if missing:
        raise Refused(f"{path} lacks the columns: {', '.join(missing)}")


def check_hook(account_id, project, content, caption):
    command = config.get("BOARD_PUBLISH_CHECK")
    if not command:
        return
    with tempfile.NamedTemporaryFile("w", suffix=".txt", encoding="utf-8") as f:
        f.write(caption)
        f.flush()
        r = subprocess.run([*shlex.split(command), account_id, project, content, f.name], capture_output=True, text=True, timeout=60)
    if r.returncode:
        raise Refused((r.stdout + r.stderr).strip() or "refused by BOARD_PUBLISH_CHECK")


def prepare(a):
    """(account, video path, caption, API metadata), or Refused."""
    data = collect.collecter()
    account = next((c for c in data["comptes"] if c["id"] == a.compte and c.get("plateforme") == "youtube"), None)
    if not account:
        raise Refused(f"{a.compte}: not a YouTube account of the registry")
    item = next((c for c in data["contenus"] if c["projet"] == a.projet and c["id"] == a.contenu), None)
    if not item:
        raise Refused(f"unknown content: {a.projet}/{a.contenu}")
    render = os.path.join(collect.RACINE, item["rendu"]) if item.get("rendu") else None
    video = a.fichier or render
    if not video or not os.path.isfile(video) or not video.lower().endswith(".mp4"):
        raise Refused("no .mp4 video: give --fichier")
    caption_file = a.legende or os.path.join(collect.RACINE, a.projet, a.contenu, "legende.txt")
    try:
        with open(caption_file, encoding="utf-8") as f:
            caption = f.read().strip()
    except OSError:
        raise Refused(f"no caption: {caption_file} (or give --legende)") from None
    if not youtube_api.available(account["id"]):
        raise Refused(f"no API authorization for {account['id']} (youtube_api.py authorize {account['id']})")
    if any(p["projet"] == a.projet and p["contenu"] == a.contenu and p["compte_id"] == account["id"] and p["etat"] != "supprimée"
           for p in data["publications"]):
        raise Refused(f"{a.contenu} is already posted on {account['id']}: nothing sent")
    if a.quand and instant(a.quand).timestamp() < time.time() + LEAD_S:
        raise Refused(f"--quand {a.quand} is less than 15 minutes away")
    check_registry(a.projet)
    check_hook(account["id"], a.projet, a.contenu, caption)
    status = {"privacyStatus": "private" if a.quand else "public", "selfDeclaredMadeForKids": False,
              "containsSyntheticMedia": a.synthetic}
    if a.quand and a.natif:
        status["publishAt"] = instant(a.quand).astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%S.000Z")
    language = (account.get("langue") or "en")[:2]
    meta = {"snippet": {"title": title_of(caption, a.titre), "description": description_of(caption, account.get("lien_bio")),
                        "tags": [h.lstrip("#") for h in re.findall(r"#[\w\-]+", caption)][:15], "categoryId": getattr(a, "category", None) or ("27" if duration_s(video) > 180 else "22"),
                        "defaultLanguage": language, "defaultAudioLanguage": language}, "status": status}
    return account, video, caption, meta


def publish(a, queue=True):
    """True, or the text of the refusal or failure."""
    try:
        account, video, _caption, meta = prepare(a)
    except Refused as e:
        return f"{a.compte}: REFUSED: {e}"
    if a.essai:
        print(f"{account['id']}: OK, {os.path.basename(video)} " + (f"scheduled {a.quand}" if a.quand else "published now"))
        print(json.dumps(meta, ensure_ascii=False, indent=1))
        return True
    try:
        video_id = upload(account["id"], video, meta)
    except Limit as e:
        if queue and a.quand:
            rows = [x for x in lire_file() if (x["compte"], x["contenu"]) != (account["id"], a.contenu)]
            rows.append({"compte": account["id"], "projet": a.projet, "contenu": a.contenu, "fichier": video,
                         "legende": a.legende, "titre": a.titre, "quand": a.quand, "synthetic": a.synthetic})
            ecrire_file(rows)
        return f"{account['id']}: YouTube limit reached{', queued' if queue and a.quand else ''}: {e}"
    except (youtube_api.ApiUnavailable, RuntimeError) as e:
        return f"{account['id']}: FAILED: {e}"
    short = 0 < duration_s(video) <= 180
    url = f"https://www.youtube.com/shorts/{video_id}" if short else f"https://www.youtube.com/watch?v={video_id}"
    if a.miniature:
        print(f"{account['id']}: thumbnail {set_thumbnail(account['id'], video_id, a.miniature)}")
    state = "programmée" if a.quand else "publiée"
    if a.quand and not a.natif:
        rows = [x for x in lire_file(SORTIES) if x["id"] != video_id]
        rows.append({"compte": account["id"], "id": video_id, "contenu": a.contenu, "quand": a.quand})
        ecrire_file(sorted(rows, key=lambda x: x["quand"]), SORTIES)
    record(a.projet, a.contenu, account, state, url, a.quand or datetime.now(ZONE).strftime("%Y-%m-%d %H:%M"),
           f"YouTube Data API, {os.path.basename(video)}")
    print(f"{account['id']}: {'scheduled' if a.quand else 'published'} {url}")
    return True


def retry_queue():
    """Send the queue again; a time that passed moves day by day. True if nothing failed."""
    left, ok, stopped = [], True, stopped_accounts()
    for x in lire_file():
        if x["compte"] in stopped:
            left.append(x)
            continue
        when = instant(x["quand"])
        while when.timestamp() < time.time() + LEAD_S:
            when += timedelta(days=1)
        a = argparse.Namespace(projet=x["projet"], contenu=x["contenu"], compte=x["compte"], quand=when.strftime("%Y-%m-%d %H:%M"),
                               legende=x.get("legende"), fichier=x.get("fichier"), titre=x.get("titre"), miniature=None,
                               natif=False, essai=False, synthetic=x.get("synthetic", False))
        result = publish(a, queue=False)
        if result is True:
            continue
        print(result)
        left.append(dict(x, quand=a.quand))
        ok = ok and "limit" in result
    ecrire_file(left)
    return ok


def parser():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("projet", nargs="?")
    ap.add_argument("contenu", nargs="?")
    for name in ("--compte", "--quand", "--legende", "--fichier", "--titre", "--miniature"):
        ap.add_argument(name)
    ap.add_argument("--synthetic", action="store_true", help="declare realistic altered or synthetic content to YouTube")
    ap.add_argument("--category", help="YouTube category id (default: 27 above 3 minutes, else 22)")
    for name in ("--natif", "--essai", "--file", "--file-reessai", "--sorties", "--sorties-echues"):
        ap.add_argument(name, action="store_true")
    return ap


def main():
    ap = parser()
    a = ap.parse_args()
    if a.sorties or a.file:
        for x in lire_file(SORTIES if a.sorties else FILE):
            print(x["quand"], x["compte"], x["contenu"], x.get("id") or os.path.basename(x.get("fichier") or ""))
        return
    if a.sorties_echues:
        sys.exit(0 if release_due() else 1)
    if a.file_reessai:
        sys.exit(0 if retry_queue() else 1)
    if not (a.projet and a.contenu and a.compte):
        ap.error("project, content and --compte are required")
    result = publish(a)
    if result is not True:
        sys.exit(result)


if __name__ == "__main__":
    main()
