"""What the publishers share: the content item, its media, its caption, the publishing notes and the guards applied
before anything is sent."""
import glob, json, os, re, sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import config  # noqa: E402
import collect as collector  # noqa: E402
import offline as out_of_service  # noqa: E402
import series as series_mod  # noqa: E402
import storage  # noqa: E402
import former_names  # noqa: E402

ROOT = config.ROOT
BIO_LINK = re.compile(r"lien\s+en\s+bio|link\s+in\s+(?:my\s+|the\s+)?bio|lien\s+dans\s+(?:ma\s+|la\s+)?bio", re.I)
# Section names of a caption file or of a script's publishing section (English and French spellings).
HEADER = re.compile(r"^(Titre|Title|Description|Réponse|Publication|Son|Heure|Hashtags?|Texte à l'écran|Sources?|Notes?|On-screen text|Publishing|Private reply|Caption)\b[^\n]*:\s*$", re.I)
INTERNAL = re.compile(r"^(Réponse en privé|Publication|Texte à l'écran|On-screen text|Publishing|Private reply)\b[^\n]*:\s*$", re.I | re.M)
AI_LINE = re.compile(r"(?:[ée]tiquette|label)\s+IA\s*[:=]\s*(oui|non|yes|no)\b|AI\s+label\s*[:=]\s*(yes|no)\b", re.I)


def ai_label(match):
    """The answer of an IA_Ligne match, lower case."""
    return (match.group(1) or match.group(2)).lower()


def post_section_of(md):
    """The "Publication" (or "Publishing") section of a script.md."""
    m = re.search(r"^##+[^\n]*Publi(?:cation|shing)[^\n]*\n(.*?)(?=^##+ |\Z)", md, re.M | re.S)
    return m.group(1) if m else ""


def caption_of_script(md):
    """The code block that follows "Description" in the publishing section of a script.md."""
    sec = post_section_of(md)
    m = re.search(r"Description\s*:?\s*\n\s*```[^\n]*\n(.*?)\n\s*```", sec, re.S)
    if not m:
        return None, None
    rows_list = m.group(1).split("\n")
    removal = min((len(line) - len(line.lstrip(" ")) for line in rows_list if line.strip()), default=0)
    title_text = re.search(r"Titr?l?e[^:\n]*:\s*`([^`]+)`", sec)
    return "\n".join(line[removal:] for line in rows_list).strip("\n"), (title_text.group(1).strip() if title_text else None)


def caption_of_text(txt):
    """caption file: either the text alone, or named sections ("Title:", "Description:", "Publication:"...), in which
    case the caption is the Description section, inner blank lines included."""
    rows_list = txt.replace("\r\n", "\n").split("\n")
    if not any(re.match(r"^Description\b[^\n]*:\s*$", line.strip(), re.I) for line in rows_list):
        if INTERNAL.search(txt):
            sys.exit("The caption file has internal sections (Publication, Private reply, On-screen text) but no "
                     "\"Description:\" section: the whole file would be posted. Add the section.")
        return txt.strip("\n").strip(), None
    rub, cur = {}, None
    for line in rows_list:
        if HEADER.match(line.strip()):
            cur = line.strip().split()[0].lower().rstrip(":")   # "Description :" and "Description:"
            rub.setdefault(cur, [])
        elif cur:
            rub[cur].append(line)
    desc = "\n".join(rub.get("description", [])).strip("\n")
    title_text = next((line.strip() for line in rub.get("titre", []) + rub.get("title", []) if line.strip()), None)
    return desc, title_text


def request_of(folder, caption_file=None):
    """(caption, title, source text, source path): the given caption file, else legende.txt, caption.txt or script.md
    of the content folder."""
    if caption_file:
        src = os.path.abspath(caption_file)
        with open(src, encoding="utf-8") as f:
            txt = f.read()
        caption_part, title_text = caption_of_text(txt)
        if "```" in txt and "Publi" in txt:
            caption_part, title_text = caption_of_script(txt)
        return caption_part, title_text, txt, src
    for name_value in ("legende.txt", "caption.txt", "script.md"):
        src = os.path.join(folder, name_value)
        if os.path.isfile(src):
            with open(src, encoding="utf-8") as f:
                txt = f.read()
            caption_part, title_text = caption_of_text(txt) if name_value in ("legende.txt", "caption.txt") else caption_of_script(txt)
            if caption_part:
                return caption_part, title_text, txt, src
    return None, None, "", None


def post_section(text_value):
    """The publishing notes of a source: the publishing section of a script.md, or the "Publication:" section of a
    caption file. Never the caption itself."""
    sec = post_section_of(text_value)
    if sec:
        return sec
    out, within = [], False
    for line in text_value.replace("\r\n", "\n").split("\n"):
        if HEADER.match(line.strip()):
            within = line.strip().split()[0].lower().rstrip(":") in ("publication", "publishing")
        elif within:
            out.append(line)
    return "\n".join(out)


def content_of(project, ident):
    pdir = os.path.join(ROOT, project)
    sheet = storage.keys(collector.read_json(os.path.join(pdir, "projet.json")))
    if not isinstance(sheet, dict):
        sys.exit(f"Unknown project: {project}")
    all_of = {x["id"]: x for x in collector.content_list(project, pdir, sheet)}
    if ident not in all_of:
        sys.exit(f"Unknown content in {project}: \"{ident}\". Examples: " + ", ".join(sorted(all_of)[:8]))
    return all_of[ident]


