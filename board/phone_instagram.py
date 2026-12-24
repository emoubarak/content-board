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

ICI = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, ICI)
import cli
import config
import collect as collecte
import accounts as C
import offline as hors_service
import storage  # noqa: E402

RACINE = collecte.RACINE
PARIS = ZoneInfo(config.get("BOARD_TIMEZONE", "UTC"))
DOSSIER = os.path.expanduser(config.get("BOARD_PHONE_STATE", os.path.join(config.STATE, "phone-instagram")))
FILE = os.path.join(DOSSIER, "file.jsonl")
TEL = config.get("BOARD_PHONE_ADB")   # adb serial or host:port; empty: the module is off
MODELE = config.get("BOARD_PHONE_MODEL")   # `model:` of `adb devices -l`, to re-open adb over Wi-Fi after a reboot
LECTEUR = os.path.expanduser(config.get("BOARD_INSTAGRAM_READER"))   # optional script printing the public posts missing from the registry
APPLI = "com.instagram.android"
CIBLE = config.get("BOARD_PHONE_DIR", "/sdcard/Movies/ContentBoard")
ESSAIS_MAX = 3
RETARD_MAX = timedelta(hours=4)
PARTI_ESSAIS = 15
PARTI_DELAI = 720


class Occupe(RuntimeError):
    pass


class Ecran(RuntimeError):
    pass



def lire_file(chemin=None):
    try:
        with open(chemin or FILE, encoding="utf-8") as f:
            return [json.loads(l) for l in f if l.strip()]
    except OSError:
        return []


def ecrire_file(lignes, chemin=None):
    chemin = chemin or FILE
    os.makedirs(os.path.dirname(chemin), exist_ok=True)
    with open(chemin + ".tmp", "w", encoding="utf-8") as f:
        f.write("".join(json.dumps(x, ensure_ascii=False) + "\n" for x in sorted(lignes, key=lambda x: x["quand"])))
    os.replace(chemin + ".tmp", chemin)


def modifier(entree, **champs):
    lignes = lire_file()
    i = next((i for i, x in enumerate(lignes) if (x["contenu"], x["compte"]) == (entree["contenu"], entree["compte"])
              and x["quand"] == entree["quand"]), None)
    if i is None:
        raise Ecran("entrée retirée ou déplacée pendant le passage : rien n'est partagé")
    entree.update(champs)
    lignes[i] = entree
    ecrire_file(lignes)


def instant(quand):
    return datetime.strptime(quand, "%Y-%m-%d %H:%M").replace(tzinfo=PARIS)


def a_faire(lignes, maintenant):
    for x in sorted(lignes, key=lambda x: x["quand"]):
        if x.get("etat", "attente") != "attente" or instant(x["quand"]) > maintenant:
            continue
        if maintenant - instant(x["quand"]) > RETARD_MAX:
            return x, f"plus de {RETARD_MAX.seconds // 3600} h de retard"
        return x, None
    return None, None



def exiger_telephone():
    if not TEL:
        sys.exit("The phone module is off: set BOARD_PHONE_ADB (adb serial or host:port) in instance.env. See docs/modules.md.")


def adb(*args, binaire=False, delai=90):
    exiger_telephone()
    try:
        r = subprocess.run(["adb", "-s", TEL, *args], capture_output=True, timeout=delai)
    except subprocess.TimeoutExpired:
        raise Occupe("téléphone injoignable par adb (délai dépassé)") from None
    if r.returncode and re.search(rb"not found|offline|unauthorized|no devices|failed to connect|closed", r.stderr):
        raise Occupe("téléphone injoignable par adb")
    if r.returncode and args[0] != "shell":
        raise RuntimeError(f"adb {args[0]} : {r.stderr.decode(errors='replace').strip()[:200]}")
    return r.stdout if binaire else r.stdout.decode(errors="replace")


def sh(commande, attente=0.0):
    s = adb("shell", commande)
    time.sleep(attente)
    return s


def noeuds_de(xml):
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


