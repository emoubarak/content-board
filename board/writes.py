"""Writes requested by the page (POST /api/ecrire): every field and value is checked here, then written through ledger.py
(lock, validation, dated lines). Body: {"quoi": "compte"|"contenu"|"publication"|"projet"|"alerte"|"essai"|"lot", ...}."""
import os, re, subprocess, sys

ICI = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, ICI)
import collect as collecte  # noqa: E402
import formats as formats_mod  # noqa: E402
import ledger  # noqa: E402
import styles  # noqa: E402

RELEVE = os.path.join(ICI, "ledger.py")
SOURCE = "tableau de bord"
STATUTS_COMPTE = ["en chauffe", "actif", "en pause", "non recommandable", "restreint", "banni", "suspendu", "arrêté"]
ETATS_PUB = ["publiée", "programmée", "privée", "supprimée"]
CHAMPS_COMPTE = ["identifiant", "nom", "statut", "projet", "pays", "langue", "profil_agents", "appareil", "groupe",
                 "monetisation", "url", "note", "masque", "commentaires"]
CHAMPS_CONTENU = ["statut", "titre", "note"]
CHAMPS_PUB = ["etat", "url", "date_pub", "note"]
LONGUEUR_MAX = 1000


class Refus(Exception):
    pass


def texte(v, nom):
    if not isinstance(v, str):
        raise Refus(f"{nom}: text expected")
    if "\x00" in v:
        raise Refus(f"{nom}: forbidden character")
    try:
        v.encode("utf-8")
    except UnicodeEncodeError:
        raise Refus(f"{nom}: unreadable character") from None
    v = v.strip()
    if len(v) > LONGUEUR_MAX:
        raise Refus(f"{nom}: {LONGUEUR_MAX} characters at most")
    return v


def arg(cle, v):
    return f"{ledger.FLAGS.get(flag := '--' + cle.replace('_', '-'), flag)}={v}"   # "--note=-5": a value starting with "-" is not an option


def lancer(args):
    r = subprocess.run([sys.executable, "-I", RELEVE] + args, capture_output=True, text=True, timeout=60,
                       env=os.environ.copy(), cwd=collecte.RACINE)
    if r.returncode:
        msg = (r.stderr or r.stdout or "").strip() or "the write failed"
        return 400, {"erreur": msg[:800]}
    return 200, {"ok": True, "message": r.stdout.strip()}


def champs_de(corps, permis):
    ch = corps.get("champs")
    if not isinstance(ch, dict) or not ch:
        raise Refus("nothing to change")
    inconnus = [k for k in ch if k not in permis]
    if inconnus:
        raise Refus(f"field cannot be changed: {', '.join(map(str, inconnus))}")
    return {k: texte(v, k) for k, v in ch.items()}


