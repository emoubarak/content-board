#!/usr/bin/env python3
"""Read every content project and the account registry and return one JSON object.

A project is a folder of the content root holding a `projet.json`. Nothing is written into projects. See docs/data.md."""
import csv, fnmatch, glob, io, json, os, re, sys, time, unicodedata
from datetime import date, datetime

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import config  # noqa: E402
import offline as hors_service  # noqa: E402
import storage
import accounts as registre_comptes  # noqa: E402
import formats as formats_mod  # noqa: E402

RACINE = config.ROOT

PLATEFORMES = {  # display names; an unknown platform is shown as is
    "tiktok": "TikTok", "youtube": "YouTube", "instagram": "Instagram", "facebook": "Facebook",
    "x": "X", "linkedin": "LinkedIn", "site": "Website", "snapchat": "Snapchat", "pinterest": "Pinterest",
    "threads": "Threads", "douyin": "Douyin", "xiaohongshu": "Xiaohongshu (RED)", "kuaishou": "Kuaishou", "bilibili": "Bilibili",
    "kwai": "Kwai",
}
HOTES = [("tiktok.com", "tiktok"), ("youtube.com", "youtube"), ("youtu.be", "youtube"), ("instagram.com", "instagram"),
         ("facebook.com", "facebook"), ("fb.watch", "facebook"), ("x.com", "x"), ("twitter.com", "x"), ("linkedin.com", "linkedin"),
         ("snapchat.com", "snapchat"), ("pinterest.", "pinterest"), ("pin.it", "pinterest"), ("threads.net", "threads"),
         ("threads.com", "threads"), ("douyin.com", "douyin"), ("xiaohongshu.com", "xiaohongshu"), ("xhslink.com", "xiaohongshu"),
         ("kuaishou.com", "kuaishou"), ("bilibili.com", "bilibili"), ("b23.tv", "bilibili"), ("kwai.com", "kwai")]
STATS = ["vues", "likes", "commentaires", "favoris", "partages", "abonnes"]
FORMATS_SP = {"arene": "Arena", "metronomes": "Metronomes", "galton": "Galton board", "territoire": "Territory",
              "duel": "Duel", "chaos": "Chaos", "course": "Race", "sable": "Sand", "fusion": "Merge", "fusion_perso": "Character merge",
              "dominos": "Dominoes", "pendules": "Pendulums", "evasion": "Escape",
              # some tools already name their formats in English
              "arena": "Arena", "merge": "Merge", "dominoes": "Dominoes", "pendulums": "Pendulums", "race": "Race",
              "territory": "Territory", "sand": "Sand", "escape": "Escape"}


def lire_json(chemin):
    try:
        with open(chemin, encoding="utf-8") as f:
            return json.load(f)
    except (OSError, ValueError):
        return None


def nombre(v):
    """"14 K", "1 234", "1,2 k", "1,234" to a number; unreadable gives None, never an error."""
    v = re.sub(r"[\s  ]", "", v or "")
    m = re.fullmatch(r"([\d.,]+)([kKmM]?)", v)
    if not m:
        return None
    chiffres, mult = m.group(1), {"": 1, "k": 1e3, "m": 1e6}[m.group(2).lower()]
    if mult == 1 and re.fullmatch(r"\d{1,3}([.,]\d{3})+", chiffres):
        chiffres = re.sub(r"[.,]", "", chiffres)  # thousands separators
    else:
        chiffres = chiffres.replace(",", ".")
    try:
        n = float(chiffres) * mult
    except ValueError:
        return None
    return int(n) if n == int(n) else round(n, 2)


def plateforme_de(url):
    """Platform from the host name of a link, never from a substring."""
    m = re.match(r"\s*(?:[a-z][a-z0-9+.-]*://)?([^/?#:\s]+)", url or "", re.I)
    hote_url = (m.group(1) if m else "").lower()
    for hote, p in HOTES:
        if hote.endswith("."):  # every country domain
            if hote_url.startswith(hote) or ("." + hote) in hote_url:
                return p
        elif hote_url == hote or hote_url.endswith("." + hote):
            return p
    return ""


def chemin_relatif(p):
    return os.path.relpath(p, RACINE)


