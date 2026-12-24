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

ICI = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, ICI)
import cli  # noqa: E402
import config  # noqa: E402
import collect as collecte  # noqa: E402
import accounts as C  # noqa: E402
import offline as hors_service  # noqa: E402
import meta_api as M  # noqa: E402
import meta_probe  # noqa: E402
import posting as T  # noqa: E402

RACINE = config.ROOT
ZONE = ZoneInfo(config.get("BOARD_TIMEZONE", "UTC"))
FILE = os.path.join(config.get("BOARD_META_STATE", os.path.join(config.STATE, "meta")), "file.jsonl")
AVANCE_MIN = 15 * 60   # Meta refuses a schedule less than 10 min ahead
IG_MAX_S = 50          # the Instagram API refuses longer Reels (ProcessingFailedError from 52 s)
CARROUSEL_MAX = 20     # Instagram: 20 images at most
PHOTO_MAX_OCTETS = 4 * 1024 * 1024   # Facebook /photos: 4 MB per photo (Instagram: 8 MB)
ATTENTE_MAX = 8 * 60   # total time left to Instagram carousel containers to be ready
RETARD_MAX = 6 * 3600  # a queue entry more than 6 h late (machine off) is not published off schedule
MINUTERIE = config.get("BOARD_META_TIMER")   # systemd user timer that runs --queue-due; empty: not checked


LIMITE_DEBIT = re.compile(r"\(#(4|17|32|613)\)|request limit|too many calls|80002", re.I)   # Meta call limit


SHOWN = {"publiée": "published", "programmée": "scheduled"}   # stored state -> printed word


class Bloque(Exception):
    """media_publish may have been sent and the container state is not certain: never publish again, report it."""


def duree_s(fichier):
    """Video length in seconds (ffprobe), None if unreadable."""
    try:
        r = subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", fichier],
                           capture_output=True, text=True, timeout=60)
        return float(r.stdout.strip())
    except (OSError, ValueError, subprocess.TimeoutExpired):
        return None


def lire_file():
    try:
        return [json.loads(l) for l in open(FILE, encoding="utf-8") if l.strip()]
    except OSError:
        return []


def ecrire_file(lignes):
    os.makedirs(os.path.dirname(FILE), exist_ok=True)
    tmp = FILE + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        f.write("".join(json.dumps(x, ensure_ascii=False) + "\n" for x in lignes))
    os.replace(tmp, FILE)


@contextlib.contextmanager
def verrou_file():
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
    if not MINUTERIE:
        return True
    try:
        return subprocess.run(["systemctl", "--user", "is-active", "--quiet", MINUTERIE], timeout=10).returncode == 0
    except (OSError, subprocess.TimeoutExpired):
        return False


def epoch(quand):
    return int(datetime.strptime(quand, "%Y-%m-%d %H:%M").replace(tzinfo=ZONE).timestamp())


def heure_unix(t):
    """scheduled_publish_time read back: Unix seconds or an ISO date."""
    try:
        return int(float(t))
    except (TypeError, ValueError):
        try:
            return int(datetime.strptime(str(t), "%Y-%m-%dT%H:%M:%S%z").timestamp())
        except ValueError:
            return None


def inscrire(projet, contenu, compte, plateforme, etat, url, quand, note):
    cmd = [sys.executable, "-I", os.path.join(ICI, "ledger.py"), "publication", projet, contenu, "--account", compte["id"],
           "--platform", plateforme, "--state", etat, "--source", "publish_meta.py (Graph API)", "--note", note]
    if url:
        cmd += ["--url", url]
    if quand:
        cmd += ["--published", quand]
    r = subprocess.run(cmd, capture_output=True, text=True)
    if r.returncode:
        print(f"  ! not recorded: {r.stderr.strip()[:200]}")


# ---------- carousels ----------

def _num(p):
    return [int(x) if x.isdigit() else x for x in re.split(r"(\d+)", os.path.basename(p))]


def images_carrousel(dossier):
    """The Instagram slides of the batch (rendu/instagram/slide-NN.jpg) in number order. A 9:16 render is outside
    the ratio Instagram accepts, so it is never taken here."""
    d = os.path.join(dossier, "rendu", "instagram")
    images = [p for p in glob.glob(os.path.join(d, "*")) if re.fullmatch(r"slide-?\d+\.jpe?g", os.path.basename(p), re.I)]
    return [os.path.realpath(p) for p in sorted(images, key=_num)]


