#!/usr/bin/env python3
"""Optional module: prepare a TikTok post (video or photo carousel) in TikTok Studio through browsie, up to the
screen read back just before the final click.

THE FINAL CLICK (Schedule, Publish, Post) IS YOURS. This module always refuses it, together with anything that would
undo the form (discard, delete, replace, save draft).

    python3 board/tiktok_prepare.py <project> <content> --account <id> --when "YYYY-MM-DD HH:MM" [--caption file]
    python3 board/tiktok_prepare.py <project> <content> --account <id> --now
    python3 board/tiktok_prepare.py --verify <project> <content> --account <id>    # after your click
    python3 board/tiktok_prepare.py --replay <archived folder>

It matches a French-language TikTok Studio (its messages are in French too), needs Pillow and tesseract (`fra`) to read
the screen back, and works on the account's own browsie profile. Date, time, option, visibility, disclosure, AI
label and caption are compared with the request; any difference or unreadable value fails the task.
Exit codes: 0 matches, 1 difference or error, 2 nothing written, 3 login, captcha or code needed, 75 offline.
"""
import argparse, glob, json, os, re, shutil, subprocess, sys, tempfile, time, unicodedata
from datetime import date, datetime, timedelta
from zoneinfo import ZoneInfo

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import browser
import cli
import config
import collect as collector
import accounts as C
import posting
import storage  # noqa: E402
import former_names  # noqa: E402

ROOT = collector.ROOT
ADMIN = browser.ADMIN
DATA_JEV = browser.DATA
EXIT_OFFLINE = 75
FILE_NAME = re.compile(r"^[\w][\w.-]{0,80}\.(png|jpe?g|webp|mp4)$", re.I)
MIN_LEAD_TIME = timedelta(minutes=20)
MAX_LEAD = timedelta(days=10)
MINUTE_STEP = 5
ACTIVE = {"en_attente", "en_cours", "login", "captcha", "2fa"}


PARIS = ZoneInfo(config.get("BOARD_TIMEZONE", "UTC"))
EXIT_TZ = os.path.join(browser.SHARED, "exit-tz.json")


def studio_timezone():
    name_value = os.environ.get("PUBLIER_FUSEAU_STUDIO")
    if not name_value:
        try:
            name_value = json.load(open(EXIT_TZ)).get("tz")
        except (OSError, ValueError):
            name_value = None
    try:
        return ZoneInfo(name_value) if name_value else PARIS
    except Exception:
        return PARIS


def de_studio(text_value, fz=None):
    if not text_value:
        return text_value
    t = datetime.fromisoformat(text_value).replace(tzinfo=fz or studio_timezone())
    return t.astimezone(PARIS).strftime("%Y-%m-%d %H:%M")


def to_studio(t, fz=None):
    if t is None:
        return None
    return t.replace(tzinfo=PARIS).astimezone(fz or studio_timezone()).replace(tzinfo=None)
MONTHS = ["janv", "févr", "mars", "avr", "mai", "juin", "juil", "août", "sept", "oct", "nov", "déc"]

FORBIDDEN = re.compile(r"\b(programmer|publier|poster|post|publish|schedule|planifier|partager|share|envoyer|"
                       r"remplacer|replace|brouillons?|drafts?|enregistrer|save|supprimer|delete|abandonner|discard|"
                       r"annuler|cancel)\b", re.I)


class Gap(Exception):
    pass


class Human(Exception):
    pass


class Coupure(Exception):
    pass


class Refusal(Exception):
    pass



def admin(*args, entry_item=None, timeout=600, ok_codes=(0,)):
    browser.require()
    r = subprocess.run([ADMIN, *map(str, args)], capture_output=True, text=True, timeout=timeout, input=entry_item)
    if r.returncode == EXIT_OFFLINE:
        raise Coupure((r.stderr or r.stdout).strip()[-300:])
    if r.returncode not in ok_codes:
        raise RuntimeError(f"admin {' '.join(map(str, args[:2]))} : {(r.stderr or r.stdout).strip()[-400:]}")
    return r


def json_of(output):
    for l in reversed((output or "").strip().splitlines()):
        l = l.strip()
        if l.startswith("{"):
            try:
                return json.loads(l)
            except ValueError:
                pass
    return {}


class Task:

    def __init__(self, num, raw_value, journal):
        self.num, self.raw_value, self.journal, self.last, self.n = str(num), raw_value, journal, None, 0

    def note(self, text_value):
        self.journal.append(text_value)
        print("  " + text_value, flush=True)

    def _captured(self, out, name_value):
        src = out.get("shot")
        if src and os.path.exists(src):
            self.n += 1
            dst = os.path.join(self.raw_value, f"{self.n:02d}-{re.sub(r'[^0-9A-Za-z]+', '-', name_value)[:40]}.jpg")
            shutil.copyfile(src, dst)
            self.last = dst
            return dst
        return None

    def click(self, label, near=None, trials=1, waiting=2.0, first_of_many=False):
        if FORBIDDEN.search(label):
            raise Refusal(f"« {label} » : clic final ou action qui défait le formulaire, refusé par tiktok_prepare.py "
                        "(le clic final est le vôtre)")
        args = ["click", self.num, label] + (["--near", near] if near else [])
        for k in range(trials):
            r = admin(*args, ok_codes=(0, 1))
            if r.returncode and first_of_many and not near and re.search(r"\d+ controls", (r.stderr or r.stdout)):
                self.note(f"plusieurs « {label} » sur la page : le premier (--nth 1)")
                r = admin(*args, "--nth", "1", ok_codes=(0, 1))
            if r.returncode == 0:
                out = json_of(r.stdout)
                self.note(f"clic « {label} »" + (f" (près de « {near} »)" if near else ""))
                return self._captured(out, label)
            err = (r.stderr or r.stdout).strip()
            if "clic final" in err:
                raise Refusal(f"« {label} » : browsie le refuse comme clic final ({err[-200:]})")
            if k + 1 < trials:
                time.sleep(waiting)
        raise Gap(f"clic « {label} » impossible : {err[-300:]}")

    def click_css(self, selector, name_value, nth=None):
        args = ["click", self.num, selector, "--css"] + (["--nth", str(nth)] if nth else [])
        r = admin(*args, ok_codes=(0, 1))
        if r.returncode:
            raise Gap(f"clic « {name_value} » ({selector}{f' #{nth}' if nth else ''}) impossible : {(r.stderr or r.stdout).strip()[-300:]}")
        self.note(f"clic « {name_value} »")
        return self._captured(json_of(r.stdout), name_value)

    def click_css_first(self, selectors, name_value):
        """Essaie plusieurs sélecteurs CSS dans l'ordre (TikTok Studio change ses classes DatePicker)."""
        last = ""
        for selector in selectors:
            r = admin("click", self.num, selector, "--css", ok_codes=(0, 1))
            if not r.returncode:
                self.note(f"clic « {name_value} »")
                return self._captured(json_of(r.stdout), name_value)
            last = (r.stderr or r.stdout).strip()[-300:]
        raise Gap(f"clic « {name_value} » impossible ({', '.join(selectors)}) : {last}")

    def choose(self, option):
        r = admin("click", self.num, option, "--option", ok_codes=(0, 1))
        if r.returncode:
            raise Gap(f"option « {option} » introuvable : {(r.stderr or r.stdout).strip()[-300:]}")
        self.note(f"option « {option} » choisie")
        return self._captured(json_of(r.stdout), "option-" + option)

    def allow_scheduling(self):
        d = self.page().get("dialog") or ""
        if re.search(r"autoriser la programmation", d, re.I):
            r = admin("click", self.num, "Autoriser", ok_codes=(0, 1))
            if r.returncode:
                raise Gap(f"« Autoriser » (programmation) refusé : {(r.stderr or r.stdout).strip()[-200:]}")
            self.note("dialogue « Autoriser la programmation » accepté")
            return self._captured(json_of(r.stdout), "autoriser")
        return None

    def type_text(self, text_value, field_name=None, replace_it=False):
        args = ["type", self.num, "-"] + (["--field", field_name] if field_name else []) + (["--replace"] if replace_it else [])
        out = json_of(admin(*args, entry_item=text_value).stdout)
        self.note(f"texte saisi ({len(text_value)} caractères{f', champ « {field_name} »' if field_name else ''})")
        return self._captured(out, "texte")

    def drop_off(self, names_list, button=None):
        args = ["upload", self.num, *names_list] + (["--click", button] if button else [])
        r = admin(*args, ok_codes=(0, 1), timeout=900)
        if r.returncode:
            raise Gap(f"dépôt de {', '.join(names_list)} impossible : {(r.stderr or r.stdout).strip()[-300:]}")
        self.note(f"fichier(s) déposé(s) : {', '.join(names_list)}")
        return self._captured(json_of(r.stdout), "depot")

    def page(self, trials=4):
        for k in range(trials):
            r = admin("page", self.num, "--text-chars", "6000", ok_codes=(0, 1))
            if r.returncode == 0:
                return json_of(r.stdout)
            err = (r.stderr or r.stdout).strip()
            if "timed out" not in err or k + 1 == trials:
                raise RuntimeError(f"admin page {self.num} : {err[-300:]}")
            time.sleep(8)

    def page_text(self, trials=4):
        for k in range(trials):
            r = admin("page", self.num, "--text", "--text-chars", "20000", ok_codes=(0, 1))
            if r.returncode == 0:
                return json_of(r.stdout).get("text") or ""
            err = (r.stderr or r.stdout).strip()
            if "timed out" not in err or k + 1 == trials:
                raise RuntimeError(f"admin page {self.num} --text : {err[-300:]}")
            time.sleep(8)

    def capture_without_click(self):
        r = admin("type", self.num, "", ok_codes=(0, 1))
        if r.returncode and "timed out" in (r.stderr or ""):
            time.sleep(8)
        return self._captured(json_of(r.stdout), "attente-import") if r.returncode == 0 else None



def post_section_of(md):
    m = re.search(r"^##+[^\n]*Publication[^\n]*\n(.*?)(?=^##+ |\Z)", md, re.M | re.S)
    return m.group(1) if m else ""


