#!/usr/bin/env python3
"""Draft replies to the comments and private messages of your accounts, with the model you configured. Nothing is sent:
the drafts go to the review queue of your scheduler, and a sender of yours sends what you approved.

    python3 board/replies.py [<account> ...]    # every account that has a registry, else those named
    python3 board/replies.py --dry-run          # shows the drafts, writes nothing (registries untouched)
    python3 board/replies.py --replay 7 <account>   # simulation: every comment of the last 7 days, whatever its status,
                                                    # sorted and drafted; nothing is written

Run by a scheduler that sets `ROUTINES_PASSAGE` (a folder for this run): the drafts go to `brouillons.json` there, one
per reply, with ref = <account>|<yt|ttc|ttm|fbc|igc>|<id> so that the sender finds the comment again. Without it they are
only printed.

Settings per account (voice, rules, length limit, maximum age, messages): `comptes/reponses.toml` (or `replies.toml`).
Input: `comptes/commentaires/<account>.tsv` (status "à répondre") and `comptes/messages/<account>.tsv` ("à lire", when
messages = true). After the run: "réponse proposée", or "ignoré" (the model found nothing to answer).
Accounts with `tri` are sorted by relevance before drafting, and offer an "exit" (a test, a book, a story form) now and
then, as the code decides. The model: board/model_engine.py. The prompts: board/reply_texts.toml, `BOARD_REPLY_TEXTS`.
"""
import argparse
import csv
import json
import math
import os
import re
import string
import sys
import time
import tomllib
from datetime import datetime, timedelta

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import accounts as C  # noqa: E402
import cli  # noqa: E402
import collect as collector  # noqa: E402
import comments_youtube as Y  # noqa: E402
import config  # noqa: E402
import embeddings as E  # noqa: E402
import former_names  # noqa: E402
import model_engine as M  # noqa: E402
import reply_context as X  # noqa: E402
import tiktok_inbox as I  # noqa: E402

ROOT = collector.ROOT
BATCH = 25   # comments per model call
NO_URL_COMMENTS = ("ttc", "fbc", "igc")   # never a URL in these comments: not clickable
PLATFORM_KIND = {"youtube": "yt", "facebook": "fbc", "instagram": "igc"}   # tiktok: "ttc"
LIMIT_CODE = M.LIMIT
DATE_DMY = re.compile(r"^(\d{1,2})/(\d{1,2})/(\d{4})$")


# ---- texts --------------------------------------------------------------------------------------------------------

_texts = {}


def texts():
    """board/reply_texts.toml, each key replaced by the one of `BOARD_REPLY_TEXTS` when that file has it."""
    path = os.path.expanduser(config.get("BOARD_REPLY_TEXTS"))
    if path not in _texts:
        with open(os.path.join(HERE, "reply_texts.toml"), "rb") as f:
            base = tomllib.load(f)
        if path:
            with open(path, "rb") as f:
                for name, value in tomllib.load(f).items():
                    if isinstance(value, dict):
                        base.setdefault(name, {}).update(value)
                    else:
                        base[name] = value
        _texts[path] = base
    return _texts[path]


def say(section, key, **values):
    return string.Template(texts()[section][key]).safe_substitute(values)


def pattern(name):
    return re.compile(texts()["filters"][name], re.I)


def field(name):
    return texts()["fields"][name]


# ---- settings -----------------------------------------------------------------------------------------------------

# English spellings of the setting keys (the stored names are accepted as they are)
SETTING_ALIASES = {
    "max_age_days": "age_max_jours", "limit": "limite", "message_limit": "limite_messages",
    "message_max_age_days": "age_max_jours_messages", "keywords": "mots_cles", "keyword_max_age_days": "age_max_jours_mots_cles",
    "allowed_links": "liens_permis", "message_rules": "regles_messages", "rules": "regles", "voice": "voix", "context": "contexte",
    "language": "langue_recherche", "sorting": "tri", "per_video_share": "part_video", "priorities": "priorites",
    "exit_share": "redirections_part", "exits": "sorties", "exit_rules": "regles_sorties", "exit_where": "ou_lien",
    "character": "personnage", "criteria": "criteres", "max_drafts": "brouillons_max", "track": "trame",
    "no_help_numbers": "sans_numero", "send_gap_s": "ecart_envoi_s", "ip_gap_s": "ecart_ip_s", "max_sends_per_hour": "max_envois_heure",
}


def settings_path():
    english = os.path.join(ROOT, "comptes", "replies.toml")
    return english if os.path.exists(english) else os.path.join(ROOT, "comptes", "reponses.toml")


def _named(table):
    return {SETTING_ALIASES.get(k, k): v for k, v in table.items()}


def settings(account_id):
    """Settings of one account: [defaut], then its sorting profile ([tris.<name>]), then [comptes.<id>]; rules add up."""
    with open(settings_path(), "rb") as f:
        d = tomllib.load(f)
    base = _named(d.get("defaut", d.get("default", {})))
    own = _named(d.get("comptes", d.get("accounts", {})).get(account_id, {}))
    rules = list(base.get("regles", [])) + list(own.get("regles", []))
    message_rules = list(base.get("regles_messages", [])) + list(own.get("regles_messages", []))
    if isinstance(own.get("tri"), str):   # criteria, cap and exits shared by a profile, each key replaceable by the account
        base.update(_named(d.get("tris", d.get("sorting_profiles", {})).get(own["tri"], {})))
    base.update(own)
    base["regles"], base["regles_messages"] = rules, message_rules
    base.setdefault("voix", "")
    base.setdefault("limite", 150)
    base.setdefault("age_max_jours", 7)
    base.setdefault("limite_messages", 600)
    base.setdefault("age_max_jours_messages", base.get("age_max_jours", 7))
    base.setdefault("liens_permis", [])
    base.setdefault("mots_cles", [])
    base.setdefault("age_max_jours_mots_cles", max(14, base.get("age_max_jours", 7)))
    base.setdefault("langue_recherche", config.get("BOARD_DEFAULT_LANGUAGE", "en"))
    base["contexte_texte"] = ""
    for f in base.get("contexte", []):   # project files (offer, typical answers): context of the model, cut at 12000 characters
        try:
            base["contexte_texte"] += f"\n--- {f} ---\n" + open(os.path.join(ROOT, f), encoding="utf-8").read()[:12000]
        except OSError:
            pass
    return base


# ---- guards on the drafts -----------------------------------------------------------------------------------------

HOST_NAME = re.compile(r"(?<![\w@.-])(?:https?://)?((?:[a-z0-9](?:[a-z0-9-]*[a-z0-9])?\.)+[a-z]{2,24})(/[^\s)»\]]*)?", re.I)
PHONE = re.compile(r"(?<![\w])(?:\+|00|0)\s?\(?\d[\d\s().-]{7,}\d")
LINK = re.compile(r"(?:https?://|www\.)\S+|\b(?:[\w-]+\.)+(?:com|fr|net|org|io|me|co|cn|hk|ly|app|shop|store|link|bio|page)"
                  r"\b(?:/[^\s)»\]]*)?", re.I)


def without_links(text_value):
    """Text without its links ("Next.js" is not one) nor emptied brackets, and the links removed. Nothing else is touched:
    the draft is flagged "link removed" for review."""
    removed = [m.group(0).rstrip(".,;:!?)") for m in LINK.finditer(text_value)]
    if not removed:
        return text_value, []
    t = text_value
    for u in removed:
        t = t.replace(u, " ")
    t = re.sub(r"\(\s*\)|\[\s*\]", " ", t)
    t = re.sub(r" +,", ",", " ".join(t.split()))
    return t.strip(" ,;"), removed