def refus_images(images):
    """Refusal text or None: 2 to 20 images, JPEG, 4 MB at most (Facebook), 320 to 1440 px wide, ratio 4:5 to
    1.91:1, all the same size (Instagram crops the carousel on the first one)."""
    if not 2 <= len(images) <= CARROUSEL_MAX:
        return f"{len(images)} slide-NN.jpg image(s) in rendu/instagram/ of the batch (2 to {CARROUSEL_MAX} expected)"
    from PIL import Image
    tailles = set()
    for p in images:
        nom = os.path.basename(p)
        try:
            with Image.open(p) as im:
                fmt, (l, h) = im.format, im.size
        except OSError as e:
            return f"{nom} unreadable ({e})"
        if fmt != "JPEG":
            return f"{nom} is {fmt}: Instagram only takes JPEG"
        if os.path.getsize(p) > PHOTO_MAX_OCTETS:
            return f"{nom} weighs {os.path.getsize(p) / 1e6:.1f} MB: Facebook refuses a photo over 4 MB"
        if not 320 <= l <= 1440 or not 0.795 <= l / h <= 1.915:
            return f"{nom} is {l}x{h}: Instagram wants 320 to 1440 px wide and a ratio from 4:5 to 1.91:1"
        tailles.add((l, h))
    if len(tailles) > 1:
        return "images of different sizes: Instagram crops the whole carousel on the first one"
    return None


def lien_fb_post(post_id):
    page, _, num = post_id.partition("_")
    return f"https://www.facebook.com/{page}/posts/{num}" if num else f"https://www.facebook.com/{post_id}"


def id_fb_post(url):
    """Graph id (<page>_<post>) of a post link written by lien_fb_post, else None."""
    m = re.search(r"facebook\.com/(\d+)/posts/(\d+)", url or "")
    return f"{m.group(1)}_{m.group(2)}" if m else None


def ecart_fb(lu, legende, n, quand=None):
    """How the post read back differs from what was sent, or None."""
    e = []
    if quand:
        if lu.get("is_published") is not False:
            e.append(f"is_published={lu.get('is_published')} while it should be scheduled")
        if heure_unix(lu.get("scheduled_publish_time")) != quand:
            e.append(f"time read back {lu.get('scheduled_publish_time')} instead of {quand}")
    elif lu.get("is_published") is False:
        e.append("post not published")
    if (lu.get("message") or "").strip() != legende.strip():
        e.append("caption read back differs")
    piece = ((lu.get("attachments") or {}).get("data") or [{}])[0]
    vues = len((piece.get("subattachments") or {}).get("data") or [])
    if vues != n:
        e.append(f"{vues} photo(s) read back out of {n}")
    return " ; ".join(e) or None


def publier_conteneur(ig, conteneur, jeton):
    """media_publish; returns the media id, or None if the answer was lost while the container says PUBLISHED. Any
    other error goes up (the caller noted the container: a later pass reads it again, never another one)."""
    try:
        return M.ig_publier(ig, conteneur, jeton)
    except Exception:
        if M.get(conteneur, jeton, fields="status_code").get("status_code") != "PUBLISHED":
            raise
        return None


def relire_ig(media, jeton, n=None):
    """After publishing: (state, link, difference), never raises (an exception would make the queue publish again).
    n: number of images expected of a carousel (None for a Reel)."""
    if not media:
        return "publiée", "", "published, but the media_publish answer was lost: attach the link by hand"
    try:
        lu = M.get(media, jeton, fields="permalink,media_type,children{id}" if n else "permalink")
    except Exception as e:
        return "publiée", "", f"published (media {media}), could not read it back ({str(e)[:150]})"
    ecart = None
    if n:
        vues = len((lu.get("children") or {}).get("data") or [])
        if lu.get("media_type") != "CAROUSEL_ALBUM" or vues != n:
            ecart = f"read back as {lu.get('media_type')} with {vues} image(s) out of {n}"
    return "publiée", lu.get("permalink") or "", ecart


def retrouver_programme(page, jeton, legende, t):
    """Scheduled Page post at this time with this caption (lost /feed answer), or None."""
    try:
        posts = M.get(f"{page}/scheduled_posts", jeton, fields="id,message,scheduled_publish_time", limit="100").get("data") or []
    except Exception:
        return None
    return next((p["id"] for p in posts if heure_unix(p.get("scheduled_publish_time")) == t
                 and (p.get("message") or "").strip() == legende.strip()), None)


