#!/usr/bin/env python3
"""Stored key names, in English or in French.

The first version of this tool was written for French use, so existing content folders have French column headers
(`comptes.tsv`: plateforme, identifiant, abonnes...) and French keys in `projet.json`. Both languages are read. The
program works with one set of names internally; a file keeps the language it is written in; new files are English,
unless BOARD_STORAGE_KEYS=french (for scripts of your own that expect the French names).

`migrate` rewrites header lines and `projet.json` keys only, never a data line, after copying each file aside.
Stored values (statuses, states) and file names are not translated: they are shown in English by the page.
"""
import argparse
import glob
import json
import os
import shutil
import sys
from datetime import datetime

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import config  # noqa: E402

# internal (French) name -> English name. Names spelled alike in both languages are absent.
ENGLISH = {
    "abonnes": "followers", "alias": "aliases", "apercu": "preview", "appareil": "device", "auteur": "author",
    "auteur_chaine": "author_channel", "categorie": "category", "change_le": "changed_on", "commentaires": "comments",
    "compte": "account", "contenu": "content", "contenus": "contents", "cout": "cost", "cree_le": "created_on",
    "da": "art_direction", "date_pub": "published_at", "date_releve": "read_on", "debut": "start",
    "deja": "already", "demande": "request", "dernier": "last", "duree": "duration", "etapes_en": "steps_en",
    "etat": "state", "exemples": "examples", "fait": "fact", "favoris": "saves", "fichier": "file",
    "groupe": "group", "heure": "time", "identifiant": "handle", "langue": "language", "lien_bio": "bio_link",
    "lu_le": "read_at", "maj": "updated", "masque": "hidden", "modele": "model", "monetisation": "monetization",
    "moteur_en": "engine_en", "nb_posts": "post_count", "nom": "name", "nom_en": "name_en", "ordre": "order",
    "outil": "tool", "partages": "shares", "pays": "country", "planche": "sheet", "plateforme": "platform",
    "priorite": "priority", "profil_agents": "browser_profile", "projet": "project", "regle": "rule",
    "releve": "reading", "replique": "line", "reponse": "reply", "reponses": "replies", "sante": "health",
    "statut": "status", "surnom": "nickname", "texte": "text", "titre": "title", "visuels": "visuals",
    "vu_le": "seen_on", "vues": "views", "vues_28j": "views_28d",
}
# `alias` is already an English word: the column keeps its name in both languages.
del ENGLISH["alias"]
FRENCH = {v: k for k, v in ENGLISH.items()}

# keys of projet.json (and of the content files it points at)
JSON_ENGLISH = {
    "nom": "name", "couleur": "color", "statut": "status", "plateformes": "platforms", "plateforme": "platform",
    "compte": "account", "contenus": "contents", "registres": "registers", "motif": "pattern", "fichier": "file",
    "colonnes": "columns", "titre": "title", "titre_modele": "title_template", "rendus": "renders",
    "rendu_depuis": "render_from", "exclure_rendus": "exclude_renders", "accroche_depuis": "hook_from",
    "ignorer": "ignore", "enfants": "children", "cle": "key", "duree": "duration", "duree_s": "duration_s",
}
JSON_FRENCH = {v: k for k, v in JSON_ENGLISH.items()}


def default_language():
    return "fr" if config.get("BOARD_STORAGE_KEYS").lower() in ("fr", "french") else "en"


def _own(header):
    """Names of this header that are internal ones although spelled in English: `handle` of the messages table."""
    return {"handle"} if any(h.strip() == "conversation" for h in header) else set()


def language(header):
    """Language of a header line: French as soon as one name is French only, English when one is English only."""
    names = {h.strip() for h in header}
    if names & set(ENGLISH):
        return "fr"
    return "en" if (names - _own(header)) & set(FRENCH) else "fr"


def internal(header):
    """Internal names of a header line."""
    if language(header) == "fr":
        return list(header)
    return [h if h.strip() in _own(header) else FRENCH.get(h.strip(), h) for h in header]


def stored(columns, lang=None):
    """Header line to write for internal column names."""
    if (lang or default_language()) == "fr":
        return list(columns)
    return [ENGLISH.get(c, c) for c in columns]


def header_for(path, columns):
    """Header to use when (re)writing `path`: the language it already has, else the default one."""
    try:
        with open(path, encoding="utf-8-sig") as f:
            first = f.readline().rstrip("\r\n")
    except (OSError, UnicodeDecodeError):
        first = ""
    return stored(columns, language(first.split("\t")) if first else None)


def rows(reader, keep=()):
    """Rows of a csv.DictReader under internal names. `keep`: header names a projet.json maps itself."""
    out = list(reader)
    header = list(reader.fieldnames or [])
    if language(header) == "fr":
        return out
    names = {h: h if h in keep else name for h, name in zip(header, internal(header))}
    return [{names.get(k, k): v for k, v in r.items()} for r in out]


def keys(value):
    """A projet.json (or content file) with its English keys turned into the internal ones."""
    if isinstance(value, list):
        return [keys(v) for v in value]
    if not isinstance(value, dict):
        return value
    out = {}
    for k, v in value.items():
        name = JSON_FRENCH.get(k, k)
        if name in value and name != k:  # both spellings: the French one wins, nothing is lost
            name = k
        if name == "colonnes" and isinstance(v, dict):
            out[name] = {FRENCH.get(c, c): h for c, h in v.items()}
        elif name == "columns":
            out[name] = v  # catchup.json: already English, its values are account ids
        else:
            out[name] = keys(v)
    return out