def caption_of_script(md):
    sec = post_section_of(md)
    m = re.search(r"Description\s*:?\s*\n\s*```[^\n]*\n(.*?)\n\s*```", sec, re.S)
    if not m:
        return None, None
    rows_list = m.group(1).split("\n")
    removal = min((len(l) - len(l.lstrip(" ")) for l in rows_list if l.strip()), default=0)
    title_text = re.search(r"Titre[^:\n]*:\s*`([^`]+)`", sec)
    return "\n".join(l[removal:] for l in rows_list).strip("\n"), (title_text.group(1).strip() if title_text else None)


HEADER = re.compile(r"^(Titre|Description|Réponse|Publication|Son|Heure|Hashtags?|Texte à l'écran|Sources?|Notes?|On-screen text|Publishing|Private reply|Caption)\b[^\n]*:\s*$", re.I)
INTERNAL = re.compile(r"^(Réponse en privé|Publication|Texte à l'écran|On-screen text|Publishing|Private reply)\b[^\n]*:\s*$", re.I | re.M)


def caption_of_text(txt):
    rows_list = txt.replace("\r\n", "\n").split("\n")
    if not any(re.match(r"^Description\b[^\n]*:\s*$", l.strip(), re.I) for l in rows_list):
        if INTERNAL.search(txt):
            sys.exit("legende.txt contient des rubriques internes (Publication, Réponse en privé, Texte à l'écran) mais "
                     "aucune rubrique « Description : » : la légende serait tapée en entier. Ajoute la rubrique.")
        return txt.strip("\n").strip(), None
    rub, cur = {}, None
    for l in rows_list:
        if HEADER.match(l.strip()):
            cur = l.strip().split()[0].lower()
            rub.setdefault(cur, [])
        elif cur:
            rub[cur].append(l)
    desc = "\n".join(rub.get("description", [])).strip("\n")
    title_text = next((l.strip() for l in rub.get("titre", []) if l.strip()), None)
    return desc, title_text


def request_of(folder, caption_file=None):
    if caption_file:
        src = os.path.abspath(caption_file)
        txt = open(src, encoding="utf-8").read()
        caption_part, title_text = caption_of_text(txt)
        if "```" in txt and "Publication" in txt:
            caption_part, title_text = caption_of_script(txt)
        return caption_part, title_text, txt, src
    for name_value in ("legende.txt", "caption.txt", "script.md"):
        src = os.path.join(folder, name_value)
        if os.path.isfile(src):
            txt = open(src, encoding="utf-8").read()
            caption_part, title_text = caption_of_text(txt) if name_value in ("legende.txt", "caption.txt") else caption_of_script(txt)
            if caption_part:
                return caption_part, title_text, txt, src
    return None, None, "", None


def post_section(text_value):
    sec = post_section_of(text_value)
    if sec:
        return sec
    out, within = [], False
    for l in text_value.replace("\r\n", "\n").split("\n"):
        if HEADER.match(l.strip()):
            within = l.strip().split()[0].lower() == "publication"
        elif within:
            out.append(l)
    return "\n".join(out)


AiLabelNeeded = re.compile(r"g[ée]n[ée]r[ée]e?s? par (l')?IA", re.I)
AI_NEGATION = re.compile(r"\b(pas|sans|non|aucun[e]?|jamais|ni)\b", re.I)
AI_LINE = re.compile(r"(?:[ée]tiquette|label)\s+IA\s*[:=]\s*(oui|non|yes|no)\b", re.I)


def ai_label_needed(sec):
    m = AI_LINE.search(sec)
    if m:
        return m.group(1).lower() in ("oui", "yes")
    for row in sec.replace("\r\n", "\n").split("\n"):
        for m in AiLabelNeeded.finditer(row):
            if AI_NEGATION.search(re.split(r"[.;:]", row[:m.start()])[-1]):
                continue
            return True
    return False


def settings_of(text_value, disclosure=None, ai_flag=False):
    sec = post_section(text_value)
    if disclosure is None:
        disclosure = "aucune"
        if re.search(r"divulg", sec, re.I):
            if re.search(r"contenu de marque", sec, re.I):
                disclosure = "contenu-de-marque"
            elif re.search(r"(votre|ta) marque", sec, re.I):
                disclosure = "ta-marque"
    ai_flag = ai_flag or ai_label_needed(sec)
    return disclosure, ai_flag


def norm(s):
    return " ".join((s or "").split())