def _digits(number):
    """Digits of a phone number, international when a country code is configured (06… and +CC (0)6… give the same)."""
    code = texts()["filters"].get("country_code", "")
    d = re.sub(r"\D", "", number.replace("(0)", ""))
    d = d[2:] if d.startswith("00") else d
    return code + d[1:] if code and len(d) == 10 and d.startswith("0") else d


def off_list(text_value, allowed):
    """Links and phone numbers of a draft that are not in the account's allowed list. A host is allowed when it is exactly
    one of the list or a subdomain of it; wa.me only for a number of the list; a phone number (starting with +, 00 or 0)
    must equal, digit for digit, one of the list. The model reads texts from strangers: this check does not depend on it."""
    hosts, numbers, wa = set(), set(), set()
    for p in allowed:
        p = p.strip().lower()
        if re.fullmatch(r"[+\d\s().-]+", p):
            numbers.add(_digits(p))
        elif p.startswith("wa.me/"):
            wa.add(_digits(p[6:]))
        else:
            hosts.add(p.split("/")[0].removeprefix("www."))
    numbers |= wa
    refused = []
    for m in HOST_NAME.finditer(text_value):
        host, path = m.group(1).lower().removeprefix("www."), m.group(2) or ""
        if re.fullmatch(r"[\d.]+", host):
            continue   # "6109.10.00", "12.500": a number, not a host
        if host == "wa.me":
            if _digits(path.strip("/").split("?")[0]) not in wa:
                refused.append(m.group(0))
        elif not any(host == h or host.endswith("." + h) for h in hosts):
            refused.append(m.group(0).rstrip(".,;:!?"))
    for m in PHONE.finditer(text_value):
        if len(re.sub(r"\D", "", m.group(0))) >= 9 and _digits(m.group(0)) not in numbers:
            refused.append(m.group(0).strip())
    return refused


def recent(date, days):
    try:
        return datetime.strptime(date[:16], "%Y-%m-%d %H:%M") >= datetime.now() - timedelta(days=days)
    except ValueError:
        return False


def conversation_date(x):
    """The time shown in the list when it is a date (d/m/yyyy), else when the preview changed."""
    m = DATE_DMY.match(x.get("heure", ""))
    return f"{m.group(3)}-{int(m.group(2)):02d}-{int(m.group(1)):02d} 00:00" if m else (x.get("change_le") or "")


# Duplicates by meaning (measured on 8666 pairs of comments by the same author): at cosine 0.95 only real copies come out;
# from 0.85 to 0.95 they are different comments that each deserve their reply. The anonymous names are everybody's name on
# those platforms: never one author. Very short texts look alike for the model without being copies: exact text only.
DUPLICATE_THRESHOLD = 0.95
ANONYMOUS_AUTHORS = {"facebook user", "utilisateur facebook", "instagram user"}
DUPLICATE_MIN_WORDS = 4


def near_duplicate(x, sent, firsts, threshold=DUPLICATE_THRESHOLD):
    """Has comment x a near duplicate of the same author? sent: {author: [text]} of comments already answered; firsts:
    {author: [(text, ref)]} of this run. Returns ("sent", None), ("copy", ref of the first) or None (also when embeddings
    are unavailable: only the exact text counts then)."""
    author, text_value = x["auteur"], x["texte"]
    if author.strip().casefold() in ANONYMOUS_AUTHORS or len(X.words(text_value)) < DUPLICATE_MIN_WORDS:
        return None
    env, pre = sent.get(author, []), firsts.get(author, [])
    if not env and not pre:
        return None   # nobody to compare with: no call
    vs = E.vectors([text_value] + env + [t for t, _ in pre])
    if not vs or vs[0] is None:
        return None
    for i, _ in enumerate(env, 1):
        if vs[i] is not None and E.cosine(vs[0], vs[i]) >= threshold:
            return ("sent", None)
    for i, (_, ref) in enumerate(pre, 1 + len(env)):
        if vs[i] is not None and E.cosine(vs[0], vs[i]) >= threshold:
            return ("copy", ref)
    return None


