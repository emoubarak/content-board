#!/usr/bin/env python3
"""Publish or schedule a Reel or a photo carousel on a Facebook Page and/or an Instagram account with Meta's official
Graph API (tokens and accounts: see meta_api.py).

    python3 board/publish_meta.py <project> <content> --account fb-mybrand,ig-mybrand \\
            [--when "YYYY-MM-DD HH:MM"] [--caption file] [--video render.mp4] [--dry-run]
    python3 board/publish_meta.py --carousel <batch folder> --account ... [--when ...]     # or <project> <batch>
    python3 board/publish_meta.py <project> <content> --account ... --when ... --replace  # replace the scheduled version
    python3 board/publish_meta.py --queue-due [--dry-run]    # publish what the local queue owes now
    python3 board/publish_meta.py --queue                    # show the queue

- Without --when: published at once. With --when (BOARD_TIMEZONE, 15 minutes ahead at least): Facebook schedules it on
  Meta's side; Instagram has no scheduling in the API, so the entry goes to a local queue (BOARD_META_STATE) that
  `--queue-due` publishes at the time, from a timer every few minutes (BOARD_META_TIMER names a systemd user timer that
  must be active for an entry to be accepted).
- Carousel: content of type "carrousel", images rendu/instagram/slide-NN.jpg in order, caption from the Description
  section of the caption file. Instagram fetches each image from a public address: the photo is first sent unpublished
  to the linked Facebook Page and Instagram reads it from Facebook's CDN. A scheduled Instagram carousel is rehearsed at
  once (containers created until ready, never published) before being queued.
- Instagram Reels longer than 50 s are refused: the API rejects them.
- Instagram posts carry is_ai_generated=true unless the publishing notes say "AI label: no".
- Guards before anything is sent: stopped or down account, bio link call, already posted or scheduled, tokens, images
  (JPEG, 2 to 20, 4:5 to 1.91:1). --dry-run runs them and sends nothing. --replace removes the former schedule only
  after they pass.
- Queue: never a content already published; a refused token does not count as an attempt; an entry more than 6 h late
  (machine off) is not published; the container is noted before media_publish and a later pass reads that same
  container again instead of creating another one, so a cut does not double post.
- A carousel is read back through the API after sending: a difference is recorded and fails the command.
- Every post is recorded in the registry (ledger.py publication) with its link.
"""
import argparse, contextlib, fcntl, glob, json, os, re, subprocess, sys, time
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import cli  # noqa: E402
import config  # noqa: E402
import collect as collector  # noqa: E402
import accounts as C  # noqa: E402
import offline as out_of_service  # noqa: E402
import meta_api as M  # noqa: E402
import meta_probe  # noqa: E402
import posting as T  # noqa: E402
import former_names  # noqa: E402

ROOT = config.ROOT
ZONE = ZoneInfo(config.get("BOARD_TIMEZONE", "UTC"))
FILE = os.path.join(config.get("BOARD_META_STATE", os.path.join(config.STATE, "meta")), "file.jsonl")
MIN_LEAD = 15 * 60   # Meta refuses a schedule less than 10 min ahead
IG_MAX_SECONDS = 50          # the Instagram API refuses longer Reels (ProcessingFailedError from 52 s)
CAROUSEL_MAX = 20     # Instagram: 20 images at most
PHOTO_MAX_BYTES = 4 * 1024 * 1024   # Facebook /photos: 4 MB per photo (Instagram: 8 MB)
MAX_WAIT = 8 * 60   # total time left to Instagram carousel containers to be ready
MAX_DELAY = 6 * 3600  # a queue entry more than 6 h late (machine off) is not published off schedule
TIMER = config.get("BOARD_META_TIMER")   # systemd user timer that runs --queue-due; empty: not checked


RATE_LIMIT = re.compile(r"\(#(4|17|32|613)\)|request limit|too many calls|80002", re.I)   # Meta call limit


SHOWN = {"publiée": "published", "programmée": "scheduled"}   # stored state -> printed word


class Blocked(Exception):
    """media_publish may have been sent and the container state is not certain: never publish again, report it."""


def duration_seconds(file_name):
    """Video length in seconds (ffprobe), None if unreadable."""
    try:
        r = subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", file_name],
                           capture_output=True, text=True, timeout=60)
        return float(r.stdout.strip())
    except (OSError, ValueError, subprocess.TimeoutExpired):
        return None


