#!/usr/bin/env python3
"""Optional module: post a queued Instagram Reel through the Instagram app of an Android phone, over adb, for an account
that the APIs cannot publish to. Off until BOARD_PHONE_ADB names the phone.

THIS MODULE TAPS "SHARE" ITSELF for entries you queued with --when, at their time (--queue-due). Every other screen is
left to you: any unexpected screen stops it before Share; Share is tapped once per entry and never retried; account,
thumbnail time, caption word for word, AI label on and cross-posting off are read back first.

    python3 board/phone_instagram.py <project> <content> --account <ig-id> --when "YYYY-MM-DD HH:MM"
    python3 board/phone_instagram.py <project> <content> --account <ig-id> --dry-run
    python3 board/phone_instagram.py --queue | --queue-due | --remove <content>

Needs adb, tesseract and Pillow; the app in English. One MP4 in <content>/rendu/ and an ASCII caption in legende.txt
under "Description :".
"""
import argparse, fcntl, json, os, re, subprocess, sys, time
import xml.etree.ElementTree as ET
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import cli
import config
import collect as collector
import accounts as C
import offline as out_of_service
import storage  # noqa: E402
import former_names  # noqa: E402

ROOT = collector.ROOT
PARIS = ZoneInfo(config.get("BOARD_TIMEZONE", "UTC"))
FOLDER = os.path.expanduser(config.get("BOARD_PHONE_STATE", os.path.join(config.STATE, "phone-instagram")))
FILE = os.path.join(FOLDER, "file.jsonl")
TEL = config.get("BOARD_PHONE_ADB")   # adb serial or host:port; empty: the module is off
MODEL = config.get("BOARD_PHONE_MODEL")   # `model:` of `adb devices -l`, to re-open adb over Wi-Fi after a reboot
READER = os.path.expanduser(config.get("BOARD_INSTAGRAM_READER"))   # optional script printing the public posts missing from the registry
APP_NAME = "com.instagram.android"
TARGET = config.get("BOARD_PHONE_DIR", "/sdcard/Movies/ContentBoard")
MAX_TRIES = 3
MAX_DELAY = timedelta(hours=4)
SENT_TRIES = 15
SENT_DELAY = 720


class Busy(RuntimeError):
    pass


class Screen(RuntimeError):
    pass



def read_queue(file_path=None):
    try:
        with open(file_path or FILE, encoding="utf-8") as f:
            return [json.loads(l) for l in f if l.strip()]
    except OSError:
        return []


def write_queue(rows_list, file_path=None):
    file_path = file_path or FILE
    os.makedirs(os.path.dirname(file_path), exist_ok=True)
    with open(file_path + ".tmp", "w", encoding="utf-8") as f:
        f.write("".join(json.dumps(x, ensure_ascii=False) + "\n" for x in sorted(rows_list, key=lambda x: x["quand"])))
    os.replace(file_path + ".tmp", file_path)


def update_entry(entry_item, **field_list):
    rows_list = read_queue()
    i = next((i for i, x in enumerate(rows_list) if (x["contenu"], x["compte"]) == (entry_item["contenu"], entry_item["compte"])
              and x["quand"] == entry_item["quand"]), None)
    if i is None:
        raise Screen("entrée retirée ou déplacée pendant le passage : rien n'est partagé")
    entry_item.update(field_list)
    rows_list[i] = entry_item
    write_queue(rows_list)


def instant(when_at):
    return datetime.strptime(when_at, "%Y-%m-%d %H:%M").replace(tzinfo=PARIS)


def to_do(rows_list, now_time):
    for x in sorted(rows_list, key=lambda x: x["quand"]):
        if x.get("etat", "attente") != "attente" or instant(x["quand"]) > now_time:
            continue
        if now_time - instant(x["quand"]) > MAX_DELAY:
            return x, f"plus de {MAX_DELAY.seconds // 3600} h de retard"
        return x, None
    return None, None



def require_phone():
    if not TEL:
        sys.exit("The phone module is off: set BOARD_PHONE_ADB (adb serial or host:port) in instance.env. See docs/modules.md.")