def to_handle(account, r, handled, replay=False):
    """Items to give the model: recent comments "à répondre" and recent conversations "à lire". A conversation whose last
    message is ours becomes "répondu" (in handled). replay (simulation, nothing written): every comment of the window,
    whatever its status, without private messages."""
    out = []
    platform = account.get("plateforme")
    path = Y.file_path(account["id"])
    register = C.read_tsv(path) if os.path.exists(path) else []
    by_id = {x["id"]: x for x in register}
    # thread (main comment) -> our replies (date, text): "de la chaîne" rows of the registry, and the sending journal
    # (a reply already gone that no reading has seen yet)
    our_replies = {}
    for x in register:
        if x.get("statut") == "de la chaîne" and x.get("parent"):
            our_replies.setdefault(x["parent"], []).append((x.get("date") or "", x.get("texte", "")))
    for e in I.T.read_jsonl(os.path.join(Y.FOLDER, "envois.jsonl")):   # tolerates a cut line
        if e.get("etat") == "envoye" and e.get("ref", "").startswith(f"{account['id']}|"):
            ident = e["ref"].split("|", 2)[2]
            when = datetime.fromtimestamp(e.get("le") or 0).strftime("%Y-%m-%d %H:%M")
            our_replies.setdefault((by_id.get(ident) or {}).get("parent") or ident, []).append((when, e.get("texte", "")))
    stopped = Y.stopped_tracking(account["id"])   # conversations you stopped in the review queue
    known = X.keywords(account["id"], r["mots_cles"])
    # same person, same text under two posts: one reply only. Against SENT replies only (a rejected draft stays
    # "réponse proposée" although nothing went out).
    sent = {(x["auteur"], " ".join(X.words(x["texte"]))) for x in register if x.get("statut") == "réponse envoyée" and not replay}
    # a comment "réponse proposée" that was marked gone, then seen again by a reading, is "à répondre" again: if its draft
    # still waits in the queue it takes back "réponse proposée", with no second draft
    pending = {b["ref"] for b in Y.pending_drafts()} if not replay and any(x.get("statut") == "à répondre" for x in register) else set()
    firsts = {}
    sent_texts, first_texts = {}, {}   # per author, for near duplicates
    for x in register:
        if x.get("statut") == "réponse envoyée" and not replay:
            sent_texts.setdefault(x["auteur"], []).append(x["texte"])
    for x in register:
        if (x.get("statut") in ("de la chaîne", I.GONE_STATUS)) if replay else x.get("statut") != "à répondre":
            continue   # a gone reply (deleted, or absent from its thread read in full) is never proposed
        if (by_id.get(x.get("parent")) or {}).get("statut") == I.GONE_STATUS:
            continue   # the main comment is gone: its reply has nowhere to go
        kind = PLATFORM_KIND.get(platform, "ttc")
        ref = f"{account['id']}|{kind}|{x['id']}"
        if ref in pending:
            handled[ref] = "réponse proposée"
            continue
        start = x.get("contenu") or x.get("video", "")
        caption = X.full_caption(account["id"], start) if platform == "tiktok" else start
        word = keyword_of(x["texte"], known, [m for _, m in X.calls(caption)])
        # a keyword is a request (a lead): it stays answerable longer than an ordinary comment
        if not recent(x.get("date") or x.get("releve") or "", r["age_max_jours_mots_cles" if word else "age_max_jours"]):
            continue
        if (x.get("parent") or x["id"]) in stopped["fils"] and not replay:
            handled[ref] = "ignoré"   # thread you stopped
            continue
        fingerprint = (x["auteur"], " ".join(X.words(x["texte"])))
        line = f"  - {account.get('identifiant')} · {x['auteur']}: \"{x['texte'][:60]}\""
        if fingerprint[1] and fingerprint in sent:
            handled[ref] = "ignoré"   # duplicate: same person, same text, a reply already gone
            handled.setdefault("_doublons", []).append(line)
            continue
        if fingerprint[1] and fingerprint in firsts:   # copy within this run: "ignoré" only if the first gets its draft
            handled.setdefault("_copies", {})[ref] = (firsts[fingerprint], line)
            continue
        close = near_duplicate(x, sent_texts, first_texts) if fingerprint[1] else None
        if close and close[0] == "sent":
            handled[ref] = "ignoré"
            handled.setdefault("_doublons", []).append(line)
            continue
        if close:
            handled.setdefault("_copies", {})[ref] = (close[1], line)
            continue
        firsts[fingerprint] = ref
        first_texts.setdefault(x["auteur"], []).append((x["texte"], ref))
        item = {"ref": ref, "type": "comment", "auteur": x["auteur"], "texte": x["texte"], "video": caption[:700], "_ligne": x}
        sentence, _ = X.first_call(caption)
        if sentence:
            item["appel_du_post"] = sentence
        if word:
            item["mot_cle"] = word
        before = sorted(n for n in our_replies.get(x.get("parent"), []) if n[0] <= (x.get("date") or "9"))
        if x.get("parent") and before:   # reply in a thread after one of ours
            main_one = by_id.get(x["parent"]) or {}
            item["type"] = "thread_reply"
            item["fil"] = {"commentaire": main_one.get("texte", ""), "notre_reponse": before[-1][1],
                           "auteur_commentaire": main_one.get("auteur", ""),
                           "date_commentaire": main_one.get("date", ""), "date_reponse": before[-1][0]}
        out.append(item)
    messages_path = os.path.join(I.MESSAGES, f"{account['id']}.tsv")
    if r.get("messages") and os.path.exists(messages_path) and not replay:
        threads = I.read_threads(account["id"])
        our_preview = re.compile(texts()["filters"]["our_message"])
        for x in C.read_tsv(messages_path):
            if x.get("statut") != "à lire":
                continue
            ref = f"{account['id']}|ttm|{x['conversation']}"
            if x["conversation"] in stopped["conversations"]:
                handled[ref] = "ignoré"   # conversation you stopped
                continue
            f = threads.get(I.conversation_key(x)) or threads.get(x["conversation"])   # filed by @ once read
            if f and f.get("lu_le", "") < x.get("change_le", ""):
                continue   # something new was seen after the last full read: never draft on the old thread
            if not f or not f.get("messages"):
                if our_preview.search(x.get("apercu", "")):
                    handled[ref] = "répondu"   # old reading without thread: the last message is ours
                continue   # not opened yet: draft at a later run, never on the preview alone
            msgs = [m for m in f["messages"] if m["qui"] in ("eux", "nous")]
            k = max((i for i, m in enumerate(msgs) if m["qui"] == "nous"), default=-1)
            new_ones = msgs[k + 1:]
            if not new_ones:
                handled[ref] = "répondu"
                continue
            if recent(new_ones[-1]["date"] or conversation_date(x), r["age_max_jours_messages"]):
                item = {"ref": ref, "type": "message_request" if f.get("demande") else "private_message",
                        "auteur": x["conversation"], "handle": f.get("handle", ""),
                        "texte": " / ".join(message_text(account, m, short=True) for m in new_ones),
                        "conversation": [{"qui": "them" if m["qui"] == "eux" else "us", "date": m["date"],
                                          "texte": message_text(account, m)} for m in msgs[-10:]],
                        "video": "", "_ligne": x, "_demande": bool(f.get("demande")),
                        # the @ travels with the draft: the sender refuses a conversation of the same name, other account
                        "_ref_envoi": f"{ref}|{f['handle']}" if f.get("handle") else ref}
                # one of our posts shared in the message (the latest): its caption and its call, as for a comment
                shared = next((p for m in reversed(new_ones) if (p := X.post_by_cover(account["id"], m.get("couverture")))), "")
                if shared:
                    item["post_partage"] = shared[:700]
                    sentence, _ = X.first_call(shared)
                    if sentence:
                        item["appel_du_post"] = sentence
                word = next((mc for m in new_ones if m["type"] == "texte" and (mc := keyword_of(m["texte"], known))), "")
                if word:
                    item["mot_cle"] = word
                # the text prepared for this word in the project files: a model does not reliably find it on its own
                prepared = X.prepared_reply(X.prepared_replies(r.get("contexte", [])), word or X.first_call(shared)[1], shared)
                if prepared:
                    item["reponse_prevue"] = prepared
                out.append(item)
                handled.setdefault("_change_le", {})[ref] = x.get("change_le", "")
    return out


def message_text(account, m, short=False):
    """A message as the model reads it: its text, or a shared post with its caption when it is one of ours."""
    if m["type"] == "texte":
        return m["texte"]
    caption = X.post_by_cover(account["id"], m.get("couverture"))
    if caption:
        return say("labels", "shared_post", caption=caption[:200])
    tag = say("labels", "shared", kind=m["type"])
    return tag if short else f"{tag} {m['texte']}"


def keyword_of(text_value, known, post_words=()):
    """The keyword (in capitals) if the comment starts with a word asked by the posts (or holds the one of the commented
    post: post_words), else ""."""
    return X.keyword(text_value, known, post_words).upper()


# ---- relevance sorting, cap and exits (accounts with `tri`) -------------------------------------------------------
# The model judges each comment (relevant, type, violence, subject, possible exit); the code decides the cap and who gets
# an exit. Accounts without `tri`: nothing changes.

TYPES = ("help", "testimony", "question", "disagreement", "discussion", "reaction", "emoji", "tag", "spam", "insult",
         "duplicate", "other")
# other spellings accepted from the model and the settings
TYPE_ALIASES = {"aide": "help", "temoignage": "testimony", "desaccord": "disagreement", "insulte": "insult",
                "doublon": "duplicate", "autre": "other"}
PRIORITIES = ("help", "testimony", "question")   # replaced by the account's `priorites`; the rest: most liked first
EXIT_LOG = os.path.join(Y.FOLDER, "sorties.jsonl")   # drafts of sorted accounts (post, author, exit): quota
ANONYMOUS = {"", "facebook user"}   # Facebook does not give the author: "one exit per person" does not apply


def kind_of(value):
    """Canonical type of a value from the model or the settings; anything that is not a string stays unknown."""
    return TYPE_ALIASES.get(value, value) if isinstance(value, str) else None


def whole(v):
    try:
        return int(float(str(v).replace(",", ".") or 0))
    except ValueError:
        return 0


def out_of_sorting(x):
    """Private messages and keywords: always drafted, outside sorting and cap (someone who writes in private or answers a
    post's call expects a reply)."""
    return x["ref"].split("|")[1] == "ttm" or bool(x.get("mot_cle"))


def _thread_fields(t):
    return {field("comment"): t["commentaire"], field("our_reply"): t["notre_reponse"],
            field("comment_author"): t.get("auteur_commentaire", ""), field("comment_date"): t.get("date_commentaire", ""),
            field("reply_date"): t.get("date_reponse", "")}


