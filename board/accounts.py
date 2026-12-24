"""Account registry, dated readings, matching of publications to accounts, and publishing alerts.

Files under <content root>/comptes: comptes.tsv (one line per account; `id` is stable, `alias` lists former names),
releves.tsv (one line per reading, never edited), alertes-ignorees.tsv. Login addresses are kept apart, outside git,
in contenu-secrets/comptes-mails.tsv."""
import config
import plugins
import storage
import csv, io, os, re
from datetime import date, datetime, timedelta

import offline as hors_service

COLS_COMPTE = ["id", "plateforme", "identifiant", "nom", "alias", "projet", "pays", "langue", "statut", "cree_le",
               "profil_agents", "appareil", "groupe", "monetisation", "url", "note", "masque", "lien_bio", "commentaires"]
COLS_RELEVE = ["date", "compte", "abonnes", "likes", "vues_28j", "nb_posts", "sante", "source", "note"]
SAINS = {"ok", "aucun problème"}   # account check results without trouble
STATUTS_PROBLEME = {"non recommandable", "restreint", "banni", "suspendu"}
STATUTS_INACTIFS = {"arrêté", "en pause", "banni", "suspendu"}
DOMAINE_MAIL = config.get("BOARD_LOGIN_DOMAIN").lower()   # empty: login addresses are never flagged
DOMAINES_MAIL_PROJET = dict(x.split(":", 1) for x in config.names("BOARD_LOGIN_DOMAINS_BY_PROJECT") if ":" in x)
RELEVE_MAX_JOURS = 7     # read every account at least weekly
DORMANT_JOURS = 7
POSTS_JOUR_MAX = {"tiktok": 3, "youtube": 3}   # upper bound of posts per day
RYTHME_JOURS = 7         # days looked back for the pace alert, plus scheduled posts
REGLES = ("rattachement", "releve", "probleme", "doublon", "rythme", "dormant", "hors_registre")
COLS_IGNOREES = ["date", "regle", "fait", "action", "source"]
ID_POST = r"(?:\d{15,22}|[\w-]{11})(?![\w-])"   # TikTok ids have 19 digits, YouTube ids 11 characters
INSTAGRAM_ECART_H = 4    # minimum hours between two Instagram posts


def lire_tsv(chemin):
    if not os.path.exists(chemin):
        return []
    try:
        with open(chemin, encoding="utf-8-sig", newline="") as f:
            texte = f.read()
    except UnicodeDecodeError:
        with open(chemin, encoding="cp1252", errors="replace", newline="") as f:
            texte = f.read()
    # csv splits on \\n only (splitlines would also split on U+2028)
    # QUOTE_NONE: a quote typed in a note is an ordinary character
    return [{k: (v if isinstance(v, str) else "").strip() for k, v in r.items() if k}
            for r in storage.rows(csv.DictReader(io.StringIO(texte, newline=""), delimiter="\t", quoting=csv.QUOTE_NONE))]


def cle(s):
    """Comparable form of a handle."""
    return re.sub(r"\s+", " ", (s or "").strip().lstrip("@").lower())


def handle_url(url):
    m = re.search(r"(?:tiktok\.com|instagram\.com|youtube\.com|x\.com|twitter\.com)/@?([\w.\-]+)", url or "")
    if m and m.group(1) not in ("shorts", "watch", "channel", "reel", "p", "video", "photo"):
        return cle(m.group(1))
    m = re.search(r"youtube\.com/channel/([\w-]+)", url or "")
    return cle(m.group(1)) if m else ""


def masque(c):
    """Hidden account: left out of lists and numbers, its page stays open."""
    return str(c.get("masque") or "").strip().lower() in ("oui", "1", "true", "x")


def projets_sans_commentaires(racine):
    """Projects whose comment reading is switched off (last line of a project wins)."""
    etat = {}
    for r in lire_tsv(os.path.join(racine, "comptes", "projets-commentaires.tsv")):
        if r.get("projet"):
            etat[r["projet"].strip()] = (r.get("commentaires") or "").strip().lower() == "non"
    return {p for p, coupe in etat.items() if coupe}


