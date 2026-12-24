#!/usr/bin/env python3
"""Write into the registries of the board without editing the TSV files by hand. Commands (run with --help):
compte, publication, nouveau-compte, modifier, retirer-programmes, contenu, importer-comptes, importer, alerte,
projet-commentaires, projet-masque, essai, verifier, commit. See docs/data.md.

Lines are never edited: each reading adds a dated line and the latest wins. No secret belongs in these files."""
import argparse, contextlib, csv, fcntl, json, os, re, shutil, sys
from datetime import date

ICI = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, ICI)
import config
import collect as collecte  # noqa: E402
import offline as hors_service  # noqa: E402
import accounts as C  # noqa: E402

RACINE = collecte.RACINE
COLS_PUB = ["contenu", "plateforme", "compte", "url", "date_pub", "etat", "vues", "likes", "commentaires", "favoris",
            "partages", "abonnes", "date_releve", "source", "note"]


SEPARATEURS = re.compile(r"[\t\n\r\x0b\x0c\x1c\x1d\x1e\x85\u2028\u2029]+")


@contextlib.contextmanager
def verrou():
    """One writer at a time on the registries."""
    os.makedirs(os.path.join(RACINE, "comptes"), exist_ok=True)
    with open(os.path.join(RACINE, "comptes", ".verrou"), "w") as f:
        fcntl.flock(f, fcntl.LOCK_EX)
        try:
            yield
        finally:
            fcntl.flock(f, fcntl.LOCK_UN)


def propre(v):
    return SEPARATEURS.sub(" ", "" if v is None else str(v)).strip()


def ajouter(chemin, colonnes, ligne, verrouiller=True):
    """Append a line following the header of the file (columns by name, never by position)."""
    with (verrou() if verrouiller else contextlib.nullcontext()):
        neuf = not os.path.exists(chemin) or os.path.getsize(chemin) == 0
        entete, fin_ok = colonnes, True
        if not neuf:
            with open(chemin, encoding="utf-8-sig", newline="") as f:
                entete = next(csv.reader(f, delimiter="\t", quoting=csv.QUOTE_NONE), colonnes)
            manquantes = [k for k, v in ligne.items() if propre(v) and k not in entete]
            if manquantes:
                sys.exit(f"{os.path.relpath(chemin, RACINE)} has no column {', '.join(manquantes)}: add it to the "
                         "header before writing (nothing was written).")
            with open(chemin, "rb") as f:
                f.seek(-1, 2)
                fin_ok = f.read(1) == b"\n"
        os.makedirs(os.path.dirname(chemin), exist_ok=True)
        with open(chemin, "a", encoding="utf-8", newline="") as f:
            if not fin_ok:
                f.write("\n")
            if neuf:
                f.write(ligne_tsv(entete))
            f.write(ligne_tsv([propre(ligne.get(c)) for c in entete]))


def completer(chemin, cle, champs):
    """Update in place the latest posting of (content, platform, account). False if no line matches."""
    with verrou():
        if not os.path.exists(chemin):
            return False
        with open(chemin, encoding="utf-8-sig", newline="") as f:
            lignes = f.read().split("\n")
        entete = lignes[0].split("\t")
        if any(k not in entete for k in ("contenu", "plateforme", "compte")) or any(
                propre(v) and k not in entete for k, v in champs.items()):
            return False
        pos = [entete.index(k) for k in ("contenu", "plateforme", "compte")]
        trouve = None
        pub = [entete.index(k) for k in ("url", "date_pub") if k in entete]
        for i, l in enumerate(lignes[1:], 1):
            v = l.split("\t")
            if len(v) >= len(entete) and tuple(v[j] for j in pos) == tuple(cle) and any(v[j] for j in pub):
                trouve = i  # the posting (URL or date), not a line of figures
        if trouve is None:
            return False
        v = lignes[trouve].split("\t")
        for k, x in champs.items():
            if propre(x) and (k == "etat" or not v[entete.index(k)]):  # the origin already noted is kept
                v[entete.index(k)] = propre(x)
        lignes[trouve] = "\t".join(v)
        with open(chemin, "w", encoding="utf-8", newline="") as f:
            f.write("\n".join(lignes))
        return True


def ligne_tsv(valeurs):
    """One raw TSV line."""
    return "\t".join(valeurs) + "\n"


def registre():
    return C.Registre(RACINE, collecte.nombre)