def adb(*args, binary=False, delai=90):
    require_phone()
    try:
        r = subprocess.run(["adb", "-s", TEL, *args], capture_output=True, timeout=delai)
    except subprocess.TimeoutExpired:
        raise Busy("téléphone injoignable par adb (délai dépassé)") from None
    if r.returncode and re.search(rb"not found|offline|unauthorized|no devices|failed to connect|closed", r.stderr):
        raise Busy("téléphone injoignable par adb")
    if r.returncode and args[0] != "shell":
        raise RuntimeError(f"adb {args[0]} : {r.stderr.decode(errors='replace').strip()[:200]}")
    return r.stdout if binary else r.stdout.decode(errors="replace")


def sh(command_line, waiting=0.0):
    s = adb("shell", command_line)
    time.sleep(waiting)
    return s


def nodes_of(xml):
    i = xml.find("<?xml")
    if i < 0:
        return []
    out = []
    for n in ET.fromstring(xml[i:]).iter("node"):
        a = n.attrib
        b = [int(v) for v in re.findall(r"-?\d+", a.get("bounds", ""))]
        if len(b) == 4:
            out.append({"id": a.get("resource-id", "").split("/")[-1], "texte": a.get("text", ""), "desc": a.get("content-desc", ""),
                        "coche": a.get("checked") == "true" if a.get("checkable") == "true" else None,
                        "x": (b[0] + b[2]) // 2, "y": (b[1] + b[3]) // 2, "haut": b[1], "bas": b[3]})
    return out


def push_prompt_button(nodes):
    button = find(nodes, texte="Not now")
    if button and any("notification" in (x["texte"] + " " + x["desc"]).lower() for x in nodes):
        return button
    return None


def screen():
    for _ in range(4):
        s = adb("shell", "uiautomator dump /sdcard/u.xml 2>&1; cat /sdcard/u.xml 2>/dev/null; rm -f /sdcard/u.xml")
        n = nodes_of(s)
        if n:
            prompt = push_prompt_button(n)
            if prompt:
                touch_it(prompt, 2)
                continue
            return n
        time.sleep(2)
    raise Screen(f"écran illisible (uiautomator : {s.strip()[:120] or 'aucune réponse'})")


def find(nodes, id=None, texte=None, desc=None):
    for n in nodes:
        if (id is None or n["id"] == id) and (texte is None or n["texte"] == texte) and (desc is None or re.search(desc, n["desc"])):
            return n
    return None


def wait_for(what, delai=40, **selectors):
    end_value = time.monotonic() + delai
    while True:
        n = screen()
        t = find(n, **selectors)
        if t:
            return t, n
        draft = find(n, id="auxiliary_button", texte="Start new video")
        if draft:
            touch_it(draft, 4)
        if time.monotonic() > end_value:
            seen = ", ".join(x["texte"] or x["desc"] for x in n if x["texte"] or x["desc"])[:300]
            raise Screen(f"{what} introuvable ; à l'écran : {seen}")
        time.sleep(1.5)


def touch_it(n, waiting=2.0):
    sh(f"input tap {n['x']} {n['y']}", waiting)


def capture(name_value):
    d = os.environ.get("ROUTINES_PASSAGE") or FOLDER
    os.makedirs(d, exist_ok=True)
    p = os.path.join(d, f"{name_value}.png")
    with open(p, "wb") as f:
        f.write(adb("exec-out", "screencap", "-p", binary=True))
    return p


def words(image):
    r = subprocess.run(["tesseract", image, "-", "--psm", "11", "tsv"], capture_output=True, text=True, timeout=90)
    out = []
    for l in r.stdout.splitlines()[1:]:
        c = l.split("\t")
        if len(c) == 12 and c[11].strip() and float(c[10]) > 20:
            out.append((c[11].strip(), int(c[6]) + int(c[8]) // 2, int(c[7]) + int(c[9]) // 2))
    return out


def read_block(image, upper=235, bottom=1100, scale=2):
    from PIL import Image, ImageOps
    z = ImageOps.invert(Image.open(image).convert("L").crop((0, upper, 1080, bottom)))
    if scale != 1:
        z = z.resize((z.width * scale, z.height * scale))
    z.save(image + ".bloc.png")
    r = subprocess.run(["tesseract", image + ".bloc.png", "-", "--psm", "6"], capture_output=True, text=True, timeout=90)
    os.remove(image + ".bloc.png")
    return r.stdout


def caption_missing(caption, image):
    missing_names = missing_words(caption, read_block(image))
    if missing_names:
        # Tesseract sometimes misreads a leading '#' as 'H' at 2x scale; retry at native 1x.
        missing_names = missing_words(caption, read_block(image, scale=1))
    return missing_names


def missing_words(caption, read_value):
    read_value, i, out = norm_value(read_value.split("Poll")[0]), 0, []
    for m in caption.split():
        j = read_value.find(norm_value(m), i)
        if j < 0:
            out.append(m)
        else:
            i = j + len(norm_value(m))
    if not out and len(read_value) > len(norm_value(caption)) + 8:
        out.append("(texte en trop)")
    return out


def switched_on(image, y, x0=905, x1=1035):
    from PIL import Image
    z = Image.open(image).convert("L").crop((x0, y - 25, x1, y + 25))
    px = list(z.tobytes())
    return sum(p > 200 for p in px) / len(px) > 0.35


def _wake_tcpip():
    r = subprocess.run(["adb", "devices", "-l"], capture_output=True, text=True, timeout=15)
    for l in r.stdout.splitlines():
        m = re.match(r"^(\S+)\s+device\b.*\bmodel:" + re.escape(MODEL) + r"\b", l) if MODEL else None
        if m and m.group(1) != TEL:
            subprocess.run(["adb", "-s", m.group(1), "tcpip", "5555"], capture_output=True, timeout=30)
            time.sleep(3)
            return True
    return False


def plug_in():
    timed_out = False
    for attempt in range(2):
        try:
            subprocess.run(["adb", "connect", TEL], capture_output=True, timeout=30)
            r = subprocess.run(["adb", "-s", TEL, "get-state"], capture_output=True, text=True, timeout=30)
        except subprocess.TimeoutExpired:
            timed_out = True
            r = None
        if r is not None and r.stdout.strip() == "device":
            return
        if attempt:
            break
        try:
            woke = _wake_tcpip()
        except subprocess.TimeoutExpired:
            woke, timed_out = False, True
        if not woke:
            break
    suffix = " (délai dépassé)" if timed_out else ""
    raise Busy(f"téléphone injoignable par adb{suffix}")


def foreground():
    s = sh("dumpsys window | grep -E 'mCurrentFocus'")
    m = re.search(r"u\d+ ([\w.]+)/", s)
    return m.group(1) if m else ""


def free(bundle):
    return bundle in ("", APP_NAME) or "launcher" in bundle or bundle.startswith("com.android.systemui")


def norm_value(s):
    return re.sub(r"[^a-z0-9#]", "", s.lower())


def thumbnail_date(desc):
    m = re.search(r"created on (\w+ \d+, \d{4} \d+(?::\d+)? [AP]M)", desc.replace("\u202f", " "))
    if not m:
        return None
    s = m.group(1)
    return datetime.strptime(s, "%B %d, %Y %I:%M %p" if ":" in s else "%B %d, %Y %I %p")


def caption_of(folder):
    s = open(os.path.join(folder, "legende.txt"), encoding="utf-8").read()
    s = re.search(r"Description\s*:\s*\n(.+?)(?:\n\s*\n|\Z)", s, re.S).group(1)
    s = " ".join(s.split())
    if not s.isascii() or "'" in s or '"' in s:
        raise RuntimeError("légende avec apostrophe, guillemet ou accent : « input text » ne sait pas la taper telle quelle")
    return s



def open_profile(handle):
    sh(f"input keyevent KEYCODE_WAKEUP; wm dismiss-keyguard; am force-stop {APP_NAME}; "
       f"monkey -p {APP_NAME} -c android.intent.category.LAUNCHER 1 >/dev/null 2>&1", 6)
    tab_name, _ = wait_for("onglet Profile", id="profile_tab")
    touch_it(tab_name, 4)
    return read_posts(handle)


def read_posts(handle):
    end_value = time.monotonic() + 30
    while True:
        n = screen()
        account = any(x["texte"].lstrip("@").lower() == handle.lower() for x in n)
        posts = next((m for x in n for m in [re.match(r"^([\d,]+)\s*posts?$", x["desc"])] if m), None)
        if account and posts:
            return int(posts.group(1).replace(",", ""))
        if time.monotonic() > end_value:
            raise Screen(f"profil @{handle} illisible ou autre compte : " + ", ".join(x["texte"] or x["desc"] for x in n if x["texte"] or x["desc"])[:200])
        time.sleep(2)


def prepare_it(video, caption, handle):
    before = open_profile(handle)
    remote = f"{TARGET}/{os.path.basename(video)}"
    sh(f"mkdir -p {TARGET}")
    adb("push", video, remote, delai=300)
    sh(f"touch {remote}; content call --method scan_volume --uri content://media --arg external_primary >/dev/null", 3)
    touch_it(wait_for("onglet Home", id="feed_tab")[0], 3)
    title_text, _ = wait_for("titre du fil", id="title_text")
    sh(f"input tap 66 {title_text['y'] + 22}", 4)
    wait_for("galerie « New reel »", id="gallery_title_text", texte="New reel")
    thumbnail, _ = wait_for("vignette", id="gallery_grid_item_thumbnail", desc="Video")
    d = thumbnail_date(thumbnail["desc"])
    ici = datetime.strptime(sh("date '+%Y-%m-%d %H:%M'").strip(), "%Y-%m-%d %H:%M")
    if not d or abs(d - ici) > timedelta(minutes=10):
        raise Screen(f"la première vidéo de la galerie n'est pas celle envoyée : {thumbnail['desc']}")
    touch_it(thumbnail, 6)
    touch_it(wait_for("bouton Next", id="clips_right_action_button")[0], 6)
    wait_for("bouton Share", id="share_button")
    field_name = next((m for m in words(capture("1-partage")) if m[0].lower().startswith("caption")), None)
    if not field_name:
        raise Screen("champ de légende introuvable sur la capture")
    sh(f"input tap {field_name[1]} {field_name[2]}", 3)
    sh(f"input text '{caption.replace(' ', '%s')}%s'", 3)
    ai_flag, n = wait_for("étiquette IA", texte="Add AI label")
    switch = min((x for x in n if x["coche"] is not None), key=lambda x: abs(x["haut"] - ai_flag["haut"]), default=None)
    if not switch or abs(switch["haut"] - ai_flag["haut"]) > 60:
        raise Screen("interrupteur de l'étiquette IA introuvable")
    if not switch["coche"]:
        touch_it(switch, 2)
    touch_it(wait_for("bouton OK", id="action_bar_button_text")[0], 2)
    ai_flag, n = wait_for("étiquette IA", texte="Add AI label")
    if not any(x["coche"] and abs(x["haut"] - ai_flag["haut"]) <= 60 for x in n):
        raise Screen("l'étiquette IA ne s'est pas cochée")
    p = capture("2-legende")
    missing_names = caption_missing(caption, p)
    if missing_names:
        raise Screen("légende mal tapée, mots pas relus : " + " ".join(missing_names))
    sh("input swipe 540 1700 540 700 400", 3)
    p = capture("3-partages-croises")
    seen = words(p)
    for name_value in ("Facebook", "WhatsApp", "story"):
        l = next((m for m in seen if m[0] == name_value), None)
        if not l:
            raise Screen(f"ligne « {name_value} » introuvable")
        if switched_on(p, l[2]):
            raise Screen(f"partage vers « {name_value} » allumé")
    return before, wait_for("bouton Share", id="share_button")[0], p


def abandon():
    for _ in range(6):
        n = screen()
        b = find(n, id="igds_alert_dialog_primary_button", texte="Start over")
        if b:
            touch_it(b, 3)
            continue
        if find(n, id="feed_tab"):
            return
        sh("input keyevent 4", 2)


def file_away(video):
    sh(f"rm -f {TARGET}/{os.path.basename(video)}; content call --method scan_volume --uri content://media --arg external_primary "
       ">/dev/null; input keyevent KEYCODE_HOME")


def publish_it(entry_item, video, caption, handle, share_out):
    plug_in()
    p = foreground()
    if not free(p):
        raise Busy(p)
    missing_ones = missing_links(entry_item["compte"]) if share_out else None
    try:
        before, button, _ = prepare_it(video, caption, handle)
    except Busy:
        raise
    except Exception:
        try:
            capture("erreur")
            abandon()
            file_away(video)
        except Exception as e:
            print(f"  nettoyage du téléphone incomplet : {e}")
        raise
    if not share_out:
        abandon()
        file_away(video)
        return False
    try:
        update_entry(entry_item, etat="partage", posts_avant=before, absents=sorted(missing_ones or []))
    except Screen:
        abandon()
        file_away(video)
        raise
    touch_it(button, 45)
    return gone_flag(before, handle)


def gone_flag(before, handle, trials=SENT_TRIES, delai=SENT_DELAY):
    unreadable = None
    end_value = time.monotonic() + delai
    for i in range(trials):
        sh(f"am start -a android.intent.action.VIEW -d https://www.instagram.com/{handle}/ -p {APP_NAME} >/dev/null 2>&1", 6)
        try:
            if read_posts(handle) > before:
                capture("4-profil")
                return True
            sh("input swipe 540 700 540 1700 300", 5)
            unreadable = None
            if read_posts(handle) > before:
                capture("4-profil")
                return True
        except Screen as e:
            unreadable = e
        if i + 1 >= trials or time.monotonic() >= end_value:
            break
        time.sleep(30)
    capture("4-profil")
    if unreadable:
        raise unreadable
    return False



def reading(*args):
    r = subprocess.run([sys.executable, "-I", os.path.join(HERE, "ledger.py"), "publication", *args], capture_output=True, text=True)
    if r.returncode:
        print(f"  ! registre non écrit : {(r.stderr or r.stdout).strip()[:200]}")
    return r.returncode == 0


def links_of(output):
    m = re.search(r"missing from the records: (.+)", output)
    return set(re.findall(r"https://www\.instagram\.com/(?:reel|p)/[\w-]+/", m.group(1))) if m else set()


def missing_links(account_id_value):
    if not READER:
        return set()
    r = subprocess.run([sys.executable, "-I", READER, account_id_value, "--essai"], capture_output=True, text=True)
    return links_of(r.stdout)


def new_link(account_id_value, before):
    for waiting in (30, 120, 240):
        time.sleep(waiting)
        fresh_ones = missing_links(account_id_value) - set(before)
        if len(fresh_ones) == 1:
            return fresh_ones.pop()
    return ""


def account_of(account_id_value):
    c = next((c for c in C.Register(ROOT, collector.number).accounts_list if c["id"] == account_id_value), None)
    if not c or c["plateforme"] != "instagram":
        sys.exit(f"Compte Instagram inconnu : {account_id_value}")
    if c.get("statut") in out_of_service.STOPPED_SET or account_id_value in out_of_service.read_it():
        sys.exit(f"{account_id_value} est arrêté ou hors service : rien n'est publié")
    return c


def files_list(project, content_item):
    d = os.path.join(ROOT, project, content_item)
    import posting
    held = posting.series_refusal(d)
    if held:
        sys.exit(f"{project}/{content_item} : {held}")
    v = [os.path.join(d, "rendu", f) for f in sorted(os.listdir(os.path.join(d, "rendu"))) if f.endswith(".mp4")] if os.path.isdir(os.path.join(d, "rendu")) else []
    if len(v) != 1:
        sys.exit(f"{project}/{content_item} : un seul MP4 attendu dans rendu/, {len(v)} trouvé(s)")
    return v[0], caption_of(d)


def already(project, content_item, account_id_value):
    import csv
    with open(os.path.join(ROOT, project, "publications.tsv"), encoding="utf-8") as f:
        return any(l["contenu"] == content_item and l["compte"] == account_id_value and l.get("etat") == "publiée"
                   for l in storage.rows(csv.DictReader(f, delimiter="\t")))


def lock_it():
    os.makedirs(FOLDER, exist_ok=True)
    v = open(os.path.join(FOLDER, "verrou"), "w")
    try:
        fcntl.flock(v, fcntl.LOCK_EX | fcntl.LOCK_NB)
        return v
    except OSError:
        v.close()
        return None


def block_it(x, reason):
    update_entry(x, etat="bloquée", note=reason[:300])
    reading(x["projet"], x["contenu"], "--compte", x["compte"], "--etat", "supprimée",
           "--source", "phone_instagram.py (bloquée)", "--note", f"Not posted: {reason[:150]}")
    import series
    series.broke_later(x["projet"], x["contenu"], x["compte"], reason)


def ask_today(x, reason):
    """Share was tapped and the post was not seen: a person looks at the profile."""
    import series
    series.may_be_out(x["projet"], x["contenu"], x["compte"], reason)


def forget_share(project, content_item, account_id_value):
    """The person did not find the post: the entry whose Share was tapped leaves the queue, so that the piece can be queued
    again. False while a pass is running."""
    def tapped(x):
        return (x["projet"], x["contenu"], x["compte"], x.get("etat")) == (project, content_item, account_id_value, "partage")
    if not any(map(tapped, read_queue())):
        return True
    lock_path = lock_it()
    if not lock_path:
        return False
    with lock_path:
        write_queue([x for x in read_queue() if not tapped(x)])
    return True


def due_queue(now_time=None):
    lock_path = lock_it()
    if not lock_path:
        print("un passage est déjà en cours")
        return True
    with lock_path:
        was_cut = next((x for x in read_queue() if x.get("etat") == "partage" and not x.get("signalee")), None)
        if was_cut:
            update_entry(was_cut, signalee=True)
            ask_today(was_cut, "\"Share\" was tapped on the phone, then the pass was cut")
            print(f"{was_cut['contenu']} : passage coupé après « Share ». À regarder sur le profil, jamais renvoyé seul")
            return False
        now_time = now_time or datetime.now(PARIS)
        x, refusals = to_do(read_queue(), now_time)
        if not x:
            print("rien d'échu")
            return True
        print(f"{x['compte']} {x['contenu']} (prévu {x['quand']})")
        if refusals:
            block_it(x, refusals)
            print(f"  pas publiée : {refusals}. Reprendre : --quand avec une nouvelle heure")
            return False
        if already(x["projet"], x["contenu"], x["compte"]):
            update_entry(x, etat="publiée", note="déjà publiée au registre")
            return True
        try:
            c = account_of(x["compte"])
            video, caption = files_list(x["projet"], x["contenu"])
            ok = publish_it(x, video, caption, c["identifiant"].lstrip("@"), True)
        except (Exception, SystemExit) as e:
            if x.get("etat") == "partage":
                update_entry(x, signalee=True, note=str(e)[:300])
                ask_today(x, "\"Share\" was tapped on the phone, but what followed could not be read")
                print(f"  « Share » touché, mais la suite n'a pas pu être lue : {e}. À regarder sur le profil, jamais renvoyé seul")
                return False
            if isinstance(e, Busy):
                print(f"  téléphone pas disponible ({e}) : nouvel essai dans 5 min")
                lateness = now_time - instant(x["quand"])
                return lateness < timedelta(minutes=30) or now_time.minute % 30 >= 5
            n = x.get("essais", 0) + 1
            print(f"  essai {n}/{MAX_TRIES} raté avant « Share » : {e}")
            if n >= MAX_TRIES:
                block_it(x, str(e))
                return False
            if any((y["contenu"], y["compte"], y["quand"]) == (x["contenu"], x["compte"], x["quand"]) for y in read_queue()):
                update_entry(x, essais=n, note=str(e)[:300])
            return True
        if not ok:
            update_entry(x, signalee=True, note="aucun post en plus au profil")
            ask_today(x, "\"Share\" was tapped on the phone, but the profile shows no new post")
            print(f"  « Share » touché, mais le profil n'a pas de post en plus après {SENT_DELAY // 60} min. À regarder, jamais renvoyé seul")
            return False
        when_at = datetime.now(PARIS).strftime("%Y-%m-%d %H:%M")
        update_entry(x, etat="publiée", sorti=when_at)
        shared_part = (x["projet"], x["contenu"], "--compte", x["compte"], "--etat", "publiée", "--date-pub", when_at,
                  "--source", "phone_instagram.py (Instagram app on the phone)", "--note", "AI label on")
        written = reading(*shared_part)
        try:
            file_away(video)
        except Exception as e:
            print(f"  vidéo pas retirée du téléphone : {e}")
        url = new_link(x["compte"], x.get("absents") or []) if READER else ""
        if url:
            written = reading(*shared_part, "--url", url) and written
        print(f"  publiée à {when_at} {url or '(lien pas lu sur le profil public : à inscrire par ledger.py publication --url)'}")
        return bool(written and (url or not READER))


def main():
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("projet", nargs="?", metavar="project")
    p.add_argument("contenu", nargs="?", metavar="content")
    p.add_argument("--account", dest="compte")
    p.add_argument("--when", dest="quand", help="YYYY-MM-DD HH:MM in BOARD_TIMEZONE: queue the Reel")
    p.add_argument("--dry-run", dest="essai", action="store_true", help="fill everything on the phone, capture, then discard")
    p.add_argument("--queue", dest="file", action="store_true", help="show the queue")
    p.add_argument("--queue-due", dest="file_echue", action="store_true", help="post at most one due entry (from a timer)")
    p.add_argument("--remove", dest="retirer", metavar="CONTENT", help="cancel a queued entry")
    p.add_argument("--redo", dest="refaire", action="store_true", help="queue again an entry whose Share was tapped, after checking the profile")
    a = p.parse_args(cli.translate(None, {"--compte": "--account", "--quand": "--when", "--essai": "--dry-run",
                                          "--file": "--queue", "--file-echue": "--queue-due", "--retirer": "--remove",
                                          "--refaire": "--redo"}))
    require_phone()
    if a.file_echue:
        sys.exit(0 if due_queue() else 1)
    if a.file:
        for x in read_queue():
            print(x["quand"], x["compte"], x["contenu"], x.get("etat", "attente"), x.get("note", ""))
        return
    if a.retirer:
        l = read_queue()
        x = next((x for x in l if x["contenu"] == a.retirer and (not a.compte or x["compte"] == a.compte) and x.get("etat", "attente") in ("attente", "bloquée")), None)
        if not x:
            sys.exit(f"{a.retirer} n'attend pas dans la file")
        write_queue([y for y in l if y is not x])
        reading(x["projet"], x["contenu"], "--compte", x["compte"], "--etat", "supprimée", "--source", "phone_instagram.py --retirer")
        print(f"retirée : {x['contenu']}")
        return
    if not (a.projet and a.contenu and a.compte and (a.quand or a.essai)):
        p.error("projet, contenu, --compte et --quand (ou --essai)")
    c = account_of(a.compte)
    video, caption = files_list(a.projet, a.contenu)
    if already(a.projet, a.contenu, a.compte):
        sys.exit(f"{a.contenu} est déjà publié sur {a.compte}")
    previous = next((x for x in read_queue() if (x["contenu"], x["compte"]) == (a.contenu, a.compte)), {})
    if previous.get("etat") in ("partage", "publiée") and not a.refaire:
        sys.exit(f"{a.contenu} : « Share » déjà touché (état « {previous['etat']} »). Regarder le profil ; --refaire s'il n'y est pas")
    if a.essai:
        lock_path = lock_it()
        if not lock_path:
            sys.exit("un passage est déjà en cours sur le téléphone")
        publish_it({}, video, caption, c["identifiant"].lstrip("@"), False)
        print(f"essai bon jusqu'à « Share », rien partagé ; captures dans {os.environ.get('ROUTINES_PASSAGE') or FOLDER}")
        return
    if instant(a.quand) <= datetime.now(PARIS):
        sys.exit("--quand est déjà passé")
    l = [x for x in read_queue() if (x["contenu"], x["compte"]) != (a.contenu, a.compte)]
    write_queue(l + [{"projet": a.projet, "contenu": a.contenu, "compte": a.compte, "quand": a.quand, "etat": "attente"}])
    reading(a.projet, a.contenu, "--compte", a.compte, "--etat", "programmée", "--date-pub", a.quand,
           "--source", "phone_instagram.py (local queue, Instagram app on the phone)")
    print(f"{a.compte} : {a.contenu} en file pour le {a.quand} (BOARD_TIMEZONE)")


former_names.install(__name__)

if __name__ == "__main__":
    main()
