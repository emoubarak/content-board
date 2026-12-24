"""What the publishers share: the content item, its media, its caption, the publishing notes and the guards applied
before anything is sent."""
import glob, json, os, re, sys

import config
import collect as collecte
import offline as hors_service
import storage  # noqa: E402

RACINE = config.ROOT
BIO_LINK = re.compile(r"lien\s+en\s+bio|link\s+in\s+(?:my\s+|the\s+)?bio|lien\s+dans\s+(?:ma\s+|la\s+)?bio", re.I)
# Section names of a caption file or of a script's publishing section (English and French spellings).
ENTETE = re.compile(r"^(Titre|Title|Description|Réponse|Publication|Son|Heure|Hashtags?|Texte à l'écran|Sources?|Notes?|On-screen text|Publishing|Private reply|Caption)\b[^\n]*:\s*$", re.I)
INTERNE = re.compile(r"^(Réponse en privé|Publication|Texte à l'écran|On-screen text|Publishing|Private reply)\b[^\n]*:\s*$", re.I | re.M)
IA_Ligne = re.compile(r"(?:[ée]tiquette|label)\s+IA\s*[:=]\s*(oui|non|yes|no)\b|AI\s+label\s*[:=]\s*(yes|no)\b", re.I)


def ai_label(match):
    """The answer of an IA_Ligne match, lower case."""
    return (match.group(1) or match.group(2)).lower()


def section_publication(md):
    """The "Publication" (or "Publishing") section of a script.md."""
    m = re.search(r"^##+[^\n]*Publi(?:cation|shing)[^\n]*\n(.*?)(?=^##+ |\Z)", md, re.M | re.S)
    return m.group(1) if m else ""


def legende_de_script(md):
    """The code block that follows "Description" in the publishing section of a script.md."""
    sec = section_publication(md)
    m = re.search(r"Description\s*:?\s*\n\s*```[^\n]*\n(.*?)\n\s*```", sec, re.S)
    if not m:
        return None, None
    lignes = m.group(1).split("\n")
    retrait = min((len(line) - len(line.lstrip(" ")) for line in lignes if line.strip()), default=0)
    titre = re.search(r"Titr?l?e[^:\n]*:\s*`([^`]+)`", sec)
    return "\n".join(line[retrait:] for line in lignes).strip("\n"), (titre.group(1).strip() if titre else None)


def legende_de_txt(txt):
    """caption file: either the text alone, or named sections ("Title:", "Description:", "Publication:"...), in which
    case the caption is the Description section, inner blank lines included."""
    lignes = txt.replace("\r\n", "\n").split("\n")
    if not any(re.match(r"^Description\b[^\n]*:\s*$", line.strip(), re.I) for line in lignes):
        if INTERNE.search(txt):
            sys.exit("The caption file has internal sections (Publication, Private reply, On-screen text) but no "
                     "\"Description:\" section: the whole file would be posted. Add the section.")
        return txt.strip("\n").strip(), None
    rub, cur = {}, None
    for line in lignes:
        if ENTETE.match(line.strip()):
            cur = line.strip().split()[0].lower()
            rub.setdefault(cur, [])
        elif cur:
            rub[cur].append(line)
    desc = "\n".join(rub.get("description", [])).strip("\n")
    titre = next((line.strip() for line in rub.get("titre", []) + rub.get("title", []) if line.strip()), None)
    return desc, titre


def demande_de(dossier, fichier_legende=None):
    """(caption, title, source text, source path): the given caption file, else legende.txt, caption.txt or script.md
    of the content folder."""
    if fichier_legende:
        src = os.path.abspath(fichier_legende)
        with open(src, encoding="utf-8") as f:
            txt = f.read()
        leg, titre = legende_de_txt(txt)
        if "```" in txt and "Publi" in txt:
            leg, titre = legende_de_script(txt)
        return leg, titre, txt, src
    for nom in ("legende.txt", "caption.txt", "script.md"):
        src = os.path.join(dossier, nom)
        if os.path.isfile(src):
            with open(src, encoding="utf-8") as f:
                txt = f.read()
            leg, titre = legende_de_txt(txt) if nom in ("legende.txt", "caption.txt") else legende_de_script(txt)
            if leg:
                return leg, titre, txt, src
    return None, None, "", None