def trouver_compte(reg, nom, plateforme=""):
    ids = reg.candidats(plateforme or "", nom)
    if len(ids) == 1:
        return reg.par_id[ids[0]]
    if len(ids) > 1:
        sys.exit(f"\"{nom}\" matches several accounts: " + ", ".join(f"{i} ({reg.par_id[i]['plateforme']})" for i in ids)
                 + ". Give the account id or --plateforme.")
    sys.exit(f"Unknown account: \"{nom}\"{f' on {plateforme}' if plateforme else ''}. Known accounts: "
             + ", ".join(f"{c['id']} ({c['identifiant']})" for c in reg.comptes[:20])
             + (" …" if len(reg.comptes) > 20 else "") + "\nTo add one: ledger.py nouveau-compte …")


def date_ok(d, avec_heure=False):
    if not d:
        return d
    jour, heure = collecte.date_heure(d)
    attendu = jour + (f" {heure}" if heure else "")
    if not jour or (" " in d.strip() and not avec_heure) or (" " in d.strip() and not heure) or d.strip() != attendu:
        sys.exit(f"Invalid date: \"{d}\" (expected a real date, AAAA-MM-JJ{' [HH:MM]' if avec_heure else ''})")
    return attendu


def pris(reg, plateforme, identifiant, sauf=None):
    """Is the handle already the current or a former handle of another account on the platform?"""
    k = C.cle(identifiant)
    return sorted(i for niv in (0, 2) for i in reg.niveaux[niv].get(k, {}).get(plateforme, set()) if i != sauf)


def cmd_compte(a):
    reg = registre()
    c = trouver_compte(reg, a.compte, a.plateforme or "")
    if all(v is None for v in (a.abonnes, a.likes, a.vues_28j, a.posts)) and not a.sante:
        sys.exit("Nothing to record: give at least --abonnes, --likes, --vues-28j, --posts or --sante.")
    ligne = {"date": date_ok(a.date, True) or date.today().isoformat(), "compte": c["id"], "abonnes": a.abonnes, "likes": a.likes,
             "vues_28j": a.vues_28j, "nb_posts": a.posts, "sante": a.sante or "", "source": a.source, "note": a.note or ""}
    ajouter(os.path.join(RACINE, "comptes", "releves.tsv"), C.COLS_RELEVE, ligne)
    print(f"Reading added: {c['id']} ({c['identifiant']}) on {ligne['date']}")


def cmd_publication(a):
    projet_dir = os.path.join(RACINE, a.projet)
    if not os.path.exists(os.path.join(projet_dir, "projet.json")):
        sys.exit(f"Unknown project: {a.projet}")
    reg = registre()
    c = trouver_compte(reg, a.compte, a.plateforme or "")
    fiche = collecte.lire_json(os.path.join(projet_dir, "projet.json")) or {}
    connus = {x["id"] for x in collecte.contenus(a.projet, projet_dir, fiche)}
    if a.contenu not in connus:
        sys.exit(f"Unknown content in {a.projet}: \"{a.contenu}\". Examples: " + ", ".join(sorted(connus)[:8]))
    if not any(r.get("fichier") == "publications.tsv" for r in fiche.get("registres", [])):
        fiche.setdefault("registres", []).append({"fichier": "publications.tsv"})
        with open(os.path.join(projet_dir, "projet.json"), "w", encoding="utf-8") as f:
            json.dump(fiche, f, ensure_ascii=False, indent=2)
            f.write("\n")
    # stable account id: a handle change never splits a post in two
    ligne = {"contenu": a.contenu, "plateforme": c["plateforme"], "compte": c["id"], "url": a.url or "",
             "date_pub": date_ok(a.date_pub, True) or "", "etat": a.etat or "", "vues": a.vues, "likes": a.likes,
             "commentaires": a.commentaires, "favoris": a.favoris, "partages": a.partages, "abonnes": a.abonnes,
             "date_releve": date_ok(a.date_releve) or (date.today().isoformat() if any(
                 getattr(a, k) is not None for k in ("vues", "likes", "commentaires", "favoris", "partages", "abonnes")) else ""),
             "source": a.source, "note": a.note or ""}
    seul_etat = a.etat and not (a.url or a.date_pub or ligne["date_releve"])
    if seul_etat and completer(os.path.join(projet_dir, "publications.tsv"), (a.contenu, c["plateforme"], c["id"]),
                               {"etat": a.etat, "source": a.source, "note": a.note}):
        print(f"Publication updated: {a.projet}/{a.contenu} on {c['identifiant']} ({c['plateforme']}) -> {a.etat}")
        if a.etat in ("publiée", "programmée") and not os.environ.get("RELEVE_SANS_TICKETS"):
            tickets_du_contenu(a.contenu, a.etat, "", "", c["identifiant"])
        return
    ajouter(os.path.join(projet_dir, "publications.tsv"), COLS_PUB, ligne)
    print(f"Publication added: {a.projet}/{a.contenu} on {c['identifiant']} ({c['plateforme']})")
    if (a.etat or "") in ("publiée", "programmée") and not os.environ.get("RELEVE_SANS_TICKETS"):
        tickets_du_contenu(a.contenu, a.etat, a.url or "", ligne["date_pub"], c["identifiant"])


