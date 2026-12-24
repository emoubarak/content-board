#!/usr/bin/env python3
"""Read only: comments on the Reels of your Facebook Pages and Instagram accounts through the Graph API (meta_api.py),
merged into comptes/commentaires/<account>.tsv. Nothing is ever posted.

    python3 board/comments_meta.py <account> ...  |  --all  [--dry-run]  |  --replay <folder> <account>
"""
import argparse, json, os, re, shutil, subprocess, sys, tempfile
from datetime import datetime

ICI = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, ICI)
import cli
import config
import collect as collecte
import accounts as C
import comments_youtube as Y
import meta_api as M
import tiktok_read as T

RACINE = collecte.RACINE
PAGE = 50
MAX_PAGES = 40
CHAMPS_FB = "id,from,message,created_time,like_count,comment_count,parent{id}"
CHAMPS_IG_REP = "id,username,text,timestamp,like_count"
CHAMPS_IG = f"id,username,text,timestamp,like_count,replies.limit({PAGE}){{{CHAMPS_IG_REP}}}"


def reel_id(url):
    m = re.search(r"/(?:reel|videos)/(\d+)", url or "")
    return m.group(1) if m else None


def derniere_par_url(pubs):
    """The registry appends a line per change: the last line of each link wins."""
    d = {}
    for p in pubs:
        if p.get("url"):
            d[p["url"]] = p
    return list(d.values())


def lien_vivant(p):
    """False for the old link of a scheduled Reel that was deleted."""
    return bool(p.get("url")) and not p.get("lien_supprime")


def shortcode(url):
    m = re.search(r"instagram\.com/(?:[\w.]+/)?(?:reel|reels|p|tv)/([\w-]+)", url or "")
    return m.group(1) if m else None


def id_post(compte, url):
    return (reel_id(url) if compte["plateforme"] == "facebook" else shortcode(url)) or ""


def pages(chemin, jeton, **params):
    out, apres = [], None
    for _ in range(MAX_PAGES):
        p = dict(params, limit=PAGE)
        if apres:
            p["after"] = apres
        r = M.get(chemin, jeton, **p)
        out += r.get("data") or []
        pg = r.get("paging") or {}
        apres = (pg.get("cursors") or {}).get("after")
        if not pg.get("next") or not apres:
            break
    return out


def posts_du_registre(compte):
    out, maintenant = [], datetime.now().strftime("%Y-%m-%d %H:%M")
    for p in derniere_par_url(T.pubs_du_compte(compte["id"])):
        en_ligne = p.get("etat") == "publiée" or (p.get("etat") == "programmée" and (p.get("date_pub") or "9") <= maintenant)
        if en_ligne and lien_vivant(p) and id_post(compte, p.get("url")):
            out.append({"id": id_post(compte, p["url"]), "contenu": p["contenu"], "url": p["url"]})
    return out


def lire_api(compte):
    sorte, ident, jeton = M.cible(compte["id"])
    posts = posts_du_registre(compte)
    arch = {"proprio": {"sorte": sorte, "id": ident}, "posts": posts, "commentaires": {}, "erreurs": {}}
    if sorte == "ig":
        arch["proprio"]["username"] = (M.get(ident, jeton, fields="username").get("username") or "")
        if posts:
            ids = {shortcode(m.get("permalink")): m["id"] for m in pages(f"{ident}/media", jeton, fields="id,permalink")}
            for p in posts:
                p["media"] = ids.get(p["id"], "")
    for p in posts:
        try:
            if sorte == "fb":
                arch["commentaires"][p["id"]] = pages(f"{p['id']}/comments", jeton, filter="stream", order="chronological",
                                                      fields=CHAMPS_FB)
            elif not p["media"]:
                arch["erreurs"][p["id"]] = "media not found in /media (deleted or not yet listed)"
            else:
                tops = pages(f"{p['media']}/comments", jeton, fields=CHAMPS_IG)
                for c in tops:
                    rep = c.get("replies") or {}
                    if (rep.get("paging") or {}).get("next"):
                        c["replies"] = {"data": pages(f"{c['id']}/replies", jeton, fields=CHAMPS_IG_REP)}
                arch["commentaires"][p["id"]] = tops
        except RuntimeError as e:
            arch["erreurs"][p["id"]] = str(e)[:200]
    return arch


def date(t):
    return (t or "")[:16].replace("T", " ")


def envoyes_fb():
    try:
        txt = open(os.path.join(Y.DOSSIER, "envois.jsonl"), encoding="utf-8").read()
    except OSError:
        return set()
    return set(re.findall(r"facebook\.com/reel/[^\s\"?]*\?comment_id=([\w-]+)", txt))