def ocr(file_path):
    from PIL import Image
    im = Image.open(file_path).convert("RGB")
    large_one = im.resize((im.width * 2, im.height * 2), Image.LANCZOS).convert("L")
    with tempfile.NamedTemporaryFile(suffix=".png") as f:
        large_one.save(f.name)
        r = subprocess.run(["tesseract", f.name, "-", "-l", "fra", "tsv"], capture_output=True, text=True, timeout=120)
    words = []
    for l in r.stdout.splitlines()[1:]:
        c = l.split("\t")
        if len(c) == 12 and c[11].strip() and float(c[10]) > 0:
            x, y, w, h = (int(v) // 2 for v in c[6:10])
            if x < 100:
                continue
            words.append({"t": c[11].strip(), "x": x, "y": y, "w": w, "h": h, "cle": (c[2], c[3], c[4])})
    rows_list = {}
    for m in words:
        rows_list.setdefault(m["cle"], []).append(m)
    out = []
    for ms in rows_list.values():
        ms.sort(key=lambda m: m["x"])
        out.append({"texte": " ".join(m["t"] for m in ms), "mots": ms, "y": min(m["y"] for m in ms),
                    "y2": max(m["y"] + m["h"] for m in ms), "x": ms[0]["x"], "x2": max(m["x"] + m["w"] for m in ms)})
    out.sort(key=lambda l: (l["y"], l["x"]))
    return im, out


def count_up(im, x0, y0, x1, y1, color):
    x0, y0, x1, y1 = max(0, x0), max(0, y0), min(im.width, x1), min(im.height, y1)
    n = 0
    for x in range(x0, x1):
        for y in range(y0, y1):
            r, g, b = im.getpixel((x, y))[:3]
            if color == "rouge" and r > 200 and g < 120 and b < 150:
                n += 1
            elif color == "turquoise" and r < 140 and g > 170 and b > 170:
                n += 1
    return n


def word_value(rows_list, pattern_value, below_y=-1):
    rx = re.compile(pattern_value, re.I)
    for l in rows_list:
        if l["y"] > below_y:
            for m in l["mots"]:
                if rx.fullmatch(m["t"].strip(".,:;")):
                    return l, m
    return None, None


def row(rows_list, pattern_value, below_y=-1):
    rx = re.compile(pattern_value, re.I)
    return next((l for l in rows_list if l["y"] > below_y and rx.search(l["texte"])), None)


DATE_MOIS = re.compile(r"(\d{1,2})\s+(janv|f[ée]vr|mars|avr|mai|juin|juil|ao[ûu]t|sept|oct|nov|d[ée]c)\w*\.?\s*(20\d\d)", re.I)


def date_field(rows_list, below_y=-1):
    ld, md = word_value(rows_list, r"20\d\d-\d\d-\d\d", below_y)
    if md:
        t = md["t"].strip(".,")
        return t, t, md["y"], md["x"]
    for l in rows_list:
        m = DATE_MOIS.search(l["texte"]) if l["y"] > below_y else None
        if m:
            key_name = flat_month(m.group(2))
            n = next(i for i, x in enumerate(MONTHS) if flat_month(x) == key_name)
            point = "" if MONTHS[n] in ("mars", "mai", "juin", "août") else "."
            an = next((w for w in l["mots"] if m.group(3) in w["t"]), l["mots"][0])
            iso = f"{m.group(3)}-{n + 1:02d}-{int(m.group(1)):02d}"
            return iso, f"{int(m.group(1))} {MONTHS[n]}{point} {m.group(3)}", an["y"], an["x"]
    return None


def crop_rows(im, box):
    """Repli OCR d'une zone (29/12/2026, tâches #2440 à #2443) : sur la page Studio du soir, tesseract rate des mots
    (« 6 29 + » pour la date, « Programmer » absent des radios) sur l'image entière ; la même zone agrandie se lit bien."""
    from PIL import Image
    crop = im.crop(box).convert("L")
    crop = crop.resize((crop.width * 3, crop.height * 3), Image.LANCZOS)
    with tempfile.NamedTemporaryFile(suffix=".png") as f:
        crop.save(f.name)
        r = subprocess.run(["tesseract", f.name, "-", "-l", "fra+eng", "--psm", "11", "tsv"],
                           capture_output=True, text=True, timeout=120)
    words = []
    for l in r.stdout.splitlines()[1:]:
        c = l.split("\t")
        if len(c) == 12 and c[11].strip() and float(c[10]) > 0:
            x, y, w, h = (int(v) // 3 for v in c[6:10])
            words.append({"t": c[11].strip(), "x": x + box[0], "y": y + box[1], "w": w, "h": h,
                          "cle": (c[2], c[3], c[4])})
    grouped = {}
    for m in words:
        grouped.setdefault(m["cle"], []).append(m)
    rows = []
    for ms in grouped.values():
        ms.sort(key=lambda m: m["x"])
        rows.append({"texte": " ".join(m["t"] for m in ms), "mots": ms, "y": min(m["y"] for m in ms),
                     "y2": max(m["y"] + m["h"] for m in ms), "x": ms[0]["x"], "x2": max(m["x"] + m["w"] for m in ms)})
    return sorted(rows, key=lambda l: (l["y"], l["x"]))


def crop_date_field(im, y0):
    return date_field(crop_rows(im, (90, max(0, y0 + 10), min(im.width, 600), min(im.height, y0 + 140))))


def time_cell(im, cd):
    cell = im.crop((cd[3] + 120, cd[2] - 8, cd[3] + 225, cd[2] + 22)).convert("L")
    with tempfile.NamedTemporaryFile(suffix=".png") as f:
        cell.resize((cell.width * 4, cell.height * 4)).save(f.name)
        r = subprocess.run(["tesseract", f.name, "-", "--psm", "7"], capture_output=True, text=True, timeout=60)
    m = re.search(r"\b(\d{1,2})[:.]?(\d\d)\b", r.stdout)
    return f"{int(m.group(1)):02d}:{m.group(2)}" if m else None


def flat_month(x):
    return x.lower().replace("é", "e").replace("û", "u")


def read_screen(file_path):
    im, rows_list = ocr(file_path)
    v = {"capture": file_path, "texte": "\n".join(l["texte"] for l in rows_list)}
    when_at = row(rows_list, r"Quand publier")
    y0 = when_at["y"] if when_at else -1
    l_prog, m_prog = word_value(rows_list, r"Programmer", y0)
    l_main, m_main = word_value(rows_list, r"Maintenant", y0)
    if m_prog and m_main and abs(m_prog["y"] - m_main["y"]) < 12:
        rp = count_up(im, m_prog["x"] - 30, m_prog["y"] - 6, m_prog["x"] - 2, m_prog["y"] + m_prog["h"] + 6, "rouge")
        rm = count_up(im, m_main["x"] - 30, m_main["y"] - 6, m_main["x"] - 2, m_main["y"] + m_main["h"] + 6, "rouge")
        v["option"] = "Programmer" if rp > 15 and rm < 5 else "Maintenant" if rm > 15 and rp < 5 else None
        v["pixels_option"] = {"Programmer": rp, "Maintenant": rm}
    else:
        v["option"] = None
    cd = date_field(rows_list, y0)
    rows_used = rows_list
    if (v["option"] is None or cd is None) and y0 >= 0:
        rows_used = crop_rows(im, (90, max(0, y0 - 15), min(im.width, 780), min(im.height, y0 + 170)))
        if v["option"] is None:
            l_prog, m_prog = word_value(rows_used, r"Programmer", -1)
            l_main, m_main = word_value(rows_used, r"Maintenant", -1)
            if m_prog and m_main and abs(m_prog["y"] - m_main["y"]) < 14:
                rp = count_up(im, m_prog["x"] - 30, m_prog["y"] - 6, m_prog["x"] - 2, m_prog["y"] + m_prog["h"] + 6, "rouge")
                rm = count_up(im, m_main["x"] - 30, m_main["y"] - 6, m_main["x"] - 2, m_main["y"] + m_main["h"] + 6, "rouge")
                v["pixels_option"] = {"Programmer": rp, "Maintenant": rm}
                v["option"] = "Programmer" if rp > 15 and rm < 5 else "Maintenant" if rm > 15 and rp < 5 else None
        if cd is None:
            cd = date_field(rows_used, -1)
    v["date"] = cd[0] if cd else None
    v["heure"] = None
    if cd:
        neighbors = [m for l in rows_used for m in l["mots"] if abs(m["y"] - cd[2]) < 15 and m["t"].strip(".,") != cd[0][:4]]
        for m in sorted(neighbors, key=lambda m: abs(cd[3] - m["x"])):
            t = m["t"].strip(".,v")
            if re.fullmatch(r"\d{1,2}:\d\d", t):
                v["heure"] = t.zfill(5)
                break
            if re.fullmatch(r"\d{4}", t):
                v["heure"] = f"{t[:2]}:{t[2:]}"
                break
    if cd and v["heure"] is None:
        v["heure"] = time_cell(im, cd)
    qui = row(rows_list, r"Qui peut voir")
    vis = row(rows_list, r"^(Tout le monde|Amis|Moi uniquement|Seulement moi|Followers)", qui["y"]) if qui else None
    v["visibilite"] = re.match(r"(Tout le monde|Amis|Moi uniquement|Seulement moi|Followers)", vis["texte"], re.I).group(1) \
        if vis and vis["y"] - qui["y"] < 90 else None
    div = row(rows_list, r"Divulguer le contenu")
    if div:
        v["divulgation_interrupteur"] = switch(im, div)
        cells = {}
        for name_value, pattern_value in (("ta-marque", r"^\W{0,3}Ta marque"), ("contenu-de-marque", r"^\W{0,3}Contenu de marque")):
            l = row(rows_list, pattern_value, div["y"])
            if l and l["y"] - div["y"] < 140:
                cells[name_value] = count_up(im, l["x"] - 30, l["y"] - 6, l["x"] - 2, l["y2"] + 6, "rouge") > 15
        v["divulgation_cases"] = cells
    ai_flag = row(rows_list, r"^\W{0,3}Contenu g[ée]n[ée]r[ée]")
    if ai_flag and ai_flag["y2"] + 6 < im.height:
        v["ia"] = switch(im, ai_flag)
    return v


def switch(im, l):
    return count_up(im, l["x"], l["y"] - 6, l["x"] + 340, l["y2"] + 6, "turquoise") > 40


def final_button(file_path):
    if not file_path:
        return None
    from PIL import Image
    im = Image.open(file_path).convert("RGB")
    red = lambda p: p[0] > 200 and p[1] < 120 and p[2] < 150
    px = im.load()
    ranks = [y for y in range(im.height) if sum(1 for x in range(0, im.width, 2) if red(px[x, y])) >= 60]
    if not ranks:
        return None
    bottom, upper = ranks[-1], ranks[-1]
    while upper - 1 in ranks:
        upper -= 1
    xs = [x for x in range(im.width) if any(red(px[x, y]) for y in range(upper, bottom + 1, 3))]
    box_item = (min(xs), upper, max(xs) + 1, bottom + 1)
    zone = im.crop(box_item)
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


def compare(vu, when_at, disclosure, ai_flag):
    gaps = []
    option = "Maintenant" if when_at is None else "Programmer"
    if vu.get("option") != option:
        gaps.append(f"option de « Quand publier » : {vu.get('option') or 'illisible'} au lieu de « {option} »")
    if when_at is not None and vu.get("date") != when_at.strftime("%Y-%m-%d"):
        gaps.append(f"date : {vu.get('date') or 'illisible'} au lieu de {when_at:%Y-%m-%d}")
    if when_at is not None and vu.get("heure") != when_at.strftime("%H:%M"):
        gaps.append(f"heure : {vu.get('heure') or 'illisible'} au lieu de {when_at:%H:%M}")
    if (vu.get("visibilite") or "").lower() != "tout le monde":
        gaps.append(f"visibilité : {vu.get('visibilite') or 'illisible'} au lieu de « Tout le monde »")
    if disclosure != "aucune":
        if "divulgation_interrupteur" not in vu:
            gaps.append("« Divulguer le contenu » absent de l'écran relu")
        else:
            if not vu["divulgation_interrupteur"]:
                gaps.append("« Divulguer le contenu » n'est pas activé")
            if not (vu.get("divulgation_cases") or {}).get(disclosure):
                gaps.append(f"case « {'Ta marque' if disclosure == 'ta-marque' else 'Contenu de marque'} » non cochée ou illisible")
    elif "divulgation_interrupteur" not in vu:
        gaps.append("« Divulguer le contenu » absent de l'écran relu (doit être désactivé)")
    elif vu["divulgation_interrupteur"]:
        gaps.append("« Divulguer le contenu » activé alors que rien ne le demande")
    ai_state = vu.get("ia")
    if ai_flag and ai_state is not True:
        gaps.append("étiquette « Contenu généré par IA » " + ("non activée" if ai_state is False else "illisible"))
    if not ai_flag and ai_state is not False:
        gaps.append("étiquette « Contenu généré par IA » " + ("activée alors que rien ne la demande" if ai_state else
                                                              "illisible (doit être désactivée)"))
    return gaps



CHECK_STEP = 15
CHECK_READS = 16
CHECK_RETRIES = 3
CHECK_SEARCH = 3
CHECK_PASSED = ("ok", "absente")
CHECK_LABELS = {"erreur": "en erreur (« Une erreur est survenue »)", "en_cours": "encore en cours",
                  "inconnu": "sans résultat reconnu", "illisible": "illisible", "introuvable": "introuvable sur la page"}
NEVER_PUBLISH = "cliquer « Annuler », jamais « Publier maintenant »"


def check_state(text_value):
    t = " ".join((text_value or "").replace("’", "'").split())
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


def wait_for_check(t, screen_text=""):
    view = False

    def read_it():
        nonlocal view
        try:
            state = check_state(t.page_text())
        except (RuntimeError, subprocess.TimeoutExpired) as e:
            t.note(f"vérification de contenu : page non relue ({str(e)[:120]})")
            return "illisible"
        view = view or state not in ("absente", "illisible")
        return state

    state, retries = read_it(), 0
    if state in ("absente", "illisible"):
        screen = check_state(screen_text)
        if screen not in ("absente", "illisible"):
            state = screen
    for _ in range(CHECK_SEARCH):
        if state != "absente" or view:
            break
        time.sleep(CHECK_STEP)
        state = read_it()
    if state == "absente" and not view:
        t.note("vérification de contenu introuvable sur la page")
        return "introuvable", 0
    if state in CHECK_PASSED:
        t.note("vérification de contenu passée")
        return state, 0
    t.note(f"vérification de contenu {CHECK_LABELS[state]} : attente ({CHECK_READS * CHECK_STEP // 60} min au plus)")
    for _ in range(CHECK_READS):
        if state == "erreur" and retries < CHECK_RETRIES:
            try:
                t.click("Réessayer")
            except (Gap, RuntimeError, subprocess.TimeoutExpired) as e:
                t.note(f"« Réessayer » non cliqué : {str(e)[:160]}")
                return state, retries
            retries += 1
        time.sleep(CHECK_STEP)
        read_value = read_it()
        state = "illisible" if read_value == "absente" and not view else read_value
        if state in CHECK_PASSED:
            break
    t.note("vérification de contenu " + ("passée" if state in CHECK_PASSED else f"toujours {CHECK_LABELS[state]}"))
    return state, retries


def check_alert(state, final):
    if state in CHECK_PASSED:
        return ""
    return (f"ATTENTION, vérification de contenu TikTok {CHECK_LABELS[state]} : avant de cliquer « {final} », attendre "
            f"« Aucun problème constaté » (« Réessayer » si erreur) ; si « Continuer à publier ? » s'ouvre, {NEVER_PUBLISH}. ")


def dialog_alert(prep_no):
    if not prep_no:
        return ""
    try:
        r = admin("page", prep_no, ok_codes=(0, 1))
    except (RuntimeError, subprocess.TimeoutExpired):
        return ""
    if r.returncode or not re.search(r"Continuer [àa] publier", json_of(r.stdout).get("dialog") or "", re.I):
        return ""
    return f"dialogue « Continuer à publier ? » ouvert sur la tâche #{prep_no} : {NEVER_PUBLISH}"



def account_of(name_value):
    reg = C.Register(ROOT, collector.number)
    ids = [i for i in reg.candidates("tiktok", name_value)]
    if len(ids) != 1:
        sys.exit(f"Compte TikTok « {name_value} » : {'inconnu' if not ids else 'ambigu (' + ', '.join(ids) + ')'} dans comptes/comptes.tsv")
    c = reg.per_id[ids[0]]
    if not c.get("profil_agents") or not c.get("identifiant"):
        sys.exit(f"{c['id']} n'a pas de profil_agents ou d'identifiant dans comptes/comptes.tsv")
    return c


def content_of(project, ident):
    pdir = os.path.join(ROOT, project)
    sheet = storage.keys(collector.read_json(os.path.join(pdir, "projet.json")))
    if not isinstance(sheet, dict):
        sys.exit(f"Projet inconnu : {project}")
    all_of = {x["id"]: x for x in collector.content_list(project, pdir, sheet)}
    if ident not in all_of:
        sys.exit(f"Contenu inconnu dans {project} : « {ident} ». Exemples : " + ", ".join(sorted(all_of)[:8]))
    return all_of[ident]


def media_of(content_item, file_name=None):
    if file_name:
        file_path = os.path.realpath(file_name)
        if not os.path.isfile(file_path):
            sys.exit(f"Fichier introuvable : {file_name}")
        return ("video" if file_path.lower().endswith(".mp4") else "photos"), [file_path]
    render_item = content_item.get("rendu")
    if content_item.get("importe"):
        sys.exit(f"{content_item['id']} est un post importé (déjà en ligne, sans dossier) : rien à publier")
    if not render_item:
        sys.exit(f"{content_item['id']} n'a pas de rendu (rien à importer)")
    file_path = os.path.realpath(os.path.join(ROOT, render_item))
    if file_path.lower().endswith(".mp4"):
        return "video", [file_path]
    images = []
    for d in (os.path.dirname(file_path), os.path.join(os.path.dirname(file_path), "tiktok")):
        images = images or [p for p in glob.glob(os.path.join(d, "*"))
                            if re.fullmatch(r"slide-?\d+\.(jpe?g|png|webp)", os.path.basename(p), re.I)]
    num_key = lambda p: [int(x) if x.isdigit() else x for x in re.split(r"(\d+)", os.path.basename(p))]
    images = sorted(images, key=num_key)
    if not 2 <= len(images) <= 35:
        sys.exit(f"Carrousel {content_item['id']} : {len(images)} image(s) slide-N trouvée(s) à côté de {render_item} (2 à 35 attendues)")
    return "photos", [os.path.realpath(p) for p in images]


def profile_busy(profile):
    import sqlite3
    file_path = os.environ.get("BROWSIE_DB") or os.path.join(DATA_JEV, "state.db")
    try:
        con = sqlite3.connect(f"file:{file_path}?mode=ro", uri=True, timeout=5)
        # browsie keeps an old profile name as a link to the browser that holds its accounts now (meta `renamed`)
        has_meta = con.execute("select 1 from sqlite_master where name='meta'").fetchone()
        renamed = has_meta and con.execute("select value from meta where key='renamed'").fetchone()
        browser = (json.loads(renamed[0]) if renamed else {}).get(profile, profile)
        # that browser may hold many accounts: under another name, only a task about TikTok is in the way
        other = "" if browser == profile else " and lower(goal || ' ' || coalesce(sites, '')) like '%%tiktok%%'"
        rows_list = con.execute(("select id, status, updated_at from tasks where identity=? and status in (%s) and updated_at > ?" + other)
                             % ",".join("?" * len(ACTIVE)), (browser, *sorted(ACTIVE), time.time() - 7200)).fetchall()
    except sqlite3.Error as e:
        sys.exit(f"Base de browsie illisible ({e}) : impossible de vérifier que le profil {profile} est libre")
    return ", ".join(f"#{i} ({s})" for i, s, _ in rows_list) or None


def already_posted(project, content_id_value, account_id_value):
    d = collector.collect_all()
    return [p for p in d["publications"] if p.get("projet") == project and p.get("contenu") == content_id_value
            and p.get("compte_id") == account_id_value and p.get("etat") != "supprimée"]


def read_studio(task_item, output, scroll=0):
    if os.path.exists(output):
        os.remove(output)
    admin("read", task_item, "https://www.tiktok.com/tiktokstudio/content", "--links", "/(video|photo)/", "--link-cards",
          "--text-chars", "20000", "--out", output, *(["--scroll", str(scroll)] if scroll else []), timeout=300)
    pages = [json.loads(l) for l in open(output, encoding="utf-8") if l.strip().startswith("{")]
    p = next((x for x in pages if x.get("url")), {})
    t = p.get("text") or ""
    pub, draft_item = re.search(r"\nPublications\s+(\d+)", "\n" + t), re.search(r"\nBrouillons\s+(\d+)", "\n" + t)
    empty = 0 if C.studio_empty(t, p.get("links") or []) else None
    return {"needs": p.get("needs"), "publications": int(pub.group(1)) if pub else empty,
            "brouillons": int(draft_item.group(1)) if draft_item else empty, "cartes": p.get("links") or [], "texte": t}


def shown_time(file_path, now_time):
    cands, cd = [], None
    if file_path:
        im, rows_list = ocr(file_path)
        cd = date_field(rows_list)
        if cd is None:
            quand = row(rows_list, r"Quand publier")
            if quand:
                cd = crop_date_field(im, quand["y"])
        alone = time_cell(im, cd) if cd and cd[0] != cd[1] else None
        cands += [alone] if alone else []
        for l in rows_list:
            for m in l["mots"]:
                t = m["t"].strip(".,v")
                if re.fullmatch(r"\d{1,2}:\d\d", t) and t.zfill(5) not in cands:
                    cands.append(t.zfill(5))
    base = now_time + timedelta(minutes=15)
    base += timedelta(minutes=(-base.minute) % 5, seconds=-base.second)
    for k in (0, 5, -5, 10):
        h = (base + timedelta(minutes=k)).strftime("%H:%M")
        if h not in cands:
            cands.append(h)
    return cands, (cd[:2] if cd else None)


FULL_MONTHS = ["janvier", "février", "mars", "avril", "mai", "juin", "juillet", "août", "septembre", "octobre",
                 "novembre", "décembre"]
MAX_MONTHS = 3


def read_month(text_value):
    import difflib
    import unicodedata
    flat = lambda x: "".join(c for c in unicodedata.normalize("NFD", x.lower()) if not unicodedata.combining(c))
    # Studio écrit « Décembre 2026 » (parfois « Décembre / 2026 » selon l'OCR) ; on accepte l'espace ou la barre.
    m = re.search(r"([A-Za-zÀ-ÿ]{3,12})\.?\s*(?:[/|]\s*)?(20\d\d)", text_value or "")
    if not m:
        return None
    near = difflib.get_close_matches(flat(m.group(1)), [flat(x) for x in FULL_MONTHS], n=1, cutoff=0.7)
    return (int(m.group(2)), [flat(x) for x in FULL_MONTHS].index(near[0]) + 1) if near else None


def months_to_advance(displayed, target):
    return (target[0] - displayed[0]) * 12 + target[1] - displayed[1]


def screen_month(file_path):
    im, rows_list = ocr(file_path)
    for l in rows_list:
        month = read_month(l["texte"])
        if month:
            return month
    # Repli : l'en-tête du calendrier (petit, en haut à gauche du popup) est raté par l'OCR pleine page.
    for box in ((90, 50, min(im.width, 900), min(im.height, 500)),
                (0, 0, min(im.width, 600), min(im.height, 450))):
        for l in crop_rows(im, box):
            month = read_month(l["texte"])
            if month:
                return month
    return None


NEXT_MONTH_SELECTORS = (
    "button.DatePicker__nav[aria-label='Next month']",
    ".month-header-wrapper .arrow:last-child",
)
EN_MONTHS = ["January", "February", "March", "April", "May", "June", "July", "August", "September", "October", "November", "December"]
EN_WEEKDAYS = ["Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday"]


def ordinal(n):
    if 10 <= n % 100 <= 20:
        return f"{n}th"
    return f"{n}{ {1: 'st', 2: 'nd', 3: 'rd'}.get(n % 10, 'th') }".replace(" ", "")


def day_label_aria(when_at):
    return (f"{EN_WEEKDAYS[when_at.weekday()]}, {EN_MONTHS[when_at.month - 1]} "
            f"{ordinal(when_at.day)}, {when_at.year}")


def day_selector_aria(when_at):
    return f"button.DatePicker__day[aria-label='{day_label_aria(when_at)}']"


def day_selector(when_at):
    rank_no = (date(when_at.year, when_at.month, 1).weekday() + 1) % 7 + when_at.day - 1
    return f".calendar-wrapper > div:nth-child({3 + rank_no // 7}) .day-span-container:nth-child({1 + rank_no % 7}) .day.valid"


def day_cell_index(when_at):
    """Nth (1-based) visible .DatePicker__day button in a Sunday-first 6-week grid (includes adjacent-month days)."""
    return (date(when_at.year, when_at.month, 1).weekday() + 1) % 7 + when_at.day


def set_date(t, when_at, view):
    seen_date, text_value = view or (None, None)
    if seen_date == when_at.strftime("%Y-%m-%d"):
        return
    if not seen_date:
        raise Gap("date de « Quand publier » illisible sur l'écran : impossible d'ouvrir le calendrier")
    t.click(text_value)
    vu = t.last
    jv = date.fromisoformat(seen_date)
    target = (when_at.year, when_at.month)
    displayed = screen_month(vu)
    if displayed is None and target == (jv.year, jv.month):
        t.click(str(when_at.day), near="27" if when_at.day == 28 else "28")
        return
    if displayed is None:
        raise Gap(f"mois du calendrier illisible sur la capture {vu} : impossible d'aller au {when_at:%m/%Y}")
    if displayed != (jv.year, jv.month):
        raise Gap(f"le calendrier s'ouvre sur {displayed[1]:02d}/{displayed[0]} alors que la date proposée est {seen_date} ({vu})")
    n = months_to_advance(displayed, target)
    if not 0 <= n <= MAX_MONTHS:
        raise Gap(f"le {when_at:%d/%m/%Y} est à {n} mois du calendrier ouvert ({seen_date}) : 0 à {MAX_MONTHS} gérés (capture : {vu})")
    for _ in range(n):
        expected_one = (displayed[0] + displayed[1] // 12, displayed[1] % 12 + 1)
        capture = t.click_css_first(NEXT_MONTH_SELECTORS, "mois suivant")
        displayed = screen_month(capture) if capture else None
        if displayed != expected_one:
            raise Gap(f"après « mois suivant », le calendrier montre {displayed} au lieu de {expected_one} (capture : {capture})")
    errors = []
    try:
        t.click_css("button.DatePicker__day", f"jour {when_at.day}", nth=day_cell_index(when_at))
    except Gap as e:
        errors.append(str(e)[-200:])
        try:
            t.click(day_label_aria(when_at))
            errors = []
        except Gap as e2:
            errors.append(str(e2)[-200:])
            for selector in (day_selector_aria(when_at), day_selector(when_at)):
                try:
                    t.click_css(selector, f"jour {when_at.day}")
                    errors = []
                    break
                except Gap as e3:
                    errors.append(str(e3)[-200:])
        if errors:
            raise Gap(f"clic « jour {when_at.day} » impossible : " + " | ".join(errors))


def set_time(t, when_at, shown_list):
    opened = False
    for h in shown_list:
        try:
            t.click(h)
            opened = True
            break
        except Gap:
            continue
    if not opened:
        raise Gap(f"heure proposée par Studio introuvable (essayé : {', '.join(shown_list)})")
    hh, mm = when_at.strftime("%H"), when_at.strftime("%M")
    t.click(hh, near="13")
    t.click(mm, near="55")


def write_meta(raw_value, meta):
    with open(os.path.join(raw_value, "meta.json"), "w", encoding="utf-8") as f:
        json.dump(meta, f, ensure_ascii=False, indent=1)


def prepare_it(a):
    account = account_of(a.compte)
    handle = account["identifiant"].lstrip("@")
    content_item = content_of(a.projet, a.contenu)
    folder = os.path.join(ROOT, content_item["dossier"])
    caption, title_text, source_text, source = request_of(folder, a.legende)
    if not caption:
        sys.exit(f"Aucune légende pour {a.projet}/{a.contenu} : ni legende.txt ni bloc « Description » dans la section "
                 f"Publication d'un script.md dans {os.path.relpath(folder, ROOT)}/ (ou --legende fichier). "
                 "Rien n'est préparé : la légende vient du dossier du contenu, jamais écrite ici.")
    if len(caption) > 4000:
        sys.exit(f"Légende de {len(caption)} caractères : TikTok en accepte 4000")
    cta_refusal = posting.refusal(account, folder, caption, (a.projet, a.contenu), [a.fichier, a.legende])
    if cta_refusal:
        sys.exit(f"{a.projet}/{a.contenu} sur {account['id']} : {cta_refusal}. Rien n'est préparé.")
    disclosure, ai_flag = settings_of(source_text, a.divulgation, a.ia)
    now_time = datetime.now()
    when_at = None
    if not a.maintenant:
        day_value, time_of_day = collector.date_time(a.quand)
        if not day_value or not time_of_day or a.quand.strip() != f"{day_value} {time_of_day}":
            sys.exit(f"--quand « {a.quand} » : attendu AAAA-MM-JJ HH:MM")
        when_at = datetime.fromisoformat(f"{day_value} {time_of_day}")
        if not (now_time + MIN_LEAD_TIME <= when_at <= now_time + MAX_LEAD):
            sys.exit(f"--quand {a.quand} : entre {now_time + MIN_LEAD_TIME:%Y-%m-%d %H:%M} et {now_time + MAX_LEAD:%Y-%m-%d %H:%M}")
        if when_at.minute % MINUTE_STEP:
            sys.exit(f"--quand {a.quand} : la roue des minutes de Studio va de {MINUTE_STEP} en {MINUTE_STEP}")
    when_text = "tout de suite (clic « Publier » à faire par vous)" if when_at is None else f"le {when_at:%d/%m/%Y à %H:%M}"
    sort_kind, media_files = media_of(content_item, a.fichier)
    if sort_kind == "video" and a.son:
        sys.exit("--son ne s'applique qu'à un carrousel : sur Studio web, une vidéo n'a pas « Ajouter un son ». "
                 "Mets la musique dans le MP4 (licence libre), puis relance sans --son.")
    if not a.essai:
        already = already_posted(a.projet, a.contenu, account["id"])
        if already:
            sys.exit(f"{a.projet}/{a.contenu} a déjà une mise en ligne sur {account['id']} ("
                     + ", ".join(f"{p['etat']} {p.get('date_pub') or ''} {p.get('heure_pub') or ''}".strip() for p in already)
                     + ") : rien n'est préparé (--essai pour un test sans suite)")
    busy = profile_busy(account["profil_agents"])
    if busy:
        sys.exit(f"Le profil browsie {account['profil_agents']} a déjà une tâche en cours ({busy}) : une seule à la fois")

    print(f"{a.projet}/{a.contenu} → @{handle} (profil {account['profil_agents']}), {when_text}")
    print(f"  {sort_kind} : " + ", ".join(os.path.relpath(m, ROOT) if m.startswith(ROOT) else m for m in media_files))
    print(f"  légende ({len(caption)} car.) depuis {os.path.relpath(source, ROOT) if source.startswith(ROOT) else source}"
          + (f", titre « {title_text} »" if sort_kind == "photos" and title_text else ""))
    print(f"  divulgation : {disclosure} ; étiquette IA : {'oui' if ai_flag else 'non'}")

    title_name = content_item.get("titre") or a.contenu
    final = "Publier" if when_at is None else "Programmer"
    but = (("[test] " if a.essai else "") + (f"Publier tout de suite sur TikTok (@{handle}) « {title_name} »" if when_at is None else
                                             f"Programmer sur TikTok (@{handle}) « {title_name} » pour le {when_at:%d/%m/%Y à %H:%M}")
           + ", avec sa légende" + (f" et le son « {a.son} »" if a.son else "") + (" et « Divulguer le contenu »" if disclosure != "aucune" else "")
           + (" et l'étiquette IA" if ai_flag else "") + f" ; le clic final « {final} » reste à vous (tiktok_prepare.py)")
    num = admin("task", "add", account["profil_agents"], but, "--sites", "tiktok.com", "--egress", "home",
                *(["--quiet"] if a.essai or os.environ.get("PUBLIER_SANS_NOTIF")
                  or "1" in (os.environ.get("BOARD_ATTENDED"), os.environ.get("CLAUDE_CODE_SESSION_ATTENDED")) else [])).stdout.strip().splitlines()[-1].strip()
    print(f"  tâche browsie #{num}" + (" (essai, sans notification)" if a.essai else ""))
    if a.essai:
        raw_value = tempfile.mkdtemp(prefix=f"publier-{account['id']}-t{num}-")
    else:
        raw_value = os.path.join(ROOT, "comptes", "releves-bruts", account["id"], f"{now_time:%Y-%m-%d}-t{num}-publication")
        os.makedirs(raw_value, exist_ok=True)
    meta = {"projet": a.projet, "contenu": a.contenu, "compte": account["id"], "profil_agents": account["profil_agents"],
            "handle": handle, "quand": when_at.strftime("%Y-%m-%d %H:%M") if when_at else "maintenant", "son": a.son, "tache": num, "essai": a.essai,
            "debut": now_time.strftime("%Y-%m-%d %H:%M:%S"), "sorte": sort_kind, "medias": media_files, "legende": caption,
            "titre": title_text, "source_legende": source, "divulgation": disclosure, "ia": ai_flag}
    write_meta(raw_value, meta)
    journal = []
    t = Task(num, raw_value, journal)
    try:
        return _prepare_and_note(t, a, meta, raw_value, when_at, handle, sort_kind, media_files, caption, title_text, disclosure, ai_flag)
    finally:
        if a.essai:
            shutil.rmtree(os.path.join(DATA_JEV, "files", num), ignore_errors=True)


def _prepare_and_note(t, a, meta, raw_value, when_at, handle, sort_kind, media_files, caption, title_text, disclosure, ai_flag):
    num, journal = t.num, t.journal
    try:
        code = _prepare(t, a, meta, raw_value, when_at, handle, sort_kind, media_files, caption, title_text, disclosure, ai_flag)
    except Coupure as e:
        print(f"COUPURE INTERNET : {e} ; tâche #{num} laissée telle quelle")
        return EXIT_OFFLINE
    except Human as e:
        print(f"  {e}")
        meta.update(journal=journal, fin="humain")
        write_meta(raw_value, meta)
        return 3
    except Exception as e:
        msg = f"Préparation arrêtée : {e if isinstance(e, (Gap, Refusal, RuntimeError)) else f'{type(e).__name__} {e}'}"
        print("  " + msg)
        meta.update(journal=journal, fin="echec", erreur=str(e))
        write_meta(raw_value, meta)
        try:
            if a.essai:
                admin("task", "result", num, "essai : " + msg[:500])
                admin("task", "set", num, "termine")
            else:
                admin("task", "set", num, "echec", "--detail", msg[:500])
        except (RuntimeError, Coupure):
            pass
        print(f"  pages et captures : {raw_value}")
        return 1
    meta["journal"] = journal
    write_meta(raw_value, meta)
    print(f"  pages et captures : {raw_value}")
    return code


def on_import_page(url):
    return "tiktokstudio/upload" in (url or "")


def open_import(t, clicks=4, reads=4):
    url = None
    for k in range(clicks):
        t.click("Importer", trials=3, first_of_many=True)
        for _ in range(reads):
            time.sleep(2)
            url = t.page().get("url")
            if on_import_page(url):
                return
        t.note(f"« Importer » n'a pas ouvert la page d'import (adresse : {url}), nouveau clic ({k + 1}/{clicks})")
    raise Gap(f"« Importer » n'ouvre pas la page d'import après {clicks} clics (adresse : {url})")


def _prepare(t, a, meta, raw_value, when_at, handle, sort_kind, media_files, caption, title_text, disclosure, ai_flag):
    num = t.num
    when_at = to_studio(when_at)
    if when_at is not None:
        meta["quand_studio"] = when_at.strftime("%Y-%m-%d %H:%M")
        meta["fuseau_studio"] = str(studio_timezone())
    before = read_studio(num, os.path.join(raw_value, "studio-avant.jsonl"))
    if before["needs"]:
        raise Human(f"TikTok Studio demande {before['needs']} sur le profil {meta['profil_agents']} : tâche #{num} passée à l'humain")
    meta["studio_avant"] = {k: before[k] for k in ("publications", "brouillons")}
    t.note(f"Studio avant : {before['publications']} publications, {before['brouillons']} brouillons")

    names_list = []
    dest = os.path.join(DATA_JEV, "files", num)
    os.makedirs(dest, exist_ok=True)
    for i, m in enumerate(media_files, 1):
        base = re.sub(r"[^\w.-]", "-", os.path.basename(m))
        name_value = base if FILE_NAME.match(base) else f"media-{i:02d}{os.path.splitext(m)[1].lower()}"
        target = os.path.join(dest, name_value)
        if os.path.lexists(target):
            os.remove(target)
        shutil.copyfile(m, target)
        names_list.append(name_value)

    out = json_of(admin("jev", num, f"https://www.tiktok.com/@{handle}",
                        "La page du profil est affichée : tu as fini, ne clique sur rien. OU si une connexion, un captcha "
                        "ou un code apparaît : arrête-toi et dis-le.", "--keep", "--budget", "60", timeout=600).stdout)
    if out.get("needs"):
        raise Human(f"la page demande {out['needs']} (profil {meta['profil_agents']}) : tâche #{num} passée à l'humain par browsie")
    t.note(f"profil @{handle} ouvert ({out.get('status')})")
    open_import(t)

    if sort_kind == "photos":
        menu, neighbor = "Photos", "Vidéos"
        try:
            t.click(menu, near=neighbor)
        except Gap:
            t.click(menu, trials=3)
        time.sleep(3)
        for k in range(2):
            if "tab=video" not in (t.page().get("url") or ""):
                break
            if k:
                raise Gap("l'onglet « Photos » de la page d'import ne s'ouvre pas (adresse encore en tab=video)")
            t.click(menu, near=neighbor, trials=3)
            time.sleep(3)
    for k in range(6):
        try:
            t.drop_off(names_list)
            break
        except Gap:
            if k == 5:
                raise
            if k and sort_kind == "video" and not on_import_page(t.page().get("url")):
                open_import(t)
            time.sleep(4)
    import_done(t)

    if a.son:
        add_sound(t, a.son)

    if sort_kind == "photos" and title_text:
        t.type_text(title_text, field_name="Ajoute un titre accrocheur")
    for trial in range(3):
        t.type_text(caption, replace_it=True)
        time.sleep(3)
        p = t.page()
        meta["page_apres_legende"] = p
        try:
            check_caption(p, caption)
            break
        except Gap:
            if trial == 2:
                raise
            t.note(f"légende incomplète dans le champ, nouvelle saisie ({trial + 1}/2)")
            time.sleep(4)
    t.note("légende relue dans le champ : identique (espaces et retours à la ligne mis à part)")

    try:
        t.click("Afficher plus")
    except Gap:
        pass
    if when_at is None:
        try:
            t.choose("Maintenant")
        except Gap as e:
            t.note(f"« Maintenant » non cliqué ({str(e)[:120]}), coché par défaut : vérifié à la relecture")
    else:
        vu = t.choose("Programmer")
        vu = t.allow_scheduling() or vu
        shown_list, seen_date = shown_time(vu, datetime.now(studio_timezone()))
        set_date(t, when_at, seen_date)
        t.click("Qui peut voir cette publication")
        shown_list2, _ = shown_time(t.last, datetime.now(studio_timezone()))
        set_time(t, when_at, shown_list2 + [h for h in shown_list if h not in shown_list2])
        t.click("Qui peut voir cette publication")

    if disclosure != "aucune":
        t.click("Divulguer le contenu de la publication")
        t.click("Ta marque" if disclosure == "ta-marque" else "Contenu de marque")
    if ai_flag:
        t.click("Contenu généré par IA")
        d = t.page().get("dialog") or ""
        if re.search(r"\bActiver\b", d):
            t.click("Activer")

    t.click("Qui peut voir cette publication")
    screen = read_screen(t.last)
    meta["ecran"] = screen
    p = t.page()
    meta["page_finale"] = p
    gaps, screens = [], {}
    for name_value, label in (("B", "Afficher moins"), ("C", "Afficher plus"), ("D", "Afficher moins")):
        try:
            cap = t.click(label)
        except Gap as e:
            gaps.append(f"« {label} » introuvable pour relire la fin du formulaire ({e})")
            break
        screens[name_value] = dict(read_screen(cap), bouton=final_button(cap) if name_value != "C" else None)
    meta["ecrans"] = {k: {x: y for x, y in v.items() if x != "texte"} for k, v in screens.items()}
    if "C" in screens:
        c = screens["C"]
        for k in ("divulgation_interrupteur", "ia"):
            if c.get(k) is not None and screen.get(k) is not None and c[k] != screen[k]:
                gaps.append(f"{k} lu « {screen[k]} » puis « {c[k]} » après avoir redéplié les réglages")
            elif c.get(k) is not None:
                screen[k] = c[k]
        cells = dict(screen.get("divulgation_cases") or {})
        for k, v in (c.get("divulgation_cases") or {}).items():
            if k in cells and cells[k] != v:
                gaps.append(f"case {k} lue « {cells[k]} » puis « {v} » après avoir redéplié les réglages")
            cells[k] = v
        if cells:
            screen["divulgation_cases"] = cells
    gaps = compare(screen, when_at, disclosure, ai_flag) + gaps
    button = (screens.get("D") or screens.get("B") or {}).get("bouton")
    meta["bouton_final"] = button
    final = "Publier" if when_at is None else "Programmer"
    for name_value in ("B", "D"):
        if name_value in screens:
            if screens[name_value]["bouton"] != final:
                gaps.append(f"bouton du bas (écran {name_value}) : {screens[name_value]['bouton'] or 'pas à l’écran'} au lieu de « {final} »")
            for k in ("option", "date", "heure", "visibilite"):
                if screens[name_value].get(k) != screen.get(k):
                    gaps.append(f"{k} relu « {screens[name_value].get(k)} » sur l'écran replié {name_value}, « {screen.get(k)} » avant")
    p = t.page()
    meta["page_finale"] = p
    try:
        check_caption(p, caption)
    except Gap as e:
        gaps.append(str(e))
    if p.get("dialog"):
        gaps.append(f"un dialogue reste ouvert : « {p['dialog'][:200]} »")
    resume_text = (("publication immédiate (« Maintenant » coché)" if when_at is None else f"programmé le {screen.get('date')} à {screen.get('heure')}")
              + f", « {screen.get('visibilite')} »" + (f", son « {a.son} »" if a.son else "")
              + (f", divulgation « {'Ta marque' if disclosure == 'ta-marque' else 'Contenu de marque'} »" if disclosure != "aucune" else "")
              + (", étiquette « Contenu généré par IA »" if ai_flag else "") + f", légende de {len(caption)} caractères")
    print("  écran relu :")
    for k in ("option", "date", "heure", "visibilite", "divulgation_interrupteur", "divulgation_cases", "ia"):
        if k in screen:
            print(f"    {k} : {screen[k]}")
    print(f"    bouton du bas : {button or 'non relu'}")
    print(f"    légende : {'identique, espaces et retours à la ligne mis à part' if not any('légende' in e for e in gaps) else 'écart'} "
          f"({len(caption)} caractères)")
    print(f"    captures : {screen['capture']}" + "".join(f" ; {v['capture']}" for v in screens.values()))
    meta["ecarts"] = gaps
    if gaps:
        raise Gap("écart avec la demande : " + " ; ".join(gaps))

    if a.essai:
        meta["fin"] = "essai conforme"
        admin("task", "result", num, f"essai conforme, abandonné sans clic final : {resume_text}")
        admin("task", "set", num, "termine")
        t.note("essai : formulaire conforme, tâche close sans clic final (le navigateur de la tâche part avec le formulaire)")
        clean_one = draft_control(meta, raw_value, before)
        meta["fin"] = "essai conforme" if clean_one else "essai : Studio a changé ou illisible"
        return 0 if clean_one else 1
    state, retries = wait_for_check(t, (screens.get("D") or {}).get("texte", ""))
    meta["verification_contenu"] = {"etat": state, "reessais": retries}
    if retries or state not in CHECK_PASSED:
        p = t.page()
        meta["page_finale"] = p
        check_caption(p, caption)
        if p.get("dialog"):
            raise Gap(f"un dialogue est ouvert après la vérification de contenu : « {p['dialog'][:200]} »")
    detail = (check_alert(state, final)
              + f"Prêt sur TikTok Studio (@{handle}) : {'vidéo' if sort_kind == 'video' else f'carrousel de {len(media_files)} images'} "
              f"« {meta['contenu']} », {resume_text} (relu à l'écran"
              + ("; divulgation et étiquette IA sous « Afficher plus »" if disclosure != "aucune" or ai_flag else "") + "). "
              + f"Reste à toi : cliquer « {final} » en bas. "
              + (f"Ensuite : python3 -I tableau/tiktok_prepare.py --verifier {meta['projet']} {meta['contenu']} --compte {meta['compte']}"
                 if when_at is not None else "Ensuite : la ligne « publiée » du registre (ledger.py publication, avec le lien du post)."))
    admin("task", "set", num, "a_valider", "--click", final, "--detail", detail)
    meta["fin"] = "a_valider"
    print(f"  tâche #{num} en a_valider : {detail}")
    return 0


def add_sound(t, sound):
    research, artist = sound, None
    if " | " in sound:
        sound, artist = (x.strip() for x in sound.split(" | ", 1))
        research = f"{sound} {artist}"
    t.click("Ajouter un son", trials=3)
    time.sleep(2)
    t.type_text(research, field_name="Rechercher des sons")
    time.sleep(4)
    try:
        t.click(research.lower())
    except Gap:
        pass
    time.sleep(4)
    cap = t.click("Use", near=artist or sound, trials=2, waiting=3)
    time.sleep(2)
    _, rows_list = ocr(cap) if cap else (None, [])
    read_value = sound_block(cap, rows_list)
    if read_value:
        gap = sound_gap(read_value, sound, artist)
        if gap:
            raise Gap(f"{gap} (capture : {cap})")
        t.note(f"son « {read_value['titre']} » de {read_value['artiste']} relu dans le formulaire")
        return
    import difflib
    target = norm(sound).lower()
    near = lambda t: target in norm(t).lower() or difflib.SequenceMatcher(None, target, norm(t).lower()).ratio() >= 0.8
    if not any(near(l["texte"]) for l in rows_list):
        raise Gap(f"son « {sound} » pas relu dans le formulaire après « Use » (capture : {cap})")
    t.note(f"son « {sound} » relu dans le formulaire (bloc « Son » illisible : page entière)")


def _flat(s):
    return re.sub(r"[^0-9a-z]+", " ", unicodedata.normalize("NFKD", s or "").encode("ascii", "ignore").decode().lower()).strip()


def _near_start(target, read_value, threshold=0.85):
    import difflib
    c, words = _flat(target).split(), _flat(read_value).split()
    if not c or len(words) < len(c):
        return False
    start_at = " ".join(words[:len(c)])
    return start_at == " ".join(c) or difflib.SequenceMatcher(None, " ".join(c), start_at).ratio() >= threshold


def sound_block(cap, rows_list):
    if not cap:
        return None
    from PIL import Image
    im = Image.open(cap).convert("L")
    buttons = [m for l in rows_list for m in l["mots"] if re.fullmatch(r"\W{0,2}Remplacer\W{0,2}", m["t"])]
    for b in sorted(buttons, key=lambda m: m["y"]):
        zone = im.crop((max(0, b["x"] - 235), max(0, b["y"] - 30), max(1, b["x"] - 50), b["y"] + 32))
        zone = zone.resize((zone.width * 3, zone.height * 3), Image.LANCZOS)
        with tempfile.NamedTemporaryFile(suffix=".png") as f:
            zone.save(f.name)
            text_value = subprocess.run(["tesseract", f.name, "-", "-l", "eng+fra", "--psm", "6"], capture_output=True, text=True,
                                   timeout=60).stdout
        rows = [norm(x) for x in text_value.splitlines() if norm(x)]
        for i, row in enumerate(rows):
            m = re.match(r"^\d{1,2}\s*[:.]\s*\d{2}\s*\S?\s+(.+)$", row)
            if m and i:
                return {"titre": rows[i - 1], "artiste": m.group(1), "brut": rows}
    return None


def sound_gap(read_value, title_text, artist=None):
    if not _near_start(title_text, read_value["titre"]):
        return f"son « {title_text} » pas posé : le bloc « Son » affiche « {read_value['titre']} » de {read_value['artiste']}"
    if artist and not _near_start(artist, read_value["artiste"]) and f" {_flat(artist)} " not in f" {_flat(read_value['artiste'])} ":
        return (f"son « {title_text} » de {artist} pas posé : le bloc « Son » affiche « {read_value['titre']} » de {read_value['artiste']} "
                "(même titre, autre artiste)")
    return None


def import_done(t, delai=900):
    end_value = time.time() + delai
    while time.time() < end_value:
        p = t.page()
        d = (p.get("dialog") or "").strip()
        if d:
            if re.search(r"J'ai compris", d):
                t.click("J'ai compris")
                continue
            if re.search(r"Activer les vérifications automatiques du contenu", d):
                t.click("Activer")
                continue
            raise Gap(f"dialogue inattendu après l'import : « {d[:300]} »")
        cap = t.capture_without_click()
        if not cap:
            time.sleep(5)
            continue
        _, rows_list = ocr(cap)
        text_value = (p.get("text") or "") + "\n" + "\n".join(l["texte"] for l in rows_list)
        if re.search(r"\d+(?:[.,]\d+)?\s*[KMG]B\s*/\s*\d|restante|Importation en cours|Téléversement", text_value, re.I):
            time.sleep(5)
            continue
        if re.search(r"Description|Import[ée]\s*[（(]\s*\d|Remplacer", text_value):
            t.note("import terminé")
            return
        time.sleep(5)
    raise Gap(f"import pas terminé après {delai // 60} min")


def check_caption(p, caption):
    field_name = (p.get("field") or {}).get("text") or ""
    if norm(field_name) == norm(caption):
        return
    if p.get("typed_present"):
        surplus = norm(field_name).replace(norm(caption), "").strip()
        raise Gap(f"la légende est dans le champ, avec en plus : « {surplus[:120]} »")
    raise Gap(f"légende absente ou modifiée dans le champ (lu : « {field_name[:160]} »)")


def draft_control(meta, raw_value, before):
    num = admin("task", "add", meta["profil_agents"], f"[test] contrôle après essai de publication #{meta['tache']} : brouillons "
                "dans TikTok Studio", "--sites", "tiktok.com", "--egress", "home", "--quiet").stdout.strip().splitlines()[-1]
    try:
        after_item = read_studio(num, os.path.join(raw_value, "studio-apres.jsonl"))
        meta["studio_apres"] = {k: after_item[k] for k in ("publications", "brouillons")}
        print(f"  Studio avant : {before['publications']} publications, {before['brouillons']} brouillons ; après (tâche #{num}) : "
              f"{after_item['publications']} publications, {after_item['brouillons']} brouillons")
        admin("task", "result", num, f"essai #{meta['tache']} : {after_item['publications']} publications, {after_item['brouillons']} brouillons")
    finally:
        admin("task", "set", num, "termine")
    read_items = all(isinstance(x[k], int) for x in (before, after_item) for k in ("publications", "brouillons"))
    if read_items and before["publications"] and not after_item["publications"]:
        read_items = False
    if not read_items:
        print("  ÉCART : nombres de Studio illisibles avant ou après l'essai, rien ne prouve qu'il n'a rien laissé")
        return False
    if after_item["publications"] > before["publications"] or after_item["brouillons"] > before["brouillons"]:
        print("  ÉCART : Studio compte plus de publications ou de brouillons qu'avant l'essai : à regarder tout de suite")
        return False
    return True



DATE_STUDIO = re.compile(r"(\d{1,2})\s+(" + "|".join(MONTHS) + r")\.?(?:\s+(\d{4}))?,?\s+(\d{1,2}):(\d\d)", re.I)


def studio_date(row, read_on):
    m = DATE_STUDIO.fullmatch((row or "").strip())
    if not m:
        return None
    month = [x.lower() for x in MONTHS].index(m.group(2).lower()) + 1
    ans = [int(m.group(3))] if m.group(3) else [read_on.year - 1, read_on.year, read_on.year + 1]
    cands = []
    for an in ans:
        try:
            cands.append(datetime(an, month, int(m.group(1)), int(m.group(4)), int(m.group(5))))
        except ValueError:
            pass
    return min(cands, key=lambda d: abs(d - read_on)) if cands else None


def analyze_studio(cards, text_value, caption, when_at, read_on):
    start_at = norm(caption)[:60]
    if len(start_at) < 20:
        return {"erreur": f"légende trop courte pour reconnaître le post sans doute ({len(start_at)} caractères)"}
    rows_list = (text_value or "").split("\n")
    idx = [i for i, l in enumerate(rows_list) if norm(l).startswith(start_at)]
    urls = sorted({c.get("u") for c in cards if c.get("u") and norm(c.get("c") or c.get("t") or "").startswith(start_at)})
    if not idx and not urls:
        return None
    if len(idx) > 1 or len(urls) > 1:
        return {"erreur": f"{max(len(idx), len(urls))} posts commencent par cette légende dans Studio : impossible de choisir"}
    d = None
    if idx:
        for l in rows_list[idx[0] + 1: idx[0] + 4]:
            d = studio_date(l, read_on)
            if d:
                break
    ok = d == when_at
    return {"url": urls[0] if urls else None, "texte": "\n".join(rows_list[idx[0]: idx[0] + 4]) if idx else "",
            "date_vue": d.strftime("%Y-%m-%d %H:%M") if d else None, "programme": bool(ok and d > read_on), "a_l_heure": ok}


def check(a):
    account = account_of(a.compte)
    content_item = content_of(a.projet, a.contenu)
    folder = os.path.join(ROOT, content_item["dossier"])
    prepared = sorted(glob.glob(os.path.join(ROOT, "comptes", "releves-bruts", account["id"], "*-publication", "meta.json")),
                   key=os.path.getmtime)
    prep = None
    for f in reversed(prepared):
        m = json.load(open(f, encoding="utf-8"))
        if m.get("projet") == a.projet and m.get("contenu") == a.contenu and m.get("fin") == "a_valider":
            prep = m
            break
    caption = (prep or {}).get("legende") or request_of(folder, a.legende)[0]
    q = a.quand or (prep or {}).get("quand")
    if not caption or not q:
        sys.exit("Rien à vérifier : aucune préparation archivée pour ce contenu (donner --quand et une légende)")
    if q == "maintenant":
        sys.exit("Préparation « --maintenant » : rien de programmé à vérifier ; la ligne « publiée » s'écrit avec ledger.py publication")
    when_at = datetime.fromisoformat(q)
    busy = profile_busy(account["profil_agents"])
    if busy:
        sys.exit(f"Le profil browsie {account['profil_agents']} a déjà une tâche en cours ({busy}) : une seule à la fois")
    handle = account["identifiant"].lstrip("@")
    num = admin("task", "add", account["profil_agents"], ("[test] " if a.essai else "") + f"[contrôle] Vérifier dans TikTok Studio "
                f"(@{handle}) que « {content_item.get('titre') or a.contenu} » est programmé le {when_at:%d/%m/%Y à %H:%M} "
                "(tiktok_prepare.py --verify)", "--sites", "tiktok.com", "--egress", "home", "--quiet"
                ).stdout.strip().splitlines()[-1].strip()
    read_on = datetime.now()
    raw_value = tempfile.mkdtemp(prefix=f"verifier-{account['id']}-t{num}-") if a.essai else \
        os.path.join(ROOT, "comptes", "releves-bruts", account["id"], f"{read_on:%Y-%m-%d}-t{num}-verification")
    os.makedirs(raw_value, exist_ok=True)
    print(f"Vérification de {a.projet}/{a.contenu} sur @{handle} (prévu le {when_at:%d/%m/%Y à %H:%M}) : tâche browsie #{num}")
    meta = {"projet": a.projet, "contenu": a.contenu, "compte": account["id"], "quand": q, "tache": num,
            "preparation": (prep or {}).get("tache"), "lu_le": read_on.strftime("%Y-%m-%d %H:%M:%S")}
    result = "vérification interrompue"
    try:
        code, result = _check(a, account, when_at, caption, num, raw_value, read_on, meta)
        return code
    except Coupure as e:
        print(f"COUPURE INTERNET : {e} ; tâche #{num} laissée telle quelle")
        result = None
        return EXIT_OFFLINE
    except Exception as e:
        result = f"erreur : {type(e).__name__} {e}"
        print("  " + result)
        return 1
    finally:
        write_meta(raw_value, dict(meta, fin=result))
        if result is not None:
            try:
                admin("task", "result", num, result[:900])
                admin("task", "set", num, "termine")
            except (RuntimeError, Coupure, subprocess.TimeoutExpired):
                pass
        if result and result.startswith(("programmée", "l'heure prévue est passée")) and not a.essai:
            close_preparation((prep or {}).get("tache"), num, result)


def close_preparation(prep_no, num, result):
    if not prep_no:
        return
    try:
        t = json.loads(admin("task", "show", str(prep_no)).stdout.split("\n}\n")[0] + "\n}")
        if t.get("status") == "a_valider":
            admin("task", "result", str(prep_no), f"{result[:800]} (relu par la tâche #{num})")
            admin("task", "set", str(prep_no), "termine")
            print(f"  tâche de préparation #{prep_no} close (programmation relue)")
    except (RuntimeError, Coupure, subprocess.TimeoutExpired, ValueError) as e:
        print(f"  tâche de préparation #{prep_no} laissée telle quelle : {e}")


def _check(a, account, when_at, caption, num, raw_value, read_on, meta):
    dialog = dialog_alert(meta.get("preparation"))
    st = read_studio(num, os.path.join(raw_value, "studio.jsonl"))
    if st["needs"]:
        print(f"  TikTok Studio demande {st['needs']} : tâche #{num} laissée à l'humain (browsie l'a passée en {st['needs']})")
        return 3, None
    if st["publications"] is None:
        print("  liste de Studio illisible (pas de « Publications N ») : rien n'est écrit")
        return 1, "liste de Studio illisible : rien n'est écrit"
    paris_when, fz = when_at, studio_timezone()
    when_at, read_on = to_studio(when_at, fz), to_studio(read_on, fz)
    res = analyze_studio(st["cartes"], st["texte"], caption, when_at, read_on)
    if not res and len(st["cartes"]) >= 8:
        st2 = read_studio(num, os.path.join(raw_value, "studio-defile.jsonl"), scroll=8)
        res2 = analyze_studio(st2["cartes"], st2["texte"], caption, when_at, read_on) if not st2["needs"] else None
        if res2:
            st, res = st2, res2
    meta["resultat"] = res
    if not res:
        msg = f"aucune publication de Studio ne commence par la légende ({len(st['cartes'])} cartes lues) : pas encore programmé"
        msg = f"{dialog} ; {msg}" if dialog else msg
        print("  " + msg + " ; rien n'est écrit")
        return 2, msg
    if res.get("erreur"):
        print(f"  {res['erreur']} ; rien n'est écrit")
        return 1, res["erreur"]
    res["date_vue_studio"], res["date_vue"] = res.get("date_vue"), de_studio(res.get("date_vue"), fz)
    print(f"  carte trouvée : {res['url']} ; date affichée {res['date_vue_studio']} dans Studio ({fz}), "
          f"soit {res['date_vue']} à Paris (lu le {read_on:%d/%m à %H:%M} heure de Studio)")
    if not res["url"]:
        msg = f"la ligne du post est dans Studio ({res['date_vue']}) mais pas son lien : rien n'est écrit"
        print("  " + msg)
        return 1, msg
    if not res["a_l_heure"]:
        msg = (f"écart : Studio montre {res['date_vue'] or 'une date illisible'} au lieu de {paris_when:%Y-%m-%d %H:%M} (Paris) ; "
               f"la ligne « programmée » n'est pas écrite. Si le post est déjà en ligne : ledger.py publication {a.projet} "
               f"{a.contenu} --compte {account['id']} --url {res['url']} --date-pub \"{res['date_vue']}\" --etat publiée")
        print("  " + msg)
        return 1, msg
    if not res["programme"]:
        msg = (f"l'heure prévue est passée : Studio montre le post en ligne depuis {res['date_vue']}, la minute demandée. "
               f"Rien n'est écrit ; pour le noter : ledger.py publication {a.projet} {a.contenu} --compte {account['id']} "
               f"--url {res['url']} --date-pub \"{res['date_vue']}\" --etat publiée")
        print("  " + msg)
        return 2, msg
    state = "programmée"
    cmd = ["publication", a.projet, a.contenu, "--compte", account["id"], "--url", res["url"], "--date-pub",
           paris_when.strftime("%Y-%m-%d %H:%M"), "--etat", state, "--source",
           f"tiktok_prepare.py : browsie #{meta['preparation'] or '?'}, vu programmé à l'heure demandée dans TikTok Studio "
           f"#{num} ({os.path.relpath(raw_value, ROOT) if not a.essai else 'essai'})"]
    if a.essai:
        print("  (essai) ledger.py " + " ".join(cmd))
    else:
        r = subprocess.run([sys.executable, "-I", os.path.join(HERE, "ledger.py"), *cmd], capture_output=True, text=True)
        if r.returncode:
            msg = f"refusé par ledger.py : {r.stderr.strip()[-300:]}"
            print("  " + msg)
            return 1, msg
        print("  " + r.stdout.strip())
    return 0, f"{state} dans Studio le {res['date_vue']} : {res['url']}" + (" (essai : rien d'écrit)" if a.essai else "")


def replay_it(folder):
    meta = json.load(open(os.path.join(folder, "meta.json"), encoding="utf-8"))
    cap = (meta.get("ecran") or {}).get("capture")
    if not cap or not os.path.exists(cap):
        cap = os.path.join(folder, os.path.basename(cap)) if cap else None
    if not cap or not os.path.exists(cap):
        sys.exit("Pas de capture finale dans ce dossier")
    vu = read_screen(cap)
    for k, v in ((meta.get("ecrans") or {}).get("C") or {}).items():
        if k in ("divulgation_interrupteur", "divulgation_cases", "ia") and vu.get(k) is None:
            vu[k] = v
    q = meta.get("quand_studio") or meta.get("quand")
    gaps = compare(vu, None if q in (None, "maintenant") else datetime.fromisoformat(q), meta["divulgation"], meta["ia"])
    for name_value in ("B", "D"):
        cap_n = ((meta.get("ecrans") or {}).get(name_value) or {}).get("capture")
        if cap_n and os.path.exists(cap_n):
            vu[f"bouton_{name_value}"] = final_button(cap_n)
            if vu[f"bouton_{name_value}"] != "Programmer":
                gaps.append(f"bouton du bas (écran {name_value}) : {vu[f'bouton_{name_value}'] or 'pas à l’écran'}")
    print(json.dumps({k: v for k, v in vu.items() if k != "texte"}, ensure_ascii=False, indent=1))
    print("écarts : " + ("; ".join(gaps) if gaps else "aucun"))
    return 1 if gaps else 0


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
        sys.exit(replay_it(a.rejouer))
    if not (a.projet and a.contenu and a.compte):
        ap.error("donner <projet> <contenu> --compte <id>")
    if a.verifier:
        sys.exit(check(a))
    if not a.quand and not a.maintenant:
        ap.error("--quand \"AAAA-MM-JJ HH:MM\" (ou --maintenant) est obligatoire")
    if a.quand and a.maintenant:
        ap.error("--quand ou --maintenant, pas les deux")
    if a.son and not a.son_du_proprietaire:
        ap.error("--sound refusé : la musique s'ajoute à la main dans browsie avant le clic. Préparer sans --sound, "
                 "sauf si le propriétaire a donné le titre à l'avance (alors --sound \"Titre\" --sound-from-owner)")
    sys.exit(prepare_it(a))


former_names.install(__name__)

if __name__ == "__main__":
    main()