CASE_OUVERTE = re.compile(r"^\s*- \[ \] (.+)$", re.M)


def tickets_du_contenu(contenu, etat, url, date_pub, compte):
    """Optional (BOARD_TICKETS): publishing a content item closes its follow-up issues with `gh` and comments on the others."""
    if not config.flag("BOARD_TICKETS"):
        return
    import subprocess
    try:
        r = subprocess.run(["gh", "issue", "list", "--state", "open", "--search", f'"{contenu}"', "--limit", "30",
                            "--json", "number,title,body,labels"], cwd=RACINE, capture_output=True, text=True, timeout=60)
        tickets = json.loads(r.stdout or "[]") if r.returncode == 0 else None
    except (OSError, ValueError, subprocess.SubprocessError):
        tickets = None
    if tickets is None:
        print(f"ALERT: open tickets about {contenu} could not be read (gh): check them by hand")
        return
    quoi = f"{'Published' if etat == 'publiée' else 'Scheduled'} on {date_pub or '?'} on {compte}" + (f" : {url}" if url else "")
    for t in tickets:
        if contenu not in (t.get("title", "") + "\n" + (t.get("body") or "")):
            continue
        reste = CASE_OUVERTE.findall(t.get("body") or "")
        # a follow-up with open boxes also tracks other items: comment, do not close
        # a bug report that quotes the content as an example stays open
        bug = any(l.get("name") == "bug" for l in t.get("labels") or [])
        suivi = t["title"].lower().startswith(("follow-up", "suivi")) and not reste and not bug
        corps = (f"{quoi}.\n\n" + ("This follow-up is closed by the publication (`ledger.py publication`)." if suivi
                 else "This issue mentions this content: close it if it is no longer needed.")
                 + ("\n\nBoxes still open at publication time:\n" + "\n".join(f"- {x}" for x in reste) if reste else ""))
        cmd = (["gh", "issue", "close", str(t["number"]), "--reason", "completed", "--comment", corps] if suivi
               else ["gh", "issue", "comment", str(t["number"]), "--body", corps])
        ok = subprocess.run(cmd, cwd=RACINE, capture_output=True, text=True, timeout=60).returncode == 0
        print(f"Ticket #{t['number']} ({t['title'][:60]}) : {'closed' if suivi else 'commented'}" + ("" if ok else ": FAILED, do it by hand"))


def cmd_nouveau(a):
    reg = registre()
    if pris(reg, a.plateforme, a.identifiant):
        sys.exit(f"{a.identifiant} is already taken on {a.plateforme} (current or former handle): {', '.join(pris(reg, a.plateforme, a.identifiant))}")
    prefixe = {"tiktok": "tt", "youtube": "yt", "instagram": "ig", "facebook": "fb", "x": "x"}.get(a.plateforme, a.plateforme[:2])
    base = f"{prefixe}-" + re.sub(r"[^a-z0-9]+", "-", a.identifiant.lstrip("@").lower()).strip("-")
    ident, n = base, 2
    while ident in reg.par_id:
        ident, n = f"{base}-{n}", n + 1
    ligne = {"id": ident, "plateforme": a.plateforme, "identifiant": a.identifiant, "nom": a.nom or "", "alias": "",
             "projet": a.projet, "pays": a.pays or "", "langue": a.langue or "", "statut": a.statut,
             "cree_le": date_ok(a.cree_le) or "", "profil_agents": a.profil_agents or "", "appareil": a.appareil or "",
             "groupe": a.groupe or "", "monetisation": a.monetisation or "", "url": a.url or "", "note": a.note or ""}
    with verrou():  # the free id is picked under the lock
        reg = registre()
        ident, n = base, 2
        while ident in reg.par_id:
            ident, n = f"{base}-{n}", n + 1
        ligne["id"] = ident
        ajouter(os.path.join(RACINE, "comptes", "comptes.tsv"), C.COLS_COMPTE, ligne, verrouiller=False)
    print(f"Account added: {ident}")