def read_queue():
    try:
        return [json.loads(l) for l in open(FILE, encoding="utf-8") if l.strip()]
    except OSError:
        return []


def write_queue(rows_list):
    os.makedirs(os.path.dirname(FILE), exist_ok=True)
    tmp = FILE + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        f.write("".join(json.dumps(x, ensure_ascii=False) + "\n" for x in rows_list))
    os.replace(tmp, FILE)


@contextlib.contextmanager
def lock_file():
    """One reader-writer of the queue at a time: a pass rewrites the whole file, an entry added in between would be lost."""
    os.makedirs(os.path.dirname(FILE), exist_ok=True)
    with open(FILE + ".verrou", "w") as v:
        fcntl.flock(v, fcntl.LOCK_EX)
        try:
            yield
        finally:
            fcntl.flock(v, fcntl.LOCK_UN)


def routine_active():
    """The timer that publishes the queue is active on this machine: a queued entry would never leave otherwise."""
    if not TIMER:
        return True
    try:
        return subprocess.run(["systemctl", "--user", "is-active", "--quiet", TIMER], timeout=10).returncode == 0
    except (OSError, subprocess.TimeoutExpired):
        return False


def epoch(when_at):
    return int(datetime.strptime(when_at, "%Y-%m-%d %H:%M").replace(tzinfo=ZONE).timestamp())


def unix_time(t):
    """scheduled_publish_time read back: Unix seconds or an ISO date."""
    try:
        return int(float(t))
    except (TypeError, ValueError):
        try:
            return int(datetime.strptime(str(t), "%Y-%m-%dT%H:%M:%S%z").timestamp())
        except ValueError:
            return None


def register_it(project, content_item, account, platform, state, url, when_at, note):
    cmd = [sys.executable, "-I", os.path.join(HERE, "ledger.py"), "publication", project, content_item, "--account", account["id"],
           "--platform", platform, "--state", state, "--source", "publish_meta.py (Graph API)", "--note", note]
    if url:
        cmd += ["--url", url]
    if when_at:
        cmd += ["--published", when_at]
    r = subprocess.run(cmd, capture_output=True, text=True)
    if r.returncode:
        print(f"  ! not recorded: {r.stderr.strip()[:200]}")


# ---------- carousels ----------

def _num(p):
    return [int(x) if x.isdigit() else x for x in re.split(r"(\d+)", os.path.basename(p))]


def carousel_images(folder):
    """The Instagram slides of the batch (rendu/instagram/slide-NN.jpg) in number order. A 9:16 render is outside
    the ratio Instagram accepts, so it is never taken here."""
    d = os.path.join(folder, "rendu", "instagram")
    images = [p for p in glob.glob(os.path.join(d, "*")) if re.fullmatch(r"slide-?\d+\.jpe?g", os.path.basename(p), re.I)]
    return [os.path.realpath(p) for p in sorted(images, key=_num)]


def image_refusal(images):
    """Refusal text or None: 2 to 20 images, JPEG, 4 MB at most (Facebook), 320 to 1440 px wide, ratio 4:5 to
    1.91:1, all the same size (Instagram crops the carousel on the first one)."""
    if not 2 <= len(images) <= CAROUSEL_MAX:
        return f"{len(images)} slide-NN.jpg image(s) in rendu/instagram/ of the batch (2 to {CAROUSEL_MAX} expected)"
    from PIL import Image
    sizes = set()
    for p in images:
        name_value = os.path.basename(p)
        try:
            with Image.open(p) as im:
                fmt, (l, h) = im.format, im.size
        except OSError as e:
            return f"{name_value} unreadable ({e})"
        if fmt != "JPEG":
            return f"{name_value} is {fmt}: Instagram only takes JPEG"
        if os.path.getsize(p) > PHOTO_MAX_BYTES:
            return f"{name_value} weighs {os.path.getsize(p) / 1e6:.1f} MB: Facebook refuses a photo over 4 MB"
        if not 320 <= l <= 1440 or not 0.795 <= l / h <= 1.915:
            return f"{name_value} is {l}x{h}: Instagram wants 320 to 1440 px wide and a ratio from 4:5 to 1.91:1"
        sizes.add((l, h))
    if len(sizes) > 1:
        return "images of different sizes: Instagram crops the whole carousel on the first one"
    return None


def fb_post_link(post_id):
    page, _, num = post_id.partition("_")
    return f"https://www.facebook.com/{page}/posts/{num}" if num else f"https://www.facebook.com/{post_id}"