def analyser(compte, brut):
    meta = json.load(open(os.path.join(brut, "meta.json"), encoding="utf-8"))
    posts = {p["id"]: p for p in json.load(open(os.path.join(brut, "posts.json"), encoding="utf-8"))}
    coms = json.load(open(os.path.join(brut, "commentaires.json"), encoding="utf-8"))
    proprio = meta.get("proprio") or {}
    fb = proprio.get("sorte") == "fb"
    moi_ig = (proprio.get("username") or (compte.get("identifiant") or "")).lstrip("@").lower()
    moment = meta.get("moment") or ""
    lignes = []
    nos = envoyes_fb() if fb else set()

    def ligne(c, parent, post, nb):
        if fb:
            de = c.get("from") or {}
            auteur, ident = de.get("name") or "Facebook user", de.get("id") or ""
            moi, texte, quand, likes = ident == proprio.get("id") or c["id"] in nos, c.get("message"), c.get("created_time"), c.get("like_count", 0)
        else:
            auteur = ident = c.get("username") or ""
            moi, texte, quand, likes = ident.lower() == moi_ig, c.get("text"), c.get("timestamp"), c.get("like_count", 0)
        return {"id": c["id"], "parent": parent or "", "video": post["id"], "contenu": post.get("contenu", ""), "auteur": auteur,
                "auteur_chaine": ident, "date": date(quand), "maj": date(quand), "likes": likes, "reponses": nb,
                "statut": "de la chaîne" if moi else "", "texte": " ".join((texte or "").split()), "releve": moment}

    for pid, liste in coms.items():
        post = posts.get(pid) or {"id": pid}
        if fb:
            enfants_de = {}
            for c in liste:
                enfants_de.setdefault((c.get("parent") or {}).get("id") or "", []).append(c)
            tops = enfants_de.get("", [])
            vus = {c["id"] for c in tops}
            orphelins = [p_ for p_ in enfants_de if p_ and p_ not in vus]
            groupes = [(c, c.get("comment_count", 0), enfants_de.get(c["id"], [])) for c in tops] \
                + [(None, 0, enfants_de[p_]) for p_ in orphelins]
            lus = [(h, nb, [(e, h["id"] if h else (e.get("parent") or {}).get("id")) for e in reps]) for h, nb, reps in groupes]
        else:
            lus = [(c, len((c.get("replies") or {}).get("data") or []), [(r, c["id"]) for r in (c.get("replies") or {}).get("data") or []])
                   for c in liste]
        for h, nb, reps in lus:
            haut = ligne(h, None, post, nb) if h else None
            enfants = [ligne(e, par, post, 0) for e, par in reps]
            if haut and not haut["statut"]:
                haut["statut"] = "répondu" if any(e["statut"] == "de la chaîne" for e in enfants) else "à répondre"
            for e in enfants:
                if not e["statut"]:
                    apres = [x for x in enfants if x["statut"] == "de la chaîne" and x["date"] > e["date"]]
                    e["statut"] = "répondu" if apres else "à répondre"
            lignes += ([haut] if haut else []) + enfants
    return lignes


def relever(compte, essai=False):
    maintenant = datetime.now()
    moment = maintenant.strftime("%Y-%m-%d %H:%M")
    brut = tempfile.mkdtemp(prefix=f"commentaires-{compte['id']}-") if essai else os.path.join(
        RACINE, "comptes", "releves-bruts", compte["id"], f"{moment[:10]}-commentaires-{maintenant.strftime('%H%M%S')}")
    os.makedirs(brut, exist_ok=True)
    try:
        arch = lire_api(compte)
        for nom, val in (("posts", arch["posts"]), ("commentaires", arch["commentaires"])):
            with open(os.path.join(brut, f"{nom}.json"), "w", encoding="utf-8") as f:
                json.dump(val, f, ensure_ascii=False)
        with open(os.path.join(brut, "meta.json"), "w", encoding="utf-8") as f:
            json.dump({"compte": compte["id"], "moment": moment, "passage": "commentaires", "proprio": arch["proprio"],
                       "erreurs": arch["erreurs"]}, f, ensure_ascii=False)
        with Y.verrou():
            lignes, nouveaux = Y.fusionner(compte["id"], analyser(compte, brut))
            if not essai:
                Y.ecrire(compte["id"], lignes)
        Y.resume(compte, lignes, nouveaux, essai)
        print(f"  {C.pl(len(arch['posts']), 'published Reel')} read" + "".join(
            f"\n  ! {pid}: {e}" for pid, e in arch["erreurs"].items()))
        return True
    except M.MetaIndisponible as e:
        print(f"{compte['id']}: Meta API unavailable: {str(e)[:300]}")
        return False
    except Exception as e:
        print(f"{compte['id']}: comments reading interrupted: {type(e).__name__} {str(e)[-300:]}")
        return False
    finally:
        if essai:
            shutil.rmtree(brut, ignore_errors=True)


def comptes_vises(noms, tous):
    reg = C.Registre(RACINE, collecte.nombre)
    meta = [x for x in reg.comptes if x["id"] in M.CLES]
    if tous:
        return [c for c in meta if c.get("statut") not in T.INACTIFS and not C.masque(c) and M.branche(c["id"])]
    out = []
    for n in noms:
        c = reg.par_id.get(n)
        if not c or c["id"] not in M.CLES:
            sys.exit(f"Unknown Facebook or Instagram account: {n}")
        out.append(c)
    return out


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("comptes", nargs="*", metavar="account")
    ap.add_argument("--all", dest="tous", action="store_true", help="every connected account that is not hidden or stopped")
    ap.add_argument("--dry-run", dest="essai", action="store_true", help="read, write nothing")
    ap.add_argument("--replay", dest="rejouer", metavar="FOLDER")
    a = ap.parse_args(cli.translate(None, {"--tous": "--all", "--essai": "--dry-run", "--rejouer": "--replay"}))
    if a.rejouer:
        (c,) = comptes_vises(a.comptes, False)
        lignes, nouveaux = Y.fusionner(c["id"], analyser(c, a.rejouer))
        if not a.essai:
            Y.ecrire(c["id"], lignes)
        Y.resume(c, lignes, nouveaux, a.essai)
        return
    if not a.comptes and not a.tous:
        ap.error("give accounts or --all")
    if a.tous and not a.essai:
        controle = config.get("BOARD_OFFLINE_CHECK")   # your command marking accounts the platform took down
        if controle:
            subprocess.run([os.path.expanduser(x) for x in controle.split()], timeout=600)
    vises = comptes_vises(a.comptes, a.tous)
    cs = Y.sans_coupes(vises)
    if vises and not cs:
        return
    ok = sum(1 for c in cs if relever(c, a.essai))
    sys.exit(0 if ok == len(cs) else 1)


if __name__ == "__main__":
    main()
