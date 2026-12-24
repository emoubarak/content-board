"""Writes requested by the page (POST /api/ecrire): every field and value is checked here, then written through ledger.py
(lock, validation, dated lines). Body: {"quoi": "compte"|"contenu"|"publication"|"projet"|"alerte"|"essai"|"lot", ...}."""
import os, re, subprocess, sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import collect as collector  # noqa: E402
import formats as formats_mod  # noqa: E402
import ledger  # noqa: E402
import styles  # noqa: E402
import former_names  # noqa: E402

READING = os.path.join(HERE, "ledger.py")
SOURCE = "tableau de bord"
ACCOUNT_STATUS_LIST = ["en chauffe", "actif", "en pause", "non recommandable", "restreint", "banni", "suspendu", "arrêté"]
POST_STATES = ["publiée", "programmée", "privée", "supprimée"]
ACCOUNT_FIELDS = ["identifiant", "nom", "statut", "projet", "pays", "langue", "profil_agents", "appareil", "groupe",
                 "monetisation", "url", "note", "masque", "commentaires"]
CONTENT_FIELDS = ["statut", "titre", "note"]
POST_FIELDS = ["etat", "url", "date_pub", "note"]
MAX_LENGTH = 1000


class Refusal(Exception):
    pass


def text_value(v, name_value):
    if not isinstance(v, str):
        raise Refusal(f"{name_value}: text expected")
    if "\x00" in v:
        raise Refusal(f"{name_value}: forbidden character")
    try:
        v.encode("utf-8")
    except UnicodeEncodeError:
        raise Refusal(f"{name_value}: unreadable character") from None
    v = v.strip()
    if len(v) > MAX_LENGTH:
        raise Refusal(f"{name_value}: {MAX_LENGTH} characters at most")
    return v


def arg(key_name, v):
    return f"{ledger.FLAGS.get(flag := '--' + key_name.replace('_', '-'), flag)}={v}"   # "--note=-5": a value starting with "-" is not an option


def launch(args):
    r = subprocess.run([sys.executable, "-I", READING] + args, capture_output=True, text=True, timeout=60,
                       env=os.environ.copy(), cwd=collector.ROOT)
    if r.returncode:
        msg = (r.stderr or r.stdout or "").strip() or "the write failed"
        return 400, {"erreur": msg[:800]}
    return 200, {"ok": True, "message": r.stdout.strip()}


def fields_of(body, allowed):
    ch = body.get("champs")
    if not isinstance(ch, dict) or not ch:
        raise Refusal("nothing to change")
    unknown_ones = [k for k in ch if k not in allowed]
    if unknown_ones:
        raise Refusal(f"field cannot be changed: {', '.join(map(str, unknown_ones))}")
    return {k: text_value(v, k) for k, v in ch.items()}