def id_fb_post(url):
    """Graph id (<page>_<post>) of a post link written by lien_fb_post, else None."""
    m = re.search(r"facebook\.com/(\d+)/posts/(\d+)", url or "")
    return f"{m.group(1)}_{m.group(2)}" if m else None


def fb_gap(read_value, caption, n, when_at=None):
    """How the post read back differs from what was sent, or None."""
    e = []
    if when_at:
        if read_value.get("is_published") is not False:
            e.append(f"is_published={read_value.get('is_published')} while it should be scheduled")
        if unix_time(read_value.get("scheduled_publish_time")) != when_at:
            e.append(f"time read back {read_value.get('scheduled_publish_time')} instead of {when_at}")
    elif read_value.get("is_published") is False:
        e.append("post not published")
    if (read_value.get("message") or "").strip() != caption.strip():
        e.append("caption read back differs")
    piece = ((read_value.get("attachments") or {}).get("data") or [{}])[0]
    views = len((piece.get("subattachments") or {}).get("data") or [])
    if views != n:
        e.append(f"{views} photo(s) read back out of {n}")
    return " ; ".join(e) or None


def publish_holder(ig, holder, token_value):
    """media_publish; returns the media id, or None if the answer was lost while the container says PUBLISHED. Any
    other error goes up (the caller noted the container: a later pass reads it again, never another one)."""
    try:
        return M.ig_publish(ig, holder, token_value)
    except Exception:
        if M.get(holder, token_value, fields="status_code").get("status_code") != "PUBLISHED":
            raise
        return None


def reread_ig(media, token_value, n=None):
    """After publishing: (state, link, difference), never raises (an exception would make the queue publish again).
    n: number of images expected of a carousel (None for a Reel)."""
    if not media:
        return "publiée", "", "published, but the media_publish answer was lost: attach the link by hand"
    try:
        read_value = M.get(media, token_value, fields="permalink,media_type,children{id}" if n else "permalink")
    except Exception as e:
        return "publiée", "", f"published (media {media}), could not read it back ({str(e)[:150]})"
    gap = None
    if n:
        views = len((read_value.get("children") or {}).get("data") or [])
        if read_value.get("media_type") != "CAROUSEL_ALBUM" or views != n:
            gap = f"read back as {read_value.get('media_type')} with {views} image(s) out of {n}"
    return "publiée", read_value.get("permalink") or "", gap


def find_scheduled(page, token_value, caption, t):
    """Scheduled Page post at this time with this caption (lost /feed answer), or None."""
    try:
        posts = M.get(f"{page}/scheduled_posts", token_value, fields="id,message,scheduled_publish_time", limit="100").get("data") or []
    except Exception:
        return None
    return next((p["id"] for p in posts if unix_time(p.get("scheduled_publish_time")) == t
                 and (p.get("message") or "").strip() == caption.strip()), None)


def send_carousel(account, images, caption, when_at=None, publish_it=True, note_it=None, ai_flag=True):
    """Facebook: Page post with several photos, scheduled by Meta if quand. Instagram: carousel published now (the
    queue calls it at the time) or, publier=False, stopped at the ready container (rehearsal, never published).
    noter(container) is called right before media_publish. Returns (state, link, difference)."""
    sort_kind, ident, token_value = M.target(account["id"])
    if sort_kind == "fb":
        t = epoch(when_at) if when_at else None
        photos = [M.fb_hidden_photo(ident, token_value, p, temporaire=bool(when_at)) for p in images]
        try:
            post_id = M.fb_post_photos(ident, token_value, photos, caption, t)
        except Exception:
            post_id = find_scheduled(ident, token_value, caption, t) if t else None   # created despite a lost answer?
            if not post_id:
                raise
        try:
            gap = fb_gap(M.fb_read_post(post_id, token_value), caption, len(images), t)
        except Exception as e:
            gap = f"could not read it back ({str(e)[:150]})"
        return ("programmée" if when_at else "publiée"), fb_post_link(post_id), gap
    _, page, page_token = M.target(M.linked_page(account["id"]))
    # Few calls and few state reads, which Meta cuts off when repeated: an image is ready as soon as it is created
    # (Meta downloads it during the call), so children are only read if the parent refuses them.
    end_value = time.time() + MAX_WAIT
    photos = [M.fb_hidden_photo(page, page_token, p) for p in images]
    children = [M.ig_child(ident, token_value, u) for u in M.fb_photo_urls(photos, page_token)]
    try:
        holder = M.ig_carousel(ident, token_value, children, caption, ai_flag)
    except Exception as e:
        if RATE_LIMIT.search(str(e)):
            raise
        M.ig_wait_all(children, token_value, delai=max(30, end_value - time.time()))   # a child not ready yet: wait
        holder = M.ig_carousel(ident, token_value, children, caption, ai_flag)
    try:
        M.ig_wait_all([holder], token_value, delai=max(30, end_value - time.time()))
        ready = True
    except Exception as e:
        if not RATE_LIMIT.search(str(e)):
            raise
        ready = False   # state read cut off by Meta: the parent exists, go on without it
        M.time.sleep(10)
    if not publish_it:
        return ("ready", holder, None) if ready else \
            ("created", holder, "container created, state unreadable (read cut off by Meta): images and caption accepted")
    if note_it:
        note_it(holder)
    return reread_ig(publish_holder(ident, holder, token_value), token_value, len(images))