def creer_chemins(projet_dir, modele, dossier, ident, parent=""):
    rel = chemin_relatif(dossier) if dossier else ""
    rel_projet = os.path.relpath(dossier, projet_dir) if dossier else ""
    motif = modele.replace("{dossier}", rel_projet).replace("{id}", ident).replace("{parent}", parent)
    return sorted(glob.glob(os.path.join(projet_dir, motif)), key=os.path.getmtime)


def depenses(dossier):
    """Sum of the costs noted in depenses.jsonl, and the first date."""
    total, premiere = 0.0, None
    try:
        with open(os.path.join(dossier, "depenses.jsonl"), encoding="utf-8") as f:
            for ligne in f:
                try:
                    d = json.loads(ligne)
                except ValueError:
                    continue
                total += float(d.get("cout") or 0)
                if d.get("date") and (premiere is None or d["date"] < premiere):
                    premiere = d["date"]
    except OSError:
        return None, None
    return round(total, 2), (premiere or "")[:10] or None


def date_fichier(p):
    return datetime.fromtimestamp(os.path.getmtime(p)).strftime("%Y-%m-%d")


def premiere_ligne(chemin):
    """First non-empty line of a text describing a content item."""
    try:
        with open(chemin, encoding="utf-8", errors="replace") as f:
            for l in f:
                l = unicodedata.normalize("NFKC", l).strip().lstrip("#").strip()  # NFKC turns styled Unicode letters into plain text
                if l and not l.endswith(":"):  # a title label: the title is on the next line
                    return {"titre": l if len(l) <= 120 else l[:117].rsplit(" ", 1)[0] + "…"}
    except OSError:
        pass
    return None


def valeur(d, chemin):
    for k in chemin.split("."):
        if isinstance(d, list):
            d = d[int(k)] if k.isdigit() and int(k) < len(d) else None
        elif isinstance(d, dict):
            d = d.get(k)
        else:
            return None
    return d


def un_contenu(pid, projet_dir, source, meta_path, ident, meta, parent=None):
    dossier = os.path.dirname(meta_path) if meta_path and not meta_path.endswith(".mp4") else None
    type_ = source.get("type") or "vidéo"
    fmt = (meta or {}).get("format")
    if source.get("type_par_format") and fmt in source["type_par_format"]:
        type_ = source["type_par_format"][fmt]
    titre = None
    if meta:
        titre = valeur(meta, source["titre_depuis"]) if source.get("titre_depuis") else meta.get("titre")
    if source.get("titre_modele") and meta:
        titre = source["titre_modele"].format(id=ident, format=FORMATS_SP.get(fmt, str(fmt or "").capitalize()))
    if not titre:
        nom = os.path.splitext(os.path.basename(meta_path))[0] if meta_path.endswith(".mp4") else ident
        titre = re.sub(r"^\d+[-_ ]*", "", nom).replace("-", " ").replace("_", " ").strip().capitalize() or nom
    titre = " ".join(str(titre).split())
    rendus = []
    if meta_path.endswith(".mp4"):
        rendus = [meta_path]
    else:
        for modele in source.get("rendus", []):
            rendus += creer_chemins(projet_dir, modele, dossier, ident.split("/")[-1], parent or "")
        # "rendu_depuis": the content file says where its render is (relative path, possibly
        # outside the content root)
        v = (meta or {}).get(source["rendu_depuis"]) if source.get("rendu_depuis") and dossier and not parent else None
        for p in ([v] if isinstance(v, str) else v if isinstance(v, list) else []):
            r = rendu_permis(dossier, p)
            if r:
                rendus.append(r)
    exclus = source.get("exclure_rendus", [])
    rendus = [r for r in rendus if not any(fnmatch.fnmatch(os.path.basename(r), e) for e in exclus)]
    rendus = sorted({os.path.realpath(r) for r in rendus if os.path.exists(r)}, key=os.path.getmtime)
    cout, debut = depenses(dossier) if dossier and not parent else (None, None)
    video = next((r for r in reversed(rendus) if r.endswith(".mp4")), None)
    image = next((r for r in reversed(rendus) if r.endswith((".jpg", ".png"))), None)
    c = {
        "projet": pid, "id": ident, "titre": titre, "type": type_, "format": fmt if isinstance(fmt, str) else None,
        "dossier": chemin_relatif(dossier) if dossier else chemin_relatif(os.path.dirname(meta_path)),
        "rendu": chemin_relatif(video) if video else (chemin_relatif(image) if image else None),
        "nb_rendus": len(rendus), "cout": cout,
        "date": debut or (date_fichier(rendus[-1]) if rendus else date_fichier(meta_path)),
        "date_rendu": date_fichier(rendus[-1]) if rendus else None,
        "duree": (meta or {}).get("duree_s") or (meta or {}).get("duree"),
        "accroche": (meta or {}).get(source["accroche_depuis"]) if source.get("accroche_depuis") else None,
        "parent": parent,
    }
    return c


