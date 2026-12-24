#!/usr/bin/env python3
"""Read only: comments of your YouTube channels through the official Data API, merged into
comptes/commentaires/<account>.tsv (the registry also used by the Meta and TikTok readers). Nothing is ever posted.

    python3 board/comments_youtube.py <account> ...  |  --all  [--dry-run]  |  --replay <folder> <account>
"""
import argparse, contextlib, fcntl, json, os, re, shutil, subprocess, sys, tempfile
from datetime import datetime

ICI = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, ICI)
import cli
import config
import collect as collecte
import accounts as C
import tiktok_read
import youtube_api as A
import storage  # noqa: E402

RACINE = collecte.RACINE
DOSSIER = os.path.join(RACINE, "comptes", "commentaires")
CHAMPS = ["id", "parent", "video", "contenu", "auteur", "auteur_chaine", "date", "maj", "likes", "reponses", "statut",
          "texte", "releve"]
CHAMP_CID = "cid"
MANUELS = {"ignoré", "réponse proposée", "réponse envoyée"}


def id_yt(url):
    m = ID_YT.search(url or "")
    return m.group(1) if m else None


def lire_meta(brut):
    try:
        return json.load(open(os.path.join(brut, "meta.json"), encoding="utf-8"))
    except (OSError, ValueError):
        m = re.match(r"(\d{4}-\d\d-\d\d)", os.path.basename(os.path.normpath(brut)))
        return {"moment": m.group(1) if m else None}


def comptes_vises(noms, tous):
    reg = C.Registre(RACINE, collecte.nombre)
    yt = [x for x in reg.comptes if x.get("plateforme") == "youtube"]
    if tous:
        dernier = {}
        for r in reg.releves:
            if r.get("compte"):
                dernier[r["compte"]] = max(dernier.get(r["compte"], ""), r.get("date") or "")
        vises = [c for c in yt if c.get("statut") not in tiktok_read.INACTIFS and not C.masque(c)]
        return sorted(vises, key=lambda c: dernier.get(c["id"], ""))
    out = []
    for n in noms:
        c = reg.par_id.get(n) or next((x for x in yt if C.cle(x.get("identifiant", "")) == C.cle(n)
                                       or C.cle(n) in [C.cle(a) for a in (x.get("alias") or "").split(";")]), None)
        if not c:
            sys.exit(f"Unknown YouTube channel: {n}")
        if c.get("plateforme") != "youtube":
            sys.exit(f"{n} is not a YouTube channel")
        out.append(c)
    return out


def lire_api(compte, max_pages=20):
    jeton = A.access_token(compte["id"])
    with open(A.token_path(compte["id"]), encoding="utf-8") as f:
        t = json.load(f)
    cid = A.channel_id(compte)
    if t.get("chaine") != cid:
        raise A.ApiUnavailable(f"token of another channel ({t.get('chaine')}, expected {cid})")
    fils, page = [], None
    for _ in range(max_pages):
        p = {"part": "snippet,replies", "allThreadsRelatedToChannelId": cid, "maxResults": 100, "textFormat": "plainText",
             "order": "time"}
        if page:
            p["pageToken"] = page
        r = A.call(f"{A.DATA}/commentThreads", p, jeton)
        fils += r.get("items") or []
        page = r.get("nextPageToken")
        if not page:
            break
    reponses = {}
    for f in fils:
        n = (f.get("snippet") or {}).get("totalReplyCount") or 0
        if n > len((f.get("replies") or {}).get("comments") or []):
            items, page = [], None
            while True:
                p = {"part": "snippet", "parentId": f["id"], "maxResults": 100, "textFormat": "plainText"}
                if page:
                    p["pageToken"] = page
                r = A.call(f"{A.DATA}/comments", p, jeton)
                items += r.get("items") or []
                page = r.get("nextPageToken")
                if not page:
                    break
            reponses[f["id"]] = items
    return {"threads": fils, "replies": reponses}