def find_ig(ident, token_value, caption, when_at):
    """Media of the account published since the planned time with this exact caption (container read ERROR or EXPIRED
    although media_publish went through), or None. Never raises."""
    if not caption:
        return None
    since = datetime.strptime(when_at, "%Y-%m-%d %H:%M").replace(tzinfo=ZONE) - timedelta(minutes=5)
    try:
        media_files = M.get(f"{ident}/media", token_value, fields="id,caption,timestamp", limit="10").get("data") or []
    except Exception:
        return None
    for m in media_files:
        try:
            t = datetime.strptime(m.get("timestamp", ""), "%Y-%m-%dT%H:%M:%S%z")
        except ValueError:
            continue
        if t >= since and (m.get("caption") or "").strip() == caption.strip():
            return m.get("id")
    return None


def resume_it(account, x, too_late=False):
    """Queue entry whose media_publish may already have been sent (container noted): read that container again, never a
    new one. PUBLISHED: done; FINISHED: publish this same container (Meta publishes it once), unless trop_tard (more
    than RETARD_MAX); other status: the media found on the account counts as published, else Bloque. An unreadable
    status raises an ordinary error: attempt counted."""
    _, ident, token_value = M.target(account["id"])
    n = len(x["fichiers"]) if x.get("sorte") == "carrousel" else None
    try:
        status = M.get(x["conteneur"], token_value, fields="status_code").get("status_code")
    except Exception as e:
        if RATE_LIMIT.search(str(e)) and not too_late:
            # state read cut off by Meta: try to publish THIS container (Meta publishes it only once)
            return reread_ig(M.ig_publish(ident, x["conteneur"], token_value), token_value, n)
        raise RuntimeError(f"container {x['conteneur']} unreadable ({str(e)[:120]})")
    if status == "PUBLISHED":
        return reread_ig(None, token_value, n)
    if status == "FINISHED" and not too_late:
        return reread_ig(publish_holder(ident, x["conteneur"], token_value), token_value, n)
    media = find_ig(ident, token_value, x.get("legende"), x["quand"])
    if media:   # media_publish can go through despite a 403 limit, the container then reading ERROR
        return reread_ig(media, token_value, n)
    raise Blocked(f"container {x['conteneur']} {status}" + (" but more than 6 h late: not published, schedule it again" if too_late else ""))


# ---------- Reels ----------

def send(account, file_name, caption, when_at=None, note_it=None, ai_flag=True):
    """Publish or schedule now (Facebook) or publish now (Instagram). Returns (state, link, difference)."""
    sort_kind, ident, token_value = M.target(account["id"])
    if sort_kind == "fb":
        video_id, upload_url = M.fb_reel_debut(ident, token_value)
        M.send_file(upload_url, token_value, file_name)
        r = M.fb_reel_fin(ident, token_value, video_id, caption, "SCHEDULED" if when_at else "PUBLISHED", epoch(when_at) if when_at else None)
        if r.get("success") is False:
            raise RuntimeError(f"Facebook refused the Reel: {r}")
        return ("programmée" if when_at else "publiée"), f"https://www.facebook.com/reel/{video_id}", None
    holder, upload_url = M.ig_holder(ident, token_value, caption, ai_flag)
    M.send_file(upload_url, token_value, file_name)
    M.ig_wait(holder, token_value)
    if note_it:
        note_it(holder)
    return reread_ig(publish_holder(ident, holder, token_value), token_value)