def commentaires_coupes(c, racine, projets=None):
    """Why comments of this account are not read, "" when they are."""
    if str(c.get("commentaires") or "").strip().lower() in ("non", "0", "false"):
        return "comments switched off for this account"
    if c.get("projet") and c["projet"] in (projets if projets is not None else projets_sans_commentaires(racine)):
        return f"comments switched off for project {c['projet']}"
    return ""


def lire_mails(racine):
    """Login address of each account, from contenu-secrets/comptes-mails.tsv."""
    return {r["id"]: r for r in lire_tsv(os.path.join(racine, "contenu-secrets", "comptes-mails.tsv")) if r.get("id") and r.get("mail")}


def studio_vide(texte, liens=()):
    """TikTok Studio of an account with nothing published yet: no post count, only the upload invitation."""
    return not liens and any(x in (texte or "") for x in ("Importe ta première vidéo", "Upload your first video"))


def mail_a_changer(plateforme, mail, projet=""):
    """The known login address is on neither the expected domain nor the project's own one."""
    if plateforme not in (config.names("BOARD_LOGIN_PLATFORMS") or ["tiktok"]):
        return False
    domaines = {d for d in (DOMAINE_MAIL, DOMAINES_MAIL_PROJET.get(projet)) if d}
    return bool(domaines) and bool(mail) and mail.lower().rsplit("@", 1)[-1] not in domaines


def lire_ignorees(racine):
    """{rule: {ignored facts}}: the last line of each (rule, fact) decides."""
    etat = {}
    for r in lire_tsv(os.path.join(racine, "comptes", "alertes-ignorees.tsv")):
        if r.get("regle") and r.get("fait") and r.get("action") in ("ignorer", "rétablir"):
            etat[(r["regle"], r["fait"])] = r["action"] == "ignorer"
    out = {}
    for (regle, fait), ign in etat.items():
        if ign:
            out.setdefault(regle, set()).add(fait)
    return out


def couvrants(deja, f):
    """Ignored facts covering this one. A fact is "key|value"; "n=N" is covered by an equal or larger number,
    "set=a,b" by a superset."""
    if f in deja:
        return [f]
    cle, _, val = f.rpartition("|")
    out = []
    for g in deja:
        gcle, _, gval = g.rpartition("|")
        if gcle != cle:
            continue
        if val.startswith("n=") and gval.startswith("n=") and val[2:].isdigit() and gval[2:].isdigit() \
                and int(gval[2:]) >= int(val[2:]):
            out.append(g)
        elif val.startswith("set=") and gval.startswith("set=") and set(val[4:].split(",")) <= set(gval[4:].split(",")):
            out.append(g)
    return sorted(out)


def couverture(deja, regle, faits):
    """Ignored facts covering all facts of a case, [] if any is new."""
    if regle == "hors_registre" and faits:
        cid = faits[0].split("|")[0]
        ids = sorted(g for g in deja if g.startswith(cid + "|id="))
        nombres = [g for g in deja if g.startswith(cid + "|n=") and g[len(cid) + 3:].isdigit()]
        if faits[0].startswith(cid + "|id="):
            if all(f in deja for f in faits):
                return list(faits)
            return sorted(g for g in nombres if int(g[len(cid) + 3:]) >= len(faits))
        n = int(faits[0][len(cid) + 3:])
        assez = sorted(g for g in nombres if int(g[len(cid) + 3:]) >= n)
        return assez or (ids if len(ids) >= n else [])
    tout = []
    for f in faits:
        c = couvrants(deja, f)
        if not c:
            return []
        tout += c
    return sorted(set(tout))


def id_post(url):
    """Post id in a TikTok or YouTube link."""
    m = re.search(r"/(?:video|photo)/(\d{15,22})", url or "") or \
        re.search(r"(?:youtu\.be/|/shorts/|/live/|/embed/|[?&]v=)([\w-]{11})(?![\w-])", url or "")
    return m.group(1) if m else None