def analyser(compte, brut):
    meta = lire_meta(brut)
    fils = json.load(open(os.path.join(brut, "threads.json"), encoding="utf-8"))
    extra = json.load(open(os.path.join(brut, "replies.json"), encoding="utf-8"))
    cid = A.channel_id(compte)
    pubs = tiktok_read.pubs_du_compte(compte["id"])
    contenu = {id_yt(p["url"]): p["contenu"] for p in pubs if id_yt(p.get("url"))}
    lignes = []

    def ligne(c, parent, video, nb):
        s = c["snippet"]
        moi = (s.get("authorChannelId") or {}).get("value") == cid
        return {"id": c["id"], "parent": parent or "", "video": video, "contenu": contenu.get(video, ""),
                "auteur": s.get("authorDisplayName", ""), "auteur_chaine": (s.get("authorChannelId") or {}).get("value", ""),
                "date": (s.get("publishedAt") or "")[:16].replace("T", " "),
                "maj": (s.get("updatedAt") or "")[:16].replace("T", " "), "likes": s.get("likeCount", 0),
                "reponses": nb, "statut": "de la chaîne" if moi else "", "texte": " ".join((s.get("textDisplay") or "").split()),
                "releve": meta.get("moment") or ""}
    for f in fils:
        sn = f["snippet"]
        top = sn["topLevelComment"]
        video = sn.get("videoId", "")
        reps = extra.get(f["id"]) or (f.get("replies") or {}).get("comments") or []
        haut = ligne(top, None, video, sn.get("totalReplyCount", 0))
        enfants = [ligne(r, f["id"], video, 0) for r in reps]
        if not haut["statut"]:
            haut["statut"] = "répondu" if any(e["statut"] == "de la chaîne" for e in enfants) else "à répondre"
        for e in enfants:
            if not e["statut"]:
                apres = [x for x in enfants if x["statut"] == "de la chaîne" and x["date"] > e["date"]]
                e["statut"] = "répondu" if apres else "à répondre"
        lignes += [haut] + enfants
    return lignes


def chemin(compte_id):
    return os.path.join(DOSSIER, f"{compte_id}.tsv")


@contextlib.contextmanager
def verrou():
    os.makedirs(DOSSIER, exist_ok=True)
    with open(os.path.join(DOSSIER, ".verrou"), "w") as f:
        fcntl.flock(f, fcntl.LOCK_EX)
        yield


# optional reply-drafting tool of yours: `<command> arretes|attente contenu-reponses` prints a JSON list
REPLIES = os.path.expanduser(config.get("BOARD_REPLY_ROUTINES"))
ID_YT = re.compile(r"(?:youtu\.be/|[?&]v=|/shorts/|/live/|/embed/)([\w-]{11})")


def suivis_arretes(compte_id):
    if not REPLIES:
        return {"fils": set(), "conversations": set()}
    r = subprocess.run([sys.executable, "-I", REPLIES, "arretes", "contenu-reponses"], capture_output=True, text=True,
                       timeout=60)
    if r.returncode:
        raise RuntimeError(f"routines arretes : {(r.stderr or r.stdout).strip()[-200:]}")
    lignes = {l["id"]: l for l in C.lire_tsv(chemin(compte_id))} if os.path.exists(chemin(compte_id)) else {}
    fils, convs = set(), set()
    for ref in json.loads(r.stdout or "[]"):
        c, kind, ident = (ref.split("|", 2) + ["", ""])[:3]
        if c != compte_id:
            continue
        if kind == "ttm":
            convs.add(ident.split("|@")[0])
        else:
            fils.add((lignes.get(ident) or {}).get("parent") or ident)
    return {"fils": fils, "conversations": convs}


def brouillons_en_attente():
    if not REPLIES:
        return []
    r = subprocess.run([sys.executable, "-I", REPLIES, "attente", "contenu-reponses"], capture_output=True, text=True,
                       timeout=60)
    if r.returncode:
        raise RuntimeError(f"routines attente : {(r.stderr or r.stdout).strip()[-200:]}")
    return [b for b in json.loads(r.stdout or "[]") if b.get("ref")]


def fusionner(compte_id, lignes):
    ancien = {r["id"]: r for r in C.lire_tsv(chemin(compte_id))} if os.path.exists(chemin(compte_id)) else {}
    nouveaux = 0
    for l in lignes:
        a = ancien.get(l["id"])
        if a is None:
            nouveaux += 1
        else:
            if a.get("statut") in MANUELS and l["statut"] != "répondu":
                l["statut"] = a["statut"]
            if a.get(CHAMP_CID) and not l.get(CHAMP_CID):
                l[CHAMP_CID] = a[CHAMP_CID]
        ancien[l["id"]] = l
    return sorted(ancien.values(), key=lambda r: (r["date"], r["id"]), reverse=True), nouveaux