def unschedule_one(account, project, content_item, trial=False):
    """--replace: remove the existing schedule of this content on this account (Facebook: the scheduled Reel or post is
    deleted on Meta; Instagram: the queue entry) and record it as deleted. Never touches a published post."""
    reg_rows = [p for p in collector.collect_all()["publications"]
                  if p.get("projet") == project and p.get("contenu") == content_item and p.get("compte_id") == account["id"]
                  and p.get("etat") == "programmée"]
    if any(p.get("etat") == "publiée" for p in collector.collect_all()["publications"]
           if p.get("projet") == project and p.get("contenu") == content_item and p.get("compte_id") == account["id"]):
        return "REFUSED: already published, a post online is not replaced"
    fact = []
    sort_kind = M.KEYS[account["id"]][0]
    if sort_kind == "fb":
        _, ident, token_value = M.target(account["id"])
        for l in reg_rows:
            m = re.search(r"/reel/(\d+)", l.get("url") or "")
            obj = m.group(1) if m else id_fb_post(l.get("url"))
            if obj and not trial:
                M.fb_delete(obj, token_value)
            if obj:
                fact.append(f"{'Reel' if m else 'post'} {obj} {'would be deleted' if trial else 'deleted'} on Meta")
    else:
        with lock_file():
            rows_list = read_queue()
            keep_it = [x for x in rows_list if not (x["compte"] == account["id"] and x["contenu"] == content_item
                                                  and x.get("fait") in (None, False, "en retard", "échec", "refusé"))]
            if len(keep_it) != len(rows_list) and not trial:
                write_queue(keep_it)
        if len(keep_it) != len(rows_list):
            fact.append(f"{len(rows_list) - len(keep_it)} entry(ies) {'to remove' if trial else 'removed'} from the local queue")
    if fact and not trial:
        platform = "facebook" if sort_kind == "fb" else "instagram"
        for l in reg_rows:
            register_it(project, content_item, account, platform, "supprimée", l.get("url") or "", None,
                     "schedule replaced by a new version (publish_meta.py --replace)")
    if reg_rows and not fact:   # scheduled elsewhere (no link, no queue entry): would be a duplicate
        return ("REFUSED: the schedule in the registry is not found here (made in Meta Business Suite?): remove it by "
                "hand before running again")
    return " ; ".join(fact) or "nothing to remove"


def checks(account, project, content_item, folder, caption, when_at, trial=False, file_name=None, images=None, replace_it=False, chosen=()):
    """Refusal text or None. remplacer: the former schedule will be removed, the registry is then no refusal. `chosen`: the
    video and the caption given by hand."""
    r = T.refusal(account, folder, caption, (project, content_item), [*chosen, *(images or [])])
    if r:
        return r
    if images is not None:
        r = image_refusal(images)
        if r:
            return r
    sort_kind = M.KEYS.get(account["id"], ("",))[0]
    if file_name and sort_kind == "ig":
        d = duration_seconds(file_name)
        if d and d > IG_MAX_SECONDS:
            return (f"Reel of {d:.0f} s: the Instagram API refuses more than ~{IG_MAX_SECONDS} s. Schedule Facebook and Instagram "
                    "together in Meta Business Suite")
    try:
        M.target(account["id"])
    except M.MetaDown as e:
        return str(e)
    if not replace_it and T.already_posted(project, content_item, account["id"]):
        return f"{content_item} is already posted or scheduled on {account['id']} (registry): nothing sent (--replace to change it)"
    if when_at and epoch(when_at) < time.time() + MIN_LEAD:
        return f"--when {when_at} is less than 15 minutes away: Meta refuses"
    if when_at and sort_kind == "ig" and not routine_active():
        return (f"the timer that publishes the Instagram queue ({TIMER}) is not active on this machine: the entry "
                "would never leave")
    return None


def ai_of(text_value):
    """Instagram AI label: on, unless the publishing notes say "AI label: no" (or « Étiquette IA : non »)."""
    m = T.AI_LINE.search(T.post_section(text_value or ""))
    return not m or T.ai_label(m) in ("oui", "yes")