class Registre:
    def __init__(self, racine, nombre):
        self.nombre = nombre
        self.comptes = [c for c in lire_tsv(os.path.join(racine, "comptes", "comptes.tsv")) if c.get("id")]
        hors_service.appliquer(self.comptes, racine)
        self.releves = lire_tsv(os.path.join(racine, "comptes", "releves.tsv"))
        self.mails = lire_mails(racine)   # never rewritten with comptes.tsv
        self.ignorees = lire_ignorees(racine)
        self.par_id = {c["id"]: c for c in self.comptes}
        self.ids = {cle(i): i for i in self.par_id}
        # three levels, safest first: current handle, then name and handle in the link, then former names
        # a recycled handle goes to the account that holds it today
        self.niveaux = [{}, {}, {}]
        for c in self.comptes:
            pl = c.get("plateforme", "")
            for niv, noms in ((0, [c.get("identifiant")]), (1, [c.get("nom"), handle_url(c.get("url"))]),
                              (2, (c.get("alias") or "").split(";"))):
                for n in noms:
                    if cle(n):
                        self.niveaux[niv].setdefault(cle(n), {}).setdefault(pl, set()).add(c["id"])

    def candidats(self, plateforme, nom):
        """Accounts answering to this name, at the safest level found."""
        k = cle(nom)
        if not k:
            return []
        if k in self.ids and (not plateforme or self.par_id[self.ids[k]].get("plateforme") == plateforme):
            return [self.ids[k]]
        for idx in self.niveaux:
            par_pl = idx.get(k, {})
            trouves = par_pl.get(plateforme, set()) if plateforme else set().union(*par_pl.values()) if par_pl else set()
            if trouves:
                return sorted(trouves)
        return []

    def resoudre(self, plateforme, compte, url):
        """Account id of a publication; None if unknown or ambiguous."""
        for e in (compte, re.sub(r"\s*\(.*\)$", "", compte or ""), handle_url(url)):
            c = self.candidats(plateforme, e)
            if len(c) == 1:
                return c[0]
        return None


MOIS = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"]
STATUT_EN = {"actif": "active", "en chauffe": "warming up", "en pause": "paused", "non recommandable": "not recommended", "restreint": "restricted",
             "banni": "banned", "suspendu": "suspended", "arrêté": "stopped"}   # statuses are stored in French; display labels


def pl(n, un, plus=None):
    """"1 account", "0 accounts", "3 accounts"."""
    return f"{n} {un if n == 1 else (plus or un + 's')}"


def fr(d):
    """Date in alert texts ("21 Nov 2026")."""
    j = jour(d)
    return f"{j.day} {MOIS[j.month - 1]} {j.year}" if j else (d or "?")


def cree_tiktok(url):
    """Local creation time of a TikTok post, read from its id."""
    m = re.search(r"tiktok\.com/@[^/]+/(?:video|photo)/(\d{15,20})", url or "")
    if not m:
        return None
    return datetime.fromtimestamp(int(m.group(1)) >> 32).strftime("%Y-%m-%d %H:%M")


def jour(d):
    try:
        return date.fromisoformat((d or "")[:10])
    except ValueError:
        return None


