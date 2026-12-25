#!/usr/bin/env python3
"""Context given to the model that drafts replies (board/replies.py), taken from your data, not from the model:

- the full caption of the commented post: the comment registry keeps only its first 100 characters. Source: the official
  TikTok API reading (`comptes/releves-bruts/<account>/*-api-*/videos.json`, field `title`), else the TikTok Studio text
  (`studio.jsonl`), else the 100 characters;
- the call to action of the post ("Send WORD with your product in a comment") and its word, read in every caption: the
  keywords of an account follow its posts, with no list to keep (`mots_cles` of the reply settings adds to it).

    python3 board/reply_context.py calls <account>   # calls and keywords read in the posts
"""
import glob
import json
import os
import re
import sys
import unicodedata

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import config  # noqa: E402
import tiktok_inbox  # noqa: E402

ROOT = config.ROOT
RAW = os.path.join(ROOT, "comptes", "releves-bruts")
cover_key = tiktok_inbox.cover_key


def words(text_value):
    """Lower case words without accents nor punctuation ("Marché !" gives ['marche'])."""
    t = unicodedata.normalize("NFD", (text_value or "").lower())
    return re.findall(r"[a-z0-9]+", "".join(c for c in t if unicodedata.category(c) != "Mn"))


def _spaces(t):
    return " ".join((t or "").split())


# ---------------------------------------------------------------- full captions

_captions = {}


def captions(account_id):
    """Full captions of the account's posts: the API (every reading, the latest wins), then the TikTok Studio lines (a
    post the API does not have: deleted, too recent)."""
    if account_id in _captions:
        return _captions[account_id]
    seen = {}
    for f in sorted(glob.glob(os.path.join(RAW, account_id, "*-api-*", "videos.json"))):
        try:
            for v in json.load(open(f, encoding="utf-8")):
                if v.get("title"):
                    seen[v.get("id") or v["title"][:100]] = _spaces(v["title"])
        except (OSError, ValueError, TypeError, AttributeError):
            continue
    studio = []
    for f in sorted(glob.glob(os.path.join(RAW, account_id, "*", "studio.jsonl"))):
        try:
            for line in open(f, encoding="utf-8"):
                d = json.loads(line)
                t = d.get("text") if isinstance(d, dict) else None
                if isinstance(t, str):   # recent readings are {url, body} captures without this text
                    studio += [_spaces(x) for x in t.split("\n") if len(x) > 100]
        except (OSError, ValueError, AttributeError):
            continue
    _captions[account_id] = list(seen.values()) + studio
    return _captions[account_id]


_covers = {}


def post_by_cover(account_id, cover):
    """Full caption of the account's post whose picture has this key, or "" (another account's post, or never read).
    Sources: the official API (videos.json, cover_image_url) then the archived TikTok Studio JSON (coverUrl and desc)."""
    if not cover:
        return ""
    if account_id not in _covers:
        index = {}
        for f in sorted(glob.glob(os.path.join(RAW, account_id, "*", "studio*.jsonl"))):
            try:
                for line in open(f, encoding="utf-8"):
                    _studio_items(line, index)
            except OSError:
                continue
        for f in sorted(glob.glob(os.path.join(RAW, account_id, "*-api-*", "videos.json"))):
            try:
                for v in json.load(open(f, encoding="utf-8")):
                    k = cover_key(v.get("cover_image_url"))
                    if k and v.get("title"):
                        index[k] = _spaces(v["title"])
            except (OSError, ValueError, TypeError, AttributeError):
                continue
        _covers[account_id] = index
    return _covers[account_id].get(cover, "")


def _studio_items(line, index):
    """Adds to index the posts (cover key to caption) of one studio.jsonl line: a {url, body} capture whose body is the
    page's JSON, or an old text line (ignored)."""
    try:
        d = json.loads(line)
    except ValueError:
        return
    stack = [d]
    while stack:
        o = stack.pop()
        if isinstance(o, str) and o[:1] in "{[":
            try:
                stack.append(json.loads(o))
            except ValueError:
                pass
        elif isinstance(o, list):
            stack += o
        elif isinstance(o, dict):
            if isinstance(o.get("desc"), str) and isinstance(o.get("coverUrl"), list) and o["desc"]:
                for u in o["coverUrl"]:
                    k = cover_key(u)
                    if k:
                        index.setdefault(k, _spaces(o["desc"]))
            stack += list(o.values())