def write(d, body):
    try:
        if not isinstance(body, dict):
            raise Refusal("JSON body expected")
        what = body.get("quoi")
        if what == "lot":   # bulk change from the page
            ch = body.get("changements")
            if not isinstance(ch, list) or not ch:
                raise Refusal("changements: a list is expected")
            if len(ch) > 300:
                raise Refusal("300 changes at most at once")
            if not all(isinstance(c, dict) and c.get("quoi") in ("contenu", "publication", "compte", "projet") for c in ch):
                raise Refusal("each change must be a content, post, account or project change")
            for i, c in enumerate(ch):
                code, r = write(d, c)
                if code != 200:
                    return code, {"erreur": (f"{i} of {len(ch)} changes saved, then refused: " if i else "") + r.get("erreur", "refused")}
            return 200, {"ok": True, "message": f"{len(ch)} changes saved"}
        for k in ("quoi", "id", "projet", "contenu", "compte_id", "plateforme", "regle"):
            if body.get(k) is not None and not isinstance(body[k], str):
                raise Refusal(f"{k}: text expected")
            if (body.get(k) or "").startswith("-"):  # passed to ledger.py as arguments: never read as options
                raise Refusal(f"{k} is invalid")
        if what == "compte":
            ids = {c["id"] for c in d["comptes"]}
            cid = body.get("id")
            if cid not in ids:
                raise Refusal("unknown account")
            ch = fields_of(body, ACCOUNT_FIELDS)
            if "statut" in ch and ch["statut"] not in ACCOUNT_STATUS_LIST:
                raise Refusal(f"unknown account status: {ch['statut']}")
            if "masque" in ch and ch["masque"] not in ("oui", "non"):
                raise Refusal("hidden: oui or non")
            if "commentaires" in ch and ch["commentaires"] not in ("oui", "non"):
                raise Refusal("comments: oui or non")
            if ch.get("projet") and ch["projet"] not in {p["id"] for p in d["projets"]}:
                raise Refusal(f"unknown project: {ch['projet']}")
            if ch.get("url") and not re.match(r"https?://", ch["url"]):
                raise Refusal("the link must start with https://")
            if "identifiant" in ch and not ch["identifiant"]:
                raise Refusal("the handle cannot be empty")
            # an undo restores the old handle without adding the dropped one to alias
            return launch(["edit-account", cid] + [arg(k, v) for k, v in ch.items()] + (["--no-alias"] if body.get("annulation") is True else []))
        if what == "projet":
            pid = body.get("id")
            if pid not in {p["id"] for p in d["projets"]}:
                raise Refusal("unknown project")
            ch = fields_of(body, ["masque", "commentaires"])
            if len(ch) != 1:
                raise Refusal("one field at a time: masque or commentaires")
            if "commentaires" in ch:
                if ch["commentaires"] not in ("oui", "non"):
                    raise Refusal("comments: oui or non")
                return launch(["project-comments", pid, ch["commentaires"], arg("source", SOURCE)])
            if ch["masque"] not in ("oui", "non"):
                raise Refusal("hidden: oui or non")
            return launch(["project-hidden", pid, ch["masque"], arg("source", SOURCE)])
        if what == "essai":   # Styles page: try a format in an art direction
            fmt, da = body.get("format"), body.get("da")
            if not isinstance(fmt, str) or not isinstance(da, str):
                raise Refusal("format and da: text expected")
            pid, _, fid = fmt.partition("/")
            if pid not in {p["id"] for p in d["projets"]} or fid not in {f["id"] for f in formats_mod.read_it(os.path.join(collector.ROOT, pid))}:
                raise Refusal("unknown format")
            if da not in {x["id"] for p in d["projets"] for x in styles.read_it(p["id"])}:
                raise Refusal("unknown art direction")
            ch = fields_of(body, ["statut", "note"])
            if ch.get("statut") not in styles.TEST_STATUSES:
                raise Refusal("unknown test status")
            already = styles.pair_count(d, fid, da)
            return launch(["style-test", pid, fid, da, ch["statut"], arg("deja", str(already)), arg("note", ch.get("note", "")), arg("source", SOURCE)])
        if what == "contenu":
            key_name = (body.get("projet"), body.get("contenu"))
            if key_name not in {(c["projet"], c["id"]) for c in d["contenus"]}:
                raise Refusal("unknown content")
            ch = fields_of(body, CONTENT_FIELDS)
            if "statut" in ch and (ch["statut"] not in collector.CONTENT_STATUSES + [collector.DELIVERY] or ch["statut"] == "programmée"):
                raise Refusal("\"programmée\" (scheduled) comes from the posts, it cannot be set by hand" if ch["statut"] == "programmée" else f"unknown content status: {ch['statut']}")
            for k in ("titre", "note"):
                if body.get("champs", {}).get(k, "").strip().lower() == collector.DELIVERY:
                    raise Refusal(f"\"{collector.DELIVERY}\" is reserved (it makes the field automatic again): write something else")
            if "titre" in ch and not ch["titre"]:
                ch["titre"] = collector.DELIVERY   # empty title: back to the automatic one
            return launch(["content", key_name[0], key_name[1]] + [arg(k, v) for k, v in ch.items()] + [arg("source", SOURCE)])
        if what == "publication":
            pub = next((p for p in d["publications"] if p["projet"] == body.get("projet") and p["contenu"] == body.get("contenu")
                        and p["compte_id"] and p["compte_id"] == body.get("compte_id") and p["plateforme"] == body.get("plateforme")), None)
            if not pub:
                raise Refusal("unknown post (or attached to no account)")
            ch = fields_of(body, POST_FIELDS)
            if "etat" in ch and ch["etat"] not in POST_STATES:
                raise Refusal(f"unknown state: {ch['etat']}")
            if ch.get("url") and not re.match(r"https?://", ch["url"]):
                raise Refusal("the link must start with https://")
            if not any(ch.values()):
                raise Refusal("nothing to change")
            return launch(["publication", pub["projet"], pub["contenu"], arg("compte", pub["compte_id"]),
                           arg("plateforme", pub["plateforme"])] + [arg(k, v) for k, v in ch.items() if v]
                          + [arg("source", SOURCE)])
        if what == "alerte":
            facts, restore_it = body.get("faits"), body.get("retablir") is True
            if not isinstance(facts, list) or not facts or not all(isinstance(f, str) for f in facts):
                raise Refusal("faits: a list of texts is expected")
            if len(facts) > 5000:
                raise Refusal("too many cases at once (5,000 at most)")
            source = d["alertes_ignorees"] if restore_it else d["alertes"]
            known_ones = {f for a in source if a["regle"] == body.get("regle") for f in a.get("faits", [])}
            unknown_ones = [f for f in facts if f not in known_ones]
            if unknown_ones:
                raise Refusal("this alert changed since it was displayed: reload the page" if known_ones
                            else ("alert already restored" if restore_it else "alert already ignored or gone"))
            return launch(["alert", body["regle"]] + [arg("fait", text_value(f, "fait")) for f in facts]
                          + (["--restore"] if restore_it else []) + [arg("source", SOURCE)])
        raise Refusal("unknown kind of change")
    except Refusal as e:
        return 400, {"erreur": str(e)}


former_names.install(__name__)