EXT_RENDU = (".mp4", ".png", ".jpg", ".jpeg", ".webp")


def rendu_permis(dossier, p):
    """A render path given by a content file must be a relative media file, outside secret and hidden folders."""
    if not isinstance(p, str) or not p.strip() or os.path.isabs(p) or any(ch in p for ch in "*?[]{}"):
        return None
    reel = os.path.realpath(os.path.join(dossier, p.strip()))
    base = os.path.realpath(os.path.dirname(RACINE))
    parts = os.path.relpath(reel, base).split(os.sep)
    if parts[0] == ".." or any(x.endswith("-secrets") or x.startswith(".") for x in parts):
        return None
    return reel if reel.lower().endswith(EXT_RENDU) and os.path.isfile(reel) else None


def contenus(pid, projet_dir, fiche):
    out = []
    for source in fiche.get("contenus", []):
        ignorer = set(source.get("ignorer", []))
        for meta_path in sorted(glob.glob(os.path.join(projet_dir, source["motif"]))):
            if meta_path.endswith(".mp4"):
                ident = os.path.basename(os.path.dirname(meta_path)) + "/" + os.path.splitext(os.path.basename(meta_path))[0]
                meta = None
            else:
                ident = os.path.basename(os.path.dirname(meta_path))
                meta = storage.keys(lire_json(meta_path)) if meta_path.endswith(".json") else storage.keys(premiere_ligne(meta_path))
            if ident in ignorer:
                continue
            out.append(un_contenu(pid, projet_dir, source, meta_path, ident, meta))
            enf = source.get("enfants")
            if enf and meta and isinstance(meta.get(enf["cle"]), list):
                for e in meta[enf["cle"]]:
                    if not isinstance(e, dict) or not e.get("id"):
                        continue
                    s = {"type": enf.get("type", "short"), "rendus": enf.get("rendus", [])}
                    out.append(un_contenu(pid, projet_dir, s, meta_path, f"{ident}/{e['id']}",
                                          {"titre": e.get("titre") or e["id"]}, parent=ident))
    return out + contenus_importes(pid, projet_dir, {c["id"] for c in out})


COLS_IMPORTES = ["id", "titre", "type", "date", "image", "note", "source"]
FICHIER_IMPORTES = "importes.tsv"


def contenus_importes(pid, projet_dir, deja=()):
    """<project>/importes.tsv: published content without a folder (older posts, posts made by hand)."""
    champs = {}
    for r in registre_comptes.lire_tsv(os.path.join(projet_dir, FICHIER_IMPORTES)):
        ident = (r.get("id") or "").strip()
        if not ident or ident in deja:
            continue
        x = champs.setdefault(ident, {})
        for k in COLS_IMPORTES[1:]:  # a newer line only replaces the fields it gives
            if (r.get(k) or "").strip():
                x[k] = r[k].strip()
    out = {}
    rangement = os.path.realpath(os.path.join(projet_dir, f"{pid}-importes"))
    for ident, r in champs.items():
        # cover: only a plain image stored in <project>-importes/
        img = rendu_permis(projet_dir, r["image"]) if r.get("image") else None
        img = img if img and img.startswith(rangement + os.sep) and not img.lower().endswith(".mp4") else None
        out[ident] = {"projet": pid, "id": ident, "titre": " ".join((r.get("titre") or ident).split()),
                      "type": r.get("type") or "vidéo", "format": None, "dossier": None,
                      "rendu": chemin_relatif(img) if img else None, "nb_rendus": 0, "cout": None,
                      "date": date_heure(r.get("date"))[0] or None, "date_rendu": None, "duree": None, "accroche": None,
                      "parent": None, "importe": True, "note_import": r.get("note") or "", "source_import": r.get("source") or ""}
    return list(out.values())