def full_caption(account_id, start):
    """The caption whose first 100 characters the registry kept (`start`); else `start` itself."""
    d = _spaces(start)
    if len(d) < 20:
        return start or ""
    for t in captions(account_id):
        if t.startswith(d):
            return t
    return start


def prepared_replies(paths):
    """Texts you prepared per post in your project files: sections "## post title", a line "Word: **WORD**" (or "Mot :")
    then the message to send, between ``` fences. Returns [(title, WORD, text on one line)]."""
    out = []
    for p in paths:
        try:
            t = open(os.path.join(ROOT, p), encoding="utf-8").read()
        except OSError:
            continue
        for sec in re.split(r"\n(?=## )", t):
            title = sec.split("\n", 1)[0].lstrip("# ").strip()
            for m in re.finditer(r"^(?:Mot|Word|Keyword) ?: \*\*([^*]+)\*\*\s*\n+```[^\n]*\n(.*?)\n```", sec, re.M | re.S):
                out.append((title, m.group(1).strip().upper(), _spaces(m.group(2))))
    return out


def prepared_reply(prepared, word, caption=""):
    """The text prepared for this word; several posts with the same word: the one whose title shares the most words with
    the caption of the shared post, else the last one (the most recent post)."""
    found = [p for p in prepared if words(p[1]) == words(word)]
    if not found:
        return ""
    if caption and len(found) > 1:
        cw = set(words(caption))
        found = sorted(found, key=lambda p: len(set(words(p[0])) & cw))   # stable sort: on a tie, the file's order
    return found[-1][2]


# ---------------------------------------------------------------- call to action and keywords (French and English)

# A call verb followed by a word in capitals ("Commente USINE", "Comment FACTORY", "DM LIST"). The French question word
# "comment" followed by an acronym does not count: the word must then be followed by punctuation or "or / + / below".
_VERB = (r"(?:[Cc]ommente[sz]?|[Ee]nvoie[sz]?|[Ee]nvoyez|[ÉéEe]cris|[ÉéEe]crivez|[Rr]éponds|[Rr]épondez|[Tt]ape[sz]?|"
         r"[Mm]ets|[Mm]ettez|[Tt]ype|[Dd]rop|[Ss]end|[Ww]rite|[Rr]eply|DM)(?:-(?:moi|nous|le|me))?")
_NEXT = r"\s+(?:le mot\s+|the word\s+|moi\s+|me\s+|us\s+)?[«\"“']?\s*([A-ZÀ-Ý][A-ZÀ-Ý0-9]{2,})\b"
CALL = re.compile(r"\b(?:" + _VERB + _NEXT + r"|[Cc]omment" + _NEXT
                  + r"(?=\s*(?:$|[.,;:!+»\"”)]|\s(?:or|and|below|to|for|by|in|on|\+|&)\b)))")
NOT_A_KEYWORD = {"OUI", "NON", "YES", "NO", "OK", "TIKTOK", "DM"}


def calls(caption):
    """[(sentence of the call, word)] of a caption, in order ("FACTORY or VISA": both)."""
    out = []
    for m in CALL.finditer(caption or ""):
        word = m.group(1) or m.group(2)
        if word in NOT_A_KEYWORD:
            continue
        start = max(caption.rfind(c, 0, m.start()) for c in ".!?\n") + 1
        ends = [i for i in (caption.find(c, m.end()) for c in ".!?\n") if i >= 0]
        sentence = caption[start:(min(ends) + 1 if ends else len(caption))].strip()[:300]
        out.append((sentence, word))
        rest = caption[m.end():m.end() + 80]
        while (n := re.match(r"\s*(?:ou|or|et|and|/|,)\s*([A-ZÀ-Ý][A-ZÀ-Ý0-9]{2,})\b", rest)):
            if n.group(1) not in NOT_A_KEYWORD:
                out.append((sentence, n.group(1)))
            rest = rest[n.end():]
    return out