def wire(x):
    """An item as the model reads it (field names of the texts file), private keys left out."""
    names = {"ref": "ref", "type": "type", "auteur": "author", "texte": "text", "video": "video", "appel_du_post": "post_call",
             "mot_cle": "keyword", "handle": "handle", "post_partage": "shared_post", "reponse_prevue": "prepared_reply",
             "fil": "thread", "conversation": "conversation", "sortie": "exit"}
    out = {}
    for k, v in x.items():
        if k.startswith("_"):
            continue
        if k == "type":
            v = say("labels", v)
        elif k == "fil":
            v = _thread_fields(v)
        elif k == "conversation":
            v = [{field("who"): say("labels", m["qui"]), field("date"): m["date"], field("text"): m["texte"]} for m in v]
        elif k == "sortie":
            v = {field("exit"): v["sortie"], field("subject"): v["sujet"], field("where"): v["ou"], field("character"): v["qui"]}
        out[field(names[k]) if k in names else k] = v
    return out


def sorting_prompt(account, r, batch):
    data = []
    for x in batch:
        row = x.get("_ligne") or {}
        kind = x["type"] if x.get("fil") or not row.get("parent") else "other_thread"
        e = {field("ref"): x["ref"], field("author"): x["auteur"], field("text"): x["texte"][:1500],
             field("likes"): whole(row.get("likes")), field("replies"): whole(row.get("reponses")),
             field("type"): say("labels", kind)}
        if account.get("plateforme") == "tiktok" and x.get("video"):
            e[field("video")] = x["video"][:300]
        if x.get("fil"):
            e[field("thread")] = {field("comment"): x["fil"]["commentaire"][:500], field("our_reply"): x["fil"]["notre_reponse"][:300]}
        data.append(e)
    protocol = texts()["protocol"]
    words = {"subjects": ", ".join(protocol["subjects"]), "exits": ", ".join(protocol["exits"]),
             "exit_choices": "|".join(protocol["exits"])}
    system = (say("sort", "head", handle=account.get("identifiant"), platform=account.get("plateforme"))
              + "\n".join(f"- {c}" for c in r.get("criteres", [])) + say("sort", "tail", **words))
    return system, say("sort", "request", **words) + json.dumps(data, ensure_ascii=False)


def truth(x):
    return x is True or (isinstance(x, str) and x.strip().lower() in ("true", "oui", "yes"))


def _first(d, *names):
    return next((d[n] for n in names if n in d), None)


def verdict(e):
    """One element returned by the model, brought to known values (unknown type: other). "true" as a string counts; a
    missing or unreadable violence gives no exit (doubt falls on the safe side)."""
    protocol = texts()["protocol"]
    raw_kind, violence = e.get("type"), e.get("violence")
    subject, exit_name = _first(e, "subject", "sujet"), _first(e, "exit", "sortie")
    known = kind_of(raw_kind) in TYPES
    v = {"relevant": truth(_first(e, "relevant", "pertinent")), "type": kind_of(raw_kind) if known else "other",
         "label": raw_kind if known else protocol["other"], "violence": truth(violence),
         "subject": subject if subject in protocol["subjects"] else protocol["other"],
         "exit": exit_name if exit_name in protocol["exits"] else "", "reason": str(_first(e, "reason", "raison") or "")[:120],
         "substance": truth(_first(e, "substance", "fond"))}
    if v["violence"] or v["type"] == "help" or not isinstance(violence, (bool, str)):
        v["exit"] = ""
    return v


def ask_json(system, request, task, max_tokens, attempts=1):
    """One structured call; an answer without valid JSON (code 3) is asked again while attempts last."""
    for _ in range(attempts):
        p = M.run(system, request, task, max_tokens=max_tokens, timeout=1200)
        if p.returncode == 0:
            try:
                M.parse_json(p.stdout)
            except ValueError:   # an engine that does not check its own answer
                p.returncode, p.stderr = M.BAD_JSON, p.stderr or "answer without valid JSON"
        if p.returncode != M.BAD_JSON:
            break
    M.check_limit(p, texts()["limit_name"])
    return p


def sort_items(account, r, items):
    """First pass of sorted accounts: the model judges each comment before any drafting. Returns {ref: verdict}; an item
    missing from the answer has no verdict (taken again next run). An unreadable answer or a failure raises: nothing is
    drafted for this account, nothing is marked."""
    verdicts = {}
    for k in range(0, len(items), BATCH):
        batch = items[k:k + BATCH]
        system, request = sorting_prompt(account, r, batch)
        p = ask_json(system, request, "sort", 4000, attempts=2)
        if p.returncode:
            raise RuntimeError(f"{p.tag} : {p.stderr.strip()[-200:]}")
        d = M.parse_json(p.stdout)
        elements = d.get("elements") if isinstance(d, dict) else d
        refs = {x["ref"] for x in batch}
        for e in elements if isinstance(elements, list) else []:
            if isinstance(e, dict) and e.get("ref") in refs:
                verdicts[e["ref"]] = verdict(e)
    return verdicts


def post_key(x):
    """The commented post: video id (YouTube, Facebook, Instagram), start of the caption (TikTok)."""
    return ((x.get("_ligne") or {}).get("video") or "").strip()


# Accounts with `selection = "criteres"`: no quota, a relevant comment gets a draft only if it meets a criterion, so the
# number of replies follows the activity of the community. The other relevant ones are "ignoré", listed apart.
ALWAYS_ANSWERED = ("help", "question")


def liked_threshold(account_id, days=30):
    """"Much liked" for this account, from its own comments: the 90th percentile of the likes of the comments received
    (outside threads and ours) over `days` days, at least 2 (a single like may be the author's)."""
    since = (datetime.now() - timedelta(days=days)).strftime("%Y-%m-%d")
    try:
        with open(Y.file_path(account_id), encoding="utf-8", newline="") as f:
            likes = sorted(whole(row.get("likes")) for row in csv.DictReader(f, delimiter="\t")
                           if not row.get("parent") and row.get("statut") != "de la chaîne" and (row.get("date") or "") >= since)
    except OSError:
        likes = []
    return max(2, likes[int(len(likes) * 0.9)] if likes else 0)


def post_counts(account_id, days=30, ignore_done=False):
    """{post: [comments received, already answered]} over `days` days: first level comments outside ours, and those that
    have a reply proposed, sent or made (share of replies per video)."""
    since = (datetime.now() - timedelta(days=days)).strftime("%Y-%m-%d")
    n = {}
    try:
        with open(Y.file_path(account_id), encoding="utf-8", newline="") as f:
            for row in csv.DictReader(f, delimiter="\t"):
                if row.get("parent") or row.get("statut") == "de la chaîne" or (row.get("date") or "") < since:
                    continue
                c = n.setdefault((row.get("video") or "").strip(), [0, 0])
                c[0] += 1
                c[1] += not ignore_done and row.get("statut") in ("réponse proposée", "réponse envoyée", "répondu", "répondu ?")
    except OSError:
        pass
    return n


def reply_criterion(x, v, threshold):
    """The criterion that earns a reply to this relevant comment, or "": help or question, a testimony that really tells
    something, an answer to our reply, a much liked comment."""
    if v["type"] in ALWAYS_ANSWERED:
        return v["type"]
    if v["type"] == "testimony" and v.get("substance"):
        return "testimony"
    if x.get("fil"):
        return "conversation"
    if whole((x.get("_ligne") or {}).get("likes")) >= threshold:
        return "much liked"
    return ""