def ecrire(d, corps):
    try:
        if not isinstance(corps, dict):
            raise Refus("JSON body expected")
        quoi = corps.get("quoi")
        if quoi == "lot":   # bulk change from the page
            ch = corps.get("changements")
            if not isinstance(ch, list) or not ch:
                raise Refus("changements: a list is expected")
            if len(ch) > 300:
                raise Refus("300 changes at most at once")
            if not all(isinstance(c, dict) and c.get("quoi") in ("contenu", "publication", "compte", "projet") for c in ch):
                raise Refus("each change must be a content, post, account or project change")
            for i, c in enumerate(ch):
                code, r = ecrire(d, c)
                if code != 200:
                    return code, {"erreur": (f"{i} of {len(ch)} changes saved, then refused: " if i else "") + r.get("erreur", "refused")}
            return 200, {"ok": True, "message": f"{len(ch)} changes saved"}
        for k in ("quoi", "id", "projet", "contenu", "compte_id", "plateforme", "regle"):
            if corps.get(k) is not None and not isinstance(corps[k], str):
                raise Refus(f"{k}: text expected")
            if (corps.get(k) or "").startswith("-"):  # passed to ledger.py as arguments: never read as options
                raise Refus(f"{k} is invalid")
        if quoi == "compte":
            ids = {c["id"] for c in d["comptes"]}
            cid = corps.get("id")
            if cid not in ids:
                raise Refus("unknown account")
            ch = champs_de(corps, CHAMPS_COMPTE)
            if "statut" in ch and ch["statut"] not in STATUTS_COMPTE:
                raise Refus(f"unknown account status: {ch['statut']}")
            if "masque" in ch and ch["masque"] not in ("oui", "non"):
                raise Refus("hidden: oui or non")
            if "commentaires" in ch and ch["commentaires"] not in ("oui", "non"):
                raise Refus("comments: oui or non")
            if ch.get("projet") and ch["projet"] not in {p["id"] for p in d["projets"]}:
                raise Refus(f"unknown project: {ch['projet']}")
            if ch.get("url") and not re.match(r"https?://", ch["url"]):
                raise Refus("the link must start with https://")
            if "identifiant" in ch and not ch["identifiant"]:
                raise Refus("the handle cannot be empty")
            # an undo restores the old handle without adding the dropped one to alias
            return lancer(["edit-account", cid] + [arg(k, v) for k, v in ch.items()] + (["--no-alias"] if corps.get("annulation") is True else []))
        if quoi == "projet":
            pid = corps.get("id")
            if pid not in {p["id"] for p in d["projets"]}:
                raise Refus("unknown project")
            ch = champs_de(corps, ["masque", "commentaires"])
            if len(ch) != 1:
                raise Refus("one field at a time: masque or commentaires")
            if "commentaires" in ch:
                if ch["commentaires"] not in ("oui", "non"):
                    raise Refus("comments: oui or non")
                return lancer(["project-comments", pid, ch["commentaires"], arg("source", SOURCE)])
            if ch["masque"] not in ("oui", "non"):
                raise Refus("hidden: oui or non")
            return lancer(["project-hidden", pid, ch["masque"], arg("source", SOURCE)])
        if quoi == "essai":   # Styles page: try a format in an art direction
            fmt, da = corps.get("format"), corps.get("da")
            if not isinstance(fmt, str) or not isinstance(da, str):
                raise Refus("format and da: text expected")
            pid, _, fid = fmt.partition("/")
            if pid not in {p["id"] for p in d["projets"]} or fid not in {f["id"] for f in formats_mod.lire(os.path.join(collecte.RACINE, pid))}:
                raise Refus("unknown format")
            if da not in {x["id"] for p in d["projets"] for x in styles.lire(p["id"])}:
                raise Refus("unknown art direction")
            ch = champs_de(corps, ["statut", "note"])
            if ch.get("statut") not in styles.STATUTS_ESSAI:
                raise Refus("unknown test status")
            deja = styles.nb_couple(d, fid, da)
            return lancer(["style-test", pid, fid, da, ch["statut"], arg("deja", str(deja)), arg("note", ch.get("note", "")), arg("source", SOURCE)])
        if quoi == "contenu":
            cle = (corps.get("projet"), corps.get("contenu"))
            if cle not in {(c["projet"], c["id"]) for c in d["contenus"]}:
                raise Refus("unknown content")
            ch = champs_de(corps, CHAMPS_CONTENU)
            if "statut" in ch and (ch["statut"] not in collecte.STATUTS_CONTENU + [collecte.REMISE] or ch["statut"] == "programmée"):
                raise Refus("\"programmée\" (scheduled) comes from the posts, it cannot be set by hand" if ch["statut"] == "programmée" else f"unknown content status: {ch['statut']}")
            for k in ("titre", "note"):
                if corps.get("champs", {}).get(k, "").strip().lower() == collecte.REMISE:
                    raise Refus(f"\"{collecte.REMISE}\" is reserved (it makes the field automatic again): write something else")
            if "titre" in ch and not ch["titre"]:
                ch["titre"] = collecte.REMISE   # empty title: back to the automatic one
            return lancer(["content", cle[0], cle[1]] + [arg(k, v) for k, v in ch.items()] + [arg("source", SOURCE)])
        if quoi == "publication":
            pub = next((p for p in d["publications"] if p["projet"] == corps.get("projet") and p["contenu"] == corps.get("contenu")
                        and p["compte_id"] and p["compte_id"] == corps.get("compte_id") and p["plateforme"] == corps.get("plateforme")), None)
            if not pub:
                raise Refus("unknown post (or attached to no account)")
            ch = champs_de(corps, CHAMPS_PUB)
            if "etat" in ch and ch["etat"] not in ETATS_PUB:
                raise Refus(f"unknown state: {ch['etat']}")
            if ch.get("url") and not re.match(r"https?://", ch["url"]):
                raise Refus("the link must start with https://")
            if not any(ch.values()):
                raise Refus("nothing to change")
            return lancer(["publication", pub["projet"], pub["contenu"], arg("compte", pub["compte_id"]),
                           arg("plateforme", pub["plateforme"])] + [arg(k, v) for k, v in ch.items() if v]
                          + [arg("source", SOURCE)])
        if quoi == "alerte":
            faits, retablir = corps.get("faits"), corps.get("retablir") is True
            if not isinstance(faits, list) or not faits or not all(isinstance(f, str) for f in faits):
                raise Refus("faits: a list of texts is expected")
            if len(faits) > 5000:
                raise Refus("too many cases at once (5,000 at most)")
            source = d["alertes_ignorees"] if retablir else d["alertes"]
            connus = {f for a in source if a["regle"] == corps.get("regle") for f in a.get("faits", [])}
            inconnus = [f for f in faits if f not in connus]
            if inconnus:
                raise Refus("this alert changed since it was displayed: reload the page" if connus
                            else ("alert already restored" if retablir else "alert already ignored or gone"))
            return lancer(["alert", corps["regle"]] + [arg("fait", texte(f, "fait")) for f in faits]
                          + (["--restore"] if retablir else []) + [arg("source", SOURCE)])
        raise Refus("unknown kind of change")
    except Refus as e:
        return 400, {"erreur": str(e)}