def ecran():
    for _ in range(4):
        s = adb("shell", "uiautomator dump /sdcard/u.xml 2>&1; cat /sdcard/u.xml 2>/dev/null; rm -f /sdcard/u.xml")
        n = noeuds_de(s)
        if n:
            return n
        time.sleep(2)
    raise Ecran(f"écran illisible (uiautomator : {s.strip()[:120] or 'aucune réponse'})")


def trouver(noeuds, id=None, texte=None, desc=None):
    for n in noeuds:
        if (id is None or n["id"] == id) and (texte is None or n["texte"] == texte) and (desc is None or re.search(desc, n["desc"])):
            return n
    return None


def attendre(quoi, delai=40, **repere):
    fin = time.monotonic() + delai
    while True:
        n = ecran()
        t = trouver(n, **repere)
        if t:
            return t, n
        brouillon = trouver(n, id="auxiliary_button", texte="Start new video")
        if brouillon:
            toucher(brouillon, 4)
        if time.monotonic() > fin:
            vus = ", ".join(x["texte"] or x["desc"] for x in n if x["texte"] or x["desc"])[:300]
            raise Ecran(f"{quoi} introuvable ; à l'écran : {vus}")
        time.sleep(1.5)


def toucher(n, attente=2.0):
    sh(f"input tap {n['x']} {n['y']}", attente)


def capture(nom):
    d = os.environ.get("ROUTINES_PASSAGE") or DOSSIER
    os.makedirs(d, exist_ok=True)
    p = os.path.join(d, f"{nom}.png")
    with open(p, "wb") as f:
        f.write(adb("exec-out", "screencap", "-p", binaire=True))
    return p