def english_keys(value):
    if isinstance(value, list):
        return [english_keys(v) for v in value]
    if not isinstance(value, dict):
        return value
    out = {}
    for k, v in value.items():
        if k in ("colonnes", "columns") and isinstance(v, dict):
            out[JSON_ENGLISH.get(k, k)] = {ENGLISH.get(c, c): h for c, h in v.items()}
        else:
            out[JSON_ENGLISH.get(k, k)] = english_keys(v)
    return out


def french_keys(value):
    """The reverse of english_keys."""
    return keys(value)


def is_english_project(project):
    return isinstance(project, dict) and ("registers" in project or "contents" in project or "name" in project)


REGISTRIES = ("comptes/comptes.tsv", "comptes/releves.tsv", "comptes/alertes-ignorees.tsv", "comptes/projets-masques.tsv",
              "comptes/projets-commentaires.tsv", "comptes/commentaires/*.tsv", "comptes/messages/*.tsv",
              "contenu-secrets/comptes-mails.tsv", "commun/lora/loras.tsv")
PROJECT_REGISTRIES = ("publications.tsv", "contenus.tsv", "importes.tsv", "formats.tsv", "da.tsv", "essais-da.tsv",
                      "idees-retenues.tsv", "rattrapage.tsv", "characters/cast.tsv", "commun/lora/loras.tsv")


def files(root):
    """(tsv files, projet.json files) of a content folder."""
    found, projects = set(), []
    for pattern in REGISTRIES:
        found.update(glob.glob(os.path.join(glob.escape(root), pattern)))
    for sheet in sorted(glob.glob(os.path.join(glob.escape(root), "*", "projet.json"))):
        folder = os.path.dirname(sheet)
        projects.append(sheet)
        found.update(os.path.join(folder, n) for n in PROJECT_REGISTRIES if os.path.isfile(os.path.join(folder, n)))
        try:
            with open(sheet, encoding="utf-8") as f:
                project = keys(json.load(f))
            for register in project.get("registres", []):
                path = os.path.join(folder, register["fichier"])
                if not register.get("colonnes") and os.path.isfile(path):  # a mapped file is the owner's format
                    found.add(path)
        except (OSError, ValueError, KeyError, TypeError, AttributeError):
            print(f"not read, left alone: {sheet}", file=sys.stderr)
    return sorted(found), projects


def converted(path, to):
    """New bytes of a file in the language `to`, or None when nothing changes."""
    with open(path, "rb") as f:
        raw = f.read()
    bom = b"\xef\xbb\xbf" if raw.startswith(b"\xef\xbb\xbf") else b""
    body = raw[len(bom):]
    if path.endswith(".json"):
        data = json.loads(body.decode("utf-8"))
        new = english_keys(data) if to == "en" else french_keys(data)
        if new == data:
            return None
        return bom + (json.dumps(new, ensure_ascii=False, indent=2) + "\n").encode()
    first, newline, rest = body.partition(b"\n")
    end = b"\r" if first.endswith(b"\r") else b""
    header = first.rstrip(b"\r").decode("utf-8").split("\t")
    names = internal(header)
    new = stored(names, to)
    if len(set(new)) != len(new):
        raise ValueError("two columns would get the same name")
    if new == header:
        return None
    return bom + "\t".join(new).encode() + end + newline + rest


def migrate(root, to="en", apply=False, out=print):
    """Rewrite header lines and projet.json keys in `to`. Returns the changed paths. Dry run unless `apply`."""
    tables, projects = files(root)
    plan = []
    for path in tables + projects:
        try:
            new = converted(path, to)
        except (OSError, ValueError, UnicodeDecodeError) as error:
            raise SystemExit(f"{path}: {error}; nothing was written") from error
        if new is not None:
            plan.append((path, new))
    if not apply:
        for path, _ in plan:
            out(f"would rewrite {os.path.relpath(path, root)}")
        out(f"{len(plan)} file(s) to rewrite (dry run: add --apply)")
        return [p for p, _ in plan]
    backup = os.path.join(root, ".content-board-backup", datetime.now().strftime("%Y%m%d-%H%M%S-%f"))
    for path, new in plan:
        copy = os.path.join(backup, os.path.relpath(path, root))
        os.makedirs(os.path.dirname(copy), exist_ok=True)
        shutil.copy2(path, copy)
        temporary = path + ".migrating"
        with open(temporary, "wb") as f:
            f.write(new)
        shutil.copymode(path, temporary)
        os.replace(temporary, path)
        out(f"rewritten {os.path.relpath(path, root)}")
    out(f"{len(plan)} file(s) rewritten" + (f", originals in {backup}" if plan else ""))
    return [p for p, _ in plan]


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--to", choices=["english", "french"], default="english")
    ap.add_argument("--apply", action="store_true", help="write; without it, only list what would change")
    a = ap.parse_args(argv)
    root = os.path.abspath(os.path.expanduser(config.get("BOARD_ROOT", os.path.join(config.HOME, "content"))))
    migrate(root, "fr" if a.to == "french" else "en", a.apply)
    return 0


if __name__ == "__main__":
    sys.exit(main())