STATUTS_COMPTE = ["en chauffe", "actif", "en pause", "non recommandable", "restreint", "banni", "suspendu", "arrêté"]


def cmd_importer_comptes(a):
    """Add several accounts at once from a TSV with a header: plateforme, identifiant, projet are required. All or nothing."""
    lignes = C.lire_tsv(a.fichier)
    if not lignes:
        sys.exit(f"No line read from {a.fichier} (TSV with a header line).")
    projets = {os.path.basename(os.path.dirname(f)) for f in collecte.glob.glob(os.path.join(RACINE, "*", "projet.json"))}
    permises = {"plateforme", "identifiant", "projet", "nom", "pays", "langue", "statut", "cree_le", "profil_agents", "appareil",
                "groupe", "monetisation", "url", "note"}
    inconnues = sorted({k for r in lignes for k in r if k and k not in permises})
    if inconnues:
        sys.exit(f"Colonne(s) inconnue(s) : {', '.join(inconnues)} (permises : {', '.join(sorted(permises))})")
    with verrou():
        reg = registre()
        vus, neufs, soucis = set(), [], []
        for k, r in enumerate(lignes, start=2):
            r = {x: (v or "").strip() for x, v in r.items() if x}
            pf, ident = r.get("plateforme", "").lower(), r.get("identifiant", "")
            if not pf or not ident or not r.get("projet"):
                soucis.append(f"line {k}: plateforme, identifiant and projet are required"); continue
            if r["projet"] not in projets:
                soucis.append(f"line {k}: unknown project '{r['projet']}'"); continue
            if pf not in collecte.PLATEFORMES:
                soucis.append(f"line {k}: unknown platform '{pf}' (known: {', '.join(collecte.PLATEFORMES)})"); continue
            statut = r.get("statut") or "en chauffe"
            if statut not in STATUTS_COMPTE:
                soucis.append(f"line {k}: status '{statut}' (expected: {', '.join(STATUTS_COMPTE)})"); continue
            if pris(reg, pf, ident) or (pf, C.cle(ident)) in vus:
                soucis.append(f"line {k}: {ident} already exists on {pf}"); continue
            vus.add((pf, C.cle(ident)))
            prefixe = {"tiktok": "tt", "youtube": "yt", "instagram": "ig", "facebook": "fb", "x": "x"}.get(pf, pf[:2])
            base = f"{prefixe}-" + re.sub(r"[^a-z0-9]+", "-", ident.lstrip("@").lower()).strip("-")
            ident_id, n = base, 2
            while ident_id in reg.par_id or ident_id in {x["id"] for x in neufs}:
                ident_id, n = f"{base}-{n}", n + 1
            neufs.append({"id": ident_id, "plateforme": pf, "identifiant": ident, "nom": r.get("nom", ""), "alias": "",
                          "projet": r["projet"], "pays": r.get("pays", "").upper(), "langue": r.get("langue", ""),
                          "statut": statut, "cree_le": date_ok(r.get("cree_le")) or "" if r.get("cree_le") else "",
                          "profil_agents": r.get("profil_agents", ""), "appareil": r.get("appareil", ""), "groupe": r.get("groupe", ""),
                          "monetisation": r.get("monetisation", ""), "url": r.get("url", ""), "note": r.get("note", "")})
        if soucis:
            sys.exit("Nothing written:\n- " + "\n- ".join(soucis))
        if a.essai:
            print(f"Dry run: {len(neufs)} account(s) would be added: " + ", ".join(x["id"] for x in neufs))
            return
        for x in neufs:
            ajouter(os.path.join(RACINE, "comptes", "comptes.tsv"), C.COLS_COMPTE, x, verrouiller=False)
    print(f"{len(neufs)} account(s) added: " + ", ".join(x["id"] for x in neufs))