def ecrire(compte_id, lignes):
    os.makedirs(DOSSIER, exist_ok=True)
    tmp = chemin(compte_id) + f".{os.getpid()}.tmp"
    champs = CHAMPS + ([CHAMP_CID] if any(r.get(CHAMP_CID) for r in lignes) else [])
    with open(tmp, "w", encoding="utf-8") as f:
        f.write("\t".join(storage.header_for(chemin(compte_id), champs)) + "\n")
        for r in lignes:
            f.write("\t".join(" ".join(str(r.get(k, "")).split()) for k in champs) + "\n")
    os.replace(tmp, chemin(compte_id))


def resume(compte, lignes, nouveaux, essai):
    att = [r for r in lignes if r["statut"] == "à répondre"]
    print(f"{compte['id']}: {C.pl(len(lignes), 'comment or reply', 'comments and replies')}, {nouveaux} new, {len(att)} to answer"
          + (" (dry run: nothing written)" if essai else ""))
    for r in att[:10]:
        print(f"  - {r['date']} {r['auteur']} on {r['contenu'] or r['video']}: {r['texte'][:110]}")


def relever(compte, essai=False):
    if not A.available(compte["id"]):
        print(f"{compte['id']}: no API authorization (python3 board/youtube_api.py authorize {compte['id']})")
        return False
    maintenant = datetime.now()
    moment = maintenant.strftime("%Y-%m-%d %H:%M")
    brut = tempfile.mkdtemp(prefix=f"commentaires-{compte['id']}-") if essai else os.path.join(
        RACINE, "comptes", "releves-bruts", compte["id"], f"{moment[:10]}-commentaires-{maintenant.strftime('%H%M%S')}")
    os.makedirs(brut, exist_ok=True)
    try:
        r = lire_api(compte)
        for nom, val in (("threads", r["threads"]), ("replies", r["replies"])):
            with open(os.path.join(brut, f"{nom}.json"), "w", encoding="utf-8") as f:
                json.dump(val, f, ensure_ascii=False)
        with open(os.path.join(brut, "meta.json"), "w", encoding="utf-8") as f:
            json.dump({"compte": compte["id"], "moment": moment, "passage": "commentaires"}, f, ensure_ascii=False)
        with verrou():
            lignes, nouveaux = fusionner(compte["id"], analyser(compte, brut))
            if not essai:
                ecrire(compte["id"], lignes)
        resume(compte, lignes, nouveaux, essai)
        return True
    except A.ApiUnavailable as e:
        print(f"{compte['id']}: YouTube API unavailable: {str(e)[:300]}")
        return False
    finally:
        if essai:
            shutil.rmtree(brut, ignore_errors=True)


def sans_coupes(cs):
    projets = C.projets_sans_commentaires(RACINE)
    out = []
    for c in cs:
        raison = C.commentaires_coupes(c, RACINE, projets)
        if raison:
            print(f"{c['id']}: skipped ({raison})")
        else:
            out.append(c)
    return out


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("comptes", nargs="*", metavar="account")
    ap.add_argument("--all", dest="tous", action="store_true", help="every authorized channel that is not hidden or stopped")
    ap.add_argument("--dry-run", dest="essai", action="store_true", help="read, write nothing")
    ap.add_argument("--replay", dest="rejouer", metavar="FOLDER")
    a = ap.parse_args(cli.translate(None, {"--tous": "--all", "--essai": "--dry-run", "--rejouer": "--replay"}))
    if a.rejouer:
        (c,) = comptes_vises(a.comptes, False)
        lignes, nouveaux = fusionner(c["id"], analyser(c, a.rejouer))
        if not a.essai:
            ecrire(c["id"], lignes)
        resume(c, lignes, nouveaux, a.essai)
        return
    vises = comptes_vises(a.comptes, a.tous)
    actifs = sans_coupes(vises)
    if vises and not actifs:
        return
    cs = [c for c in actifs if not a.tous or A.available(c["id"])]
    if not cs:
        sys.exit("No authorized YouTube channel to check.")
    ok = sum(1 for c in cs if relever(c, a.essai))
    sys.exit(0 if ok == len(cs) else 1)


if __name__ == "__main__":
    main()