def media_of(content_item, file_name=None):
    """(kind, paths): the video, or the images of a carousel in the order of their number."""
    if file_name:
        file_path = os.path.realpath(file_name)
        if not os.path.isfile(file_path):
            sys.exit(f"File not found: {file_name}")
        return ("video" if file_path.lower().endswith(".mp4") else "photos"), [file_path]
    render_item = content_item.get("rendu")
    if content_item.get("importe"):
        sys.exit(f"{content_item['id']} is an imported post (already online, no folder): nothing to publish")
    if not render_item:
        sys.exit(f"{content_item['id']} has no render")
    file_path = os.path.realpath(os.path.join(ROOT, render_item))
    if file_path.lower().endswith(".mp4"):
        return "video", [file_path]
    images = []
    for d in (os.path.dirname(file_path), os.path.join(os.path.dirname(file_path), "tiktok")):
        images = images or [p for p in glob.glob(os.path.join(d, "*"))
                            if re.fullmatch(r"slide-?\d+\.(jpe?g|png|webp)", os.path.basename(p), re.I)]
    num_key = lambda p: [int(x) if x.isdigit() else x for x in re.split(r"(\d+)", os.path.basename(p))]  # noqa: E731
    images = sorted(images, key=num_key)
    if not 2 <= len(images) <= 35:
        sys.exit(f"Carousel {content_item['id']}: {len(images)} slide-N image(s) found next to {render_item} (2 to 35 expected)")
    return "photos", [os.path.realpath(p) for p in images]


def content_folder(file_name):
    """The content folder of a video: the parent of its rendu/ folder, else its own folder."""
    parent = os.path.dirname(file_name)
    return os.path.dirname(parent) if os.path.basename(parent) == "rendu" else parent


def already_posted(project, content_id_value, account_id_value):
    d = collector.collect_all()
    return [p for p in d["publications"] if p.get("projet") == project and p.get("contenu") == content_id_value
            and p.get("compte_id") == account_id_value and p.get("etat") != "supprimée"]


def video_has_bio_call(folder):
    """True if the video.json of the folder says `cta_lien_bio` (the video itself tells viewers to use the bio link)."""
    file_path = os.path.join(folder if os.path.isabs(folder) else os.path.join(ROOT, folder), "video.json")
    try:
        with open(file_path, encoding="utf-8") as f:
            return bool(json.load(f).get("cta_lien_bio"))
    except (OSError, ValueError):
        return False


def series_refusal(folder, files=()):
    """Why the series of this content folder keeps it from going out (practice, not approved yet), or None. `files`: what is
    about to be sent, when the caller chose it (a video or a caption given by hand)."""
    parts = os.path.relpath(os.path.join(ROOT, folder), ROOT).split(os.sep)   # an absolute folder stays as it is
    if len(parts) < 2 or parts[0] == "..":
        return None
    project, ident = parts[0], "/".join(parts[1:])
    try:
        if not series_mod.read(project):
            return None
        pdir = os.path.join(ROOT, project)
        sheet = storage.keys(collector.read_json(os.path.join(pdir, "projet.json")))
        found = next((c for c in collector.content_list(project, pdir, sheet) if c["id"] == ident), {}) if isinstance(sheet, dict) else {}
        held = series_mod.refusal(project, ident, found.get("date"))
        other = None if held or series_mod.older(project, ident, found.get("date")) else series_mod.stranger(project, ident, found.get("rendu"), files)
        return held or (f"{os.path.basename(other)} is not part of the piece that was approved: put it in its folder and approve it in Today" if other else None)
    except series_mod.Refused as error:   # an unreadable file is never an approval
        return str(error)


def refusal(account, folder=None, caption=None, piece=None, files=()):
    """Why nothing may be posted on this account, or None: the account is stopped or down, the series of the content asks
    first, or the content sends viewers to a bio link the account does not have. `piece`: (project, content) named by the
    caller, whose series decides even when the file sent comes from another folder."""
    status = (account or {}).get("statut") or ""
    name_value = (account or {}).get("identifiant") or (account or {}).get("id") or "this account"
    if status in out_of_service.STOPPED_SET:
        if (account or {}).get("hors_service"):
            return f"{name_value} is down ({account['hors_service']}): nothing is posted until it is back"
        return (f"{name_value} is marked \"{status}\" in comptes/comptes.tsv: nothing is posted on this account "
                "(to resume it: ledger.py edit-account <account> --status active)")
    held = (series_refusal(os.path.join(ROOT, *piece), files) if piece else None) or (series_refusal(folder) if folder else None)
    if held:
        return held
    if str((account or {}).get("lien_bio") or "").strip():
        return None
    if folder and video_has_bio_call(folder):
        return (f"this video sends viewers to the bio link and {name_value} has none: use a version without the call, "
                "or add the link (ledger.py edit-account <account> --bio-link URL)")
    if caption and BIO_LINK.search(caption):
        return (f"the caption sends viewers to the bio link and {name_value} has none: remove the sentence, "
                "or add the link (ledger.py edit-account <account> --bio-link URL)")
    return None


def main(argv=None):
    """python3 board/posting.py <project> <content> <account>: may this content go out on this account?"""
    args = sys.argv[1:] if argv is None else argv
    if len(args) != 3 or args[0].startswith("-"):
        sys.exit(main.__doc__)
    import accounts
    project, content, account_id = args
    account = accounts.Register(ROOT, collector.number).per_id.get(account_id)
    if not account:
        sys.exit(f"Unknown account: {account_id}")
    why = refusal(account, os.path.join(ROOT, project, content))
    print("OK" if not why else f"REFUSED: {why}")
    sys.exit(1 if why else 0)


former_names.install(__name__)

if __name__ == "__main__":
    main()