def publications(projet_dir, fiche):
    lignes = []
    for reg in fiche.get("registres", []):
        f = os.path.join(projet_dir, reg["fichier"])
        if not os.path.exists(f):
            continue
        cols = reg.get("colonnes") or {}
        try:
            with open(f, encoding="utf-8-sig", newline="") as fh:
                texte = fh.read()
        except UnicodeDecodeError:
            with open(f, encoding="cp1252", errors="replace", newline="") as fh:  # Excel export
                texte = fh.read()
        if texte:
            lecteur = csv.DictReader(io.StringIO(texte, newline=""), delimiter="\t", quoting=csv.QUOTE_NONE)
            for r in storage.rows(lecteur, keep=set(cols.values())):
                g = (lambda k: (r.get(cols.get(k, k)) or "").strip())
                if not g("contenu"):
                    continue
                url = g("url")
                jp, hp = date_heure(g("date_pub"))
                p = {"contenu": g("contenu"), "plateforme": (g("plateforme") or plateforme_de(url)).lower(),
                     "compte": g("compte"), "url": url if re.match(r"https?://", url) else "", "date_pub": jp,
                     "heure_pub": hp, "etat": g("etat").lower(), "date_releve": date_heure(g("date_releve"))[0],
                     "source": g("source") or reg["fichier"], "note": g("note"), "ordre": len(lignes)}
                for k in STATS:
                    p[k] = nombre(g(k))
                lignes.append(p)
    return lignes


def date_heure(v):
    """"YYYY-MM-DD" or "YYYY-MM-DD HH:MM", really validated; empty otherwise."""
    m = re.match(r"\s*(\d{4}-\d{2}-\d{2})(?:[ T](\d{1,2}):(\d{2}))?", v or "")
    if not m:
        return "", ""
    try:
        date.fromisoformat(m.group(1))
    except ValueError:
        return "", ""
    h = ""
    if m.group(2) is not None and int(m.group(2)) < 24 and int(m.group(3)) < 60:
        h = f"{int(m.group(2)):02d}:{m.group(3)}"
    return m.group(1), h


def fusionner(lignes):
    """One publication per (project, content, platform, account): the last written state, link and date win; each figure
    comes from the most recent reading that gives it. `lien_supprime` is True when the last line of a link says deleted."""
    fus = {}
    cle_de = lambda p: (p["projet"], p["contenu"], p["plateforme"], p["compte_id"] or registre_comptes.cle(p["compte"]))  # noqa: E731
    dernier_etat = {}   # state of the last line written for each link
    for p in sorted(lignes, key=lambda x: x["ordre"]):
        if p["url"]:
            dernier_etat[p["url"]] = p["etat"]
        base = fus.get(cle_de(p))
        if not base:
            fus[cle_de(p)] = dict(p, releves=1, **{x: None for x in STATS}, date_releve="", dates_stats={})
            continue
        base["releves"] += 1
        for cle in ("url", "source", "note", "compte", "etat"):
            if p[cle]:
                base[cle] = p[cle]
        if p["date_pub"]:
            base["date_pub"], base["heure_pub"] = p["date_pub"], p["heure_pub"]
    for p in sorted(lignes, key=lambda x: (x["date_releve"] or "", x["ordre"])):
        if any(p[x] is not None for x in STATS):
            base = fus[cle_de(p)]
            for x in STATS:
                if p[x] is not None:
                    base[x] = p[x]
                    base["dates_stats"][x] = p["date_releve"] or ""  # date of each figure
            base["date_releve"] = p["date_releve"] or base["date_releve"]
            if p["vues"] is not None and p["date_releve"]:  # views curve: one point per reading day (highest of the day)
                sv = base.setdefault("_serie_vues", {})
                sv[p["date_releve"]] = max(p["vues"], sv.get(p["date_releve"], 0))
    for p in fus.values():
        p["gains"] = gains_par_jour(p.pop("_serie_vues", {}), p.get("date_pub"))
        p["etat"] = p["etat"] or "publiée"
        p["lien_supprime"] = bool(p["url"]) and dernier_etat.get(p["url"]) == "supprimée"
        p.pop("ordre", None)
    return list(fus.values())