def handle_it(a):
    reg = C.Register(ROOT, collector.number)
    content_item = T.content_of(a.projet, a.contenu)
    file_name = images = None
    if a.carrousel or content_item.get("type") == "carrousel":
        if a.fichier:
            sys.exit("--video is for Reels only: a carousel takes the images of rendu/instagram/ of its batch")
        if not (content_item.get("dossier") or a.carrousel):
            sys.exit(f"{a.contenu}: carousel without a known folder, give it with --carousel <batch folder>")
        folder = os.path.join(ROOT, content_item["dossier"]) if content_item.get("dossier") else os.path.realpath(a.carrousel)
        images = carousel_images(folder)
        obj = f"carousel of {len(images)} images (rendu/instagram/)"
    else:
        sort_kind, files_list = T.media_of(content_item, a.fichier)
        if sort_kind != "video":
            sys.exit("publish_meta.py publishes Reels and carousels (content of type \"carrousel\", or --carousel)")
        file_name = files_list[0]
        folder = T.content_folder(file_name)
        obj = os.path.basename(file_name)
    caption, _title_of_item, txt, _src = T.request_of(folder, a.legende)
    ai_flag = ai_of(txt)
    if not caption:
        sys.exit(f"No caption for {a.contenu} (legende.txt or --caption)")
    ok = True
    for cid in [c.strip() for c in a.compte.split(",") if c.strip()]:
        account = reg.per_id.get(cid)
        if not account:
            print(f"{cid}: account unknown in comptes/comptes.tsv")
            ok = False
            continue
        # checks (and rehearsal) before removing anything: a refusal keeps the former schedule
        refusals = checks(account, a.projet, a.contenu, folder, caption, a.quand, a.essai, file_name, images, a.remplacer, [a.fichier, a.legende])
        if refusals:
            print(f"{cid}: REFUSED: {refusals}")
            ok = False
            continue
        c_kind = M.KEYS[cid][0]
        platform = "facebook" if c_kind == "fb" else "instagram"
        mode = ("scheduled on Meta" if a.quand else "published now") if c_kind == "fb" else \
               ("queued (published at the time by --queue-due)" if a.quand else "published now")
        if a.essai:
            if a.remplacer:
                print(f"{cid}: replacement (dry run): {unschedule_one(account, a.projet, a.contenu, trial=True)}")
            print(f"{cid}: OK, {obj} would be {mode}" + (f" on {a.quand}" if a.quand else ""))
            continue
        holder = None
        if c_kind == "ig" and a.quand and images:
            try:
                r_state, holder, remark = send_carousel(account, images, caption, publish_it=False, ai_flag=ai_flag)
            except Exception as e:
                print(f"{cid}: rehearsal FAILED, nothing queued: {e}")
                ok = False
                continue
            print(f"{cid}: rehearsal OK (container {holder} {r_state}, never published, expires in 24 h)"
                  + (f" ; {remark}" if remark else ""))
        if a.remplacer:
            try:
                removal = unschedule_one(account, a.projet, a.contenu)
            except Exception as e:
                removal = f"REFUSED: could not remove the former schedule ({str(e)[:150]})"
            print(f"{cid}: replacement: {removal}")
            if removal.startswith("REFUSED"):
                ok = False
                continue
        if c_kind == "ig" and a.quand:
            entry_item = {"compte": cid, "projet": a.projet, "contenu": a.contenu, "legende": caption, "dossier": folder,
                      "quand": a.quand, "fait": False, "ia": ai_flag}
            note = "publish_meta.py local queue"
            if images:
                entry_item.update(sorte="carrousel", fichiers=images)
                note += f" (carousel of {len(images)} photos, rehearsal passed)"
            else:
                entry_item["fichier"] = file_name
            with lock_file():
                rows_list = read_queue()
                rows_list.append(entry_item)
                write_queue(rows_list)
            register_it(a.projet, a.contenu, account, platform, "programmée", "", a.quand, note)
            print(f"{cid}: queued for {a.quand}")
            continue
        sent = []   # Instagram container noted right before media_publish
        try:
            if images:
                state, link, gap = send_carousel(account, images, caption, a.quand, note_it=sent.append, ai_flag=ai_flag)
            else:
                state, link, gap = send(account, file_name, caption, a.quand, note_it=sent.append, ai_flag=ai_flag)
        except Exception as e:
            print(f"{cid}: FAILED: {type(e).__name__} {e}" + (
                f"\n{cid}: media_publish had been sent (container {sent[0]}): it may be published, check Instagram "
                "before running again" if sent else ""))
            ok = False
            continue
        note = "Graph API" + (f", carousel of {len(images)} photos read back" if images else "")
        if gap:
            note += f" ; DIFFERENCE ON READ BACK: {gap}"
        register_it(a.projet, a.contenu, account, platform, state, link, a.quand or datetime.now(ZONE).strftime("%Y-%m-%d %H:%M"),
                 note)
        print(f"{cid}: {SHOWN.get(state, state)} {link}" + (f"\n{cid}: DIFFERENCE on read back: {gap}" if gap else
                                          " (read back: matches)" if images else ""))
        ok = ok and not gap
    return ok