def envoyer_carrousel(compte, images, legende, quand=None, publier=True, noter=None, ia=True):
    """Facebook: Page post with several photos, scheduled by Meta if quand. Instagram: carousel published now (the
    queue calls it at the time) or, publier=False, stopped at the ready container (rehearsal, never published).
    noter(container) is called right before media_publish. Returns (state, link, difference)."""
    sorte, ident, jeton = M.cible(compte["id"])
    if sorte == "fb":
        t = epoch(quand) if quand else None
        photos = [M.fb_photo_cachee(ident, jeton, p, temporaire=bool(quand)) for p in images]
        try:
            post_id = M.fb_post_photos(ident, jeton, photos, legende, t)
        except Exception:
            post_id = retrouver_programme(ident, jeton, legende, t) if t else None   # created despite a lost answer?
            if not post_id:
                raise
        try:
            ecart = ecart_fb(M.fb_lire_post(post_id, jeton), legende, len(images), t)
        except Exception as e:
            ecart = f"could not read it back ({str(e)[:150]})"
        return ("programmée" if quand else "publiée"), lien_fb_post(post_id), ecart
    _, page, jeton_page = M.cible(M.page_reliee(compte["id"]))
    # Few calls and few state reads, which Meta cuts off when repeated: an image is ready as soon as it is created
    # (Meta downloads it during the call), so children are only read if the parent refuses them.
    fin = time.time() + ATTENTE_MAX
    photos = [M.fb_photo_cachee(page, jeton_page, p) for p in images]
    enfants = [M.ig_enfant(ident, jeton, u) for u in M.fb_photo_urls(photos, jeton_page)]
    try:
        conteneur = M.ig_carrousel(ident, jeton, enfants, legende, ia)
    except Exception as e:
        if LIMITE_DEBIT.search(str(e)):
            raise
        M.ig_attendre_tous(enfants, jeton, delai=max(30, fin - time.time()))   # a child not ready yet: wait
        conteneur = M.ig_carrousel(ident, jeton, enfants, legende, ia)
    try:
        M.ig_attendre_tous([conteneur], jeton, delai=max(30, fin - time.time()))
        pret = True
    except Exception as e:
        if not LIMITE_DEBIT.search(str(e)):
            raise
        pret = False   # state read cut off by Meta: the parent exists, go on without it
        M.time.sleep(10)
    if not publier:
        return ("ready", conteneur, None) if pret else \
            ("created", conteneur, "container created, state unreadable (read cut off by Meta): images and caption accepted")
    if noter:
        noter(conteneur)
    return relire_ig(publier_conteneur(ident, conteneur, jeton), jeton, len(images))


def retrouver_ig(ident, jeton, legende, quand):
    """Media of the account published since the planned time with this exact caption (container read ERROR or EXPIRED
    although media_publish went through), or None. Never raises."""
    if not legende:
        return None
    depuis = datetime.strptime(quand, "%Y-%m-%d %H:%M").replace(tzinfo=ZONE) - timedelta(minutes=5)
    try:
        medias = M.get(f"{ident}/media", jeton, fields="id,caption,timestamp", limit="10").get("data") or []
    except Exception:
        return None
    for m in medias:
        try:
            t = datetime.strptime(m.get("timestamp", ""), "%Y-%m-%dT%H:%M:%S%z")
        except ValueError:
            continue
        if t >= depuis and (m.get("caption") or "").strip() == legende.strip():
            return m.get("id")
    return None


def reprendre(compte, x, trop_tard=False):
    """Queue entry whose media_publish may already have been sent (container noted): read that container again, never a
    new one. PUBLISHED: done; FINISHED: publish this same container (Meta publishes it once), unless trop_tard (more
    than RETARD_MAX); other status: the media found on the account counts as published, else Bloque. An unreadable
    status raises an ordinary error: attempt counted."""
    _, ident, jeton = M.cible(compte["id"])
    n = len(x["fichiers"]) if x.get("sorte") == "carrousel" else None
    try:
        statut = M.get(x["conteneur"], jeton, fields="status_code").get("status_code")
    except Exception as e:
        if LIMITE_DEBIT.search(str(e)) and not trop_tard:
            # state read cut off by Meta: try to publish THIS container (Meta publishes it only once)
            return relire_ig(M.ig_publier(ident, x["conteneur"], jeton), jeton, n)
        raise RuntimeError(f"container {x['conteneur']} unreadable ({str(e)[:120]})")
    if statut == "PUBLISHED":
        return relire_ig(None, jeton, n)
    if statut == "FINISHED" and not trop_tard:
        return relire_ig(publier_conteneur(ident, x["conteneur"], jeton), jeton, n)
    media = retrouver_ig(ident, jeton, x.get("legende"), x["quand"])
    if media:   # media_publish can go through despite a 403 limit, the container then reading ERROR
        return relire_ig(media, jeton, n)
    raise Bloque(f"container {x['conteneur']} {statut}" + (" but more than 6 h late: not published, schedule it again" if trop_tard else ""))