def select(r, items, verdicts, log, threshold=2, posts=None):
    """Returns (chosen, set_aside, postponed). chosen: items outside sorting, then the relevant ones by priority
    (`priorites`, then most liked, most answered, most recent), at most `brouillons_max`; set_aside: [(item, verdict)] not
    relevant ("ignoré"); postponed: relevant ones over the cap, left "à répondre". Without a verdict: none of these."""
    free, relevant, set_aside = [], [], []
    for x in items:
        if out_of_sorting(x):
            free.append(x)
        elif x["ref"] in verdicts:
            (relevant if verdicts[x["ref"]]["relevant"] else set_aside).append((x, verdicts[x["ref"]]))
    order = [kind_of(t) for t in (r.get("priorites") or PRIORITIES)]
    relevant.sort(key=lambda xv: (xv[0].get("_ligne") or {}).get("date", ""), reverse=True)
    relevant.sort(key=lambda xv: (order.index(xv[1]["type"]) if xv[1]["type"] in order else len(order),
                                  -whole((xv[0].get("_ligne") or {}).get("likes")),
                                  -whole((xv[0].get("_ligne") or {}).get("reponses"))))
    if r.get("selection") in ("criteres", "criteria"):
        # largest share of replies per video (`part_video`); a help request and a running conversation do not count
        share, posts = float(r.get("part_video") or 0), posts or {}
        chosen, taken = [], {}
        for x, v in relevant:
            if not reply_criterion(x, v, threshold):
                set_aside.append((x, dict(v, no_criterion=True)))
                continue
            post = post_key(x)
            if share and v["type"] != "help" and not x.get("fil"):
                received, done = posts.get(post, [0, 0])
                permitted = math.ceil(share * max(received, 1))
                if done + taken.get(post, 0) >= permitted:
                    set_aside.append((x, dict(v, no_criterion=True, share_reached=True)))
                    continue
                taken[post] = taken.get(post, 0) + 1
            chosen.append((x, v))
        postponed = []
    else:
        n = whole(r.get("brouillons_max"))
        chosen, postponed = (relevant[:n], relevant[n:]) if n > 0 else (relevant, [])
    grant_exits(r, chosen, log)
    return free + [x for x, _ in chosen], set_aside, [x for x, _ in postponed]


def grant_exits(r, chosen, log):
    """An exit now and then, decided here: at most `redirections_part` of the account's drafts over 7 days (log and this
    run), never two in a row on a post, one per person, never under a violent testimony or a help request (verdict without
    exit), only among the account's `sorties`. The item gets x["sortie"]; without it, any exit is removed from the text."""
    permitted = r.get("sorties") or []
    share = float(r.get("redirections_part") or 0)
    total = len(log) + len(chosen)
    k = sum(1 for e in log if e.get("sortie"))
    last, already = {}, set()
    for e in sorted(log, key=lambda e: e.get("le") or 0):
        last[e.get("post", "")] = bool(e.get("sortie"))
        if e.get("sortie") and (e.get("auteur") or "").lower() not in ANONYMOUS:
            already.add(e["auteur"].lower())
    for x, v in chosen:
        post, who = post_key(x), (x.get("auteur") or "").lower()
        ok = (v["exit"] in permitted and k + 1 <= share * total + 1e-9 and not (post and last.get(post))
              and who not in already)
        if ok:
            x["sortie"] = {"sortie": v["exit"], "sujet": v["subject"], "ou": r.get("ou_lien", ""), "qui": r.get("personnage", "")}
            k += 1
            if who not in ANONYMOUS:
                already.add(who)
        if post:
            last[post] = ok


def read_log(account_id, days=7):
    since = time.time() - days * 86400
    return [e for e in I.T.read_jsonl(EXIT_LOG) if e.get("compte") == account_id and (e.get("le") or 0) >= since]


def write_log(entries):
    if entries:
        os.makedirs(os.path.dirname(EXIT_LOG), exist_ok=True)
        with open(EXIT_LOG, "a", encoding="utf-8") as f:
            f.write("".join(json.dumps(e, ensure_ascii=False) + "\n" for e in entries))


def _sentences(text_value):
    """Sentences of a reply, cut after . ! ? … followed by a space, or after an emoji followed by a capital; an address
    stays whole."""
    return [p for p in re.split(r"(?<=[.!?…])\s+|(?<=[^\w\s.,;:!?…'’«»()\[\]\-])\s+(?=[A-ZÀ-ÖØ-Ý])", text_value.strip()) if p]


def without_exit(text_value):
    """Removes the sentences sending to an exit (an exit word and a place in one sentence, or a place alone right after a
    sentence naming the exit): the code did not grant it. A help pointer ("the numbers are on the website") stays."""
    help_phrase, place, word = pattern("help_phrase"), pattern("exit_place"), pattern("exit_word")
    sentences = _sentences(text_value)
    drop = set()
    for i, p in enumerate(sentences):
        if help_phrase.search(p) or not place.search(p):
            continue
        if word.search(p):
            drop.add(i)
        elif i and word.search(sentences[i - 1]) and not help_phrase.search(sentences[i - 1]):
            drop |= {i - 1, i}
    return " ".join(p for i, p in enumerate(sentences) if i not in drop).strip() if drop else text_value


def without_price(text_value):
    """In a public comment: no sentence with the price of an offer (advertising rules want the mention with it), nor "free"
    next to a brand whose offer is paid. An amount quoted from the comment stays."""
    price, offer, brand, free = pattern("price"), pattern("offer"), pattern("no_free_with"), pattern("free")
    sentences = _sentences(text_value)
    kept = [p for p in sentences if not ((price.search(p) and offer.search(p)) or (brand.search(p) and free.search(p)))]
    return " ".join(kept).strip() if len(kept) != len(sentences) else text_value


# ---- drafting -----------------------------------------------------------------------------------------------------

def draft_prompt(account, r, batch):
    system = say("draft", "head", handle=account.get("identifiant"), platform=account.get("plateforme"), voice=r["voix"],
                 rules="\n".join(f"- {x}" for x in r["regles"]), limit=r["limite"], target=r["limite"] - 30)
    if account.get("plateforme") == "tiktok":   # elsewhere "video" is an id or a content name, without caption
        system += say("draft", "video")
    # the language is judged by the model, item by item, and written before the text so that it does not follow the batch's
    languages = texts()["languages"]
    system += say("draft", "language", fallback=languages.get(r["langue_recherche"], languages["default"]))
    if any(x.get("mot_cle") for x in batch):
        system += say("draft", "keyword")
    if r.get("tri"):
        system += (say("draft", "exits")
                   + (say("draft", "exit_rules") + "\n".join(f"- {x}" for x in r["regles_sorties"]) if r.get("regles_sorties") else "")
                   + say("draft", "today", today=f"{datetime.now():%Y-%m-%d}"))
    data = [wire(x) for x in batch]
    if any(x["ref"].split("|")[1] == "ttm" for x in batch):
        system += (say("draft", "messages", limit=r["limite_messages"])
                   + (say("draft", "message_rules") + "\n".join(f"- {x}" for x in r["regles_messages"]) if r["regles_messages"] else "")
                   + say("draft", "brief"))
    if r.get("contexte_texte"):
        system += say("draft", "context") + r["contexte_texte"]
    request = (say("draft", "request") + (say("draft", "track") if r.get("trame") else "") + say("draft", "request_end")
               + json.dumps(data, ensure_ascii=False))
    return system, request


def _answers(d):
    """The list of an answer {"replies": [...]} (or a bare list), in either language of the keys."""
    found = (_first(d, "replies", "reponses") if isinstance(d, dict) else d) or []
    return [x for x in found if isinstance(x, dict)]