def cmd_modifier(a):
    with verrou():
        reg = registre()
        c = trouver_compte(reg, a.compte, a.plateforme or "")
        if a.identifiant and pris(reg, c["plateforme"], a.identifiant, sauf=c["id"]):
            sys.exit(f"{a.identifiant} is already taken on {c['plateforme']}: {', '.join(pris(reg, c['plateforme'], a.identifiant, sauf=c['id']))}")
        chemin = os.path.join(RACINE, "comptes", "comptes.tsv")
        lignes = C.lire_tsv(chemin)
        with open(chemin, encoding="utf-8-sig", newline="") as f:
            texte = f.read()
        entete = [x.strip() for x in texte.split("\n", 1)[0].rstrip("\r").split("\t")]
        n_lignes = sum(1 for l in texte.split("\n")[1:] if l.strip())
        if n_lignes != len(lignes):  # doubtful read: rewriting would lose accounts
            sys.exit(f"comptes.tsv: {n_lignes} lines in the file but {len(lignes)} accounts read; nothing was rewritten.")
        champs = {k: getattr(a, k) for k in ("identifiant", "nom", "statut", "projet", "pays", "langue", "profil_agents",
                                            "appareil", "groupe", "monetisation", "url", "note") if getattr(a, k) is not None}
        if a.lien_bio is not None:
            champs["lien_bio"] = a.lien_bio.strip()
        if a.masque is not None:
            champs["masque"] = "oui" if a.masque == "oui" else ""
        if a.commentaires is not None:
            champs["commentaires"] = "non" if a.commentaires == "non" else ""
        if not champs:
            sys.exit("Nothing to change.")
        hs = hors_service.lire().get(c["id"])
        if hs and champs.get("statut") == "suspendu":   # the page's Undo sends back the derived status: never written
            champs["statut"] = hs.get("statut") or "actif"
        if champs.get("projet") and not os.path.exists(os.path.join(RACINE, champs["projet"], "projet.json")):
            sys.exit(f"Unknown project: {champs['projet']}")
        # a column missing from the header is added, else the value would be lost
        entete += [k for k in champs if k not in entete]
        for l in lignes:
            if l.get("id") != c["id"]:
                continue
            alias = [x for x in (l.get("alias") or "").split(";") if x.strip()]
            for k in ("identifiant", "nom"):
                if k in champs and l.get(k) and l[k] != champs[k] and l[k] not in alias and not a.sans_alias:
                    alias.append(l[k])
            nouveaux = {C.cle(champs[k]) for k in ("identifiant", "nom") if champs.get(k)}
            alias = [x for x in alias if C.cle(x) not in nouveaux]   # the current name is not a former one
            l.update(champs)
            l["alias"] = ";".join(alias)
        tmp = chemin + ".tmp"
        with open(tmp, "w", encoding="utf-8", newline="") as f:
            f.write(ligne_tsv(entete))
            for l in lignes:
                f.write(ligne_tsv([propre(l.get(k, "")) for k in entete]))
        os.replace(tmp, chemin)
        # a new status is a new episode: ignored sanction alerts
        # of this account are restored
        if champs.get("statut") and champs["statut"] != c.get("statut"):
            ign = C.lire_ignorees(RACINE)
            a_retablir = [("probleme", f) for f in ign.get("probleme", set()) if f.startswith(c["id"] + "|")] + \
                         [("cascade", f) for f in ign.get("cascade", set()) if f"={c['id']}:" in f or f",{c['id']}:" in f]
            for regle, f in sorted(a_retablir):
                ajouter(os.path.join(RACINE, "comptes", "alertes-ignorees.tsv"), C.COLS_IGNOREES,
                        {"date": date.today().isoformat(), "regle": regle, "fait": f, "action": "rétablir",
                         "source": f"status of {c['id']} changed"}, verrouiller=False)
        print(f"Account changed: {c['id']} ({', '.join(f'{k} = {v}' for k, v in champs.items())})")
    if champs.get("statut") == "arrêté" and c.get("statut") != "arrêté":
        retirer_programmes(c["id"], "ledger.py modifier (account stopped)")


def youtube_queue():
    """The optional YouTube publisher keeps a queue of pending releases; None when it is not installed."""
    try:
        import publish_youtube
        return publish_youtube
    except ImportError:
        return None


def retirer_programmes(cid, source):
    """Stopped account: its scheduled posts are marked deleted in the registry. Nothing is cancelled on the platform."""
    PY = youtube_queue()
    sorties = PY.lire_file(PY.SORTIES) if PY else []
    ids = {x["id"] for x in sorties if x["compte"] == cid}
    n = 0
    for p in collecte.collecter()["publications"]:
        m = re.search(r"(?:v=|youtu\.be/|shorts/)([\w-]{11})", p.get("url") or "")
        if p.get("compte_id") == cid and (p["etat"] == "programmée" or (p.get("auto") and m and m.group(1) in ids)):
            ajouter(os.path.join(RACINE, p["projet"], "publications.tsv"), COLS_PUB,
                    {"contenu": p["contenu"], "plateforme": p["plateforme"], "compte": cid, "url": p.get("url") or "",
                     "etat": "supprimée", "source": source, "note": "compte arrêté: schedule removed du registre"})
            print(f"  {p['contenu']} ({p['date_pub']} {p.get('heure_pub') or ''}): schedule removed")
            n += 1
    if ids:
        PY.ecrire_file([x for x in PY.lire_file(PY.SORTIES) if x["compte"] != cid], PY.SORTIES)
        print(f"  YouTube queue: {len(ids)} release(s) removed")
    return n