def first_call(caption):
    """(sentence of the first call, word), or ("", "")."""
    a = calls(caption)
    return a[0] if a else ("", "")


def keywords(account_id, extra=()):
    """Words asked by the account's posts (read in the captions) and those of the settings, normalised."""
    found = {words(m)[0] for t in captions(account_id) for _, m in calls(t) if words(m)}
    return found | {m[0] for k in extra if (m := words(k))}


GREETINGS = {"bonjour", "bonsoir", "salut", "slt", "coucou", "cc", "hello", "hi", "hey", "yo", "salam", "salamalikoum"}


def keyword(text_value, known, post_words=()):
    """The keyword (normalised, "" otherwise) of a short comment starting with a keyword, alone or followed by a product,
    as in the call "WORD + your product". Whole words only ("Marcher" is not "marché"; "nice project" does not count: first
    word, after a greeting or a mention). A false keyword only costs one more draft, that you review.

    post_words: the call words of the commented post. Under that post its word also counts past the first place, or cut in
    two ("Check list" for CHECKLIST). Matching is on words, not on embeddings: measured on one keyword account, the cosine
    between comment and call separates nothing."""
    t = re.sub(r"@\S+", " ", text_value or "")
    m = words(t)
    while m and m[0] in GREETINGS:
        m = m[1:]
    if not 0 < len(m) <= 12:
        return ""
    if known and m[0] in known:
        return m[0]
    own = {w[0] for k in post_words if (w := words(k))}
    return next((w for w in m if w in own), "") or next((a + b for a, b in zip(m, m[1:]) if a + b in own), "")


def is_keyword(text_value, known, post_words=()):
    return bool(keyword(text_value, known, post_words))


# ---------------------------------------------------------------- company names of a draft

_COMPANY_WORD = (r"(?:Co|Ltd|Inc|Industrial|Industry|Industries|Trading|Trade|Garments?|Technology|Tech|Packaging|Printing|"
                 r"Factory|Manufacturing|Manufacturer|Textiles?|Group|Crafts?|Electronics?|Machinery|Products|Import|Export|"
                 r"Imp|Exp|Apparel|Fashion|Materials?|Plastics?|Paper|Cosmetics?|Furniture|Toys?|Shoes|Bags?|Leather|"
                 r"Jewelry|Footwear|Knitting|Socks|Goods|Gifts?|Holdings?|Clothing|Hair|Sports|Accessories|Communication|"
                 r"Metal|Steel|Glass|Ceramics?|Printing|Package|Decoration|Commerce|Logistics|Supply|Enterprise)")
COMPANY_NAME = re.compile(r"\b(?:(?:[A-Z][\w'&.()-]*|&)\s+){1,6}" + _COMPANY_WORD + r"\b")

# sentence words that may precede a name
LEADING = {"regarde", "voici", "voila", "essaie", "contacte", "vois", "va", "chez", "pour", "avec", "et", "ou", "sur",
           "check", "try", "see", "contact", "at", "with", "and", "or", "the", "for", "on"}


def unknown_names(text_value, allowed):
    """Company names of a draft that are in none of the allowed texts (comment, caption): flagged on the draft for review.
    A name is allowed when all its words are in one allowed text; only a leading sentence word may be dropped, never an
    invented prefix."""
    sets = [set(words(p)) for p in allowed if p]
    out = []
    for m in COMPANY_NAME.finditer(text_value or ""):
        w = words(m.group(0))
        if not any(set(w) <= e or (w[0] in LEADING and len(w) > 2 and set(w[1:]) <= e) for e in sets):
            out.append(m.group(0))
    return out


def main(argv=None):
    argv = list(sys.argv[1:] if argv is None else argv)
    if len(argv) > 1 and argv[0] in ("calls", "appels"):
        for t in captions(argv[1]):
            sentence, word = first_call(t)
            if word:
                print(f"{word:12} | {sentence[:150]}")
        print("keywords:", sorted(keywords(argv[1])))
    else:
        print(__doc__)


if __name__ == "__main__":
    main()