# ---------- Reels ----------

def envoyer(compte, fichier, legende, quand=None, noter=None, ia=True):
    """Publish or schedule now (Facebook) or publish now (Instagram). Returns (state, link, difference)."""
    sorte, ident, jeton = M.cible(compte["id"])
    if sorte == "fb":
        video_id, url_envoi = M.fb_reel_debut(ident, jeton)
        M.envoyer_fichier(url_envoi, jeton, fichier)
        r = M.fb_reel_fin(ident, jeton, video_id, legende, "SCHEDULED" if quand else "PUBLISHED", epoch(quand) if quand else None)
        if r.get("success") is False:
            raise RuntimeError(f"Facebook refused the Reel: {r}")
        return ("programmée" if quand else "publiée"), f"https://www.facebook.com/reel/{video_id}", None
    conteneur, url_envoi = M.ig_conteneur(ident, jeton, legende, ia)
    M.envoyer_fichier(url_envoi, jeton, fichier)
    M.ig_attendre(conteneur, jeton)
    if noter:
        noter(conteneur)
    return relire_ig(publier_conteneur(ident, conteneur, jeton), jeton)


def retirer_programme(compte, projet, contenu, essai=False):
    """--replace: remove the existing schedule of this content on this account (Facebook: the scheduled Reel or post is
    deleted on Meta; Instagram: the queue entry) and record it as deleted. Never touches a published post."""
    reg_lignes = [p for p in collecte.collecter()["publications"]
                  if p.get("projet") == projet and p.get("contenu") == contenu and p.get("compte_id") == compte["id"]
                  and p.get("etat") == "programmée"]
    if any(p.get("etat") == "publiée" for p in collecte.collecter()["publications"]
           if p.get("projet") == projet and p.get("contenu") == contenu and p.get("compte_id") == compte["id"]):
        return "REFUSED: already published, a post online is not replaced"
    fait = []
    sorte = M.CLES[compte["id"]][0]
    if sorte == "fb":
        _, ident, jeton = M.cible(compte["id"])
        for l in reg_lignes:
            m = re.search(r"/reel/(\d+)", l.get("url") or "")
            objet = m.group(1) if m else id_fb_post(l.get("url"))
            if objet and not essai:
                M.fb_supprimer(objet, jeton)
            if objet:
                fait.append(f"{'Reel' if m else 'post'} {objet} {'would be deleted' if essai else 'deleted'} on Meta")
    else:
        with verrou_file():
            lignes = lire_file()
            garde = [x for x in lignes if not (x["compte"] == compte["id"] and x["contenu"] == contenu
                                                  and x.get("fait") in (None, False, "en retard", "échec", "refusé"))]
            if len(garde) != len(lignes) and not essai:
                ecrire_file(garde)
        if len(garde) != len(lignes):
            fait.append(f"{len(lignes) - len(garde)} entry(ies) {'to remove' if essai else 'removed'} from the local queue")
    if fait and not essai:
        plateforme = "facebook" if sorte == "fb" else "instagram"
        for l in reg_lignes:
            inscrire(projet, contenu, compte, plateforme, "supprimée", l.get("url") or "", None,
                     "schedule replaced by a new version (publish_meta.py --replace)")
    if reg_lignes and not fait:   # scheduled elsewhere (no link, no queue entry): would be a duplicate
        return ("REFUSED: the schedule in the registry is not found here (made in Meta Business Suite?): remove it by "
                "hand before running again")
    return " ; ".join(fait) or "nothing to remove"