def reply_of(x):
    """One element of the model's answer with English keys."""
    names = {"repondre": "reply", "categorie": "category", "langue": "language", "texte": "text", "pourquoi": "why", "piste": "track"}
    return {names.get(k, k): v for k, v in x.items()}


def draft(account, r, batch):
    system, request = draft_prompt(account, r, batch)
    p = ask_json(system, request, "draft", 6000)
    if p.returncode:
        raise RuntimeError(f"{p.tag} : {p.stderr.strip()[-300:]}")
    by_ref = {x.get("ref"): reply_of(x) for x in _answers(M.parse_json(p.stdout))}
    shorten(r, batch, by_ref)
    return by_ref, (p.by, p.tag)


def sent_length(x, text_value, r):
    """(length of the text as it will go out, limit): same cleaning as the main loop."""
    kind = x["ref"].split("|")[1]
    t, _ = clean(text_value, 0)
    if kind in NO_URL_COMMENTS:
        t, _ = without_links(t)
    if x.get("fil"):
        t = without_question(t)
    return len(t), r["limite_messages"] if kind == "ttm" else r["limite"]


def shorten(r, batch, by_ref, attempts=2):
    """Replies over the limit (the field would cut the text and the sending be refused): rewritten shorter by the model,
    up to twice. What stays too long keeps its flag."""
    for _ in range(attempts):
        over = []
        for x in batch:
            rep = by_ref.get(x["ref"]) or {}
            if rep.get("reply") and rep.get("text"):
                n, limit = sent_length(x, rep["text"], r)
                if n > limit:
                    over.append((x["ref"], rep["text"], n, limit))
        if not over:
            return
        s = texts()["shorten"]
        data = [{field("ref"): ref, field("text"): t, s["length"]: n, s["limit"]: limit, s["target"]: limit - max(10, limit // 10)}
                for ref, t, n, limit in over]
        p = M.run(say("shorten", "system"), say("shorten", "request") + json.dumps(data, ensure_ascii=False), "draft",
                  max_tokens=3000, timeout=600)
        try:
            d = M.parse_json(p.stdout) if p.returncode == 0 else {}
        except ValueError:
            d = {}
        shorter = {y.get("ref"): y.get("text") for y in map(reply_of, _answers(d)) if y.get("text")}
        for ref, _, _, _ in over:
            if shorter.get(ref):
                by_ref[ref]["text"] = shorter[ref]


TYPE_TITLES = {"comment": "Comment", "thread_reply": "Reply to our reply, in a comment thread",
               "message_request": "Message request (not accepted yet)", "private_message": "Private message"}


def bubbles(x):
    """The exchange as bubbles for the review queue (field `fil` of a draft): [{de: eux|nous, auteur, date, texte}], oldest
    first, down to the message being answered."""
    if x.get("conversation"):
        return [{"de": "nous" if m["qui"] == "us" else "eux", "auteur": "" if m["qui"] == "us" else x["auteur"],
                 "date": m.get("date") or "", "texte": m["texte"][:2000]} for m in x["conversation"]]
    them = {"de": "eux", "auteur": x["auteur"], "date": (x.get("_ligne") or {}).get("date", ""), "texte": x["texte"][:2000]}
    f = x.get("fil")
    if not f:
        return [them]
    return [{"de": "eux", "auteur": f.get("auteur_commentaire", ""), "date": f.get("date_commentaire", ""), "texte": f["commentaire"][:2000]},
            {"de": "nous", "auteur": "", "date": f.get("date_reponse", ""), "texte": f["notre_reponse"][:2000]}, them]


def nature(x):
    """Label of a draft in the queue: what is being answered."""
    if x["ref"].split("|")[1] == "ttm":
        return say("labels", "nature_request" if x.get("_demande") else "nature_message")
    if x.get("fil"):
        return say("labels", "nature_reply_to_you")
    return say("labels", "nature_thread" if x["_ligne"].get("parent") else "nature_comment")


def without_question(text_value):
    """Answer to our reply, or under a testimony: the sentences ending with "?" are removed; "" if it was all question."""
    sentences = re.findall(r"[^.!?…]+(?:[.!?…]+|$)\s*[^\w\s]*", text_value)
    return " ".join(p.strip() for p in sentences if p.strip() and "?" not in p).strip()


def guard_testimony(text_value, rep, r=None):
    """No closing question under a testimony, nor, for an account with a track structure, outside the "question" track.
    No helpline number is added: pointing to help is the job of the site."""
    if rep.get("category") in ("testimony", "temoignage") or ((r or {}).get("trame") and rep.get("track") != "question"):
        return without_question(text_value)
    return text_value


def without_help_number(text_value):
    """Accounts with `sans_numero`: sentences giving a helpline or emergency number are removed (we do not judge how serious
    a situation is). off_list only sees numbers of 9 digits or more."""
    number = pattern("help_number")
    if not number.search(text_value):
        return text_value   # nothing to remove: text untouched (a URL must not be re-cut at its dots)
    sentences = re.findall(r"[^.!?…;]+(?:[.!?…;]+|$)\s*[^\w\s]*", text_value)
    return " ".join(p.strip() for p in sentences if p.strip() and not number.search(p)).strip()


def clean(text_value, limit):
    # one line (a line break would be Enter in a web field), never an em dash
    t = re.sub(r"\s*—\s*", ", ", " ".join((text_value or "").split()))
    return t, len(t) <= limit


def link(account, x):
    kind, row = x["ref"].split("|")[1], x["_ligne"]
    v = row.get("video") if kind != "ttm" else None
    if kind == "yt":
        return f"https://www.youtube.com/watch?v={v}&lc={row['id']}" if v else ""
    if kind == "ttm":
        return I.MESSAGES_URL
    if kind == "fbc":
        return f"https://www.facebook.com/reel/{v}?comment_id={row['id']}" if v else ""
    if kind == "igc":
        return f"https://www.instagram.com/reel/{v}/" if v else ""
    return I.STUDIO


def update_registries(account, handled):
    """handled: ref -> new status. Comments and messages."""
    if not handled:
        return
    with Y.lock_path():
        _update_registries(account, handled)


def _update_registries(account, handled):
    p = Y.file_path(account["id"])
    if os.path.exists(p):
        rows = C.read_tsv(p)
        for row in rows:
            for kind in ("yt", "ttc", "fbc", "igc"):
                st = handled.get(f"{account['id']}|{kind}|{row['id']}")
                if st:
                    row["statut"] = st
        Y.write(account["id"], rows)
    messages_path = os.path.join(I.MESSAGES, f"{account['id']}.tsv")
    if os.path.exists(messages_path):
        rows = C.read_tsv(messages_path)
        expected = handled.get("_change_le", {})
        for row in rows:
            ref = f"{account['id']}|ttm|{row['conversation']}"
            st = handled.get(ref)
            if st and (ref not in expected or row.get("change_le", "") == expected[ref]):   # a reading that arrived during
                row["statut"] = st                                                         # drafting keeps its "à lire"
        I.write_messages(account["id"], rows)


def note_limit(folder, lim):
    """{limit_key: ...} in bilan.json of the run: the scheduler says it waits for the limit and runs the task again."""
    p = os.path.join(folder, "bilan.json")
    try:
        with open(p) as f:
            b = json.load(f)
        b = b if isinstance(b, dict) else {}
    except (OSError, ValueError):
        b = {}
    b[texts()["limit_key"]] = {k: lim[k] for k in ("libelle", "reprise", "heure", "message") if k in lim}
    with open(p + ".tmp", "w") as f:
        json.dump(b, f, ensure_ascii=False)
    os.replace(p + ".tmp", p)


PLATFORM_NAMES = {"yt": "YouTube", "ttc": "TikTok", "ttm": "TikTok (message)", "fbc": "Facebook", "igc": "Instagram"}
FORMER_FLAGS = {"--essai": "--dry-run", "--age-max": "--max-age", "--rejouer": "--replay", "--plafond": "--cap"}


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("accounts", nargs="*")
    ap.add_argument("--dry-run", action="store_true")
    ap.add_argument("--max-age", type=int, help="replaces age_max_jours of the settings (trials)")
    ap.add_argument("--replay", type=int, metavar="DAYS", help="simulation: every comment of the last DAYS days, whatever "
                    "its status (private messages left out), sorted and drafted; nothing is written")
    ap.add_argument("--cap", type=int, help="replaces brouillons_max of the settings (trials; 0: no cap)")
    a = ap.parse_args(cli.translate(argv, flags=FORMER_FLAGS))
    if a.replay:
        a.dry_run, a.max_age = True, a.replay
    register = C.Register(ROOT, collector.number)
    chosen_accounts = [c for c in register.accounts_list if (c["id"] in a.accounts or not a.accounts)
                       and (os.path.exists(Y.file_path(c["id"])) or os.path.exists(os.path.join(I.MESSAGES, f"{c['id']}.tsv")))]
    d = os.environ.get("ROUTINES_PASSAGE")
    if not d and not a.dry_run:
        print("(outside Routines: nothing is written, same as --dry-run; drafts only reach \"To review\" through the scheduled task)")
        a.dry_run = True
    if not M.settings():
        sys.exit(f"content-board replies: {M.NOT_CONFIGURED}")
    limit_name = texts()["limit_name"]
    drafts, summary, failures, ignored, set_aside, refused, duplicates, no_criterion = [], [], 0, [], [], [], [], []
    limit = None   # usage limit of the model: the next accounts and batches wait for the next run
    silenced = C.projects_without_comments(ROOT)
    for c in chosen_accounts:
        if limit:
            summary.append(f"- {c['id']}: not processed ({limit_name}), picked up on the next run")
            continue
        cut = C.cut_comments(c, ROOT, silenced)
        if cut:   # switched off: no draft (rows already read stay "à répondre" for later)
            summary.append(f"- {c['id']}: skipped ({cut})")
            continue
        r = settings(c["id"])
        if a.max_age:
            r["age_max_jours"] = r["age_max_jours_mots_cles"] = a.max_age
        if a.cap is not None:
            r["brouillons_max"] = a.cap
        handled = {}
        items = to_handle(c, r, handled, replay=True) if a.replay else to_handle(c, r, handled)
        if not items:
            duplicates += handled.pop("_doublons", [])
            handled.pop("_copies", None)
            if handled and not a.dry_run:
                update_registries(c, handled)
            summary.append(f"- {c['id']}: nothing new to answer")
            continue
        n_drafts, n_ignored, n_skipped = 0, 0, 0
        duplicates += handled.pop("_doublons", [])
        n_items, sort_note, log, new_entries, verdicts = len(items), "", [], [], {}
        if r.get("tri"):   # sorted accounts: only relevant comments are drafted
            try:
                verdicts = sort_items(c, r, [x for x in items if not out_of_sorting(x)])
            except M.UsageLimit as e:
                limit = e.lim
                summary.append(f"- {c['id']}: {e}: nothing sorted nor drafted, picked up on the next run")
                if handled and not a.dry_run:
                    update_registries(c, handled)
                continue
            except Exception as e:  # noqa: BLE001 : without sorting no comment is drafted (never the whole flow), taken again
                summary.append(f"- {c['id']}: relevance sorting failed ({str(e)[:200]}), comments picked up on the next run")
                failures += 1   # next run; messages and keywords go on
                verdicts = {}
                items = [x for x in items if out_of_sorting(x)]
                if not items:
                    if handled and not a.dry_run:
                        update_registries(c, handled)
                    continue
            log = read_log(c["id"]) if not a.replay else []
            threshold = liked_threshold(c["id"]) if r.get("selection") in ("criteres", "criteria") else 2
            items, sorted_out, postponed = select(r, items, verdicts, log, threshold,
                                                  post_counts(c["id"], ignore_done=bool(a.replay)) if r.get("part_video") else None)
            for x, v in sorted_out:
                handled[x["ref"]], n_ignored = "ignoré", n_ignored + 1
                if v.get("no_criterion"):
                    no_criterion.append(f"  - {c.get('identifiant')} · {x['auteur']}: \"{x['texte'][:80]}\" ({v['label']}, "
                                        f"{whole((x.get('_ligne') or {}).get('likes'))} likes"
                                        + (", video reply share reached" if v.get("share_reached") else "") + f") {link(c, x)}")
                else:
                    ignored.append(f"  - {c.get('identifiant')} · {x['auteur']}: \"{x['texte'][:80]}\" (not relevant, {v['label']}: {v['reason'][:60]})")
            n_nc = sum(1 for _, v in sorted_out if v.get("no_criterion"))
            n_sr = sum(1 for _, v in sorted_out if v.get("share_reached"))
            unsorted = n_items - len(items) - len(sorted_out) - len(postponed)
            sort_note = (f", {len(sorted_out) - n_nc} not relevant"
                         + (f", {n_nc - n_sr} relevant but no reply criterion (liked count threshold {threshold})" if n_nc - n_sr else "")
                         + (f", {n_sr} over the video reply share of {r.get('part_video'):.0%}" if n_sr else "")
                         + (f", {len(postponed)} relevant over the cap of {r.get('brouillons_max')} (kept for the next run)" if postponed else "")
                         + (f", {unsorted} not sorted by the model (picked up on the next run)" if unsorted else ""))
        for k in range(0, len(items), BATCH):
            batch = items[k:k + BATCH]
            try:
                by_ref, (by, tag) = draft(c, r, batch)
            except M.UsageLimit as e:   # this batch and the next stay "à répondre"
                limit = e.lim
                summary.append(f"- {c['id']}: {e}: {C.pl(len(items) - k, 'item')} left for the next run")
                break
            except Exception as e:  # noqa: BLE001 : one failing account does not stop the others
                summary.append(f"- {c['id']}: drafting failed ({str(e)[:200]})")
                failures += 1
                continue
            for x in batch:
                rep = by_ref.get(x["ref"])
                if not rep:
                    n_skipped += 1
                    continue   # skipped by the model: comes back next run
                if not rep.get("reply") and x.get("mot_cle"):
                    # never silently: listed apart in the result, "ignoré" so that it does not come back
                    handled[x["ref"]] = "ignoré"
                    refused.append(f"  - {c.get('identifiant')} · {x['auteur']}: \"{x['texte'][:80]}\" ({rep.get('why', '')[:60]})")
                    continue
                if not rep.get("reply"):
                    handled[x["ref"]], n_ignored = "ignoré", n_ignored + 1
                    ignored.append(f"  - {c.get('identifiant')} · {x['auteur']}: \"{x['texte'][:80]}\" ({rep.get('category', '?')}: {rep.get('why', '')[:60]})")
                    continue
                kind = x["ref"].split("|")[1]
                is_message = kind == "ttm"
                max_length = r["limite_messages"] if is_message else r["limite"]
                text_value, ok = clean(rep.get("text"), max_length)
                if x.get("fil"):
                    text_value = without_question(text_value)
                text_value = guard_testimony(text_value, rep, r)
                if r.get("sans_numero"):
                    text_value = without_help_number(text_value)
                exit_written = False
                if r.get("tri") and not out_of_sorting(x):
                    before = text_value
                    if not x.get("sortie"):
                        text_value = without_exit(text_value)   # an exit the code did not grant: removed
                    text_value = without_price(text_value)      # no price in a public comment
                    exit_written = bool(x.get("sortie")) and without_exit(text_value) != text_value
                    if len(text_value) < 15:   # emptied by the filters: listed, never taken again at each run
                        set_aside.append(f"  - {c.get('identifiant')} · {x['auteur']}: reply reduced to nothing without its exit or price (\"{before[:80]}\")")
                        handled[x["ref"]] = "ignoré"
                        continue
                if not text_value:
                    continue
                ok = len(text_value) <= max_length
                removed = []
                if kind in NO_URL_COMMENTS:
                    # never a URL in these comments: removed, the person goes through the profile link
                    text_value, removed = without_links(text_value)
                    if len(text_value) < 15:
                        set_aside.append(f"  - {c.get('identifiant')} · {x['auteur']}: reply reduced to nothing without its links ({', '.join(removed)[:100]})")
                        handled[x["ref"]] = "ignoré"
                        continue
                    ok = len(text_value) <= r["limite"]
                unknown = X.unknown_names(text_value, [x["texte"], x.get("video", "")])   # flagged on the draft for review
                off = off_list(text_value, r["liens_permis"])
                if off:   # link or number outside the account's list: draft set aside, never proposed
                    set_aside.append(f"  - {c.get('identifiant')} · {x['auteur']}: {', '.join(off)[:120]} in \"{text_value[:80]}\"")
                    handled[x["ref"]] = "ignoré"
                    continue
                platform = PLATFORM_NAMES[kind]
                context = ((f"Thread: comment \"{x['fil']['commentaire']}\", your reply \"{x['fil']['notre_reponse']}\"\n" if x.get("fil") else "")
                           + ("Conversation:\n" + "\n".join(f"  {m['date'] or '?'} · {say('labels', m['qui'])}: {m['texte'][:300]}"
                                                            for m in x["conversation"]) + "\n" if x.get("conversation") else "")
                           + (f"Brief for the closer: {rep['brief']}\n" if is_message and rep.get("brief") else "")
                           + f"{TYPE_TITLES[x['type']]} from {x['auteur']}: \"{x['texte']}\""
                           + (f"\nVideo: {x['video']}" if x["video"] else "")
                           + (f"\nPost call to action: {x['appel_du_post']}" if x.get("appel_du_post") else "")
                           + (f"\nCompany name not found in the comment or caption, to check: {', '.join(unknown)}" if unknown else "")
                           + (f"\nLink removed (not clickable in a comment): {', '.join(removed)}" if removed else "")
                           + f"\nCategory: {rep.get('category', '?')}; why: {rep.get('why', '')}"
                           + (f"; track: {rep['track']}" if rep.get("track") else "")
                           + (f"; language read: {rep['language']}" if rep.get("language") else "")
                           + (f"\nRelevance: {verdicts[x['ref']]['label']}, {verdicts[x['ref']]['reason']}" if x["ref"] in verdicts else "")
                           + (f"\nExit offered (1 in {round(1 / r['redirections_part']) if r.get('redirections_part') else '?'} at most): "
                              f"{x['sortie']['sortie']}" + (f" ({x['sortie']['sujet']})" if x['sortie']['sortie'] == texts()['protocol']['exit_with_subject'] else "")
                              if exit_written else "")
                           + f"\nWritten by {by} ({tag}).")
                drafts.append({
                    "titre": say("labels", "title", platform=platform, handle=c.get("identifiant"), author=x["auteur"])
                             + ("" if ok else say("labels", "too_long", length=len(text_value)))
                             + (f" (name to check: {', '.join(unknown)[:80]})" if unknown else "")
                             + (" (link removed, please review)" if removed else ""),
                    "contexte": context,
                    "texte": text_value, "lien": link(c, x), "plateforme": platform, "ref": x.get("_ref_envoi", x["ref"]),
                    "nature": nature(x), "fil": bubbles(x),
                    # TikTok cuts past its limit and the sender refuses the text: the queue refuses to approve it too
                    **({"limite": int(max_length)} if kind in ("ttc", "ttm") else {})})
                handled[x["ref"]], n_drafts = "réponse proposée", n_drafts + 1
                if r.get("tri") and not out_of_sorting(x):   # exit log: quota and "never two in a row on a post"
                    new_entries.append({"le": time.time(), "compte": c["id"], "ref": x["ref"], "post": post_key(x),
                                        "auteur": x["auteur"], "sortie": x["sortie"]["sortie"] if exit_written else ""})
        for copy, (first, line) in handled.pop("_copies", {}).items():
            if handled.get(first) == "réponse proposée":
                handled[copy] = "ignoré"
                duplicates.append(line)
        if not a.dry_run:   # drafts first (a stopped run loses nothing), registries next
            with open(os.path.join(d, "brouillons.json"), "w", encoding="utf-8") as f:
                json.dump(drafts, f, ensure_ascii=False, indent=1)
            update_registries(c, handled)
            write_log(new_entries)
        if r.get("tri"):
            n_model = n_ignored - len(sorted_out)   # relevant ones that drafting found not worth a reply
            summary.append(f"- {c['id']}: {C.pl(n_items, 'item')}{sort_note}, {C.pl(n_drafts, 'draft')} ({sum(1 for e in new_entries if e['sortie'])} with an exit)"
                           + (f", {n_model} judged not worth a reply when drafting" if n_model else "")
                           + (f", {n_skipped} skipped by the model (picked up on the next run)" if n_skipped else ""))
        else:
            summary.append(f"- {c['id']}: {C.pl(len(items), 'item')}, {C.pl(n_drafts, 'draft')}, {n_ignored} without a useful reply"
                           + (f", {n_skipped} skipped by the model (picked up on the next run)" if n_skipped else ""))
    if a.dry_run:
        for b in drafts:
            print(f"\n## {b['titre']}\n{b['contexte']}\n→ {b['texte']}")
    now = datetime.now()
    print(f"# Replies prepared on {now.day} {C.MONTHS[now.month - 1]} {now.year}, {now:%H:%M}\n\n{C.pl(len(drafts), 'draft')} to review.\n\n" + "\n".join(summary)
          + ("\n\nRelevant, but no reply criterion met (question, help, testimony with substance, conversation, very "
             "liked): set to \"ignoré\", like them yourself if you want:\n" + "\n".join(no_criterion) if no_criterion else "")
          + ("\n\nJudged not worth a reply (set to \"ignoré\", review if needed):\n" + "\n".join(ignored) if ignored else "")
          + ("\n\nKeywords the model refused to handle (set to \"ignoré\", review: a lead may be there):\n" + "\n".join(refused) if refused else "")
          + ("\n\nDuplicates (same person, same text, a reply already sent: set to \"ignoré\"):\n" + "\n".join(duplicates) if duplicates else "")
          + ("\n\nSet aside (link or number outside the account's allowed list in reponses.toml, or reply empty without its links):\n" + "\n".join(set_aside) if set_aside else ""))
    if limit and d and not a.dry_run:
        note_limit(d, limit)
    if limit:
        sys.exit(LIMIT_CODE)   # not a failure: the scheduler reads bilan.json and runs again after the reset
    sys.exit(1 if failures and not drafts else 0)


former_names.install(__name__)

if __name__ == "__main__":
    main()
