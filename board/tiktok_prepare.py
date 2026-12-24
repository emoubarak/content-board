#!/usr/bin/env python3
"""Optional module: prepare a TikTok post (video or photo carousel) in TikTok Studio through browser-agents, up to the
screen read back just before the final click.

THE FINAL CLICK (Schedule, Publish, Post) IS YOURS. This module always refuses it, together with anything that would
undo the form (discard, delete, replace, save draft).

    python3 board/tiktok_prepare.py <project> <content> --account <id> --when "YYYY-MM-DD HH:MM" [--caption file]
    python3 board/tiktok_prepare.py <project> <content> --account <id> --now
    python3 board/tiktok_prepare.py --verify <project> <content> --account <id>    # after your click
    python3 board/tiktok_prepare.py --replay <archived folder>

It matches a French-language TikTok Studio (its messages are in French too), needs Pillow and tesseract (`fra`) to read
the screen back, and works on the account's own browser-agents profile. Date, time, option, visibility, disclosure, AI
label and caption are compared with the request; any difference or unreadable value fails the task.
Exit codes: 0 matches, 1 difference or error, 2 nothing written, 3 login, captcha or code needed, 75 offline.
"""
import argparse, glob, json, os, re, shutil, subprocess, sys, tempfile, time, unicodedata
from datetime import date, datetime, timedelta
from zoneinfo import ZoneInfo

ICI = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, ICI)
import browser
import cli
import config
import collect as collecte
import accounts as C
import posting
import storage  # noqa: E402

RACINE = collecte.RACINE
ADMIN = browser.ADMIN
DATA_JEV = browser.DATA
EXIT_OFFLINE = 75
NOM_FICHIER = re.compile(r"^[\w][\w.-]{0,80}\.(png|jpe?g|webp|mp4)$", re.I)
MIN_AVANCE = timedelta(minutes=20)
MAX_AVANCE = timedelta(days=10)
PAS_MINUTES = 5
ACTIFS = {"en_attente", "en_cours", "login", "captcha", "2fa"}


PARIS = ZoneInfo(config.get("BOARD_TIMEZONE", "UTC"))
EXIT_TZ = os.path.join(browser.SHARED, "exit-tz.json")


def fuseau_studio():
    nom = os.environ.get("PUBLIER_FUSEAU_STUDIO")
    if not nom:
        try:
            nom = json.load(open(EXIT_TZ)).get("tz")
        except (OSError, ValueError):
            nom = None
    try:
        return ZoneInfo(nom) if nom else PARIS
    except Exception:
        return PARIS


def de_studio(texte, fz=None):
    if not texte:
        return texte
    t = datetime.fromisoformat(texte).replace(tzinfo=fz or fuseau_studio())
    return t.astimezone(PARIS).strftime("%Y-%m-%d %H:%M")


def vers_studio(t, fz=None):
    if t is None:
        return None
    return t.replace(tzinfo=PARIS).astimezone(fz or fuseau_studio()).replace(tzinfo=None)
MOIS = ["janv", "févr", "mars", "avr", "mai", "juin", "juil", "août", "sept", "oct", "nov", "déc"]

INTERDITS = re.compile(r"\b(programmer|publier|poster|post|publish|schedule|planifier|partager|share|envoyer|"
                       r"remplacer|replace|brouillons?|drafts?|enregistrer|save|supprimer|delete|abandonner|discard|"
                       r"annuler|cancel)\b", re.I)


class Ecart(Exception):
    pass


class Humain(Exception):
    pass


class Coupure(Exception):
    pass


class Refus(Exception):
    pass



def admin(*args, entree=None, timeout=600, ok_codes=(0,)):
    browser.require()
    r = subprocess.run([ADMIN, *map(str, args)], capture_output=True, text=True, timeout=timeout, input=entree)
    if r.returncode == EXIT_OFFLINE:
        raise Coupure((r.stderr or r.stdout).strip()[-300:])
    if r.returncode not in ok_codes:
        raise RuntimeError(f"admin {' '.join(map(str, args[:2]))} : {(r.stderr or r.stdout).strip()[-400:]}")
    return r


def json_de(sortie):
    for l in reversed((sortie or "").strip().splitlines()):
        l = l.strip()
        if l.startswith("{"):
            try:
                return json.loads(l)
            except ValueError:
                pass
    return {}


class Tache:

    def __init__(self, num, brut, journal):
        self.num, self.brut, self.journal, self.dernier, self.n = str(num), brut, journal, None, 0

    def note(self, texte):
        self.journal.append(texte)
        print("  " + texte, flush=True)

    def _capture(self, out, nom):
        src = out.get("shot")
        if src and os.path.exists(src):
            self.n += 1
            dst = os.path.join(self.brut, f"{self.n:02d}-{re.sub(r'[^0-9A-Za-z]+', '-', nom)[:40]}.jpg")
            shutil.copyfile(src, dst)
            self.dernier = dst
            return dst
        return None

    def cliquer(self, label, near=None, essais=1, attente=2.0, premier_si_plusieurs=False):
        if INTERDITS.search(label):
            raise Refus(f"« {label} » : clic final ou action qui défait le formulaire, refusé par tiktok_prepare.py "
                        "(le clic final est le vôtre)")
        args = ["click", self.num, label] + (["--near", near] if near else [])
        for k in range(essais):
            r = admin(*args, ok_codes=(0, 1))
            if r.returncode and premier_si_plusieurs and not near and re.search(r"\d+ controls", (r.stderr or r.stdout)):
                self.note(f"plusieurs « {label} » sur la page : le premier (--nth 1)")
                r = admin(*args, "--nth", "1", ok_codes=(0, 1))
            if r.returncode == 0:
                out = json_de(r.stdout)
                self.note(f"clic « {label} »" + (f" (près de « {near} »)" if near else ""))
                return self._capture(out, label)
            err = (r.stderr or r.stdout).strip()
            if "clic final" in err:
                raise Refus(f"« {label} » : browser-agents le refuse comme clic final ({err[-200:]})")
            if k + 1 < essais:
                time.sleep(attente)
        raise Ecart(f"clic « {label} » impossible : {err[-300:]}")

    def cliquer_css(self, selecteur, nom):
        r = admin("click", self.num, selecteur, "--css", ok_codes=(0, 1))
        if r.returncode:
            raise Ecart(f"clic « {nom} » ({selecteur}) impossible : {(r.stderr or r.stdout).strip()[-300:]}")
        self.note(f"clic « {nom} »")
        return self._capture(json_de(r.stdout), nom)

    def choisir(self, option):
        r = admin("click", self.num, option, "--option", ok_codes=(0, 1))
        if r.returncode:
            raise Ecart(f"option « {option} » introuvable : {(r.stderr or r.stdout).strip()[-300:]}")
        self.note(f"option « {option} » choisie")
        return self._capture(json_de(r.stdout), "option-" + option)

    def autoriser_programmation(self):
        d = self.page().get("dialog") or ""
        if re.search(r"autoriser la programmation", d, re.I):
            r = admin("click", self.num, "Autoriser", ok_codes=(0, 1))
            if r.returncode:
                raise Ecart(f"« Autoriser » (programmation) refusé : {(r.stderr or r.stdout).strip()[-200:]}")
            self.note("dialogue « Autoriser la programmation » accepté")
            return self._capture(json_de(r.stdout), "autoriser")
        return None

    def taper(self, texte, champ=None, remplacer=False):
        args = ["type", self.num, "-"] + (["--field", champ] if champ else []) + (["--replace"] if remplacer else [])
        out = json_de(admin(*args, entree=texte).stdout)
        self.note(f"texte saisi ({len(texte)} caractères{f', champ « {champ} »' if champ else ''})")
        return self._capture(out, "texte")

    def deposer(self, noms, bouton=None):
        args = ["upload", self.num, *noms] + (["--click", bouton] if bouton else [])
        r = admin(*args, ok_codes=(0, 1), timeout=900)
        if r.returncode:
            raise Ecart(f"dépôt de {', '.join(noms)} impossible : {(r.stderr or r.stdout).strip()[-300:]}")
        self.note(f"fichier(s) déposé(s) : {', '.join(noms)}")
        return self._capture(json_de(r.stdout), "depot")

    def page(self, essais=4):
        for k in range(essais):
            r = admin("page", self.num, "--text-chars", "6000", ok_codes=(0, 1))
            if r.returncode == 0:
                return json_de(r.stdout)
            err = (r.stderr or r.stdout).strip()
            if "timed out" not in err or k + 1 == essais:
                raise RuntimeError(f"admin page {self.num} : {err[-300:]}")
            time.sleep(8)

    def texte_page(self, essais=4):
        for k in range(essais):
            r = admin("page", self.num, "--text", "--text-chars", "20000", ok_codes=(0, 1))
            if r.returncode == 0:
                return json_de(r.stdout).get("text") or ""
            err = (r.stderr or r.stdout).strip()
            if "timed out" not in err or k + 1 == essais:
                raise RuntimeError(f"admin page {self.num} --text : {err[-300:]}")
            time.sleep(8)

    def capture_sans_clic(self):
        r = admin("type", self.num, "", ok_codes=(0, 1))
        if r.returncode and "timed out" in (r.stderr or ""):
            time.sleep(8)
        return self._capture(json_de(r.stdout), "attente-import") if r.returncode == 0 else None



def section_publication(md):
    m = re.search(r"^##+[^\n]*Publication[^\n]*\n(.*?)(?=^##+ |\Z)", md, re.M | re.S)
    return m.group(1) if m else ""