def gains_par_jour(serie, date_pub, age_max_premier=3):
    """Views gained per reading day. The first reading only counts if taken within `age_max_premier` days of posting."""
    out, prec = {}, None
    for d in sorted(serie):
        v = serie[d]
        if prec is None:
            try:
                recent = bool(date_pub) and (date.fromisoformat(d) - date.fromisoformat(date_pub)).days <= age_max_premier
            except ValueError:
                recent = False
            if recent and v:
                out[d] = v
        elif v > prec:
            out[d] = v - prec
        prec = v if prec is None else max(prec, v)
    return out


STATUTS_CONTENU = ["en préparation", "prête", "programmée", "publiée", "essai", "retirée", "abandonnée"]
COLS_REGLAGES = ["date", "contenu", "statut", "titre", "note", "source"]
REMISE = "auto"   # value that clears a manual setting


def etat_du_moment(p, maintenant, compte=None):
    """A scheduled publication becomes published once its time has passed; the registry is not rewritten."""
    p["prevue"] = p["auto"] = False
    if p["etat"] != "programmée" or not p["date_pub"]:
        return p
    p["prevue"] = True
    if p["heure_pub"]:
        passee = datetime.fromisoformat(f'{p["date_pub"]} {p["heure_pub"]}') <= maintenant
    else:
        passee = date.fromisoformat(p["date_pub"]) < maintenant.date()
    prevu = datetime.fromisoformat(f'{p["date_pub"]} {p["heure_pub"] or "12:00"}')
    if passee and not hors_service.pendant_arret(compte, prevu):   # account down at that time: it did not go out
        p["etat"], p["auto"] = "publiée", True
    return p


def reglages_contenus(projet_dir):
    """<project>/contenus.tsv: status, title or note set by hand; the last value of each field wins, "auto" clears it."""
    out = {}
    for r in registre_comptes.lire_tsv(os.path.join(projet_dir, "contenus.tsv")):
        if not r.get("contenu"):
            continue
        x = out.setdefault(r["contenu"], {})
        for k in ("statut", "titre", "note"):
            v = r.get(k, "")
            if v == REMISE:
                x.pop(k, None)
            elif v and (k != "statut" or (v in STATUTS_CONTENU and v != "programmée")):  # "scheduled" is derived, never set
                x[k] = v
    return out


def depenses_projet(projet_dir):
    """All costs of a project, including those outside content folders."""
    total = 0.0
    for d, sous, fichiers in os.walk(projet_dir):
        sous[:] = [x for x in sous if x not in ("node_modules", ".git", ".venv", "__pycache__")]
        if "depenses.jsonl" in fichiers:
            total += depenses(d)[0] or 0
    return round(total, 2)