def verifs(compte, projet, contenu, dossier, legende, quand, essai=False, fichier=None, images=None, remplacer=False):
    """Refusal text or None. remplacer: the former schedule will be removed, the registry is then no refusal."""
    r = T.refusal(compte, dossier, legende)
    if r:
        return r
    if images is not None:
        r = refus_images(images)
        if r:
            return r
    sorte = M.CLES.get(compte["id"], ("",))[0]
    if fichier and sorte == "ig":
        d = duree_s(fichier)
        if d and d > IG_MAX_S:
            return (f"Reel of {d:.0f} s: the Instagram API refuses more than ~{IG_MAX_S} s. Schedule Facebook and Instagram "
                    "together in Meta Business Suite")
    try:
        M.cible(compte["id"])
    except M.MetaIndisponible as e:
        return str(e)
    if not remplacer and T.deja_publie(projet, contenu, compte["id"]):
        return f"{contenu} is already posted or scheduled on {compte['id']} (registry): nothing sent (--replace to change it)"
    if quand and epoch(quand) < time.time() + AVANCE_MIN:
        return f"--when {quand} is less than 15 minutes away: Meta refuses"
    if quand and sorte == "ig" and not routine_active():
        return (f"the timer that publishes the Instagram queue ({MINUTERIE}) is not active on this machine: the entry "
                "would never leave")
    return None


def ia_de(texte):
    """Instagram AI label: on, unless the publishing notes say "AI label: no" (or « Étiquette IA : non »)."""
    m = T.IA_Ligne.search(T.rubrique_publication(texte or ""))
    return not m or T.ai_label(m) in ("oui", "yes")


def traiter(a):
    reg = C.Registre(RACINE, collecte.nombre)
    contenu = T.contenu_de(a.projet, a.contenu)
    fichier = images = None
    if a.carrousel or contenu.get("type") == "carrousel":
        if a.fichier:
            sys.exit("--video is for Reels only: a carousel takes the images of rendu/instagram/ of its batch")
        if not (contenu.get("dossier") or a.carrousel):
            sys.exit(f"{a.contenu}: carousel without a known folder, give it with --carousel <batch folder>")
        dossier = os.path.join(RACINE, contenu["dossier"]) if contenu.get("dossier") else os.path.realpath(a.carrousel)
        images = images_carrousel(dossier)
        objet = f"carousel of {len(images)} images (rendu/instagram/)"
    else:
        sorte, fichiers = T.medias_de(contenu, a.fichier)
        if sorte != "video":
            sys.exit("publish_meta.py publishes Reels and carousels (content of type \"carrousel\", or --carousel)")
        fichier = fichiers[0]
        dossier = T.content_folder(fichier)
        objet = os.path.basename(fichier)
    legende, _titre, txt, _src = T.demande_de(dossier, a.legende)
    ia = ia_de(txt)
    if not legende:
        sys.exit(f"No caption for {a.contenu} (legende.txt or --caption)")
    ok = True
    for cid in [c.strip() for c in a.compte.split(",") if c.strip()]:
        compte = reg.par_id.get(cid)
        if not compte:
            print(f"{cid}: account unknown in comptes/comptes.tsv")
            ok = False
            continue
        # checks (and rehearsal) before removing anything: a refusal keeps the former schedule
        refus = verifs(compte, a.projet, a.contenu, dossier, legende, a.quand, a.essai, fichier, images, a.remplacer)
        if refus:
            print(f"{cid}: REFUSED: {refus}")
            ok = False
            continue
        sorte_c = M.CLES[cid][0]
        plateforme = "facebook" if sorte_c == "fb" else "instagram"
        mode = ("scheduled on Meta" if a.quand else "published now") if sorte_c == "fb" else \
               ("queued (published at the time by --queue-due)" if a.quand else "published now")
        if a.essai:
            if a.remplacer:
                print(f"{cid}: replacement (dry run): {retirer_programme(compte, a.projet, a.contenu, essai=True)}")
            print(f"{cid}: OK, {objet} would be {mode}" + (f" on {a.quand}" if a.quand else ""))
            continue
        conteneur = None
        if sorte_c == "ig" and a.quand and images:
            try:
                etat_r, conteneur, remarque = envoyer_carrousel(compte, images, legende, publier=False, ia=ia)
            except Exception as e:
                print(f"{cid}: rehearsal FAILED, nothing queued: {e}")
                ok = False
                continue
            print(f"{cid}: rehearsal OK (container {conteneur} {etat_r}, never published, expires in 24 h)"
                  + (f" ; {remarque}" if remarque else ""))
        if a.remplacer:
            try:
                retrait = retirer_programme(compte, a.projet, a.contenu)
            except Exception as e:
                retrait = f"REFUSED: could not remove the former schedule ({str(e)[:150]})"
            print(f"{cid}: replacement: {retrait}")
            if retrait.startswith("REFUSED"):
                ok = False
                continue
        if sorte_c == "ig" and a.quand:
            entree = {"compte": cid, "projet": a.projet, "contenu": a.contenu, "legende": legende, "dossier": dossier,
                      "quand": a.quand, "fait": False, "ia": ia}
            note = "publish_meta.py local queue"
            if images:
                entree.update(sorte="carrousel", fichiers=images)
                note += f" (carousel of {len(images)} photos, rehearsal passed)"
            else:
                entree["fichier"] = fichier
            with verrou_file():
                lignes = lire_file()
                lignes.append(entree)
                ecrire_file(lignes)
            inscrire(a.projet, a.contenu, compte, plateforme, "programmée", "", a.quand, note)
            print(f"{cid}: queued for {a.quand}")
            continue
        envoye = []   # Instagram container noted right before media_publish
        try:
            if images:
                etat, lien, ecart = envoyer_carrousel(compte, images, legende, a.quand, noter=envoye.append, ia=ia)
            else:
                etat, lien, ecart = envoyer(compte, fichier, legende, a.quand, noter=envoye.append, ia=ia)
        except Exception as e:
            print(f"{cid}: FAILED: {type(e).__name__} {e}" + (
                f"\n{cid}: media_publish had been sent (container {envoye[0]}): it may be published, check Instagram "
                "before running again" if envoye else ""))
            ok = False
            continue
        note = "Graph API" + (f", carousel of {len(images)} photos read back" if images else "")
        if ecart:
            note += f" ; DIFFERENCE ON READ BACK: {ecart}"
        inscrire(a.projet, a.contenu, compte, plateforme, etat, lien, a.quand or datetime.now(ZONE).strftime("%Y-%m-%d %H:%M"),
                 note)
        print(f"{cid}: {SHOWN.get(etat, etat)} {lien}" + (f"\n{cid}: DIFFERENCE on read back: {ecart}" if ecart else
                                          " (read back: matches)" if images else ""))
        ok = ok and not ecart
    return ok