def legende_de_script(md):
    sec = section_publication(md)
    m = re.search(r"Description\s*:?\s*\n\s*```[^\n]*\n(.*?)\n\s*```", sec, re.S)
    if not m:
        return None, None
    lignes = m.group(1).split("\n")
    retrait = min((len(l) - len(l.lstrip(" ")) for l in lignes if l.strip()), default=0)
    titre = re.search(r"Titre[^:\n]*:\s*`([^`]+)`", sec)
    return "\n".join(l[retrait:] for l in lignes).strip("\n"), (titre.group(1).strip() if titre else None)


ENTETE = re.compile(r"^(Titre|Description|Réponse|Publication|Son|Heure|Hashtags?|Texte à l'écran|Sources?|Notes?|On-screen text|Publishing|Private reply|Caption)\b[^\n]*:\s*$", re.I)
INTERNE = re.compile(r"^(Réponse en privé|Publication|Texte à l'écran|On-screen text|Publishing|Private reply)\b[^\n]*:\s*$", re.I | re.M)


def legende_de_txt(txt):
    lignes = txt.replace("\r\n", "\n").split("\n")
    if not any(re.match(r"^Description\b[^\n]*:\s*$", l.strip(), re.I) for l in lignes):
        if INTERNE.search(txt):
            sys.exit("legende.txt contient des rubriques internes (Publication, Réponse en privé, Texte à l'écran) mais "
                     "aucune rubrique « Description : » : la légende serait tapée en entier. Ajoute la rubrique.")
        return txt.strip("\n").strip(), None
    rub, cur = {}, None
    for l in lignes:
        if ENTETE.match(l.strip()):
            cur = l.strip().split()[0].lower()
            rub.setdefault(cur, [])
        elif cur:
            rub[cur].append(l)
    desc = "\n".join(rub.get("description", [])).strip("\n")
    titre = next((l.strip() for l in rub.get("titre", []) if l.strip()), None)
    return desc, titre


def demande_de(dossier, fichier_legende=None):
    if fichier_legende:
        src = os.path.abspath(fichier_legende)
        txt = open(src, encoding="utf-8").read()
        leg, titre = legende_de_txt(txt)
        if "```" in txt and "Publication" in txt:
            leg, titre = legende_de_script(txt)
        return leg, titre, txt, src
    for nom in ("legende.txt", "caption.txt", "script.md"):
        src = os.path.join(dossier, nom)
        if os.path.isfile(src):
            txt = open(src, encoding="utf-8").read()
            leg, titre = legende_de_txt(txt) if nom in ("legende.txt", "caption.txt") else legende_de_script(txt)
            if leg:
                return leg, titre, txt, src
    return None, None, "", None


def rubrique_publication(texte):
    sec = section_publication(texte)
    if sec:
        return sec
    out, dedans = [], False
    for l in texte.replace("\r\n", "\n").split("\n"):
        if ENTETE.match(l.strip()):
            dedans = l.strip().split()[0].lower() == "publication"
        elif dedans:
            out.append(l)
    return "\n".join(out)


IA_Demandee = re.compile(r"g[ée]n[ée]r[ée]e?s? par (l')?IA", re.I)
IA_Negation = re.compile(r"\b(pas|sans|non|aucun[e]?|jamais|ni)\b", re.I)
IA_Ligne = re.compile(r"(?:[ée]tiquette|label)\s+IA\s*[:=]\s*(oui|non|yes|no)\b", re.I)


def etiquette_ia_demandee(sec):
    m = IA_Ligne.search(sec)
    if m:
        return m.group(1).lower() in ("oui", "yes")
    for ligne in sec.replace("\r\n", "\n").split("\n"):
        for m in IA_Demandee.finditer(ligne):
            if IA_Negation.search(re.split(r"[.;:]", ligne[:m.start()])[-1]):
                continue
            return True
    return False


def reglages_de(texte, divulgation=None, ia=False):
    sec = rubrique_publication(texte)
    if divulgation is None:
        divulgation = "aucune"
        if re.search(r"divulg", sec, re.I):
            if re.search(r"contenu de marque", sec, re.I):
                divulgation = "contenu-de-marque"
            elif re.search(r"(votre|ta) marque", sec, re.I):
                divulgation = "ta-marque"
    ia = ia or etiquette_ia_demandee(sec)
    return divulgation, ia


def norm(s):
    return " ".join((s or "").split())