def online(project, content_item, account_id_value):
    """The registry has a really "publiée" line. A "programmée" line whose time passed comes out as "publiée" with
    auto=True: it does not count, else the queue would skip every entry at its time."""
    return any(p.get("etat") == "publiée" and not p.get("auto") for p in T.already_posted(project, content_item, account_id_value))


def check_by_hand(x, reason):
    """The entry may be out: never sent again by the queue, a person looks at the profile."""
    x["fait"] = "à vérifier"
    T.series_mod.may_be_out(x["projet"], x["contenu"], x["compte"], f"Sent to Instagram without a confirmation: {reason}")


def give_up(x, account, word, reason):
    """A queued entry that will not go out: out of the registry, and a person sees it in Today. With a container noted, it may
    be out already: kept in the registry, and Today asks whether it is there."""
    if x.get("conteneur"):
        check_by_hand(x, reason)
        return
    x["fait"] = word
    if account:
        register_it(x["projet"], x["contenu"], account, "instagram", "supprimée", "", None, f"Not posted: {reason[:150]}")
    T.series_mod.broke_later(x["projet"], x["contenu"], x["compte"], reason)


def due_queue(trial=False):
    """Publish the queue entries whose time passed (run from a timer)."""
    with lock_file():
        return _due_queue(trial)


def _due_queue(trial, now_time=None):
    reg = C.Register(ROOT, collector.number)
    rows_list = read_queue()
    now_time = now_time or datetime.now(ZONE)
    ok = True
    for x in rows_list:
        planned = datetime.strptime(x["quand"], "%Y-%m-%d %H:%M").replace(tzinfo=ZONE)
        if x.get("fait") or planned > now_time or now_time.strftime("%Y-%m-%d %H:%M") < x.get("pause_jusqua", ""):
            continue
        name_value = f"{x['compte']} {x['contenu']}"
        account = reg.per_id.get(x["compte"])
        if account and account.get("hors_service"):   # the entry waits for the account to come back (over 6 h: "en retard", schedule it again)
            if not x.get("attente"):
                print(f"{name_value}: account down, the entry waits for it")
                if not trial:
                    x["attente"] = "compte hors service"
            continue
        refusals = T.refusal(account, x.get("dossier"), x.get("legende"), (x["projet"], x["contenu"]), [x.get("fichier"), *(x.get("fichiers") or [])]) \
            if account else "unknown account"
        if refusals:
            print(f"{name_value}: REFUSED: {refusals}")
            if not trial:
                give_up(x, account, "refusé", refusals)
            ok = False
            continue
        if not x.get("conteneur") and online(x["projet"], x["contenu"], x["compte"]):
            print(f"{name_value}: already published in the registry, not published twice (check it)")
            if not trial:
                x["fait"] = "déjà publiée"
            ok = False
            continue
        if not x.get("conteneur") and (now_time - planned).total_seconds() > MAX_DELAY:
            print(f"{name_value}: planned on {x['quand']}, more than 6 h late (machine off?): not published off schedule, schedule it again")
            if not trial:
                give_up(x, account, "en retard", f"planned on {x['quand']}, more than 6 h late (computer off?)")
            ok = False
            continue
        carousel = x.get("sorte") == "carrousel"
        if trial:
            print(f"{name_value}: {'carousel' if carousel else 'Reel'} would be published now"
                  + (" (resuming the noted container)" if x.get("conteneur") else ""))
            continue

        def note_it(holder, x=x):   # before media_publish: a stop or a cut afterwards recreates nothing
            x["conteneur"] = holder
            write_queue(rows_list)
        try:
            if x.get("conteneur"):
                state, link, gap = resume_it(account, x, (now_time - planned).total_seconds() > MAX_DELAY)
            elif carousel:
                state, link, gap = send_carousel(account, x["fichiers"], x["legende"], note_it=note_it, ai_flag=x.get("ia", True))
            else:
                state, link, gap = send(account, x["fichier"], x["legende"], note_it=note_it, ai_flag=x.get("ia", True))
        except Blocked as e:
            print(f"{name_value}: CHECK BY HAND (it may be published, no retry): {e}")
            check_by_hand(x, str(e))
            ok = False
            continue
        except Exception as e:
            if isinstance(e, M.MetaDown) and "401" in str(e):   # refused token: no attempt counted, the entry waits for new ones
                hint = config.get("BOARD_META_TOKEN_HINT", "renew META_USER_TOKEN_LONG")
                print(f"{name_value}: Meta tokens refused (401): the entry waits; {hint}")
                x["attente"] = "jetons refusés"
                ok = False
                continue
            if getattr(e, "sous_code", None) == 33:   # account not found: checked at once, no attempt counted
                meta_probe.go_past()
                if x["compte"] in out_of_service.read_it():
                    x["attente"] = "compte hors service"
                    continue
            if RATE_LIMIT.search(str(e)):   # app call limit: retried in 20 min, not counted
                x["pause_jusqua"] = (now_time + timedelta(minutes=20)).strftime("%Y-%m-%d %H:%M")
                print(f"{name_value}: Meta call limit reached, next attempt at {x['pause_jusqua'][11:]} ({str(e)[:120]})")
                ok = ok and (now_time - planned).total_seconds() < 1800   # alert only after 30 min of delay
                continue
            x["essais"] = x.get("essais", 0) + 1
            print(f"{name_value}: FAILED ({x['essais']}): {type(e).__name__} {e}")
            if x["essais"] >= 3:
                give_up(x, account, "échec", f"failed 3 times: {e}")
            ok = False
            continue
        x["fait"] = True
        write_queue(rows_list)   # at once: a stop while recording does not publish again
        note = "local queue" + (f", carousel of {len(x['fichiers'])} photos read back" if carousel else "")
        if gap:
            note += f" ; DIFFERENCE ON READ BACK: {gap}"
            ok = False
        register_it(x["projet"], x["contenu"], account, "instagram", state, link, now_time.strftime("%Y-%m-%d %H:%M"), note)
        print(f"{name_value}: {SHOWN.get(state, state)} {link}" + (f" ; DIFFERENCE: {gap}" if gap else ""))
    if not trial:
        write_queue(rows_list)
    if not rows_list:
        print("queue empty")
    return ok