def cmd_retirer_programmes(a):
    c = trouver_compte(registre(), a.compte)
    if c.get("statut") != "arrêté":
        sys.exit(f"{c['id']} is not stopped: nothing removed.")
    print(f"{c['id']} : {retirer_programmes(c['id'], a.source)} scheduled post(s) removed")


def cmd_contenu(a):
    projet_dir = os.path.join(RACINE, a.projet)
    fiche = collecte.lire_json(os.path.join(projet_dir, "projet.json"))
    if not isinstance(fiche, dict):
        sys.exit(f"Unknown project: {a.projet}")
    connus = {x["id"] for x in collecte.contenus(a.projet, projet_dir, fiche)}
    if a.contenu not in connus:
        sys.exit(f"Unknown content in {a.projet}: \"{a.contenu}\". Examples: " + ", ".join(sorted(connus)[:8]))
    if a.statut == "programmée":
        sys.exit("\"programmée\" (scheduled) comes from the posts (ledger.py publication --etat programmée): it cannot be set by hand.")
    if a.statut and a.statut not in collecte.STATUTS_CONTENU + [collecte.REMISE]:
        sys.exit(f"Unknown status: \"{a.statut}\" (expected: {', '.join(collecte.STATUTS_CONTENU)} or {collecte.REMISE})")
    if all(v is None for v in (a.statut, a.titre, a.note)):
        sys.exit("Nothing to change: give --statut, --titre or --note.")
    ligne = {"date": date.today().isoformat(), "contenu": a.contenu, "statut": a.statut or "", "titre": a.titre or "",
             "note": a.note if a.note is not None else "", "source": a.source}
    if a.note == "":
        ligne["note"] = collecte.REMISE   # empty note: no note
    ajouter(os.path.join(projet_dir, "contenus.tsv"), collecte.COLS_REGLAGES, ligne)
    print(f"Content changed: {a.projet}/{a.contenu} (" + ", ".join(f"{k} = {ligne[k]}" for k in ("statut", "titre", "note") if ligne[k]) + ")")


def cmd_importer(a):
    """Record published content that has no folder, into <project>/importes.tsv."""
    projet_dir = os.path.join(RACINE, a.projet)
    fiche = collecte.lire_json(os.path.join(projet_dir, "projet.json"))
    if not isinstance(fiche, dict):
        sys.exit(f"Unknown project: {a.projet}")
    if not re.fullmatch(r"[\w][\w./-]*", a.contenu):
        sys.exit(f"Identifier refused: « {a.contenu} » (letters, digits, - _ . / only)")
    deja = {x["id"]: x for x in collecte.contenus(a.projet, projet_dir, fiche)}
    if a.contenu in deja and not deja[a.contenu].get("importe"):
        sys.exit(f"« {a.contenu} » is already a content item of {a.projet}: no need to import it.")
    if a.date and not date_ok(a.date):
        sys.exit(f"Date illisible : « {a.date} » (attendu : AAAA-MM-JJ)")
    image = ""
    if a.image:
        src = os.path.realpath(a.image)
        if not os.path.isfile(src):
            sys.exit(f"Image introuvable : {a.image}")
        if not src.lower().endswith((".jpg", ".jpeg", ".png", ".webp")):
            sys.exit(f"Cover refused: {a.image} (.jpg, .png or .webp only)")
        dest_dir = os.path.join(projet_dir, f"{a.projet}-importes")
        os.makedirs(dest_dir, exist_ok=True)
        dest = os.path.join(dest_dir, re.sub(r"[^\w.-]", "-", a.contenu) + os.path.splitext(src)[1].lower())
        if src != os.path.realpath(dest):
            shutil.copyfile(src, dest)
        image = os.path.relpath(dest, projet_dir)
    ligne = {"id": a.contenu, "titre": a.titre, "type": a.type or "", "date": date_ok(a.date) or "", "image": image,
             "note": a.note or "", "source": a.source}
    ajouter(os.path.join(projet_dir, collecte.FICHIER_IMPORTES), collecte.COLS_IMPORTES, ligne)
    print(f"Content imported: {a.projet}/{a.contenu} ({a.type or 'type unchanged'}, {a.titre})")