def mots(image):
    r = subprocess.run(["tesseract", image, "-", "--psm", "11", "tsv"], capture_output=True, text=True, timeout=90)
    out = []
    for l in r.stdout.splitlines()[1:]:
        c = l.split("\t")
        if len(c) == 12 and c[11].strip() and float(c[10]) > 20:
            out.append((c[11].strip(), int(c[6]) + int(c[8]) // 2, int(c[7]) + int(c[9]) // 2))
    return out


def lire_bloc(image, haut=235, bas=1100):
    from PIL import Image, ImageOps
    z = ImageOps.invert(Image.open(image).convert("L").crop((0, haut, 1080, bas)))
    z.resize((z.width * 2, z.height * 2)).save(image + ".bloc.png")
    r = subprocess.run(["tesseract", image + ".bloc.png", "-", "--psm", "6"], capture_output=True, text=True, timeout=90)
    os.remove(image + ".bloc.png")
    return r.stdout


def mots_manquants(legende, lu):
    lu, i, out = norme(lu.split("Poll")[0]), 0, []
    for m in legende.split():
        j = lu.find(norme(m), i)
        if j < 0:
            out.append(m)
        else:
            i = j + len(norme(m))
    if not out and len(lu) > len(norme(legende)) + 8:
        out.append("(texte en trop)")
    return out


def allume(image, y, x0=905, x1=1035):
    from PIL import Image
    z = Image.open(image).convert("L").crop((x0, y - 25, x1, y + 25))
    px = list(z.tobytes())
    return sum(p > 200 for p in px) / len(px) > 0.35


def _reveiller_tcpip():
    r = subprocess.run(["adb", "devices", "-l"], capture_output=True, text=True, timeout=15)
    for l in r.stdout.splitlines():
        m = re.match(r"^(\S+)\s+device\b.*\bmodel:" + re.escape(MODELE) + r"\b", l) if MODELE else None
        if m and m.group(1) != TEL:
            subprocess.run(["adb", "-s", m.group(1), "tcpip", "5555"], capture_output=True, timeout=30)
            time.sleep(3)
            return True
    return False


def brancher():
    try:
        subprocess.run(["adb", "connect", TEL], capture_output=True, timeout=30)
        r = subprocess.run(["adb", "-s", TEL, "get-state"], capture_output=True, text=True, timeout=30)
        if r.stdout.strip() != "device" and _reveiller_tcpip():
            subprocess.run(["adb", "connect", TEL], capture_output=True, timeout=30)
            r = subprocess.run(["adb", "-s", TEL, "get-state"], capture_output=True, text=True, timeout=30)
    except subprocess.TimeoutExpired:
        raise Occupe("téléphone injoignable par adb (délai dépassé)") from None
    if r.stdout.strip() != "device":
        raise Occupe("téléphone injoignable par adb")


def premier_plan():
    s = sh("dumpsys window | grep -E 'mCurrentFocus'")
    m = re.search(r"u\d+ ([\w.]+)/", s)
    return m.group(1) if m else ""


def libre(paquet):
    return paquet in ("", APPLI) or "launcher" in paquet or paquet.startswith("com.android.systemui")


def norme(s):
    return re.sub(r"[^a-z0-9#]", "", s.lower())


def date_vignette(desc):
    m = re.search(r"created on (\w+ \d+, \d{4} \d+(?::\d+)? [AP]M)", desc.replace("\u202f", " "))
    if not m:
        return None
    s = m.group(1)
    return datetime.strptime(s, "%B %d, %Y %I:%M %p" if ":" in s else "%B %d, %Y %I %p")


def legende_de(dossier):
    s = open(os.path.join(dossier, "legende.txt"), encoding="utf-8").read()
    s = re.search(r"Description\s*:\s*\n(.+?)(?:\n\s*\n|\Z)", s, re.S).group(1)
    s = " ".join(s.split())
    if not s.isascii() or "'" in s or '"' in s:
        raise RuntimeError("légende avec apostrophe, guillemet ou accent : « input text » ne sait pas la taper telle quelle")
    return s



def ouvrir_profil(handle):
    sh(f"input keyevent KEYCODE_WAKEUP; wm dismiss-keyguard; am force-stop {APPLI}; "
       f"monkey -p {APPLI} -c android.intent.category.LAUNCHER 1 >/dev/null 2>&1", 6)
    onglet, _ = attendre("onglet Profile", id="profile_tab")
    toucher(onglet, 4)
    return lire_posts(handle)


def lire_posts(handle):
    fin = time.monotonic() + 30
    while True:
        n = ecran()
        compte = any(x["texte"].lstrip("@").lower() == handle.lower() for x in n)
        posts = next((m for x in n for m in [re.match(r"^([\d,]+)\s*posts?$", x["desc"])] if m), None)
        if compte and posts:
            return int(posts.group(1).replace(",", ""))
        if time.monotonic() > fin:
            raise Ecran(f"profil @{handle} illisible ou autre compte : " + ", ".join(x["texte"] or x["desc"] for x in n if x["texte"] or x["desc"])[:200])
        time.sleep(2)


def preparer(video, legende, handle):
    avant = ouvrir_profil(handle)
    distant = f"{CIBLE}/{os.path.basename(video)}"
    sh(f"mkdir -p {CIBLE}")
    adb("push", video, distant, delai=300)
    sh(f"touch {distant}; content call --method scan_volume --uri content://media --arg external_primary >/dev/null", 3)
    toucher(attendre("onglet Home", id="feed_tab")[0], 3)
    titre, _ = attendre("titre du fil", id="title_text")
    sh(f"input tap 66 {titre['y'] + 22}", 4)
    attendre("galerie « New reel »", id="gallery_title_text", texte="New reel")
    vignette, _ = attendre("vignette", id="gallery_grid_item_thumbnail", desc="Video")
    d = date_vignette(vignette["desc"])
    ici = datetime.strptime(sh("date '+%Y-%m-%d %H:%M'").strip(), "%Y-%m-%d %H:%M")
    if not d or abs(d - ici) > timedelta(minutes=10):
        raise Ecran(f"la première vidéo de la galerie n'est pas celle envoyée : {vignette['desc']}")
    toucher(vignette, 6)
    toucher(attendre("bouton Next", id="clips_right_action_button")[0], 6)
    attendre("bouton Share", id="share_button")
    champ = next((m for m in mots(capture("1-partage")) if m[0].lower().startswith("caption")), None)
    if not champ:
        raise Ecran("champ de légende introuvable sur la capture")
    sh(f"input tap {champ[1]} {champ[2]}", 3)
    sh(f"input text '{legende.replace(' ', '%s')}%s'", 3)
    ia, n = attendre("étiquette IA", texte="Add AI label")
    interrupteur = min((x for x in n if x["coche"] is not None), key=lambda x: abs(x["haut"] - ia["haut"]), default=None)
    if not interrupteur or abs(interrupteur["haut"] - ia["haut"]) > 60:
        raise Ecran("interrupteur de l'étiquette IA introuvable")
    if not interrupteur["coche"]:
        toucher(interrupteur, 2)
    toucher(attendre("bouton OK", id="action_bar_button_text")[0], 2)
    ia, n = attendre("étiquette IA", texte="Add AI label")
    if not any(x["coche"] and abs(x["haut"] - ia["haut"]) <= 60 for x in n):
        raise Ecran("l'étiquette IA ne s'est pas cochée")
    p = capture("2-legende")
    manquants = mots_manquants(legende, lire_bloc(p))
    if manquants:
        raise Ecran("légende mal tapée, mots pas relus : " + " ".join(manquants))
    sh("input swipe 540 1700 540 700 400", 3)
    p = capture("3-partages-croises")
    vus = mots(p)
    for nom in ("Facebook", "WhatsApp", "story"):
        l = next((m for m in vus if m[0] == nom), None)
        if not l:
            raise Ecran(f"ligne « {nom} » introuvable")
        if allume(p, l[2]):
            raise Ecran(f"partage vers « {nom} » allumé")
    return avant, attendre("bouton Share", id="share_button")[0], p


def abandonner():
    for _ in range(6):
        n = ecran()
        b = trouver(n, id="igds_alert_dialog_primary_button", texte="Start over")
        if b:
            toucher(b, 3)
            continue
        if trouver(n, id="feed_tab"):
            return
        sh("input keyevent 4", 2)


def ranger(video):
    sh(f"rm -f {CIBLE}/{os.path.basename(video)}; content call --method scan_volume --uri content://media --arg external_primary "
       ">/dev/null; input keyevent KEYCODE_HOME")


def publier(entree, video, legende, handle, partager):
    brancher()
    p = premier_plan()
    if not libre(p):
        raise Occupe(p)
    absents = liens_absents(entree["compte"]) if partager else None
    try:
        avant, bouton, _ = preparer(video, legende, handle)
    except Occupe:
        raise
    except Exception:
        try:
            capture("erreur")
            abandonner()
            ranger(video)
        except Exception as e:
            print(f"  nettoyage du téléphone incomplet : {e}")
        raise
    if not partager:
        abandonner()
        ranger(video)
        return False
    try:
        modifier(entree, etat="partage", posts_avant=avant, absents=sorted(absents or []))
    except Ecran:
        abandonner()
        ranger(video)
        raise
    toucher(bouton, 45)
    return parti(avant, handle)


def parti(avant, handle, essais=PARTI_ESSAIS, delai=PARTI_DELAI):
    illisible = None
    fin = time.monotonic() + delai
    for i in range(essais):
        sh(f"am start -a android.intent.action.VIEW -d https://www.instagram.com/{handle}/ -p {APPLI} >/dev/null 2>&1", 6)
        try:
            if lire_posts(handle) > avant:
                capture("4-profil")
                return True
            sh("input swipe 540 700 540 1700 300", 5)
            illisible = None
            if lire_posts(handle) > avant:
                capture("4-profil")
                return True
        except Ecran as e:
            illisible = e
        if i + 1 >= essais or time.monotonic() >= fin:
            break
        time.sleep(30)
    capture("4-profil")
    if illisible:
        raise illisible
    return False



def releve(*args):
    r = subprocess.run([sys.executable, "-I", os.path.join(ICI, "ledger.py"), "publication", *args], capture_output=True, text=True)
    if r.returncode:
        print(f"  ! registre non écrit : {(r.stderr or r.stdout).strip()[:200]}")
    return r.returncode == 0


def liens_de(sortie):
    m = re.search(r"missing from the records: (.+)", sortie)
    return set(re.findall(r"https://www\.instagram\.com/(?:reel|p)/[\w-]+/", m.group(1))) if m else set()


def liens_absents(compte_id):
    if not LECTEUR:
        return set()
    r = subprocess.run([sys.executable, "-I", LECTEUR, compte_id, "--essai"], capture_output=True, text=True)
    return liens_de(r.stdout)


def lien_nouveau(compte_id, avant):
    for attente in (30, 120, 240):
        time.sleep(attente)
        neufs = liens_absents(compte_id) - set(avant)
        if len(neufs) == 1:
            return neufs.pop()
    return ""


def compte_de(compte_id):
    c = next((c for c in C.Registre(RACINE, collecte.nombre).comptes if c["id"] == compte_id), None)
    if not c or c["plateforme"] != "instagram":
        sys.exit(f"Compte Instagram inconnu : {compte_id}")
    if c.get("statut") in hors_service.ARRETES or compte_id in hors_service.lire():
        sys.exit(f"{compte_id} est arrêté ou hors service : rien n'est publié")
    return c


def fichiers(projet, contenu):
    d = os.path.join(RACINE, projet, contenu)
    v = [os.path.join(d, "rendu", f) for f in sorted(os.listdir(os.path.join(d, "rendu"))) if f.endswith(".mp4")] if os.path.isdir(os.path.join(d, "rendu")) else []
    if len(v) != 1:
        sys.exit(f"{projet}/{contenu} : un seul MP4 attendu dans rendu/, {len(v)} trouvé(s)")
    return v[0], legende_de(d)


def deja(projet, contenu, compte_id):
    import csv
    with open(os.path.join(RACINE, projet, "publications.tsv"), encoding="utf-8") as f:
        return any(l["contenu"] == contenu and l["compte"] == compte_id and l.get("etat") == "publiée"
                   for l in storage.rows(csv.DictReader(f, delimiter="\t")))


def verrouiller():
    os.makedirs(DOSSIER, exist_ok=True)
    v = open(os.path.join(DOSSIER, "verrou"), "w")
    try:
        fcntl.flock(v, fcntl.LOCK_EX | fcntl.LOCK_NB)
        return v
    except OSError:
        v.close()
        return None


def bloquer(x, raison):
    modifier(x, etat="bloquée", note=raison[:300])
    releve(x["projet"], x["contenu"], "--compte", x["compte"], "--etat", "supprimée",
           "--source", "phone_instagram.py (bloquée)", "--note", f"Not posted: {raison[:150]}")


def file_echue(maintenant=None):
    verrou = verrouiller()
    if not verrou:
        print("un passage est déjà en cours")
        return True
    with verrou:
        coupee = next((x for x in lire_file() if x.get("etat") == "partage" and not x.get("signalee")), None)
        if coupee:
            modifier(coupee, signalee=True)
            print(f"{coupee['contenu']} : passage coupé après « Share ». À regarder sur le profil, jamais renvoyé seul")
            return False
        maintenant = maintenant or datetime.now(PARIS)
        x, refus = a_faire(lire_file(), maintenant)
        if not x:
            print("rien d'échu")
            return True
        print(f"{x['compte']} {x['contenu']} (prévu {x['quand']})")
        if refus:
            bloquer(x, refus)
            print(f"  pas publiée : {refus}. Reprendre : --quand avec une nouvelle heure")
            return False
        if deja(x["projet"], x["contenu"], x["compte"]):
            modifier(x, etat="publiée", note="déjà publiée au registre")
            return True
        try:
            c = compte_de(x["compte"])
            video, legende = fichiers(x["projet"], x["contenu"])
            ok = publier(x, video, legende, c["identifiant"].lstrip("@"), True)
        except (Exception, SystemExit) as e:
            if x.get("etat") == "partage":
                modifier(x, signalee=True, note=str(e)[:300])
                print(f"  « Share » touché, mais la suite n'a pas pu être lue : {e}. À regarder sur le profil, jamais renvoyé seul")
                return False
            if isinstance(e, Occupe):
                print(f"  téléphone pas disponible ({e}) : nouvel essai dans 5 min")
                retard = maintenant - instant(x["quand"])
                return retard < timedelta(minutes=30) or maintenant.minute % 30 >= 5
            n = x.get("essais", 0) + 1
            print(f"  essai {n}/{ESSAIS_MAX} raté avant « Share » : {e}")
            if n >= ESSAIS_MAX:
                bloquer(x, str(e))
                return False
            if any((y["contenu"], y["compte"], y["quand"]) == (x["contenu"], x["compte"], x["quand"]) for y in lire_file()):
                modifier(x, essais=n, note=str(e)[:300])
            return True
        if not ok:
            modifier(x, signalee=True, note="aucun post en plus au profil")
            print(f"  « Share » touché, mais le profil n'a pas de post en plus après {PARTI_DELAI // 60} min. À regarder, jamais renvoyé seul")
            return False
        quand = datetime.now(PARIS).strftime("%Y-%m-%d %H:%M")
        modifier(x, etat="publiée", sorti=quand)
        commun = (x["projet"], x["contenu"], "--compte", x["compte"], "--etat", "publiée", "--date-pub", quand,
                  "--source", "phone_instagram.py (Instagram app on the phone)", "--note", "AI label on")
        ecrit = releve(*commun)
        try:
            ranger(video)
        except Exception as e:
            print(f"  vidéo pas retirée du téléphone : {e}")
        url = lien_nouveau(x["compte"], x.get("absents") or []) if LECTEUR else ""
        if url:
            ecrit = releve(*commun, "--url", url) and ecrit
        print(f"  publiée à {quand} {url or '(lien pas lu sur le profil public : à inscrire par ledger.py publication --url)'}")
        return bool(ecrit and (url or not LECTEUR))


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
    exiger_telephone()
    if a.file_echue:
        sys.exit(0 if file_echue() else 1)
    if a.file:
        for x in lire_file():
            print(x["quand"], x["compte"], x["contenu"], x.get("etat", "attente"), x.get("note", ""))
        return
    if a.retirer:
        l = lire_file()
        x = next((x for x in l if x["contenu"] == a.retirer and (not a.compte or x["compte"] == a.compte) and x.get("etat", "attente") in ("attente", "bloquée")), None)
        if not x:
            sys.exit(f"{a.retirer} n'attend pas dans la file")
        ecrire_file([y for y in l if y is not x])
        releve(x["projet"], x["contenu"], "--compte", x["compte"], "--etat", "supprimée", "--source", "phone_instagram.py --retirer")
        print(f"retirée : {x['contenu']}")
        return
    if not (a.projet and a.contenu and a.compte and (a.quand or a.essai)):
        p.error("projet, contenu, --compte et --quand (ou --essai)")
    c = compte_de(a.compte)
    video, legende = fichiers(a.projet, a.contenu)
    if deja(a.projet, a.contenu, a.compte):
        sys.exit(f"{a.contenu} est déjà publié sur {a.compte}")
    ancienne = next((x for x in lire_file() if (x["contenu"], x["compte"]) == (a.contenu, a.compte)), {})
    if ancienne.get("etat") in ("partage", "publiée") and not a.refaire:
        sys.exit(f"{a.contenu} : « Share » déjà touché (état « {ancienne['etat']} »). Regarder le profil ; --refaire s'il n'y est pas")
    if a.essai:
        verrou = verrouiller()
        if not verrou:
            sys.exit("un passage est déjà en cours sur le téléphone")
        publier({}, video, legende, c["identifiant"].lstrip("@"), False)
        print(f"essai bon jusqu'à « Share », rien partagé ; captures dans {os.environ.get('ROUTINES_PASSAGE') or DOSSIER}")
        return
    if instant(a.quand) <= datetime.now(PARIS):
        sys.exit("--quand est déjà passé")
    l = [x for x in lire_file() if (x["contenu"], x["compte"]) != (a.contenu, a.compte)]
    ecrire_file(l + [{"projet": a.projet, "contenu": a.contenu, "compte": a.compte, "quand": a.quand, "etat": "attente"}])
    releve(a.projet, a.contenu, "--compte", a.compte, "--etat", "programmée", "--date-pub", a.quand,
           "--source", "phone_instagram.py (local queue, Instagram app on the phone)")
    print(f"{a.compte} : {a.contenu} en file pour le {a.quand} (BOARD_TIMEZONE)")


if __name__ == "__main__":
    main()