def collecter(maintenant=None):
    maintenant = maintenant or datetime.now()
    reg = registre_comptes.Registre(RACINE, nombre)
    projets, tous, pubs = [], [], []
    for fiche_path in sorted(glob.glob(os.path.join(RACINE, "*", "projet.json"))):
        projet_dir = os.path.dirname(fiche_path)
        pid = os.path.basename(projet_dir)
        fiche = storage.keys(lire_json(fiche_path))
        try:
            if not isinstance(fiche, dict):
                raise ValueError("unreadable file (invalid JSON)")
            cs = contenus(pid, projet_dir, fiche)
            ps = publications(projet_dir, fiche)
        except Exception as e:  # noqa: BLE001 : l'erreur s'affiche sur la carte du projet, les autres restent lisibles
            nom = fiche.get("nom", pid) if isinstance(fiche, dict) else pid
            projets.append({"id": pid, "nom": nom, "description": "", "statut": "erreur",
                            "note": f"{pid}/projet.json : {type(e).__name__} {e}", "couleur": "#ff453a",
                            "plateformes": [], "cout_total": None})
            continue
        connus = {c["id"] for c in cs}
        for p in ps:
            p["projet"] = pid
            p["inconnu"] = p["contenu"] not in connus
            p["compte_id"] = reg.resoudre(p["plateforme"], p["compte"], p["url"])
        ps = [etat_du_moment(p, maintenant, reg.par_id.get(p["compte_id"])) for p in fusionner(ps)]
        par_contenu = {}
        for p in ps:
            par_contenu.setdefault(p["contenu"], []).append(p)
        manuels = reglages_contenus(projet_dir)
        fmts = formats_mod.lire(projet_dir)  # <project>/formats.tsv: recipe of each content item
        for c in cs:
            mes = par_contenu.get(c["id"], [])
            c["publications"] = [p["plateforme"] for p in mes]
            c["comptes"] = sorted({p["compte_id"] for p in mes if p["compte_id"]})
            a_venir = sorted((p for p in mes if p["etat"] == "programmée"), key=lambda p: (p["date_pub"], p["heure_pub"]))
            c["prevue"] = {"date": a_venir[0]["date_pub"], "heure": a_venir[0]["heure_pub"]} if a_venir else None
            if any(p["etat"] == "publiée" for p in mes):
                c["statut"] = "publiée"
            elif a_venir:
                c["statut"] = "programmée"
            elif mes:
                c["statut"] = "retirée"
            elif c.get("importe"):
                c["statut"] = "publiée"  # imported from the platform: it was published
            elif c["type"] == "pilote":
                c["statut"] = "essai"  # a pilot tests a format and waits for no publication
            elif c["nb_rendus"]:
                c["statut"] = "prête"
            else:
                c["statut"] = "en préparation"
            c["vues"] = sum(p["vues"] or 0 for p in mes) if any(p["vues"] is not None for p in mes) else None
            c["date_pub"] = min((p["date_pub"] for p in mes if p["date_pub"]), default=None)
            m = manuels.get(c["id"], {})
            c["statut_auto"], c["statut_manuel"] = c["statut"], bool(m.get("statut"))
            c["statut"] = m.get("statut") or c["statut"]
            c["titre_auto"], c["titre_manuel"] = c["titre"], bool(m.get("titre"))
            c["titre"] = m.get("titre") or c["titre"]
            c["note"] = m.get("note", c.get("note_import", ""))
            fv = formats_mod.format_de(fmts, c["id"])
            c["format_video"] = fv[0] if fv else None
        projets.append({
            "id": pid, "nom": fiche.get("nom", pid), "description": fiche.get("description", ""),
            "statut": fiche.get("statut", "actif"), "note": fiche.get("note", ""), "couleur": fiche.get("couleur"),
            "plateformes": [x for x in fiche.get("plateformes", []) if isinstance(x, dict)],
            "cout_total": depenses_projet(projet_dir),
        })
        tous += cs
        pubs += ps
    masques = {}  # comptes/projets-masques.tsv: the last line of a project wins
    for r in registre_comptes.lire_tsv(os.path.join(RACINE, "comptes", "projets-masques.tsv")):
        if (r.get("projet") or "").strip():
            masques[r["projet"].strip()] = (r.get("masque") or "").strip().lower() == "oui"
    sans_com = registre_comptes.projets_sans_commentaires(RACINE)
    for pr in projets:
        pr["masque"] = masques.get(pr["id"], False)
        pr["commentaires_coupes"] = pr["id"] in sans_com
    comptes, alertes, ignorees = registre_comptes.calculer(reg, pubs)
    for pr in projets:
        pr["comptes"] = [c["id"] for c in comptes if c.get("projet") == pr["id"] or pr["id"] in c["projets_publies"]]
    return {"genere": datetime.now().isoformat(timespec="seconds"), "projets": projets, "contenus": tous,
            "publications": pubs, "comptes": comptes, "alertes": alertes, "alertes_ignorees": ignorees, "libelles_plateformes": PLATEFORMES}


if __name__ == "__main__":
    t = time.time()
    d = collecter()
    json.dump(d, sys.stdout, ensure_ascii=False, indent=1)
    print(f"\n{len(d['projets'])} projets, {len(d['comptes'])} comptes, {len(d['contenus'])} contenus, {len(d['publications'])} publications "
          f"en {time.time() - t:.2f} s", file=sys.stderr)