def cmd_alerte(a):
    if a.regle not in C.REGLES:
        sys.exit(f"Unknown rule: \"{a.regle}\" (expected: {', '.join(C.REGLES)})")
    faits = [propre(f) for f in a.fait if propre(f)]
    if not faits:
        sys.exit("No fact: give --fait (the \"faits\" field of the alert).")
    chemin = os.path.join(RACINE, "comptes", "alertes-ignorees.tsv")
    action = "rétablir" if a.retablir else "ignorer"
    with verrou():
        for f in faits:
            ajouter(chemin, C.COLS_IGNOREES, {"date": date.today().isoformat(), "regle": a.regle, "fait": f,
                                              "action": action, "source": a.source}, verrouiller=False)
    print(f"Alert {a.regle}: {len(faits)} case(s) {'restored' if a.retablir else 'ignored'}.")


COLS_PROJETS_MASQUES = ["date", "projet", "masque", "source"]


def cmd_projet_masque(a):
    if not os.path.exists(os.path.join(RACINE, a.projet, "projet.json")) or a.projet.startswith((".", "-")) or "/" in a.projet:
        sys.exit(f"Unknown project: \"{a.projet}\" (a folder with a projet.json)")
    ajouter(os.path.join(RACINE, "comptes", "projets-masques.tsv"), COLS_PROJETS_MASQUES,
            {"date": date.today().isoformat(), "projet": a.projet, "masque": a.masque, "source": a.source})
    print(f"Project '{a.projet}': {'hidden' if a.masque == 'oui' else 'shown'}.")


COLS_PROJETS_COMMENTAIRES = ["date", "projet", "commentaires", "source"]


def cmd_projet_commentaires(a):
    if not os.path.exists(os.path.join(RACINE, a.projet, "projet.json")) or a.projet.startswith((".", "-")) or "/" in a.projet:
        sys.exit(f"Unknown project: \"{a.projet}\" (a folder with a projet.json)")
    ajouter(os.path.join(RACINE, "comptes", "projets-commentaires.tsv"), COLS_PROJETS_COMMENTAIRES,
            {"date": date.today().isoformat(), "projet": a.projet, "commentaires": a.commentaires, "source": a.source})
    print(f"Project '{a.projet}': comments and replies {'off' if a.commentaires == 'non' else 'on'}.")


def cmd_essai(a):
    import styles  # noqa: E402
    if not os.path.exists(os.path.join(RACINE, a.projet, "formats.tsv")) or a.projet.startswith((".", "-")) or "/" in a.projet:
        sys.exit(f"Unknown project, or without formats.tsv: \"{a.projet}\"")
    ajouter(os.path.join(RACINE, a.projet, styles.ESSAIS), styles.COLS_ESSAIS,
            {"date": date.today().isoformat(), "format": a.format, "da": a.da, "statut": a.statut, "deja": a.deja or "0", "note": a.note or "", "source": a.source})
    print(f"Essai {a.format} × {a.da} : {a.statut}.")


def cmd_verifier(_a):
    d = collecte.collecter()
    soucis = [al for al in d["alertes"] + d["alertes_ignorees"] if al["regle"] == "rattachement"]
    for al in soucis:
        print(f"- {al['titre']} : {al['detail']}")
    print(f"{len(d['comptes'])} accounts, {len(d['publications'])} publications, "
          f"{sum(1 for p in d['publications'] if p['compte_id'])} matched to an account.")
    sys.exit(1 if soucis else 0)