def batch_of(folder):
    """(project, content) of a batch folder: first folder under the content root, name of the batch."""
    file_path = os.path.realpath(folder)
    rel = os.path.relpath(file_path, ROOT)
    if rel.startswith("..") or not os.path.isdir(file_path):
        sys.exit(f"--carousel {folder}: not a folder of the content root {ROOT}")
    return rel.split(os.sep)[0], os.path.basename(file_path)


FLAGS = {**cli.PUBLISHER, "--carrousel": "--carousel", "--remplacer": "--replace", "--file-echue": "--queue-due"}


def parser():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("projet", nargs="?", metavar="project")
    ap.add_argument("contenu", nargs="?", metavar="content")
    ap.add_argument("--account", dest="compte", help="registry ids, comma separated (fb-..., ig-...)")
    ap.add_argument("--when", dest="quand")
    ap.add_argument("--caption", dest="legende")
    ap.add_argument("--video", dest="fichier")
    ap.add_argument("--carousel", dest="carrousel", metavar="FOLDER",
                    help="folder of a carousel batch (rendu/instagram/slide-NN.jpg, legende.txt); project and content come from it")
    ap.add_argument("--replace", dest="remplacer", action="store_true",
                    help="first remove the existing schedule of this content")
    ap.add_argument("--dry-run", dest="essai", action="store_true")
    ap.add_argument("--queue-due", dest="file_echue", action="store_true")
    ap.add_argument("--queue", dest="file", action="store_true")
    return ap


def main(argv=None):
    ap = parser()
    a = ap.parse_args(cli.translate(argv, FLAGS))
    if a.file:
        for x in read_queue():
            print(x["quand"], x["compte"], x["contenu"], x.get("sorte") or "reel", x.get("fait") or "waiting")
        return
    if a.file_echue:
        sys.exit(0 if due_queue(a.essai) else 1)
    if a.carrousel:
        project, content_item = batch_of(a.carrousel)
        a.projet, a.contenu = a.projet or project, a.contenu or content_item
    if not (a.projet and a.contenu and a.compte):
        ap.error("project, content (or --carousel) and --account are required")
    sys.exit(0 if handle_it(a) else 1)


former_names.install(__name__)

if __name__ == "__main__":
    main()