def calculer(registre, publications, aujourd_hui=None):
    """Add the latest figures, weekly change, pace and series to each account, and return the alerts."""
    auj = aujourd_hui or date.today()
    alertes = []
    series = {}
    # time of the latest reading per account and day
    moment_releve = {}
    for r in registre.releves:
        d = (r.get("date") or "").strip()
        if len(d) >= 16 and r.get("compte"):
            moment_releve[(r["compte"], d[:10])] = max(moment_releve.get((r["compte"], d[:10]), ""), d[:16])
    for r in sorted(registre.releves, key=lambda r: r.get("date", "")):
        if r.get("compte") not in registre.par_id:   # see the unmatched alert below
            continue
        if not jour(r.get("date")):
            continue
        series.setdefault(r["compte"], []).append(r)

    pubs_par_compte = {}
    for p in publications:
        if p.get("compte_id"):
            pubs_par_compte.setdefault(p["compte_id"], []).append(p)

    out = []
    for c in registre.comptes:
        s = series.get(c["id"], [])
        pts = [{"date": r["date"][:10], "abonnes": registre.nombre(r.get("abonnes")), "likes": registre.nombre(r.get("likes")),
                "vues_28j": registre.nombre(r.get("vues_28j")), "nb_posts": registre.nombre(r.get("nb_posts")),
                "sante": r.get("sante", ""), "source": r.get("source", ""),
                # the reading listed the whole platform: exact posts missing from the registry
                "absents": (lambda m: None if not m else [] if m.group(1) == "aucun" else m.group(1).split())(
                    re.search(rf"posts absents des registres : (aucun|{ID_POST}(?: {ID_POST})*)", r.get("note") or ""))} for r in s]
        dernier = {}
        for p in pts:  # last known value of each measure, with its date
            for k in ("abonnes", "likes", "vues_28j", "nb_posts"):
                if p[k] is not None:
                    dernier[k] = (p[k], p["date"])
            if p["nb_posts"] is not None:
                dernier["absents_np"] = p["absents"]  # None if that line did not read the whole list
            if p["sante"]:
                dernier["sante"] = (p["sante"], p["date"])
        sante_depuis = None   # first reading of the current run of failed checks
        for p in pts:
            if p["sante"]:
                sante_depuis = None if p["sante"].lower() in SAINS else (sante_depuis or p["date"])
        par_date = {}
        for p in pts:  # two readings the same day: the last one wins
            if p["abonnes"] is not None:
                par_date[p["date"]] = p
        ab = [par_date[d] for d in sorted(par_date)]
        delta7 = None
        if len(ab) > 1 and (auj - jour(ab[-1]["date"])).days <= RELEVE_MAX_JOURS:
            fin = jour(ab[-1]["date"])
            ref = [p for p in ab[:-1] if jour(p["date"]) <= fin - timedelta(days=7)]
            base = ref[-1] if ref else ab[0]
            delta7 = {"valeur": ab[-1]["abonnes"] - base["abonnes"], "depuis": base["date"]}
        mes = pubs_par_compte.get(c["id"], [])
        vivantes = [p for p in mes if p["etat"] not in ("supprimée",)]
        # past posts only: scheduled ones count neither for the pace nor against "dormant"
        dates_pub = sorted(p["date_pub"] for p in vivantes if p["etat"] != "programmée" and jour(p.get("date_pub")) and jour(p["date_pub"]) <= auj)
        derniere_pub = dates_pub[-1] if dates_pub else None
        posts7 = sum(1 for d in dates_pub if (auj - jour(d)).days < 7)
        dernier_releve = pts[-1]["date"] if pts else None
        # posts counted by the platform that no registry knows (posted before, or by hand),
        # compared with the publications already out at the time of the reading
        np_, np_date = dernier.get("nb_posts", (None, None))
        np_moment = moment_releve.get((c["id"], np_date)) if np_date else None

        def avant_releve(p):  # out before the reading: to the hour when known, else to the day
            if not jour(p.get("date_pub")) or not np_date:
                return True
            if np_moment and p.get("heure_pub"):
                return f'{p["date_pub"]} {p["heure_pub"]}' <= np_moment
            return jour(p["date_pub"]) <= jour(np_date)
        # TikTok Studio also counts private and scheduled posts;
        # a TikTok post exists as soon as its id is created
        # (the first 32 bits are the time). YouTube without sign-in only shows public videos.
        if c.get("plateforme") == "youtube":
            suivis = sum(1 for p in mes if p["etat"] == "publiée" and avant_releve(p))
        elif c.get("plateforme") == "tiktok":
            def deja_cree(p):
                cree = cree_tiktok(p.get("url"))
                if not cree or not np_date:
                    return avant_releve(p)
                return cree <= np_moment if np_moment and len(np_moment) > 10 else cree[:10] <= np_date
            suivis = sum(1 for p in mes if p["etat"] in ("publiée", "privée", "programmée") and deja_cree(p))
        else:
            suivis = sum(1 for p in mes if p["etat"] in ("publiée", "privée") and avant_releve(p))
        hors_registre = max(0, int(np_) - suivis) if np_ is not None else None
        encore = None
        if dernier.get("absents_np") is not None:  # that line read the whole list
            liens = {i for p in mes if (i := id_post(p.get("url")))}
            encore = [i for i in dernier["absents_np"] if i not in liens]  # imported since: no longer missing
            comptes_par = ("publiée",) if c.get("plateforme") == "youtube" else ("publiée", "privée", "programmée")
            sans_lien = sum(1 for p in mes if p["etat"] in comptes_par and not p.get("url") and avant_releve(p))
            hors_registre = max(0, len(encore) - sans_lien)  # a line without a link may be one of them
        vues = sum(p["vues"] or 0 for p in mes)
        out.append(dict(c, abonnes=dernier.get("abonnes", (None, None))[0], abonnes_date=dernier.get("abonnes", (None, None))[1],
                        likes=dernier.get("likes", (None,))[0], vues_28j=dernier.get("vues_28j", (None,))[0],
                        sante=dernier.get("sante", ("",))[0], sante_depuis=sante_depuis, delta7=delta7, serie=pts, nb_publications=len(mes),
                        nb_vivantes=sum(1 for p in vivantes if p["etat"] != "programmée"), vues_publications=vues if mes else None, posts7=posts7,
                        derniere_pub=derniere_pub, dernier_releve=dernier_releve,
                        posts_plateforme=np_, posts_plateforme_date=np_date, posts_hors_registre=hors_registre,
                        posts_absents=sorted(encore) if encore else None,
                                                projets_publies=sorted({p["projet"] for p in mes}), masque=masque(c),
                        mail=registre.mails.get(c["id"], {}).get("mail", ""),
                        mail_a_changer=mail_a_changer(c.get("plateforme"), registre.mails.get(c["id"], {}).get("mail", ""), c.get("projet"))))
        for enrich in plugins.ACCOUNT_ENRICHERS:
            enrich(out[-1], c)

    # hidden accounts skip routine reminders but not the warnings
    tous = out
    visibles = [c for c in tous if not c["masque"]]
    nom_c = lambda c: (c.get("identifiant") or c["id"]) + (" (hidden)" if c["masque"] else "")  # noqa: E731
    actifs = [c for c in visibles if c.get("statut") not in STATUTS_INACTIFS]
    nom_id = lambda i: registre.par_id.get(i, {}).get("identifiant") or i  # noqa: E731

    # each alert carries its facts; an ignored fact leaves the alert,
    # a new case brings it back
    ignorees = []

    def poser(regle, items, fait, faire, qui=lambda x: [x["id"]]):
        """fait(x): fact(s) of a case; qui(x): its accounts."""
        deja = registre.ignorees.get(regle, set())
        garde, cote = [], []
        for x in items:
            fs = fait(x)
            fs = [fs] if isinstance(fs, str) else list(fs)
            cv = couverture(deja, regle, fs)
            (cote if cv else garde).append((x, cv or fs))
        for liste, dest in ((garde, alertes), (cote, ignorees)):
            if liste:
                fpc = {}
                for x, fs in liste:
                    for i in qui(x):
                        fpc.setdefault(i, set()).update(fs)
                dest.append(dict(faire([x for x, _ in liste]), faits=sorted({f for _, fs in liste for f in fs}),
                                 faits_par_compte={i: sorted(v) for i, v in fpc.items()}))

    # readings of accounts missing from comptes.tsv
    inconnus = [r for r in registre.releves if r.get("compte") not in registre.par_id]
    poser("rattachement", inconnus, lambda r: f"releve|{r.get('compte')}|{r.get('date')}", qui=lambda r: [],
          faire=
          lambda rs: {"niveau": "attention", "regle": "rattachement", "titre": f"{pl(len(rs), 'update')} for an unknown account",
                      "detail": "comptes/releves.tsv: " + "; ".join(f"\"{r.get('compte')}\" of {fr(r.get('date'))}" for r in rs[:6])
                                + ": not in comptes.tsv", "comptes": []})
    # weekly reading
    # an account created less than a week ago is not late yet
    neuf = lambda c: jour(c.get("cree_le")) and (auj - jour(c["cree_le"])).days <= RELEVE_MAX_JOURS  # noqa: E731
    pas_releves = [c for c in actifs if (not c["dernier_releve"] and not neuf(c))
                   or (c["dernier_releve"] and (auj - jour(c["dernier_releve"])).days > RELEVE_MAX_JOURS)]
    poser("releve", pas_releves, lambda c: f"{c['id']}|{c['dernier_releve'] or 'jamais'}",
          lambda cs: {"niveau": "attention", "regle": "releve", "titre": f"{pl(len(cs), 'account')} not updated for more than {RELEVE_MAX_JOURS} days",
                      "detail": "Followers, views and the account check must be updated every week (rule 10 of the health report).",
                      "comptes": [c["id"] for c in cs]})
    # status in trouble
    touches = [c for c in out if c.get("statut") in STATUTS_PROBLEME or (c.get("sante") and c["sante"].lower() not in SAINS)]
    pb = lambda c: c.get("statut") if c.get("statut") in STATUTS_PROBLEME else c.get("sante")  # noqa: E731
    # one episode: the status, or the check result and the day it started
    episode = lambda c: (f"{c['statut']}@{c['hors_depuis']}" if c.get("hors_depuis") else c["statut"] if c.get("statut") in STATUTS_PROBLEME  # noqa: E731
                         else f"{c.get('sante')}@{c.get('sante_depuis') or '?'}").replace(",", " ").replace("|", " ")
    def probleme(cs):
        noms = ", ".join(f"{nom_c(c)} ({STATUT_EN.get(pb(c), pb(c))})" for c in cs[:5])
        return {"niveau": "grave", "regle": "probleme", "titre": f"{pl(len(cs), 'account')} sanctioned or in trouble",
                "detail": f"{noms}{' …' if len(cs) > 5 else ''}.",
                "comptes": [c["id"] for c in cs]}
    poser("probleme", touches, lambda c: f"{c['id']}|{episode(c)}", probleme)
    for rule in plugins.ACCOUNT_RULES:
        rule({"add": poser, "accounts": out, "troubled": touches, "episode": episode, "count": pl,
              "raised": alertes + ignorees})
    # same content on several accounts of one platform
    par_contenu = {}
    for p in publications:
        if p.get("compte_id") and p["etat"] != "supprimée":
            par_contenu.setdefault((p["projet"], p["contenu"], p["plateforme"]), set()).add(p["compte_id"])
    doublons = [(k, v) for k, v in par_contenu.items() if len(v) > 1]
    poser("doublon", doublons, lambda kv: "|".join(kv[0]) + "|set=" + ",".join(sorted(kv[1])), qui=lambda kv: sorted(kv[1]),
          faire=
          lambda ds: {"niveau": "grave", "regle": "doublon", "titre": f"{pl(len(ds), 'content item')} posted on several accounts of the same platform",
                      "detail": "Not allowed on the three platforms: each account needs its own variant (rule 2). "
                                + "; ".join(f"{k[1]} ({k[2]})" for k, _ in ds[:8]),
                      "comptes": sorted({i for _, v in ds for i in v})})
    # pace: the last 7 days and the scheduled posts
    debut = auj - timedelta(days=RYTHME_JOURS - 1)
    trop = []
    for c in visibles:
        par_jour = {}
        for p in pubs_par_compte.get(c["id"], []):
            j = jour(p.get("date_pub"))
            if j and j >= debut and p["etat"] in ("publiée", "programmée"):
                par_jour.setdefault(p["date_pub"][:10], []).append(p)
        mx = POSTS_JOUR_MAX.get(c.get("plateforme"))
        for d, ps in sorted(par_jour.items()):
            futur = jour(d) > auj or any(p["etat"] == "programmée" for p in ps)
            heures = sorted(p["heure_pub"] for p in ps if p.get("heure_pub"))
            if mx and len(ps) > mx:
                quand = " at " + ", ".join(heures) if len(heures) == len(ps) else ""
                trop.append((c["id"], d, f"{len(ps)} posts {'planned ' if futur else ''}on {fr(d)}{quand}", f"n={len(ps)}"))
            if c.get("plateforme") == "instagram":
                for a, b in zip(heures, heures[1:]):
                    try:
                        ecart = (datetime.strptime(b, "%H:%M") - datetime.strptime(a, "%H:%M")).seconds / 3600
                    except ValueError:
                        continue
                    if ecart < INSTAGRAM_ECART_H:
                        trop.append((c["id"], d, f"two posts {'planned ' if futur else ''}{ecart:.1f} h apart on {fr(d)} ({a} and {b})", f"{a}-{b}"))
    poser("rythme", trop, lambda t: f"{t[0]}|{t[1]}|{t[3]}", qui=lambda t: [t[0]], faire=
          lambda ts: {"niveau": "attention", "regle": "rythme", "titre": f"Posting too often on {pl(len({t[0] for t in ts}), 'account')}",
                      "detail": "; ".join(f"{nom_id(t[0])}: {t[2]}" for t in ts[:6]) + (" …" if len(ts) > 6 else "")
                                + ". Guideline: TikTok and YouTube, 1 to 3 posts a day; Instagram, no two posts a few hours apart (rule 7).",
                      "comptes": sorted({t[0] for t in ts})})
    # dormant accounts
    dormants = [c for c in actifs if c.get("statut") == "actif" and (not c["derniere_pub"] or (auj - jour(c["derniere_pub"])).days > DORMANT_JOURS)]
    poser("dormant", dormants, lambda c: f"{c['id']}|{c['derniere_pub'] or 'aucune'}",
          lambda cs: {"niveau": "info", "regle": "dormant", "titre": f"{pl(len(cs), 'active account')} with no post for more than {DORMANT_JOURS} days",
                      "detail": "Or with no post recorded in the records at all.", "comptes": [c["id"] for c in cs]})
    # posts the platform shows and no registry follows (fact: their ids when read,
    # else their number)
    trous = [c for c in visibles if c.get("posts_hors_registre")]
    poser("hors_registre", trous, lambda c: [f"{c['id']}|id={i}" for i in c["posts_absents"]] if c.get("posts_absents")
          else f"{c['id']}|n={c['posts_hors_registre']}",
          lambda cs: {"niveau": "info", "regle": "hors_registre",
                      "titre": f"{pl(sum(c['posts_hors_registre'] for c in cs), 'live post')} missing from the records",
                      "detail": "The platform counts more than the records do (posts from before this board, made by hand or by the client): "
                                + "; ".join(f"{nom_c(c)}: {c['posts_hors_registre']} out of {c['posts_plateforme']} at the update of {fr(c['posts_plateforme_date'])}" for c in cs[:6])
                                + ". To add them: ledger.py import-content, then ledger.py publication.",
                      "comptes": [c["id"] for c in cs]})
    # publications without a known account
    orphelines = [p for p in publications if not p.get("compte_id")]
    poser("rattachement", orphelines, lambda p: f"pub|{p['plateforme']}|{p['compte'] or p['url'] or '?'}", qui=lambda p: [],
          faire=
          lambda ps: {"niveau": "attention", "regle": "rattachement", "titre": f"{pl(len(ps), 'post')} attached to no known account",
                      "detail": "Add the account to comptes/comptes.tsv, or its former name in the alias column: "
                                + "; ".join(sorted({f"{p['plateforme']} \"{p['compte'] or p['url'] or '?'}\"" for p in ps})[:6]),
                      "comptes": []})
    ordre = {"grave": 0, "attention": 1, "info": 2}
    alertes.sort(key=lambda a: ordre[a["niveau"]])
    ignorees.sort(key=lambda a: ordre[a["niveau"]])
    for c in tous:  # each account knows its open alerts
        c["alertes"] = sorted({a["regle"] for a in alertes if c["id"] in a["comptes"]})
    return tous, alertes, ignorees