def ocr(chemin):
    from PIL import Image
    im = Image.open(chemin).convert("RGB")
    grand = im.resize((im.width * 2, im.height * 2), Image.LANCZOS).convert("L")
    with tempfile.NamedTemporaryFile(suffix=".png") as f:
        grand.save(f.name)
        r = subprocess.run(["tesseract", f.name, "-", "-l", "fra", "tsv"], capture_output=True, text=True, timeout=120)
    mots = []
    for l in r.stdout.splitlines()[1:]:
        c = l.split("\t")
        if len(c) == 12 and c[11].strip() and float(c[10]) > 0:
            x, y, w, h = (int(v) // 2 for v in c[6:10])
            if x < 100:
                continue
            mots.append({"t": c[11].strip(), "x": x, "y": y, "w": w, "h": h, "cle": (c[2], c[3], c[4])})
    lignes = {}
    for m in mots:
        lignes.setdefault(m["cle"], []).append(m)
    out = []
    for ms in lignes.values():
        ms.sort(key=lambda m: m["x"])
        out.append({"texte": " ".join(m["t"] for m in ms), "mots": ms, "y": min(m["y"] for m in ms),
                    "y2": max(m["y"] + m["h"] for m in ms), "x": ms[0]["x"], "x2": max(m["x"] + m["w"] for m in ms)})
    out.sort(key=lambda l: (l["y"], l["x"]))
    return im, out


def compter(im, x0, y0, x1, y1, couleur):
    x0, y0, x1, y1 = max(0, x0), max(0, y0), min(im.width, x1), min(im.height, y1)
    n = 0
    for x in range(x0, x1):
        for y in range(y0, y1):
            r, g, b = im.getpixel((x, y))[:3]
            if couleur == "rouge" and r > 200 and g < 120 and b < 150:
                n += 1
            elif couleur == "turquoise" and r < 140 and g > 170 and b > 170:
                n += 1
    return n


def mot(lignes, motif, apres_y=-1):
    rx = re.compile(motif, re.I)
    for l in lignes:
        if l["y"] > apres_y:
            for m in l["mots"]:
                if rx.fullmatch(m["t"].strip(".,:;")):
                    return l, m
    return None, None


def ligne(lignes, motif, apres_y=-1):
    rx = re.compile(motif, re.I)
    return next((l for l in lignes if l["y"] > apres_y and rx.search(l["texte"])), None)


DATE_MOIS = re.compile(r"(\d{1,2})\s+(janv|f[ée]vr|mars|avr|mai|juin|juil|ao[ûu]t|sept|oct|nov|d[ée]c)\w*\.?\s*(20\d\d)", re.I)


def champ_date(lignes, apres_y=-1):
    ld, md = mot(lignes, r"20\d\d-\d\d-\d\d", apres_y)
    if md:
        t = md["t"].strip(".,")
        return t, t, md["y"], md["x"]
    for l in lignes:
        m = DATE_MOIS.search(l["texte"]) if l["y"] > apres_y else None
        if m:
            cle = plat_mois(m.group(2))
            n = next(i for i, x in enumerate(MOIS) if plat_mois(x) == cle)
            point = "" if MOIS[n] in ("mars", "mai", "juin", "août") else "."
            an = next((w for w in l["mots"] if m.group(3) in w["t"]), l["mots"][0])
            iso = f"{m.group(3)}-{n + 1:02d}-{int(m.group(1)):02d}"
            return iso, f"{int(m.group(1))} {MOIS[n]}{point} {m.group(3)}", an["y"], an["x"]
    return None


def heure_case(im, cd):
    case = im.crop((cd[3] + 120, cd[2] - 8, cd[3] + 225, cd[2] + 22)).convert("L")
    with tempfile.NamedTemporaryFile(suffix=".png") as f:
        case.resize((case.width * 4, case.height * 4)).save(f.name)
        r = subprocess.run(["tesseract", f.name, "-", "--psm", "7"], capture_output=True, text=True, timeout=60)
    m = re.search(r"\b(\d{1,2})[:.]?(\d\d)\b", r.stdout)
    return f"{int(m.group(1)):02d}:{m.group(2)}" if m else None


def plat_mois(x):
    return x.lower().replace("é", "e").replace("û", "u")


def lire_ecran(chemin):
    im, lignes = ocr(chemin)
    v = {"capture": chemin, "texte": "\n".join(l["texte"] for l in lignes)}
    quand = ligne(lignes, r"Quand publier")
    y0 = quand["y"] if quand else -1
    l_prog, m_prog = mot(lignes, r"Programmer", y0)
    l_main, m_main = mot(lignes, r"Maintenant", y0)
    if m_prog and m_main and abs(m_prog["y"] - m_main["y"]) < 12:
        rp = compter(im, m_prog["x"] - 30, m_prog["y"] - 6, m_prog["x"] - 2, m_prog["y"] + m_prog["h"] + 6, "rouge")
        rm = compter(im, m_main["x"] - 30, m_main["y"] - 6, m_main["x"] - 2, m_main["y"] + m_main["h"] + 6, "rouge")
        v["option"] = "Programmer" if rp > 15 and rm < 5 else "Maintenant" if rm > 15 and rp < 5 else None
        v["pixels_option"] = {"Programmer": rp, "Maintenant": rm}
    else:
        v["option"] = None
    cd = champ_date(lignes, y0)
    v["date"] = cd[0] if cd else None
    v["heure"] = None
    if cd:
        voisins = [m for l in lignes for m in l["mots"] if abs(m["y"] - cd[2]) < 15 and m["t"].strip(".,") != cd[0][:4]]
        for m in sorted(voisins, key=lambda m: abs(cd[3] - m["x"])):
            t = m["t"].strip(".,v")
            if re.fullmatch(r"\d{1,2}:\d\d", t):
                v["heure"] = t.zfill(5)
                break
            if re.fullmatch(r"\d{4}", t):
                v["heure"] = f"{t[:2]}:{t[2:]}"
                break
    if cd and v["heure"] is None:
        v["heure"] = heure_case(im, cd)
    qui = ligne(lignes, r"Qui peut voir")
    vis = ligne(lignes, r"^(Tout le monde|Amis|Moi uniquement|Seulement moi|Followers)", qui["y"]) if qui else None
    v["visibilite"] = re.match(r"(Tout le monde|Amis|Moi uniquement|Seulement moi|Followers)", vis["texte"], re.I).group(1) \
        if vis and vis["y"] - qui["y"] < 90 else None
    div = ligne(lignes, r"Divulguer le contenu")
    if div:
        v["divulgation_interrupteur"] = interrupteur(im, div)
        cases = {}
        for nom, motif in (("ta-marque", r"^\W{0,3}Ta marque"), ("contenu-de-marque", r"^\W{0,3}Contenu de marque")):
            l = ligne(lignes, motif, div["y"])
            if l and l["y"] - div["y"] < 140:
                cases[nom] = compter(im, l["x"] - 30, l["y"] - 6, l["x"] - 2, l["y2"] + 6, "rouge") > 15
        v["divulgation_cases"] = cases
    ia = ligne(lignes, r"^\W{0,3}Contenu g[ée]n[ée]r[ée]")
    if ia and ia["y2"] + 6 < im.height:
        v["ia"] = interrupteur(im, ia)
    return v


def interrupteur(im, l):
    return compter(im, l["x"], l["y"] - 6, l["x"] + 340, l["y2"] + 6, "turquoise") > 40


def bouton_final(chemin):
    if not chemin:
        return None
    from PIL import Image
    im = Image.open(chemin).convert("RGB")
    rouge = lambda p: p[0] > 200 and p[1] < 120 and p[2] < 150
    px = im.load()
    rangs = [y for y in range(im.height) if sum(1 for x in range(0, im.width, 2) if rouge(px[x, y])) >= 60]
    if not rangs:
        return None
    bas, haut = rangs[-1], rangs[-1]
    while haut - 1 in rangs:
        haut -= 1
    xs = [x for x in range(im.width) if any(rouge(px[x, y]) for y in range(haut, bas + 1, 3))]
    boite = (min(xs), haut, max(xs) + 1, bas + 1)
    zone = im.crop(boite)
    nb = Image.new("L", zone.size, 255)
    zp, np_ = zone.load(), nb.load()
    for x in range(zone.width):
        for y in range(zone.height):
            r, g, b = zp[x, y]
            if r > 200 and g > 170 and b > 170:
                np_[x, y] = 0
    nb = nb.resize((nb.width * 3, nb.height * 3), Image.LANCZOS)
    with tempfile.NamedTemporaryFile(suffix=".png") as f:
        nb.save(f.name)
        txt = subprocess.run(["tesseract", f.name, "-", "-l", "fra", "--psm", "7"], capture_output=True, text=True,
                             timeout=60).stdout.strip()
    m = re.fullmatch(r"\W*(Programmer|Publier|Poster)\W*", txt, re.I)
    return m.group(1).capitalize() if m else (f"illisible ({txt[:30]})" if txt else None)


def comparer(vu, quand, divulgation, ia):
    ecarts = []
    option = "Maintenant" if quand is None else "Programmer"
    if vu.get("option") != option:
        ecarts.append(f"option de « Quand publier » : {vu.get('option') or 'illisible'} au lieu de « {option} »")
    if quand is not None and vu.get("date") != quand.strftime("%Y-%m-%d"):
        ecarts.append(f"date : {vu.get('date') or 'illisible'} au lieu de {quand:%Y-%m-%d}")
    if quand is not None and vu.get("heure") != quand.strftime("%H:%M"):
        ecarts.append(f"heure : {vu.get('heure') or 'illisible'} au lieu de {quand:%H:%M}")
    if (vu.get("visibilite") or "").lower() != "tout le monde":
        ecarts.append(f"visibilité : {vu.get('visibilite') or 'illisible'} au lieu de « Tout le monde »")
    if divulgation != "aucune":
        if "divulgation_interrupteur" not in vu:
            ecarts.append("« Divulguer le contenu » absent de l'écran relu")
        else:
            if not vu["divulgation_interrupteur"]:
                ecarts.append("« Divulguer le contenu » n'est pas activé")
            if not (vu.get("divulgation_cases") or {}).get(divulgation):
                ecarts.append(f"case « {'Ta marque' if divulgation == 'ta-marque' else 'Contenu de marque'} » non cochée ou illisible")
    elif "divulgation_interrupteur" not in vu:
        ecarts.append("« Divulguer le contenu » absent de l'écran relu (doit être désactivé)")
    elif vu["divulgation_interrupteur"]:
        ecarts.append("« Divulguer le contenu » activé alors que rien ne le demande")
    etat_ia = vu.get("ia")
    if ia and etat_ia is not True:
        ecarts.append("étiquette « Contenu généré par IA » " + ("non activée" if etat_ia is False else "illisible"))
    if not ia and etat_ia is not False:
        ecarts.append("étiquette « Contenu généré par IA » " + ("activée alors que rien ne la demande" if etat_ia else
                                                              "illisible (doit être désactivée)"))
    return ecarts



VERIF_PAS = 15
VERIF_LECTURES = 16
VERIF_REESSAIS = 3
VERIF_CHERCHE = 3
VERIF_PASSEE = ("ok", "absente")
VERIF_LIBELLES = {"erreur": "en erreur (« Une erreur est survenue »)", "en_cours": "encore en cours",
                  "inconnu": "sans résultat reconnu", "illisible": "illisible", "introuvable": "introuvable sur la page"}
JAMAIS_PUBLIER = "cliquer « Annuler », jamais « Publier maintenant »"


def etat_verification(texte):
    t = " ".join((texte or "").replace("’", "'").split())
    if not t:
        return "illisible"
    m = re.search(r"V[ée]rification de contenu|V[ée]rifications\b", t)
    section = t[m.start():] if m else t
    if m and re.search(r"Une erreur est survenue", section, re.I):
        return "erreur"
    if re.search(r"V[ée]rification en cours", section, re.I):
        return "en_cours"
    if not m:
        return "absente"
    return "ok" if re.search(r"Aucun probl[èe]me constat[ée]", section, re.I) else "inconnu"


def attendre_verification(t, texte_ecran=""):
    vue = False

    def lire():
        nonlocal vue
        try:
            etat = etat_verification(t.texte_page())
        except (RuntimeError, subprocess.TimeoutExpired) as e:
            t.note(f"vérification de contenu : page non relue ({str(e)[:120]})")
            return "illisible"
        vue = vue or etat not in ("absente", "illisible")
        return etat

    etat, reessais = lire(), 0
    if etat in ("absente", "illisible"):
        ecran = etat_verification(texte_ecran)
        if ecran not in ("absente", "illisible"):
            etat = ecran
    for _ in range(VERIF_CHERCHE):
        if etat != "absente" or vue:
            break
        time.sleep(VERIF_PAS)
        etat = lire()
    if etat == "absente" and not vue:
        t.note("vérification de contenu introuvable sur la page")
        return "introuvable", 0
    if etat in VERIF_PASSEE:
        t.note("vérification de contenu passée")
        return etat, 0
    t.note(f"vérification de contenu {VERIF_LIBELLES[etat]} : attente ({VERIF_LECTURES * VERIF_PAS // 60} min au plus)")
    for _ in range(VERIF_LECTURES):
        if etat == "erreur" and reessais < VERIF_REESSAIS:
            try:
                t.cliquer("Réessayer")
            except (Ecart, RuntimeError, subprocess.TimeoutExpired) as e:
                t.note(f"« Réessayer » non cliqué : {str(e)[:160]}")
                return etat, reessais
            reessais += 1
        time.sleep(VERIF_PAS)
        lu = lire()
        etat = "illisible" if lu == "absente" and not vue else lu
        if etat in VERIF_PASSEE:
            break
    t.note("vérification de contenu " + ("passée" if etat in VERIF_PASSEE else f"toujours {VERIF_LIBELLES[etat]}"))
    return etat, reessais


def alerte_verification(etat, final):
    if etat in VERIF_PASSEE:
        return ""
    return (f"ATTENTION, vérification de contenu TikTok {VERIF_LIBELLES[etat]} : avant de cliquer « {final} », attendre "
            f"« Aucun problème constaté » (« Réessayer » si erreur) ; si « Continuer à publier ? » s'ouvre, {JAMAIS_PUBLIER}. ")


def alerte_dialogue(prep_num):
    if not prep_num:
        return ""
    try:
        r = admin("page", prep_num, ok_codes=(0, 1))
    except (RuntimeError, subprocess.TimeoutExpired):
        return ""
    if r.returncode or not re.search(r"Continuer [àa] publier", json_de(r.stdout).get("dialog") or "", re.I):
        return ""
    return f"dialogue « Continuer à publier ? » ouvert sur la tâche #{prep_num} : {JAMAIS_PUBLIER}"



def compte_de(nom):
    reg = C.Registre(RACINE, collecte.nombre)
    ids = [i for i in reg.candidats("tiktok", nom)]
    if len(ids) != 1:
        sys.exit(f"Compte TikTok « {nom} » : {'inconnu' if not ids else 'ambigu (' + ', '.join(ids) + ')'} dans comptes/comptes.tsv")
    c = reg.par_id[ids[0]]
    if not c.get("profil_agents") or not c.get("identifiant"):
        sys.exit(f"{c['id']} n'a pas de profil_agents ou d'identifiant dans comptes/comptes.tsv")
    return c


def contenu_de(projet, ident):
    pdir = os.path.join(RACINE, projet)
    fiche = storage.keys(collecte.lire_json(os.path.join(pdir, "projet.json")))
    if not isinstance(fiche, dict):
        sys.exit(f"Projet inconnu : {projet}")
    tous = {x["id"]: x for x in collecte.contenus(projet, pdir, fiche)}
    if ident not in tous:
        sys.exit(f"Contenu inconnu dans {projet} : « {ident} ». Exemples : " + ", ".join(sorted(tous)[:8]))
    return tous[ident]


def medias_de(contenu, fichier=None):
    if fichier:
        chemin = os.path.realpath(fichier)
        if not os.path.isfile(chemin):
            sys.exit(f"Fichier introuvable : {fichier}")
        return ("video" if chemin.lower().endswith(".mp4") else "photos"), [chemin]
    rendu = contenu.get("rendu")
    if contenu.get("importe"):
        sys.exit(f"{contenu['id']} est un post importé (déjà en ligne, sans dossier) : rien à publier")
    if not rendu:
        sys.exit(f"{contenu['id']} n'a pas de rendu (rien à importer)")
    chemin = os.path.realpath(os.path.join(RACINE, rendu))
    if chemin.lower().endswith(".mp4"):
        return "video", [chemin]
    images = []
    for d in (os.path.dirname(chemin), os.path.join(os.path.dirname(chemin), "tiktok")):
        images = images or [p for p in glob.glob(os.path.join(d, "*"))
                            if re.fullmatch(r"slide-?\d+\.(jpe?g|png|webp)", os.path.basename(p), re.I)]
    cle_num = lambda p: [int(x) if x.isdigit() else x for x in re.split(r"(\d+)", os.path.basename(p))]
    images = sorted(images, key=cle_num)
    if not 2 <= len(images) <= 35:
        sys.exit(f"Carrousel {contenu['id']} : {len(images)} image(s) slide-N trouvée(s) à côté de {rendu} (2 à 35 attendues)")
    return "photos", [os.path.realpath(p) for p in images]


def profil_occupe(profil):
    import sqlite3
    chemin = os.environ.get("BROWSER_AGENTS_DB") or os.path.join(DATA_JEV, "state.db")
    try:
        con = sqlite3.connect(f"file:{chemin}?mode=ro", uri=True, timeout=5)
        lignes = con.execute("select id, status, updated_at from tasks where identity=? and status in (%s) and updated_at > ?"
                             % ",".join("?" * len(ACTIFS)), (profil, *sorted(ACTIFS), time.time() - 7200)).fetchall()
    except sqlite3.Error as e:
        sys.exit(f"Base de browser-agents illisible ({e}) : impossible de vérifier que le profil {profil} est libre")
    return ", ".join(f"#{i} ({s})" for i, s, _ in lignes) or None


def deja_publie(projet, contenu_id, compte_id):
    d = collecte.collecter()
    return [p for p in d["publications"] if p.get("projet") == projet and p.get("contenu") == contenu_id
            and p.get("compte_id") == compte_id and p.get("etat") != "supprimée"]


def lire_studio(tache, sortie, defiler=0):
    if os.path.exists(sortie):
        os.remove(sortie)
    admin("read", tache, "https://www.tiktok.com/tiktokstudio/content", "--links", "/(video|photo)/", "--link-cards",
          "--text-chars", "20000", "--out", sortie, *(["--scroll", str(defiler)] if defiler else []), timeout=300)
    pages = [json.loads(l) for l in open(sortie, encoding="utf-8") if l.strip().startswith("{")]
    p = next((x for x in pages if x.get("url")), {})
    t = p.get("text") or ""
    pub, brou = re.search(r"\nPublications\s+(\d+)", "\n" + t), re.search(r"\nBrouillons\s+(\d+)", "\n" + t)
    vide = 0 if C.studio_vide(t, p.get("links") or []) else None
    return {"needs": p.get("needs"), "publications": int(pub.group(1)) if pub else vide,
            "brouillons": int(brou.group(1)) if brou else vide, "cartes": p.get("links") or [], "texte": t}


def heure_affichee(chemin, maintenant):
    cands, cd = [], None
    if chemin:
        im, lignes = ocr(chemin)
        cd = champ_date(lignes)
        seule = heure_case(im, cd) if cd and cd[0] != cd[1] else None
        cands += [seule] if seule else []
        for l in lignes:
            for m in l["mots"]:
                t = m["t"].strip(".,v")
                if re.fullmatch(r"\d{1,2}:\d\d", t) and t.zfill(5) not in cands:
                    cands.append(t.zfill(5))
    base = maintenant + timedelta(minutes=15)
    base += timedelta(minutes=(-base.minute) % 5, seconds=-base.second)
    for k in (0, 5, -5, 10):
        h = (base + timedelta(minutes=k)).strftime("%H:%M")
        if h not in cands:
            cands.append(h)
    return cands, (cd[:2] if cd else None)


MOIS_COMPLETS = ["janvier", "février", "mars", "avril", "mai", "juin", "juillet", "août", "septembre", "octobre",
                 "novembre", "décembre"]
MAX_MOIS = 3


def lire_mois(texte):
    import difflib
    import unicodedata
    plat = lambda x: "".join(c for c in unicodedata.normalize("NFD", x.lower()) if not unicodedata.combining(c))
    m = re.search(r"([A-Za-zÀ-ÿ]{3,10})\s*[/|1l]?\s*[/|]\s*(20\d\d)", texte or "")
    if not m:
        return None
    proche = difflib.get_close_matches(plat(m.group(1)), [plat(x) for x in MOIS_COMPLETS], n=1, cutoff=0.7)
    return (int(m.group(2)), [plat(x) for x in MOIS_COMPLETS].index(proche[0]) + 1) if proche else None


def mois_a_avancer(affiche, cible):
    return (cible[0] - affiche[0]) * 12 + cible[1] - affiche[1]


def mois_de_ecran(chemin):
    _, lignes = ocr(chemin)
    for l in lignes:
        mois = lire_mois(l["texte"])
        if mois:
            return mois
    return None


SEL_MOIS_SUIVANT = ".month-header-wrapper .arrow:last-child"


def selecteur_jour(quand):
    rang = (date(quand.year, quand.month, 1).weekday() + 1) % 7 + quand.day - 1
    return f".calendar-wrapper > div:nth-child({3 + rang // 7}) .day-span-container:nth-child({1 + rang % 7}) .day.valid"


def regler_date(t, quand, vue):
    date_vue, texte = vue or (None, None)
    if date_vue == quand.strftime("%Y-%m-%d"):
        return
    if not date_vue:
        raise Ecart("date de « Quand publier » illisible sur l'écran : impossible d'ouvrir le calendrier")
    t.cliquer(texte)
    vu = t.dernier
    jv = date.fromisoformat(date_vue)
    cible = (quand.year, quand.month)
    affiche = mois_de_ecran(vu)
    if affiche is None and cible == (jv.year, jv.month):
        t.cliquer(str(quand.day), near="27" if quand.day == 28 else "28")
        return
    if affiche is None:
        raise Ecart(f"mois du calendrier illisible sur la capture {vu} : impossible d'aller au {quand:%m/%Y}")
    if affiche != (jv.year, jv.month):
        raise Ecart(f"le calendrier s'ouvre sur {affiche[1]:02d}/{affiche[0]} alors que la date proposée est {date_vue} ({vu})")
    n = mois_a_avancer(affiche, cible)
    if not 0 <= n <= MAX_MOIS:
        raise Ecart(f"le {quand:%d/%m/%Y} est à {n} mois du calendrier ouvert ({date_vue}) : 0 à {MAX_MOIS} gérés (capture : {vu})")
    for _ in range(n):
        attendu = (affiche[0] + affiche[1] // 12, affiche[1] % 12 + 1)
        capture = t.cliquer_css(SEL_MOIS_SUIVANT, "mois suivant")
        affiche = mois_de_ecran(capture) if capture else None
        if affiche != attendu:
            raise Ecart(f"après « mois suivant », le calendrier montre {affiche} au lieu de {attendu} (capture : {capture})")
    t.cliquer_css(selecteur_jour(quand), f"jour {quand.day}")


def regler_heure(t, quand, affichees):
    ouvert = False
    for h in affichees:
        try:
            t.cliquer(h)
            ouvert = True
            break
        except Ecart:
            continue
    if not ouvert:
        raise Ecart(f"heure proposée par Studio introuvable (essayé : {', '.join(affichees)})")
    hh, mm = quand.strftime("%H"), quand.strftime("%M")
    t.cliquer(hh, near="13")
    t.cliquer(mm, near="55")


def ecrire_meta(brut, meta):
    with open(os.path.join(brut, "meta.json"), "w", encoding="utf-8") as f:
        json.dump(meta, f, ensure_ascii=False, indent=1)


def preparer(a):
    compte = compte_de(a.compte)
    handle = compte["identifiant"].lstrip("@")
    contenu = contenu_de(a.projet, a.contenu)
    dossier = os.path.join(RACINE, contenu["dossier"])
    legende, titre, source_txt, source = demande_de(dossier, a.legende)
    if not legende:
        sys.exit(f"Aucune légende pour {a.projet}/{a.contenu} : ni legende.txt ni bloc « Description » dans la section "
                 f"Publication d'un script.md dans {os.path.relpath(dossier, RACINE)}/ (ou --legende fichier). "
                 "Rien n'est préparé : la légende vient du dossier du contenu, jamais écrite ici.")
    if len(legende) > 4000:
        sys.exit(f"Légende de {len(legende)} caractères : TikTok en accepte 4000")
    refus_cta = posting.refusal(compte, dossier, legende)
    if refus_cta:
        sys.exit(f"{a.projet}/{a.contenu} sur {compte['id']} : {refus_cta}. Rien n'est préparé.")
    divulgation, ia = reglages_de(source_txt, a.divulgation, a.ia)
    maintenant = datetime.now()
    quand = None
    if not a.maintenant:
        jour, heure = collecte.date_heure(a.quand)
        if not jour or not heure or a.quand.strip() != f"{jour} {heure}":
            sys.exit(f"--quand « {a.quand} » : attendu AAAA-MM-JJ HH:MM")
        quand = datetime.fromisoformat(f"{jour} {heure}")
        if not (maintenant + MIN_AVANCE <= quand <= maintenant + MAX_AVANCE):
            sys.exit(f"--quand {a.quand} : entre {maintenant + MIN_AVANCE:%Y-%m-%d %H:%M} et {maintenant + MAX_AVANCE:%Y-%m-%d %H:%M}")
        if quand.minute % PAS_MINUTES:
            sys.exit(f"--quand {a.quand} : la roue des minutes de Studio va de {PAS_MINUTES} en {PAS_MINUTES}")
    quand_txt = "tout de suite (clic « Publier » à faire par vous)" if quand is None else f"le {quand:%d/%m/%Y à %H:%M}"
    sorte, medias = medias_de(contenu, a.fichier)
    if sorte == "video" and a.son:
        sys.exit("--son ne s'applique qu'à un carrousel : sur Studio web, une vidéo n'a pas « Ajouter un son ». "
                 "Mets la musique dans le MP4 (licence libre), puis relance sans --son.")
    if not a.essai:
        deja = deja_publie(a.projet, a.contenu, compte["id"])
        if deja:
            sys.exit(f"{a.projet}/{a.contenu} a déjà une mise en ligne sur {compte['id']} ("
                     + ", ".join(f"{p['etat']} {p.get('date_pub') or ''} {p.get('heure_pub') or ''}".strip() for p in deja)
                     + ") : rien n'est préparé (--essai pour un test sans suite)")
    occupe = profil_occupe(compte["profil_agents"])
    if occupe:
        sys.exit(f"Le profil browser-agents {compte['profil_agents']} a déjà une tâche en cours ({occupe}) : une seule à la fois")

    print(f"{a.projet}/{a.contenu} → @{handle} (profil {compte['profil_agents']}), {quand_txt}")
    print(f"  {sorte} : " + ", ".join(os.path.relpath(m, RACINE) if m.startswith(RACINE) else m for m in medias))
    print(f"  légende ({len(legende)} car.) depuis {os.path.relpath(source, RACINE) if source.startswith(RACINE) else source}"
          + (f", titre « {titre} »" if sorte == "photos" and titre else ""))
    print(f"  divulgation : {divulgation} ; étiquette IA : {'oui' if ia else 'non'}")

    nom_titre = contenu.get("titre") or a.contenu
    final = "Publier" if quand is None else "Programmer"
    but = (("[test] " if a.essai else "") + (f"Publier tout de suite sur TikTok (@{handle}) « {nom_titre} »" if quand is None else
                                             f"Programmer sur TikTok (@{handle}) « {nom_titre} » pour le {quand:%d/%m/%Y à %H:%M}")
           + ", avec sa légende" + (f" et le son « {a.son} »" if a.son else "") + (" et « Divulguer le contenu »" if divulgation != "aucune" else "")
           + (" et l'étiquette IA" if ia else "") + f" ; le clic final « {final} » reste à vous (tiktok_prepare.py)")
    num = admin("task", "add", compte["profil_agents"], but, "--sites", "tiktok.com", "--egress", "home",
                *(["--quiet"] if a.essai or os.environ.get("PUBLIER_SANS_NOTIF")
                  or "1" in (os.environ.get("BOARD_ATTENDED"), os.environ.get("CLAUDE_CODE_SESSION_ATTENDED")) else [])).stdout.strip().splitlines()[-1].strip()
    print(f"  tâche browser-agents #{num}" + (" (essai, sans notification)" if a.essai else ""))
    if a.essai:
        brut = tempfile.mkdtemp(prefix=f"publier-{compte['id']}-t{num}-")
    else:
        brut = os.path.join(RACINE, "comptes", "releves-bruts", compte["id"], f"{maintenant:%Y-%m-%d}-t{num}-publication")
        os.makedirs(brut, exist_ok=True)
    meta = {"projet": a.projet, "contenu": a.contenu, "compte": compte["id"], "profil_agents": compte["profil_agents"],
            "handle": handle, "quand": quand.strftime("%Y-%m-%d %H:%M") if quand else "maintenant", "son": a.son, "tache": num, "essai": a.essai,
            "debut": maintenant.strftime("%Y-%m-%d %H:%M:%S"), "sorte": sorte, "medias": medias, "legende": legende,
            "titre": titre, "source_legende": source, "divulgation": divulgation, "ia": ia}
    ecrire_meta(brut, meta)
    journal = []
    t = Tache(num, brut, journal)
    try:
        return _preparer_et_noter(t, a, meta, brut, quand, handle, sorte, medias, legende, titre, divulgation, ia)
    finally:
        if a.essai:
            shutil.rmtree(os.path.join(DATA_JEV, "files", num), ignore_errors=True)


def _preparer_et_noter(t, a, meta, brut, quand, handle, sorte, medias, legende, titre, divulgation, ia):
    num, journal = t.num, t.journal
    try:
        code = _preparer(t, a, meta, brut, quand, handle, sorte, medias, legende, titre, divulgation, ia)
    except Coupure as e:
        print(f"COUPURE INTERNET : {e} ; tâche #{num} laissée telle quelle")
        return EXIT_OFFLINE
    except Humain as e:
        print(f"  {e}")
        meta.update(journal=journal, fin="humain")
        ecrire_meta(brut, meta)
        return 3
    except Exception as e:
        msg = f"Préparation arrêtée : {e if isinstance(e, (Ecart, Refus, RuntimeError)) else f'{type(e).__name__} {e}'}"
        print("  " + msg)
        meta.update(journal=journal, fin="echec", erreur=str(e))
        ecrire_meta(brut, meta)
        try:
            if a.essai:
                admin("task", "result", num, "essai : " + msg[:500])
                admin("task", "set", num, "termine")
            else:
                admin("task", "set", num, "echec", "--detail", msg[:500])
        except (RuntimeError, Coupure):
            pass
        print(f"  pages et captures : {brut}")
        return 1
    meta["journal"] = journal
    ecrire_meta(brut, meta)
    print(f"  pages et captures : {brut}")
    return code


def sur_page_import(url):
    return "tiktokstudio/upload" in (url or "")


def ouvrir_import(t, clics=4, lectures=4):
    url = None
    for k in range(clics):
        t.cliquer("Importer", essais=3, premier_si_plusieurs=True)
        for _ in range(lectures):
            time.sleep(2)
            url = t.page().get("url")
            if sur_page_import(url):
                return
        t.note(f"« Importer » n'a pas ouvert la page d'import (adresse : {url}), nouveau clic ({k + 1}/{clics})")
    raise Ecart(f"« Importer » n'ouvre pas la page d'import après {clics} clics (adresse : {url})")


def _preparer(t, a, meta, brut, quand, handle, sorte, medias, legende, titre, divulgation, ia):
    num = t.num
    quand = vers_studio(quand)
    if quand is not None:
        meta["quand_studio"] = quand.strftime("%Y-%m-%d %H:%M")
        meta["fuseau_studio"] = str(fuseau_studio())
    avant = lire_studio(num, os.path.join(brut, "studio-avant.jsonl"))
    if avant["needs"]:
        raise Humain(f"TikTok Studio demande {avant['needs']} sur le profil {meta['profil_agents']} : tâche #{num} passée à l'humain")
    meta["studio_avant"] = {k: avant[k] for k in ("publications", "brouillons")}
    t.note(f"Studio avant : {avant['publications']} publications, {avant['brouillons']} brouillons")

    noms = []
    dest = os.path.join(DATA_JEV, "files", num)
    os.makedirs(dest, exist_ok=True)
    for i, m in enumerate(medias, 1):
        base = re.sub(r"[^\w.-]", "-", os.path.basename(m))
        nom = base if NOM_FICHIER.match(base) else f"media-{i:02d}{os.path.splitext(m)[1].lower()}"
        cible = os.path.join(dest, nom)
        if os.path.lexists(cible):
            os.remove(cible)
        shutil.copyfile(m, cible)
        noms.append(nom)

    out = json_de(admin("jev", num, f"https://www.tiktok.com/@{handle}",
                        "La page du profil est affichée : tu as fini, ne clique sur rien. OU si une connexion, un captcha "
                        "ou un code apparaît : arrête-toi et dis-le.", "--keep", "--budget", "60", timeout=600).stdout)
    if out.get("needs"):
        raise Humain(f"la page demande {out['needs']} (profil {meta['profil_agents']}) : tâche #{num} passée à l'humain par browser-agents")
    t.note(f"profil @{handle} ouvert ({out.get('status')})")
    ouvrir_import(t)

    if sorte == "photos":
        menu, voisin = "Photos", "Vidéos"
        try:
            t.cliquer(menu, near=voisin)
        except Ecart:
            t.cliquer(menu, essais=3)
        time.sleep(3)
        for k in range(2):
            if "tab=video" not in (t.page().get("url") or ""):
                break
            if k:
                raise Ecart("l'onglet « Photos » de la page d'import ne s'ouvre pas (adresse encore en tab=video)")
            t.cliquer(menu, near=voisin, essais=3)
            time.sleep(3)
    for k in range(6):
        try:
            t.deposer(noms)
            break
        except Ecart:
            if k == 5:
                raise
            if k and sorte == "video" and not sur_page_import(t.page().get("url")):
                ouvrir_import(t)
            time.sleep(4)
    importer_fini(t)

    if a.son:
        ajouter_son(t, a.son)

    if sorte == "photos" and titre:
        t.taper(titre, champ="Ajoute un titre accrocheur")
    for essai in range(3):
        t.taper(legende, remplacer=True)
        time.sleep(3)
        p = t.page()
        meta["page_apres_legende"] = p
        try:
            verifier_legende(p, legende)
            break
        except Ecart:
            if essai == 2:
                raise
            t.note(f"légende incomplète dans le champ, nouvelle saisie ({essai + 1}/2)")
            time.sleep(4)
    t.note("légende relue dans le champ : identique (espaces et retours à la ligne mis à part)")

    try:
        t.cliquer("Afficher plus")
    except Ecart:
        pass
    if quand is None:
        try:
            t.choisir("Maintenant")
        except Ecart as e:
            t.note(f"« Maintenant » non cliqué ({str(e)[:120]}), coché par défaut : vérifié à la relecture")
    else:
        vu = t.choisir("Programmer")
        vu = t.autoriser_programmation() or vu
        affichees, date_vue = heure_affichee(vu, datetime.now(fuseau_studio()))
        regler_date(t, quand, date_vue)
        t.cliquer("Qui peut voir cette publication")
        affichees2, _ = heure_affichee(t.dernier, datetime.now(fuseau_studio()))
        regler_heure(t, quand, affichees2 + [h for h in affichees if h not in affichees2])
        t.cliquer("Qui peut voir cette publication")

    if divulgation != "aucune":
        t.cliquer("Divulguer le contenu de la publication")
        t.cliquer("Ta marque" if divulgation == "ta-marque" else "Contenu de marque")
    if ia:
        t.cliquer("Contenu généré par IA")
        d = t.page().get("dialog") or ""
        if re.search(r"\bActiver\b", d):
            t.cliquer("Activer")

    t.cliquer("Qui peut voir cette publication")
    ecran = lire_ecran(t.dernier)
    meta["ecran"] = ecran
    p = t.page()
    meta["page_finale"] = p
    ecarts, ecrans = [], {}
    for nom, label in (("B", "Afficher moins"), ("C", "Afficher plus"), ("D", "Afficher moins")):
        try:
            cap = t.cliquer(label)
        except Ecart as e:
            ecarts.append(f"« {label} » introuvable pour relire la fin du formulaire ({e})")
            break
        ecrans[nom] = dict(lire_ecran(cap), bouton=bouton_final(cap) if nom != "C" else None)
    meta["ecrans"] = {k: {x: y for x, y in v.items() if x != "texte"} for k, v in ecrans.items()}
    if "C" in ecrans:
        c = ecrans["C"]
        for k in ("divulgation_interrupteur", "ia"):
            if c.get(k) is not None and ecran.get(k) is not None and c[k] != ecran[k]:
                ecarts.append(f"{k} lu « {ecran[k]} » puis « {c[k]} » après avoir redéplié les réglages")
            elif c.get(k) is not None:
                ecran[k] = c[k]
        cases = dict(ecran.get("divulgation_cases") or {})
        for k, v in (c.get("divulgation_cases") or {}).items():
            if k in cases and cases[k] != v:
                ecarts.append(f"case {k} lue « {cases[k]} » puis « {v} » après avoir redéplié les réglages")
            cases[k] = v
        if cases:
            ecran["divulgation_cases"] = cases
    ecarts = comparer(ecran, quand, divulgation, ia) + ecarts
    bouton = (ecrans.get("D") or ecrans.get("B") or {}).get("bouton")
    meta["bouton_final"] = bouton
    final = "Publier" if quand is None else "Programmer"
    for nom in ("B", "D"):
        if nom in ecrans:
            if ecrans[nom]["bouton"] != final:
                ecarts.append(f"bouton du bas (écran {nom}) : {ecrans[nom]['bouton'] or 'pas à l’écran'} au lieu de « {final} »")
            for k in ("option", "date", "heure", "visibilite"):
                if ecrans[nom].get(k) != ecran.get(k):
                    ecarts.append(f"{k} relu « {ecrans[nom].get(k)} » sur l'écran replié {nom}, « {ecran.get(k)} » avant")
    p = t.page()
    meta["page_finale"] = p
    try:
        verifier_legende(p, legende)
    except Ecart as e:
        ecarts.append(str(e))
    if p.get("dialog"):
        ecarts.append(f"un dialogue reste ouvert : « {p['dialog'][:200]} »")
    resume = (("publication immédiate (« Maintenant » coché)" if quand is None else f"programmé le {ecran.get('date')} à {ecran.get('heure')}")
              + f", « {ecran.get('visibilite')} »" + (f", son « {a.son} »" if a.son else "")
              + (f", divulgation « {'Ta marque' if divulgation == 'ta-marque' else 'Contenu de marque'} »" if divulgation != "aucune" else "")
              + (", étiquette « Contenu généré par IA »" if ia else "") + f", légende de {len(legende)} caractères")
    print("  écran relu :")
    for k in ("option", "date", "heure", "visibilite", "divulgation_interrupteur", "divulgation_cases", "ia"):
        if k in ecran:
            print(f"    {k} : {ecran[k]}")
    print(f"    bouton du bas : {bouton or 'non relu'}")
    print(f"    légende : {'identique, espaces et retours à la ligne mis à part' if not any('légende' in e for e in ecarts) else 'écart'} "
          f"({len(legende)} caractères)")
    print(f"    captures : {ecran['capture']}" + "".join(f" ; {v['capture']}" for v in ecrans.values()))
    meta["ecarts"] = ecarts
    if ecarts:
        raise Ecart("écart avec la demande : " + " ; ".join(ecarts))

    if a.essai:
        meta["fin"] = "essai conforme"
        admin("task", "result", num, f"essai conforme, abandonné sans clic final : {resume}")
        admin("task", "set", num, "termine")
        t.note("essai : formulaire conforme, tâche close sans clic final (le navigateur de la tâche part avec le formulaire)")
        propre = controle_brouillons(meta, brut, avant)
        meta["fin"] = "essai conforme" if propre else "essai : Studio a changé ou illisible"
        return 0 if propre else 1
    etat, reessais = attendre_verification(t, (ecrans.get("D") or {}).get("texte", ""))
    meta["verification_contenu"] = {"etat": etat, "reessais": reessais}
    if reessais or etat not in VERIF_PASSEE:
        p = t.page()
        meta["page_finale"] = p
        verifier_legende(p, legende)
        if p.get("dialog"):
            raise Ecart(f"un dialogue est ouvert après la vérification de contenu : « {p['dialog'][:200]} »")
    detail = (alerte_verification(etat, final)
              + f"Prêt sur TikTok Studio (@{handle}) : {'vidéo' if sorte == 'video' else f'carrousel de {len(medias)} images'} "
              f"« {meta['contenu']} », {resume} (relu à l'écran"
              + ("; divulgation et étiquette IA sous « Afficher plus »" if divulgation != "aucune" or ia else "") + "). "
              + f"Reste à toi : cliquer « {final} » en bas. "
              + (f"Ensuite : python3 -I tableau/tiktok_prepare.py --verifier {meta['projet']} {meta['contenu']} --compte {meta['compte']}"
                 if quand is not None else "Ensuite : la ligne « publiée » du registre (ledger.py publication, avec le lien du post)."))
    admin("task", "set", num, "a_valider", "--click", final, "--detail", detail)
    meta["fin"] = "a_valider"
    print(f"  tâche #{num} en a_valider : {detail}")
    return 0


def ajouter_son(t, son):
    recherche, artiste = son, None
    if " | " in son:
        son, artiste = (x.strip() for x in son.split(" | ", 1))
        recherche = f"{son} {artiste}"
    t.cliquer("Ajouter un son", essais=3)
    time.sleep(2)
    t.taper(recherche, champ="Rechercher des sons")
    time.sleep(4)
    try:
        t.cliquer(recherche.lower())
    except Ecart:
        pass
    time.sleep(4)
    cap = t.cliquer("Use", near=artiste or son, essais=2, attente=3)
    time.sleep(2)
    _, lignes = ocr(cap) if cap else (None, [])
    lu = bloc_son(cap, lignes)
    if lu:
        ecart = ecart_son(lu, son, artiste)
        if ecart:
            raise Ecart(f"{ecart} (capture : {cap})")
        t.note(f"son « {lu['titre']} » de {lu['artiste']} relu dans le formulaire")
        return
    import difflib
    cible = norm(son).lower()
    proche = lambda t: cible in norm(t).lower() or difflib.SequenceMatcher(None, cible, norm(t).lower()).ratio() >= 0.8
    if not any(proche(l["texte"]) for l in lignes):
        raise Ecart(f"son « {son} » pas relu dans le formulaire après « Use » (capture : {cap})")
    t.note(f"son « {son} » relu dans le formulaire (bloc « Son » illisible : page entière)")


def _plat(s):
    return re.sub(r"[^0-9a-z]+", " ", unicodedata.normalize("NFKD", s or "").encode("ascii", "ignore").decode().lower()).strip()


def _debut_proche(cible, lu, seuil=0.85):
    import difflib
    c, mots = _plat(cible).split(), _plat(lu).split()
    if not c or len(mots) < len(c):
        return False
    debut = " ".join(mots[:len(c)])
    return debut == " ".join(c) or difflib.SequenceMatcher(None, " ".join(c), debut).ratio() >= seuil


def bloc_son(cap, lignes):
    if not cap:
        return None
    from PIL import Image
    im = Image.open(cap).convert("L")
    boutons = [m for l in lignes for m in l["mots"] if re.fullmatch(r"\W{0,2}Remplacer\W{0,2}", m["t"])]
    for b in sorted(boutons, key=lambda m: m["y"]):
        zone = im.crop((max(0, b["x"] - 235), max(0, b["y"] - 30), max(1, b["x"] - 50), b["y"] + 32))
        zone = zone.resize((zone.width * 3, zone.height * 3), Image.LANCZOS)
        with tempfile.NamedTemporaryFile(suffix=".png") as f:
            zone.save(f.name)
            texte = subprocess.run(["tesseract", f.name, "-", "-l", "eng+fra", "--psm", "6"], capture_output=True, text=True,
                                   timeout=60).stdout
        rows = [norm(x) for x in texte.splitlines() if norm(x)]
        for i, row in enumerate(rows):
            m = re.match(r"^\d{1,2}\s*[:.]\s*\d{2}\s*\S?\s+(.+)$", row)
            if m and i:
                return {"titre": rows[i - 1], "artiste": m.group(1), "brut": rows}
    return None


def ecart_son(lu, titre, artiste=None):
    if not _debut_proche(titre, lu["titre"]):
        return f"son « {titre} » pas posé : le bloc « Son » affiche « {lu['titre']} » de {lu['artiste']}"
    if artiste and not _debut_proche(artiste, lu["artiste"]) and f" {_plat(artiste)} " not in f" {_plat(lu['artiste'])} ":
        return (f"son « {titre} » de {artiste} pas posé : le bloc « Son » affiche « {lu['titre']} » de {lu['artiste']} "
                "(même titre, autre artiste)")
    return None


def importer_fini(t, delai=900):
    fin = time.time() + delai
    while time.time() < fin:
        p = t.page()
        d = (p.get("dialog") or "").strip()
        if d:
            if re.search(r"J'ai compris", d):
                t.cliquer("J'ai compris")
                continue
            if re.search(r"Activer les vérifications automatiques du contenu", d):
                t.cliquer("Activer")
                continue
            raise Ecart(f"dialogue inattendu après l'import : « {d[:300]} »")
        cap = t.capture_sans_clic()
        if not cap:
            time.sleep(5)
            continue
        _, lignes = ocr(cap)
        texte = (p.get("text") or "") + "\n" + "\n".join(l["texte"] for l in lignes)
        if re.search(r"\d+(?:[.,]\d+)?\s*[KMG]B\s*/\s*\d|restante|Importation en cours|Téléversement", texte, re.I):
            time.sleep(5)
            continue
        if re.search(r"Description|Import[ée]\s*[（(]\s*\d|Remplacer", texte):
            t.note("import terminé")
            return
        time.sleep(5)
    raise Ecart(f"import pas terminé après {delai // 60} min")


def verifier_legende(p, legende):
    champ = (p.get("field") or {}).get("text") or ""
    if norm(champ) == norm(legende):
        return
    if p.get("typed_present"):
        surplus = norm(champ).replace(norm(legende), "").strip()
        raise Ecart(f"la légende est dans le champ, avec en plus : « {surplus[:120]} »")
    raise Ecart(f"légende absente ou modifiée dans le champ (lu : « {champ[:160]} »)")


def controle_brouillons(meta, brut, avant):
    num = admin("task", "add", meta["profil_agents"], f"[test] contrôle après essai de publication #{meta['tache']} : brouillons "
                "dans TikTok Studio", "--sites", "tiktok.com", "--egress", "home", "--quiet").stdout.strip().splitlines()[-1]
    try:
        apres = lire_studio(num, os.path.join(brut, "studio-apres.jsonl"))
        meta["studio_apres"] = {k: apres[k] for k in ("publications", "brouillons")}
        print(f"  Studio avant : {avant['publications']} publications, {avant['brouillons']} brouillons ; après (tâche #{num}) : "
              f"{apres['publications']} publications, {apres['brouillons']} brouillons")
        admin("task", "result", num, f"essai #{meta['tache']} : {apres['publications']} publications, {apres['brouillons']} brouillons")
    finally:
        admin("task", "set", num, "termine")
    lus = all(isinstance(x[k], int) for x in (avant, apres) for k in ("publications", "brouillons"))
    if lus and avant["publications"] and not apres["publications"]:
        lus = False
    if not lus:
        print("  ÉCART : nombres de Studio illisibles avant ou après l'essai, rien ne prouve qu'il n'a rien laissé")
        return False
    if apres["publications"] > avant["publications"] or apres["brouillons"] > avant["brouillons"]:
        print("  ÉCART : Studio compte plus de publications ou de brouillons qu'avant l'essai : à regarder tout de suite")
        return False
    return True



DATE_STUDIO = re.compile(r"(\d{1,2})\s+(" + "|".join(MOIS) + r")\.?(?:\s+(\d{4}))?,?\s+(\d{1,2}):(\d\d)", re.I)


def date_studio(ligne, lu_le):
    m = DATE_STUDIO.fullmatch((ligne or "").strip())
    if not m:
        return None
    mois = [x.lower() for x in MOIS].index(m.group(2).lower()) + 1
    ans = [int(m.group(3))] if m.group(3) else [lu_le.year - 1, lu_le.year, lu_le.year + 1]
    cands = []
    for an in ans:
        try:
            cands.append(datetime(an, mois, int(m.group(1)), int(m.group(4)), int(m.group(5))))
        except ValueError:
            pass
    return min(cands, key=lambda d: abs(d - lu_le)) if cands else None


def analyser_studio(cartes, texte, legende, quand, lu_le):
    debut = norm(legende)[:60]
    if len(debut) < 20:
        return {"erreur": f"légende trop courte pour reconnaître le post sans doute ({len(debut)} caractères)"}
    lignes = (texte or "").split("\n")
    idx = [i for i, l in enumerate(lignes) if norm(l).startswith(debut)]
    urls = sorted({c.get("u") for c in cartes if c.get("u") and norm(c.get("c") or c.get("t") or "").startswith(debut)})
    if not idx and not urls:
        return None
    if len(idx) > 1 or len(urls) > 1:
        return {"erreur": f"{max(len(idx), len(urls))} posts commencent par cette légende dans Studio : impossible de choisir"}
    d = None
    if idx:
        for l in lignes[idx[0] + 1: idx[0] + 4]:
            d = date_studio(l, lu_le)
            if d:
                break
    ok = d == quand
    return {"url": urls[0] if urls else None, "texte": "\n".join(lignes[idx[0]: idx[0] + 4]) if idx else "",
            "date_vue": d.strftime("%Y-%m-%d %H:%M") if d else None, "programme": bool(ok and d > lu_le), "a_l_heure": ok}


def verifier(a):
    compte = compte_de(a.compte)
    contenu = contenu_de(a.projet, a.contenu)
    dossier = os.path.join(RACINE, contenu["dossier"])
    preps = sorted(glob.glob(os.path.join(RACINE, "comptes", "releves-bruts", compte["id"], "*-publication", "meta.json")),
                   key=os.path.getmtime)
    prep = None
    for f in reversed(preps):
        m = json.load(open(f, encoding="utf-8"))
        if m.get("projet") == a.projet and m.get("contenu") == a.contenu and m.get("fin") == "a_valider":
            prep = m
            break
    legende = (prep or {}).get("legende") or demande_de(dossier, a.legende)[0]
    q = a.quand or (prep or {}).get("quand")
    if not legende or not q:
        sys.exit("Rien à vérifier : aucune préparation archivée pour ce contenu (donner --quand et une légende)")
    if q == "maintenant":
        sys.exit("Préparation « --maintenant » : rien de programmé à vérifier ; la ligne « publiée » s'écrit avec ledger.py publication")
    quand = datetime.fromisoformat(q)
    occupe = profil_occupe(compte["profil_agents"])
    if occupe:
        sys.exit(f"Le profil browser-agents {compte['profil_agents']} a déjà une tâche en cours ({occupe}) : une seule à la fois")
    handle = compte["identifiant"].lstrip("@")
    num = admin("task", "add", compte["profil_agents"], ("[test] " if a.essai else "") + f"[contrôle] Vérifier dans TikTok Studio "
                f"(@{handle}) que « {contenu.get('titre') or a.contenu} » est programmé le {quand:%d/%m/%Y à %H:%M} "
                "(tiktok_prepare.py --verify)", "--sites", "tiktok.com", "--egress", "home", "--quiet"
                ).stdout.strip().splitlines()[-1].strip()
    lu_le = datetime.now()
    brut = tempfile.mkdtemp(prefix=f"verifier-{compte['id']}-t{num}-") if a.essai else \
        os.path.join(RACINE, "comptes", "releves-bruts", compte["id"], f"{lu_le:%Y-%m-%d}-t{num}-verification")
    os.makedirs(brut, exist_ok=True)
    print(f"Vérification de {a.projet}/{a.contenu} sur @{handle} (prévu le {quand:%d/%m/%Y à %H:%M}) : tâche browser-agents #{num}")
    meta = {"projet": a.projet, "contenu": a.contenu, "compte": compte["id"], "quand": q, "tache": num,
            "preparation": (prep or {}).get("tache"), "lu_le": lu_le.strftime("%Y-%m-%d %H:%M:%S")}
    resultat = "vérification interrompue"
    try:
        code, resultat = _verifier(a, compte, quand, legende, num, brut, lu_le, meta)
        return code
    except Coupure as e:
        print(f"COUPURE INTERNET : {e} ; tâche #{num} laissée telle quelle")
        resultat = None
        return EXIT_OFFLINE
    except Exception as e:
        resultat = f"erreur : {type(e).__name__} {e}"
        print("  " + resultat)
        return 1
    finally:
        ecrire_meta(brut, dict(meta, fin=resultat))
        if resultat is not None:
            try:
                admin("task", "result", num, resultat[:900])
                admin("task", "set", num, "termine")
            except (RuntimeError, Coupure, subprocess.TimeoutExpired):
                pass
        if resultat and resultat.startswith(("programmée", "l'heure prévue est passée")) and not a.essai:
            fermer_preparation((prep or {}).get("tache"), num, resultat)


def fermer_preparation(prep_num, num, resultat):
    if not prep_num:
        return
    try:
        t = json.loads(admin("task", "show", str(prep_num)).stdout.split("\n}\n")[0] + "\n}")
        if t.get("status") == "a_valider":
            admin("task", "result", str(prep_num), f"{resultat[:800]} (relu par la tâche #{num})")
            admin("task", "set", str(prep_num), "termine")
            print(f"  tâche de préparation #{prep_num} close (programmation relue)")
    except (RuntimeError, Coupure, subprocess.TimeoutExpired, ValueError) as e:
        print(f"  tâche de préparation #{prep_num} laissée telle quelle : {e}")


def _verifier(a, compte, quand, legende, num, brut, lu_le, meta):
    dialogue = alerte_dialogue(meta.get("preparation"))
    st = lire_studio(num, os.path.join(brut, "studio.jsonl"))
    if st["needs"]:
        print(f"  TikTok Studio demande {st['needs']} : tâche #{num} laissée à l'humain (browser-agents l'a passée en {st['needs']})")
        return 3, None
    if st["publications"] is None:
        print("  liste de Studio illisible (pas de « Publications N ») : rien n'est écrit")
        return 1, "liste de Studio illisible : rien n'est écrit"
    quand_paris, fz = quand, fuseau_studio()
    quand, lu_le = vers_studio(quand, fz), vers_studio(lu_le, fz)
    res = analyser_studio(st["cartes"], st["texte"], legende, quand, lu_le)
    if not res and len(st["cartes"]) >= 8:
        st2 = lire_studio(num, os.path.join(brut, "studio-defile.jsonl"), defiler=8)
        res2 = analyser_studio(st2["cartes"], st2["texte"], legende, quand, lu_le) if not st2["needs"] else None
        if res2:
            st, res = st2, res2
    meta["resultat"] = res
    if not res:
        msg = f"aucune publication de Studio ne commence par la légende ({len(st['cartes'])} cartes lues) : pas encore programmé"
        msg = f"{dialogue} ; {msg}" if dialogue else msg
        print("  " + msg + " ; rien n'est écrit")
        return 2, msg
    if res.get("erreur"):
        print(f"  {res['erreur']} ; rien n'est écrit")
        return 1, res["erreur"]
    res["date_vue_studio"], res["date_vue"] = res.get("date_vue"), de_studio(res.get("date_vue"), fz)
    print(f"  carte trouvée : {res['url']} ; date affichée {res['date_vue_studio']} dans Studio ({fz}), "
          f"soit {res['date_vue']} à Paris (lu le {lu_le:%d/%m à %H:%M} heure de Studio)")
    if not res["url"]:
        msg = f"la ligne du post est dans Studio ({res['date_vue']}) mais pas son lien : rien n'est écrit"
        print("  " + msg)
        return 1, msg
    if not res["a_l_heure"]:
        msg = (f"écart : Studio montre {res['date_vue'] or 'une date illisible'} au lieu de {quand_paris:%Y-%m-%d %H:%M} (Paris) ; "
               f"la ligne « programmée » n'est pas écrite. Si le post est déjà en ligne : ledger.py publication {a.projet} "
               f"{a.contenu} --compte {compte['id']} --url {res['url']} --date-pub \"{res['date_vue']}\" --etat publiée")
        print("  " + msg)
        return 1, msg
    if not res["programme"]:
        msg = (f"l'heure prévue est passée : Studio montre le post en ligne depuis {res['date_vue']}, la minute demandée. "
               f"Rien n'est écrit ; pour le noter : ledger.py publication {a.projet} {a.contenu} --compte {compte['id']} "
               f"--url {res['url']} --date-pub \"{res['date_vue']}\" --etat publiée")
        print("  " + msg)
        return 2, msg
    etat = "programmée"
    cmd = ["publication", a.projet, a.contenu, "--compte", compte["id"], "--url", res["url"], "--date-pub",
           quand_paris.strftime("%Y-%m-%d %H:%M"), "--etat", etat, "--source",
           f"tiktok_prepare.py : browser-agents #{meta['preparation'] or '?'}, vu programmé à l'heure demandée dans TikTok Studio "
           f"#{num} ({os.path.relpath(brut, RACINE) if not a.essai else 'essai'})"]
    if a.essai:
        print("  (essai) ledger.py " + " ".join(cmd))
    else:
        r = subprocess.run([sys.executable, "-I", os.path.join(ICI, "ledger.py"), *cmd], capture_output=True, text=True)
        if r.returncode:
            msg = f"refusé par ledger.py : {r.stderr.strip()[-300:]}"
            print("  " + msg)
            return 1, msg
        print("  " + r.stdout.strip())
    return 0, f"{etat} dans Studio le {res['date_vue']} : {res['url']}" + (" (essai : rien d'écrit)" if a.essai else "")


def rejouer(dossier):
    meta = json.load(open(os.path.join(dossier, "meta.json"), encoding="utf-8"))
    cap = (meta.get("ecran") or {}).get("capture")
    if not cap or not os.path.exists(cap):
        cap = os.path.join(dossier, os.path.basename(cap)) if cap else None
    if not cap or not os.path.exists(cap):
        sys.exit("Pas de capture finale dans ce dossier")
    vu = lire_ecran(cap)
    for k, v in ((meta.get("ecrans") or {}).get("C") or {}).items():
        if k in ("divulgation_interrupteur", "divulgation_cases", "ia") and vu.get(k) is None:
            vu[k] = v
    q = meta.get("quand_studio") or meta.get("quand")
    ecarts = comparer(vu, None if q in (None, "maintenant") else datetime.fromisoformat(q), meta["divulgation"], meta["ia"])
    for nom in ("B", "D"):
        cap_n = ((meta.get("ecrans") or {}).get(nom) or {}).get("capture")
        if cap_n and os.path.exists(cap_n):
            vu[f"bouton_{nom}"] = bouton_final(cap_n)
            if vu[f"bouton_{nom}"] != "Programmer":
                ecarts.append(f"bouton du bas (écran {nom}) : {vu[f'bouton_{nom}'] or 'pas à l’écran'}")
    print(json.dumps({k: v for k, v in vu.items() if k != "texte"}, ensure_ascii=False, indent=1))
    print("écarts : " + ("; ".join(ecarts) if ecarts else "aucun"))
    return 1 if ecarts else 0


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("projet", nargs="?", metavar="project")
    ap.add_argument("contenu", nargs="?", metavar="content")
    ap.add_argument("--account", dest="compte")
    ap.add_argument("--when", dest="quand", help="YYYY-MM-DD HH:MM in BOARD_TIMEZONE")
    ap.add_argument("--caption", dest="legende", help="caption file (default: legende.txt or script.md of the content)")
    ap.add_argument("--video", dest="fichier", help="file to import, when it is not the board's render")
    ap.add_argument("--ai", dest="ia", action="store_true", help="switch on the AI-generated label")
    ap.add_argument("--disclosure", dest="divulgation", choices=["ta-marque", "contenu-de-marque", "aucune"],
                    help="your brand, branded content, or none")
    ap.add_argument("--dry-run", dest="essai", action="store_true", help="test task: prepare and read back, then drop it")
    ap.add_argument("--now", dest="maintenant", action="store_true", help="prepare an immediate post; you click Publish")
    ap.add_argument("--sound", dest="son", help="title of a TikTok library sound; needs --sound-from-owner")
    ap.add_argument("--sound-from-owner", dest="son_du_proprietaire", action="store_true",
                    help="the title of --sound was chosen by the account owner; without it --sound is refused")
    ap.add_argument("--verify", dest="verifier", action="store_true", help="after your click: read Studio, record the post")
    ap.add_argument("--replay", dest="rejouer", metavar="FOLDER", help="read an archived screen again, no browser")
    a = ap.parse_args(cli.translate(None, {"--compte": "--account", "--quand": "--when", "--legende": "--caption",
                                           "--fichier": "--video", "--ia": "--ai", "--divulgation": "--disclosure",
                                           "--essai": "--dry-run", "--maintenant": "--now", "--son": "--sound",
                                           "--verifier": "--verify", "--rejouer": "--replay"}))
    if a.rejouer:
        sys.exit(rejouer(a.rejouer))
    if not (a.projet and a.contenu and a.compte):
        ap.error("donner <projet> <contenu> --compte <id>")
    if a.verifier:
        sys.exit(verifier(a))
    if not a.quand and not a.maintenant:
        ap.error("--quand \"AAAA-MM-JJ HH:MM\" (ou --maintenant) est obligatoire")
    if a.quand and a.maintenant:
        ap.error("--quand ou --maintenant, pas les deux")
    if a.son and not a.son_du_proprietaire:
        ap.error("--sound refusé : la musique s'ajoute à la main dans browser-agents avant le clic. Préparer sans --sound, "
                 "sauf si le propriétaire a donné le titre à l'avance (alors --sound \"Titre\" --sound-from-owner)")
    sys.exit(preparer(a))


if __name__ == "__main__":
    main()