def en_ligne(projet, contenu, compte_id):
    """The registry has a really "publiée" line. A "programmée" line whose time passed comes out as "publiée" with
    auto=True: it does not count, else the queue would skip every entry at its time."""
    return any(p.get("etat") == "publiée" and not p.get("auto") for p in T.deja_publie(projet, contenu, compte_id))


def file_echue(essai=False):
    """Publish the queue entries whose time passed (run from a timer)."""
    with verrou_file():
        return _file_echue(essai)


def _file_echue(essai, maintenant=None):
    reg = C.Registre(RACINE, collecte.nombre)
    lignes = lire_file()
    maintenant = maintenant or datetime.now(ZONE)
    ok = True
    for x in lignes:
        prevu = datetime.strptime(x["quand"], "%Y-%m-%d %H:%M").replace(tzinfo=ZONE)
        if x.get("fait") or prevu > maintenant or maintenant.strftime("%Y-%m-%d %H:%M") < x.get("pause_jusqua", ""):
            continue
        nom = f"{x['compte']} {x['contenu']}"
        compte = reg.par_id.get(x["compte"])
        if compte and compte.get("hors_service"):   # the entry waits for the account to come back (over 6 h: "en retard", schedule it again)
            if not x.get("attente"):
                print(f"{nom}: account down, the entry waits for it")
                if not essai:
                    x["attente"] = "compte hors service"
            continue
        refus = T.refusal(compte, x.get("dossier"), x.get("legende")) if compte else "unknown account"
        if refus:
            print(f"{nom}: REFUSED: {refus}")
            x["fait"] = "refusé"
            ok = False
            continue
        if not x.get("conteneur") and en_ligne(x["projet"], x["contenu"], x["compte"]):
            print(f"{nom}: already published in the registry, not published twice (check it)")
            if not essai:
                x["fait"] = "déjà publiée"
            ok = False
            continue
        if not x.get("conteneur") and (maintenant - prevu).total_seconds() > RETARD_MAX:
            print(f"{nom}: planned on {x['quand']}, more than 6 h late (machine off?): not published off schedule, schedule it again")
            if not essai:
                x["fait"] = "en retard"
            ok = False
            continue
        carrousel = x.get("sorte") == "carrousel"
        if essai:
            print(f"{nom}: {'carousel' if carrousel else 'Reel'} would be published now"
                  + (" (resuming the noted container)" if x.get("conteneur") else ""))
            continue

        def noter(conteneur, x=x):   # before media_publish: a stop or a cut afterwards recreates nothing
            x["conteneur"] = conteneur
            ecrire_file(lignes)
        try:
            if x.get("conteneur"):
                etat, lien, ecart = reprendre(compte, x, (maintenant - prevu).total_seconds() > RETARD_MAX)
            elif carrousel:
                etat, lien, ecart = envoyer_carrousel(compte, x["fichiers"], x["legende"], noter=noter, ia=x.get("ia", True))
            else:
                etat, lien, ecart = envoyer(compte, x["fichier"], x["legende"], noter=noter, ia=x.get("ia", True))
        except Bloque as e:
            print(f"{nom}: CHECK BY HAND (it may be published, no retry): {e}")
            x["fait"] = "à vérifier"
            ok = False
            continue
        except Exception as e:
            if isinstance(e, M.MetaIndisponible) and "401" in str(e):   # refused token: no attempt counted, the entry waits for new ones
                hint = config.get("BOARD_META_TOKEN_HINT", "renew META_USER_TOKEN_LONG")
                print(f"{nom}: Meta tokens refused (401): the entry waits; {hint}")
                x["attente"] = "jetons refusés"
                ok = False
                continue
            if getattr(e, "sous_code", None) == 33:   # account not found: checked at once, no attempt counted
                meta_probe.passer()
                if x["compte"] in hors_service.lire():
                    x["attente"] = "compte hors service"
                    continue
            if LIMITE_DEBIT.search(str(e)):   # app call limit: retried in 20 min, not counted
                x["pause_jusqua"] = (maintenant + timedelta(minutes=20)).strftime("%Y-%m-%d %H:%M")
                print(f"{nom}: Meta call limit reached, next attempt at {x['pause_jusqua'][11:]} ({str(e)[:120]})")
                ok = ok and (maintenant - prevu).total_seconds() < 1800   # alert only after 30 min of delay
                continue
            x["essais"] = x.get("essais", 0) + 1
            print(f"{nom}: FAILED ({x['essais']}): {type(e).__name__} {e}")
            if x["essais"] >= 3:
                x["fait"] = "à vérifier" if x.get("conteneur") else "échec"
            ok = False
            continue
        x["fait"] = True
        ecrire_file(lignes)   # at once: a stop while recording does not publish again
        note = "local queue" + (f", carousel of {len(x['fichiers'])} photos read back" if carrousel else "")
        if ecart:
            note += f" ; DIFFERENCE ON READ BACK: {ecart}"
            ok = False
        inscrire(x["projet"], x["contenu"], compte, "instagram", etat, lien, maintenant.strftime("%Y-%m-%d %H:%M"), note)
        print(f"{nom}: {SHOWN.get(etat, etat)} {lien}" + (f" ; DIFFERENCE: {ecart}" if ecart else ""))
    if not essai:
        ecrire_file(lignes)
    if not lignes:
        print("queue empty")
    return ok


def lot_de(dossier):
    """(project, content) of a batch folder: first folder under the content root, name of the batch."""
    chemin = os.path.realpath(dossier)
    rel = os.path.relpath(chemin, RACINE)
    if rel.startswith("..") or not os.path.isdir(chemin):
        sys.exit(f"--carousel {dossier}: not a folder of the content root {RACINE}")
    return rel.split(os.sep)[0], os.path.basename(chemin)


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
        for x in lire_file():
            print(x["quand"], x["compte"], x["contenu"], x.get("sorte") or "reel", x.get("fait") or "waiting")
        return
    if a.file_echue:
        sys.exit(0 if file_echue(a.essai) else 1)
    if a.carrousel:
        projet, contenu = lot_de(a.carrousel)
        a.projet, a.contenu = a.projet or projet, a.contenu or contenu
    if not (a.projet and a.contenu and a.compte):
        ap.error("project, content (or --carousel) and --account are required")
    sys.exit(0 if traiter(a) else 1)


if __name__ == "__main__":
    main()