def rubrique_publication(texte):
    """The publishing notes of a source: the publishing section of a script.md, or the "Publication:" section of a
    caption file. Never the caption itself."""
    sec = section_publication(texte)
    if sec:
        return sec
    out, dedans = [], False
    for line in texte.replace("\r\n", "\n").split("\n"):
        if ENTETE.match(line.strip()):
            dedans = line.strip().split()[0].lower() in ("publication", "publishing")
        elif dedans:
            out.append(line)
    return "\n".join(out)


def contenu_de(projet, ident):
    pdir = os.path.join(RACINE, projet)
    fiche = storage.keys(collecte.lire_json(os.path.join(pdir, "projet.json")))
    if not isinstance(fiche, dict):
        sys.exit(f"Unknown project: {projet}")
    tous = {x["id"]: x for x in collecte.contenus(projet, pdir, fiche)}
    if ident not in tous:
        sys.exit(f"Unknown content in {projet}: \"{ident}\". Examples: " + ", ".join(sorted(tous)[:8]))
    return tous[ident]


def medias_de(contenu, fichier=None):
    """(kind, paths): the video, or the images of a carousel in the order of their number."""
    if fichier:
        chemin = os.path.realpath(fichier)
        if not os.path.isfile(chemin):
            sys.exit(f"File not found: {fichier}")
        return ("video" if chemin.lower().endswith(".mp4") else "photos"), [chemin]
    rendu = contenu.get("rendu")
    if contenu.get("importe"):
        sys.exit(f"{contenu['id']} is an imported post (already online, no folder): nothing to publish")
    if not rendu:
        sys.exit(f"{contenu['id']} has no render")
    chemin = os.path.realpath(os.path.join(RACINE, rendu))
    if chemin.lower().endswith(".mp4"):
        return "video", [chemin]
    images = []
    for d in (os.path.dirname(chemin), os.path.join(os.path.dirname(chemin), "tiktok")):
        images = images or [p for p in glob.glob(os.path.join(d, "*"))
                            if re.fullmatch(r"slide-?\d+\.(jpe?g|png|webp)", os.path.basename(p), re.I)]
    cle_num = lambda p: [int(x) if x.isdigit() else x for x in re.split(r"(\d+)", os.path.basename(p))]  # noqa: E731
    images = sorted(images, key=cle_num)
    if not 2 <= len(images) <= 35:
        sys.exit(f"Carousel {contenu['id']}: {len(images)} slide-N image(s) found next to {rendu} (2 to 35 expected)")
    return "photos", [os.path.realpath(p) for p in images]


def content_folder(fichier):
    """The content folder of a video: the parent of its rendu/ folder, else its own folder."""
    parent = os.path.dirname(fichier)
    return os.path.dirname(parent) if os.path.basename(parent) == "rendu" else parent


def deja_publie(projet, contenu_id, compte_id):
    d = collecte.collecter()
    return [p for p in d["publications"] if p.get("projet") == projet and p.get("contenu") == contenu_id
            and p.get("compte_id") == compte_id and p.get("etat") != "supprimée"]


def video_has_bio_call(dossier):
    """True if the video.json of the folder says `cta_lien_bio` (the video itself tells viewers to use the bio link)."""
    chemin = os.path.join(dossier if os.path.isabs(dossier) else os.path.join(RACINE, dossier), "video.json")
    try:
        with open(chemin, encoding="utf-8") as f:
            return bool(json.load(f).get("cta_lien_bio"))
    except (OSError, ValueError):
        return False


def refusal(compte, dossier=None, legende=None):
    """Why nothing may be posted on this account, or None: the account is stopped or down, or the content sends viewers
    to a bio link the account does not have."""
    statut = (compte or {}).get("statut") or ""
    nom = (compte or {}).get("identifiant") or (compte or {}).get("id") or "this account"
    if statut in hors_service.ARRETES:
        if (compte or {}).get("hors_service"):
            return f"{nom} is down ({compte['hors_service']}): nothing is posted until it is back"
        return (f"{nom} is marked \"{statut}\" in comptes/comptes.tsv: nothing is posted on this account "
                "(to resume it: ledger.py edit-account <account> --status active)")
    if str((compte or {}).get("lien_bio") or "").strip():
        return None
    if dossier and video_has_bio_call(dossier):
        return (f"this video sends viewers to the bio link and {nom} has none: use a version without the call, "
                "or add the link (ledger.py edit-account <account> --bio-link URL)")
    if legende and BIO_LINK.search(legende):
        return (f"the caption sends viewers to the bio link and {nom} has none: remove the sentence, "
                "or add the link (ledger.py edit-account <account> --bio-link URL)")
    return None