def cmd_commit(a):
    import autocommit as versionner
    sys.exit(0 if versionner.commit(None, a_blanc=a.essai, pousse=not a.sans_push) else 1)


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sp = ap.add_subparsers(dest="cmd", required=True)
    n = lambda s: collecte.nombre(s) if collecte.nombre(s) is not None else sys.exit(f"Nombre illisible : {s}")  # noqa: E731

    c = sp.add_parser("compte")
    c.add_argument("compte")
    c.add_argument("--plateforme")
    c.add_argument("--date")
    c.add_argument("--abonnes", type=n)
    c.add_argument("--likes", type=n)
    c.add_argument("--vues-28j", type=n)
    c.add_argument("--posts", type=n)
    c.add_argument("--sante")
    c.add_argument("--source", required=True)
    c.add_argument("--note")
    c.set_defaults(f=cmd_compte)

    p = sp.add_parser("publication")
    p.add_argument("projet")
    p.add_argument("contenu")
    p.add_argument("--compte", required=True)
    p.add_argument("--plateforme")
    p.add_argument("--url")
    p.add_argument("--date-pub")
    p.add_argument("--etat", choices=["publiée", "programmée", "privée", "supprimée"])
    for k in ("vues", "likes", "commentaires", "favoris", "partages", "abonnes"):
        p.add_argument(f"--{k}", type=n)
    p.add_argument("--date-releve")
    p.add_argument("--source", required=True)
    p.add_argument("--note")
    p.set_defaults(f=cmd_publication)

    k = sp.add_parser("nouveau-compte")
    k.add_argument("--plateforme", required=True, choices=["tiktok", "youtube", "instagram", "facebook", "x", "linkedin"])
    k.add_argument("--identifiant", required=True)
    k.add_argument("--projet", required=True)
    for x in ("nom", "pays", "langue", "cree-le", "profil-agents", "appareil", "groupe", "monetisation", "url", "note"):
        k.add_argument(f"--{x}")
    k.add_argument("--statut", default="en chauffe", choices=["en chauffe", "actif", "en pause", "non recommandable",
                                                               "restreint", "banni", "suspendu", "arrêté"])
    k.set_defaults(f=cmd_nouveau)

    m = sp.add_parser("modifier")
    m.add_argument("compte")
    m.add_argument("--plateforme")
    for x in ("identifiant", "nom", "projet", "pays", "langue", "profil-agents", "appareil", "groupe", "monetisation", "url", "note"):
        m.add_argument(f"--{x}")
    m.add_argument("--statut", choices=["en chauffe", "actif", "en pause", "non recommandable", "restreint", "banni",
                                        "suspendu", "arrêté"])
    m.add_argument("--lien-bio", dest="lien_bio", help="bio link URL of the account, \"\" to remove")
    m.add_argument("--masque", choices=["oui", "non"])
    m.add_argument("--commentaires", choices=["oui", "non"], help="non: stop reading the comments of this account")
    m.add_argument("--sans-alias", action="store_true", help="undo: the replaced handle or name is not added to alias")
    m.set_defaults(f=cmd_modifier)

    rp = sp.add_parser("retirer-programmes")
    rp.add_argument("compte")
    rp.add_argument("--source", required=True)
    rp.set_defaults(f=cmd_retirer_programmes)

    t = sp.add_parser("contenu")
    t.add_argument("projet")
    t.add_argument("contenu")
    t.add_argument("--statut")
    t.add_argument("--titre")
    t.add_argument("--note")
    t.add_argument("--source", required=True)
    t.set_defaults(f=cmd_contenu)

    ic = sp.add_parser("importer-comptes")
    ic.add_argument("fichier")
    ic.add_argument("--essai", action="store_true", help="check and show what would be added")
    ic.set_defaults(f=cmd_importer_comptes)

    i = sp.add_parser("importer")
    i.add_argument("projet")
    i.add_argument("contenu")
    i.add_argument("--titre", required=True)
    i.add_argument("--type", help="carrousel, vidéo, short (empty: vidéo, or the imported type)")
    i.add_argument("--date")
    i.add_argument("--image")
    i.add_argument("--note")
    i.add_argument("--source", required=True)
    i.set_defaults(f=cmd_importer)

    al = sp.add_parser("alerte")
    al.add_argument("regle")
    al.add_argument("--fait", action="append", default=[])
    al.add_argument("--retablir", action="store_true")
    al.add_argument("--source", required=True)
    al.set_defaults(f=cmd_alerte)

    pm = sp.add_parser("projet-masque")
    pm.add_argument("projet")
    pm.add_argument("masque", choices=["oui", "non"])
    pm.add_argument("--source", required=True)
    pm.set_defaults(f=cmd_projet_masque)

    pc = sp.add_parser("projet-commentaires")
    pc.add_argument("projet")
    pc.add_argument("commentaires", choices=["oui", "non"])
    pc.add_argument("--source", required=True)
    pc.set_defaults(f=cmd_projet_commentaires)

    es = sp.add_parser("essai")
    for k in ("projet", "format", "da"):
        es.add_argument(k)
    es.add_argument("statut", choices=["prévu", "retiré"])
    es.add_argument("--deja")
    es.add_argument("--note")
    es.add_argument("--source", required=True)
    es.set_defaults(f=cmd_essai)

    v = sp.add_parser("verifier")
    v.set_defaults(f=cmd_verifier)

    cm = sp.add_parser("commit")
    cm.add_argument("--essai", action="store_true", help="show what would be committed")
    cm.add_argument("--sans-push", action="store_true", help="commite sans pousser")
    cm.set_defaults(f=cmd_commit)
    a = ap.parse_args()
    a.f(a)


if __name__ == "__main__":
    main()
