"""Views of the board: each screen gets only what it shows, filtered, sorted and paged on the server.

Every view takes the data of collect.collecter() and the URL parameters."""
import os
from datetime import date, timedelta

from collect import RACINE
import accounts as comptes_mod
import plugins
import formats as formats_mod
import guides
import styles
import scripts as textes

PAGE_MAX = 2000


def p1(q, k, d=""):
    v = q.get(k)
    return (v[0] if isinstance(v, list) else v) if v else d


AUCUN = "_aucun"  # empty value of a facet, filterable like the others


def ensemble(q, k):
    """Multi-value filter: ?plateforme=tiktok&plateforme=youtube."""
    return {v for v in (q.get(k, []) or []) if v != ""}


def valeurs(v):
    vs = set(v) if isinstance(v, (list, set, tuple)) else {v}
    return {x if x not in ("", None) else AUCUN for x in vs} or {AUCUN}


def entier(q, k, d, mn=0, mx=10**9):
    try:
        return max(mn, min(mx, int(p1(q, k, d))))
    except ValueError:
        return d


def semaine(d):
    x = date.fromisoformat(d)
    return (x - timedelta(days=x.weekday())).isoformat()


def requete(lignes, q, facettes, cherche, tris, tri_defaut, groupes=None):
    """Filter (facets and search), count each facet without its own filter, sort, page."""
    filtres = {k: ensemble(q, k) for k in facettes}
    texte = p1(q, "q").strip().lower()

    def passe(r, sauf=None):
        for k, s in filtres.items():
            if k != sauf and s and not (valeurs(facettes[k](r)) & s):
                return False
        return not texte or texte in cherche(r).lower()

    comptes = {}
    for k, get in facettes.items():
        n = {}
        for r in lignes:
            if passe(r, k):
                for x in valeurs(get(r)):
                    n[x] = n.get(x, 0) + 1
        for x in filtres[k]:  # a ticked value stays visible even at 0
            n.setdefault(x, 0)
        comptes[k] = n
    res = [r for r in lignes if passe(r)]
    tri = p1(q, "tri", tri_defaut)
    cle, inverse = tris.get(tri, tris[tri_defaut])
    res.sort(key=cle, reverse=inverse)
    resume_groupes = None
    g = (groupes or {}).get(p1(q, "groupe"))
    if g:  # group the whole result, largest group first
        tailles = {}
        for r in res:
            x = tailles.setdefault(g["cle"](r), {"cle": g["cle"](r), "n": 0, "abonnes": 0})
            x["n"] += 1
            x["abonnes"] += r.get("abonnes") or 0
        rang = {k: i for i, k in enumerate(sorted(tailles, key=lambda k: (-tailles[k]["n"], str(k))))}
        res.sort(key=lambda r: rang[g["cle"](r)])  # stable sort
        resume_groupes = {str(k): v for k, v in tailles.items()}
        for r in res:
            r["_groupe"] = g["cle"](r)
    offset, limit = entier(q, "offset", 0), entier(q, "limit", 60, 1, PAGE_MAX)
    return {"total": len(res), "offset": offset, "limit": limit, "items": res[offset:offset + limit],
            "facettes": comptes, "filtres": {k: sorted(v) for k, v in filtres.items()}, "tri": tri, "groupes": resume_groupes}


_VISIBLE = {"src": None, "d": None}


def visible(d):
    """Data without the hidden projects; only the Settings view reads everything."""
    if _VISIBLE["src"] is d:
        return _VISIBLE["d"]
    caches_p = {p["id"] for p in d["projets"] if p.get("masque")}
    if not caches_p:
        v = d
    else:
        def du_projet(c):
            if c.get("projet"):
                return c["projet"] in caches_p
            pp = set(c.get("projets_publies") or [])
            return bool(pp) and pp <= caches_p
        comptes_out = {c["id"] for c in d["comptes"] if du_projet(c)}
        def alertes(liste):
            out = []
            for a in liste:
                cs = [i for i in a.get("comptes", []) if i not in comptes_out]
                if a.get("comptes") and not cs:
                    continue
                out.append(dict(a, comptes=cs))
            return out
        pubs_v = [p for p in d["publications"] if p["projet"] not in caches_p and p.get("compte_id") not in comptes_out]
        par_c = {}
        for p in pubs_v:
            par_c.setdefault(p["compte_id"], []).append(p)
        auj = date.today().isoformat()

        def sans_projets_caches(c):
            """Accounts that also posted for a hidden project: post figures recomputed on the visible posts."""
            if not set(c.get("projets_publies") or []) & caches_p:
                return c
            mes = par_c.get(c["id"], [])
            viv = [p for p in mes if p["etat"] != "supprimée"]
            dates = sorted(p["date_pub"] for p in viv if p["etat"] != "programmée" and p.get("date_pub") and p["date_pub"] <= auj)
            return dict(c, nb_publications=len(mes), nb_vivantes=sum(1 for p in viv if p["etat"] != "programmée"),
                        vues_publications=sum(p["vues"] or 0 for p in mes) if mes else None,
                        posts7=sum(1 for j in dates if (date.today() - date.fromisoformat(j)).days < 7),
                        derniere_pub=dates[-1] if dates else None,
                        projets_publies=sorted({p["projet"] for p in mes}))
        v = dict(d, projets=[dict(p, comptes=[i for i in p.get("comptes", []) if i not in comptes_out]) for p in d["projets"] if p["id"] not in caches_p],
                 contenus=[c for c in d["contenus"] if c["projet"] not in caches_p],
                 publications=pubs_v,
                 comptes=[sans_projets_caches(c) for c in d["comptes"] if c["id"] not in comptes_out],
                 alertes=alertes(d["alertes"]), alertes_ignorees=alertes(d["alertes_ignorees"]))
    v = dict(v, projets_masques=sorted(caches_p))
    _VISIBLE.update(src=d, d=v)
    return v


def reglages(d, q):
    """Settings page: hidden projects and accounts."""
    return {"projets": [{"id": p["id"], "nom": p["nom"], "couleur": p.get("couleur"), "statut": p.get("statut"), "masque": bool(p.get("masque")),
                         "commentaires_coupes": bool(p.get("commentaires_coupes")),
                         "contenus": sum(1 for c in d["contenus"] if c["projet"] == p["id"]),
                         "posts": sum(1 for x in d["publications"] if x["projet"] == p["id"]),
                         "comptes": sum(1 for c in d["comptes"] if c.get("projet") == p["id"])} for p in d["projets"]],
            "comptes_masques": [{"id": c["id"], "identifiant": c.get("identifiant") or c["id"], "plateforme": c.get("plateforme")} for c in d["comptes"] if c.get("masque")],
            "comptes_sans_commentaires": [{"id": c["id"], "identifiant": c.get("identifiant") or c["id"], "plateforme": c.get("plateforme"), "commentaires": "non"}
                                          for c in d["comptes"] if str(c.get("commentaires") or "").strip().lower() == "non"]}


def caches(d):
    """Hidden accounts, left out unless ?masques=1."""
    return {c["id"] for c in d["comptes"] if c.get("masque")}


def avec_masques(q):
    return p1(q, "masques") == "1"


def leger_compte(c):
    s = [p for p in c["serie"] if p["abonnes"] is not None]
    return {k: v for k, v in c.items() if k != "serie"} | {"spark": [[p["date"], p["abonnes"]] for p in s[-20:]]}


def somme_gains(gains, auj, debut, fin):
    """Views gained between `debut` (included) and `fin` (excluded) days ago."""
    t = 0
    for j, v in gains.items():
        try:
            age = (auj - date.fromisoformat(j)).days
        except ValueError:
            continue
        if debut <= age < fin:
            t += v
    return t


def abonnes_gagnes(c, auj, jours):
    """Followers gained over the period; None without two readings."""
    s = [p for p in c.get("serie") or [] if p.get("abonnes") is not None and p.get("date")]
    if len(s) < 2:
        return None
    lim = (auj - timedelta(days=jours)).isoformat()
    avant = [p for p in s if p["date"] <= lim]
    base = avant[-1] if avant else s[0]
    return s[-1]["abonnes"] - base["abonnes"]


def pouls(d, q, comptes, pubs, auj):
    """What moved over 7 or 28 days compared with the period before."""
    P = 28 if p1(q, "periode") == "28" else 7
    noms = {c["id"]: c.get("identifiant") or c.get("nom") or c["id"] for c in d["comptes"]}
    titres = {(x["projet"], x["id"]): x["titre"] for x in d["contenus"]}
    rendus = {(x["projet"], x["id"]) for x in d["contenus"] if x.get("rendu")}
    vivantes = [p for p in pubs if p["etat"] != "supprimée"]
    par = p1(q, "par", "projet")
    jours = {}
    for p in vivantes:
        cle = p["projet"] if par == "projet" else p["plateforme"]
        for j, v in p.get("gains", {}).items():
            try:
                age = (auj - date.fromisoformat(j)).days
            except ValueError:
                continue
            if 0 <= age < max(P, 28):
                x = jours.setdefault(j, {})
                x[cle] = x.get(cle, 0) + v
    def postes(p, a, b):
        if p["etat"] == "programmée" or not p["date_pub"]:
            return False
        age = (auj - date.fromisoformat(p["date_pub"])).days
        return a <= age < b
    top = []
    for p in vivantes:
        g = somme_gains(p.get("gains", {}), auj, 0, P)
        if g > 0:
            top.append({"projet": p["projet"], "contenu": p["contenu"], "titre": titres.get((p["projet"], p["contenu"]), p["contenu"]),
                        "compte_id": p["compte_id"] or "", "plateforme": p["plateforme"], "date_pub": p["date_pub"], "url": p["url"],
                        "gain": g, "gain_prec": somme_gains(p.get("gains", {}), auj, P, 2 * P), "vues": p["vues"],
                        "partages": p.get("partages"), "rendu": (p["projet"], p["contenu"]) in rendus})
    top.sort(key=lambda x: -x["gain"])
    par_compte = {}
    for p in vivantes:
        x = par_compte.setdefault(p["compte_id"], {"gain": 0, "gain_prec": 0, "posts": 0, "posts_prec": 0, "fin_prog": None, "nb_prog": 0})
        x["gain"] += somme_gains(p.get("gains", {}), auj, 0, P)
        x["gain_prec"] += somme_gains(p.get("gains", {}), auj, P, 2 * P)
        x["posts"] += postes(p, 0, P)
        x["posts_prec"] += postes(p, P, 2 * P)
        if p["etat"] == "programmée" and p["date_pub"] and p["date_pub"] >= auj.isoformat():
            x["nb_prog"] += 1
            x["fin_prog"] = max(x["fin_prog"] or "", p["date_pub"])
    lignes = []
    for c in comptes:
        x = par_compte.get(c["id"], {"gain": 0, "gain_prec": 0, "posts": 0, "posts_prec": 0, "fin_prog": None, "nb_prog": 0})
        lignes.append(leger_compte(c) | {"pouls": x | {"abonnes": abonnes_gagnes(c, auj, P)}})
    lignes.sort(key=lambda c: (-c["pouls"]["gain"], -(c["abonnes"] or 0)))
    # findings are all computed
    constats = []
    actifs = [c for c in lignes if c.get("statut") in ("actif", "en chauffe")]
    for c in actifs:  # schedule running out
        x = c["pouls"]
        if (x["posts"] or x["posts_prec"]) and (not x["fin_prog"] or x["fin_prog"] <= (auj + timedelta(days=1)).isoformat()):
            constats.append({"genre": "prog_fin", "compte": c["id"], "fin": x["fin_prog"]})
    # account stalling: half the views of the period before; the three biggest
    # drops spelled out, the others counted
    baisses = sorted([c for c in actifs if c["pouls"]["gain_prec"] >= 200 and c["pouls"]["gain"] < c["pouls"]["gain_prec"] / 2],
                     key=lambda c: c["pouls"]["gain"] / c["pouls"]["gain_prec"])
    for c in baisses[:3]:
        constats.append({"genre": "cale", "compte": c["id"], "gain": c["pouls"]["gain"], "gain_prec": c["pouls"]["gain_prec"]})
    if len(baisses) > 3:
        constats.append({"genre": "cale_autres", "comptes": [c["id"] for c in baisses[3:]]})
    # account taking off: twice the views of the period before, which must exist;
    # three strongest
    hausses = [c for c in actifs if c["pouls"]["gain_prec"] >= 100 and c["pouls"]["gain"] >= max(500, 2 * c["pouls"]["gain_prec"])]
    for c in sorted(hausses, key=lambda c: -c["pouls"]["gain"] / c["pouls"]["gain_prec"])[:3]:
        constats.append({"genre": "decolle", "compte": c["id"], "gain": c["pouls"]["gain"], "gain_prec": c["pouls"]["gain_prec"]})
    g_tot = sum(c["pouls"]["gain"] for c in lignes)
    if top and g_tot:
        constats.append({"genre": "top_post", "part": round(100 * top[0]["gain"] / g_tot), **top[0]})
    return {
        "periode": P, "par": par,
        "gain": g_tot, "gain_prec": sum(c["pouls"]["gain_prec"] for c in lignes),
        "abonnes": sum(c["pouls"]["abonnes"] or 0 for c in lignes),
        "posts": sum(c["pouls"]["posts"] for c in lignes), "posts_prec": sum(c["pouls"]["posts_prec"] for c in lignes),
        "fin_prog": min((c["pouls"]["fin_prog"] for c in actifs if c["pouls"]["fin_prog"]), default=None),
        "jours": [{"jour": k, "valeurs": v} for k, v in sorted(jours.items())],
        # first 8 accounts that moved
        "top": top[:6], "comptes": [c for c in lignes if c["pouls"]["gain"] or c["pouls"]["posts"] or c["pouls"]["nb_prog"]][:8],
        "nb_comptes": len(lignes), "constats": constats,
        "noms_comptes": {k: v for k, v in noms.items() if k in {x.get("compte") for x in constats} | {i for x in constats for i in x.get("comptes", [])} | {t["compte_id"] for t in top[:5]}},
        "dernier_releve": max((j for p in vivantes for j in p.get("gains", {})), default=None),
    }


def resume(d, q):
    cc = caches(d)
    cs = d["contenus"]
    pubs = [p for p in d["publications"] if p["compte_id"] not in cc]
    comptes = [c for c in d["comptes"] if c["id"] not in cc]
    auj = date.today()
    vivantes = [p for p in pubs if p["etat"] != "supprimée"]
    actifs = [c for c in comptes if c.get("statut") not in ("arrêté", "banni", "suspendu")]
    deltas = [c["delta7"]["valeur"] for c in comptes if c.get("delta7")]
    # posts per week and per project or platform
    par = p1(q, "par", "projet")
    sem = {}
    for p in vivantes:
        if not p["date_pub"]:
            continue
        cle = p["projet"] if par == "projet" else p["plateforme"]
        s = sem.setdefault(semaine(p["date_pub"]), {})
        s[cle] = s.get(cle, 0) + (1 if p1(q, "mesure", "nombre") == "nombre" else (p["vues"] or 0))
    bouge = sorted([c for c in comptes if c.get("delta7")], key=lambda c: -c["delta7"]["valeur"])[:6]
    return {
        "genere": d["genere"],
        "kpis": {
            "comptes_actifs": len(actifs), "comptes": len(comptes),
            "abonnes": sum(c["abonnes"] or 0 for c in comptes) if any(c["abonnes"] is not None for c in comptes) else None,
            "delta7": sum(deltas) if deltas else None,
            "pubs7": sum(1 for p in vivantes if p["etat"] != "programmée" and p["date_pub"] and (auj - date.fromisoformat(p["date_pub"])).days < 7),
            "mises_en_ligne": sum(1 for p in vivantes if p["etat"] != "programmée"),
            "programmees": sum(1 for p in vivantes if p["etat"] == "programmée"),
            "vues": sum(p["vues"] or 0 for p in pubs),
            "prets": len(prets(d)),
            "programmes": sum(1 for c in cs if c["statut"] == "programmée"),
            "en_preparation": sum(1 for c in cs if c["statut"] == "en préparation"),
            "cout": round(sum(p.get("cout_total") or 0 for p in d["projets"]), 2),
            "masques": len(cc),
        },
        "alertes": d["alertes"],
        "alertes_ignorees": d["alertes_ignorees"],
        "semaines": [{"semaine": k, "valeurs": v} for k, v in sorted(sem.items())],
        "par": par,
        "bouge": [leger_compte(c) for c in bouge],
        "projets": projets(d, q)["items"],
        "noms_comptes": {c["id"]: c.get("identifiant") or c.get("nom") or c["id"] for c in comptes},
        "pouls": pouls(d, q, comptes, pubs, auj),
        "prochains": prochains(d, pubs, auj),
        "prets": prets(d)[:8],
        "a_sec": comptes_a_sec(comptes, pubs, auj),
    }


def case_post(p, contenus_):
    """One post in the calendar."""
    ct = contenus_.get((p["projet"], p["contenu"])) or {}
    return {"projet": p["projet"], "contenu": p["contenu"], "titre": ct.get("titre") or p["contenu"], "rendu": bool(ct.get("rendu")),
            "plateforme": p["plateforme"], "compte_id": p["compte_id"] or "", "etat": p["etat"], "auto": p.get("auto"),
            "date": p["date_pub"], "heure": p.get("heure_pub") or "", "vues": p["vues"], "url": p.get("url") or ""}


def prochains(d, pubs, auj, jours=7, cap=4):
    """Scheduled posts of the coming days, the first `cap` of each day."""
    fin, contenus_, par = (auj + timedelta(days=jours)).isoformat(), {(x["projet"], x["id"]): x for x in d["contenus"]}, {}
    for p in pubs:
        if p["etat"] == "programmée" and auj.isoformat() <= (p["date_pub"] or "") < fin:
            par.setdefault(p["date_pub"], []).append(p)
    return {j: {"n": len(l), "items": [case_post(p, contenus_) for p in sorted(l, key=lambda p: p.get("heure_pub") or "")[:cap]]} for j, l in sorted(par.items())}


def vue_prochains(d, q):
    """"Next 7 days" of one project."""
    cc, pj = caches(d), ensemble(q, "projet")
    return {"jours": prochains(d, [p for p in d["publications"] if p["compte_id"] not in cc and (not pj or p["projet"] in pj)], date.today())}


def prets(d, projet=None):
    """Finished content with no post yet, newest first."""
    out = [{k: c.get(k) for k in ("projet", "id", "titre", "type", "date_rendu", "date")} | {"rendu": bool(c.get("rendu"))}
           for c in d["contenus"] if c["statut"] == "prête" and not c.get("publications") and (not projet or c["projet"] in projet)]
    return sorted(out, key=lambda c: c["date_rendu"] or c["date"] or "", reverse=True)


def a_sec(c, posts, posts_prec, fin_prog, auj):
    """Still posting (one post in 14 days) with nothing scheduled after tomorrow."""
    return bool(c.get("statut") in ("actif", "en chauffe") and (posts or posts_prec)
                and (not fin_prog or fin_prog <= (auj + timedelta(days=1)).isoformat()))


def comptes_a_sec(comptes, pubs, auj):
    """Ids of those accounts."""
    nb, fin = {}, {}
    for p in pubs:
        if p["etat"] == "supprimée" or not p["date_pub"]:
            continue
        i, ecart = p["compte_id"], (auj - date.fromisoformat(p["date_pub"])).days
        if p["etat"] == "programmée":
            if ecart <= 0:
                fin[i] = max(fin.get(i, ""), p["date_pub"])
        elif 0 <= ecart < 14:
            nb[i] = nb.get(i, 0) + 1
    return [c["id"] for c in comptes if a_sec(c, nb.get(c["id"], 0), 0, fin.get(c["id"]), auj)]


def calendrier(d, q):
    """Calendar page: one account per row, one day per column, plus the ready content without a post."""
    auj = date.today()
    n = entier(q, "jours", 14, 1, 42)
    try:
        debut = date.fromisoformat(p1(q, "debut"))
        jours = [(debut + timedelta(days=i)).isoformat() for i in range(n)]
    except (ValueError, OverflowError):  # unreadable date
        debut = auj - timedelta(days=3)
        jours = [(debut + timedelta(days=i)).isoformat() for i in range(n)]
    dans, cc, pj, texte = set(jours), caches(d), ensemble(q, "projet"), p1(q, "q").strip().lower()
    contenus_ = {(x["projet"], x["id"]): x for x in d["contenus"]}
    cases, fin, nb, p7, p14 = {}, {}, {}, {}, {}
    for p in d["publications"]:
        i = p["compte_id"]
        if not i or i in cc or p["etat"] == "supprimée" or not p["date_pub"]:
            continue
        if p["date_pub"] in dans:
            cases.setdefault(i, {}).setdefault(p["date_pub"], []).append(case_post(p, contenus_))
        if p["etat"] == "programmée":
            if p["date_pub"] >= auj.isoformat():
                fin[i], nb[i] = max(fin.get(i, ""), p["date_pub"]), nb.get(i, 0) + 1
        else:
            age = (auj - date.fromisoformat(p["date_pub"])).days
            p7[i] = p7.get(i, 0) + (0 <= age < 7)
            p14[i] = p14.get(i, 0) + (7 <= age < 14)
    lignes = []
    for c in d["comptes"]:
        if c["id"] in cc or (texte and texte not in f"{c.get('identifiant')} {c.get('nom')} {c['id']}".lower()):
            continue
        mes = cases.get(c["id"], {})
        if not mes and c.get("statut") not in ("actif", "en chauffe"):
            continue
        lignes.append({k: c.get(k) for k in ("id", "identifiant", "nom", "plateforme", "projet", "statut", "langue")}
                      | {"jours": {j: sorted(v, key=lambda x: x["heure"]) for j, v in mes.items()}, "fin_prog": fin.get(c["id"]),
                         "nb_prog": nb.get(c["id"], 0), "a_sec": a_sec(c, p7.get(c["id"], 0), p14.get(c["id"], 0), fin.get(c["id"]), auj)})
    par_projet = {}
    for l in lignes:
        par_projet[l["projet"] or AUCUN] = par_projet.get(l["projet"] or AUCUN, 0) + 1
    if pj:
        lignes = [l for l in lignes if (l["projet"] or AUCUN) in pj]
    lignes.sort(key=lambda l: (not l["jours"] and not l["a_sec"], not l["a_sec"], l["fin_prog"] or "9999", l["projet"] or "", l["identifiant"] or ""))
    offset, limit = entier(q, "offset", 0), entier(q, "limit", 60, 1, PAGE_MAX)
    tas, agenda, cap = prets(d, pj), {}, entier(q, "agenda", 0, 0, 1000)
    if cap:  # phone layout: all accounts, day by day
        for j in jours:
            l = sorted(({**p, "compte": c["identifiant"] or c["id"]} for c in lignes for p in c["jours"].get(j, [])), key=lambda p: p["heure"])
            agenda[j] = {"n": len(l), "items": l[:cap]}
    return {"agenda": agenda, "debut": debut.isoformat(), "jours": jours, "aujourdhui": auj.isoformat(), "total": len(lignes), "offset": offset, "limit": limit,
            "items": lignes[offset:offset + limit], "a_sec": sum(l["a_sec"] for l in lignes), "nb_prog": sum(l["nb_prog"] for l in lignes),
            "prets": tas[:40], "nb_prets": len(tas), "facettes": {"projet": par_projet},
            "projets": {p["id"]: {"nom": p["nom"], "couleur": p.get("couleur")} for p in d["projets"]}}


def sections_projet(pid, d, avec_scripts=None):
    """Tabs of a project page, according to what the project really has."""
    import media as medias, catchup as rattrapage  # noqa: E401
    existe = lambda f: os.path.exists(os.path.join(RACINE, pid, f))  # noqa: E731
    comptes_ = any(c.get("projet") == pid for c in d["comptes"])
    oui = {"calendrier": comptes_, "contenus": any(c["projet"] == pid for c in d["contenus"]),
           "scripts": pid in (avec_scripts if avec_scripts is not None else {e["projet"] for e in textes.catalogue() if e["courant"]}),
           "idees": existe("idees-retenues.tsv"), "styles": bool(formats_mod.lire(os.path.join(RACINE, pid)) or styles.lire(pid)),
           "rattrapage": rattrapage.disponible(pid), "comptes": comptes_,
           "musique": True, "lora": medias.a_lora(pid)}
    out = [k for k, v in oui.items() if v]
    for name, after, shown in plugins.PROJECT_TABS:
        if shown(pid, d):
            noms = list(oui)
            rang = sum(1 for k in out if k in noms and noms.index(k) <= noms.index(after)) if after in noms else len(out)
            out.insert(rang, name)
    return out


def projets(d, q):
    out = []
    avec_scripts = {e["projet"] for e in textes.catalogue() if e["courant"]}
    cc, auj = caches(d), date.today()
    for p in d["projets"]:
        cs = [c for c in d["contenus"] if c["projet"] == p["id"]]
        pubs = [x for x in d["publications"] if x["projet"] == p["id"] and x["compte_id"] not in cc]
        mes_comptes = [c for c in d["comptes"] if c["id"] in p.get("comptes", []) and c["id"] not in cc]
        actuels = [c for c in mes_comptes if c.get("projet") == p["id"]]
        statuts = {}
        for c in cs:
            statuts[c["statut"]] = statuts.get(c["statut"], 0) + 1
        out.append(dict(p, statuts=statuts, nb_contenus=len(cs),
                        vues=sum(x["vues"] or 0 for x in pubs) or None,
                        # shares and saves of all its accounts (None: not read yet)
                        likes=sum(x.get("likes") or 0 for x in pubs) if any(x.get("likes") is not None for x in pubs) else None,
                        partages=sum(x.get("partages") or 0 for x in pubs) if any(x.get("partages") is not None for x in pubs) else None,
                        favoris=sum(x.get("favoris") or 0 for x in pubs) if any(x.get("favoris") is not None for x in pubs) else None,
                        releve=max((x["date_releve"] for x in pubs if x["date_releve"]), default=None),
                        gain7=sum(somme_gains(x.get("gains") or {}, auj, 0, 7) for x in pubs if x["etat"] != "supprimée"),
                        gain7_prec=sum(somme_gains(x.get("gains") or {}, auj, 7, 14) for x in pubs if x["etat"] != "supprimée"),
                        nb_prog=sum(1 for x in pubs if x["etat"] == "programmée"),
                        posts7=sum(1 for x in pubs if x["etat"] not in ("programmée", "supprimée") and x["date_pub"] and 0 <= (auj - date.fromisoformat(x["date_pub"])).days < 7),
                        nb_comptes=len(actuels), apercu_comptes=[{k: c.get(k) for k in ("id", "plateforme", "identifiant")} for c in actuels[:6]],
                        comptes_passes=[c["id"] for c in mes_comptes if c.get("projet") != p["id"]],
                        abonnes=sum(c["abonnes"] or 0 for c in actuels) if actuels else None,
                        sections=sections_projet(p["id"], d, avec_scripts)))
    ordre = {"actif": 0, "essais": 1, "en pause": 2, "arrêté": 3, "outil": 4, "erreur": 5}
    out.sort(key=lambda p: (ordre.get(p["statut"], 9), p["nom"].lower()))
    return {"items": out, "nb_masques": len(d.get("projets_masques") or [])}


def liste_comptes(d, q):
    cc = caches(d)
    lignes = [leger_compte(c) for c in d["comptes"] if avec_masques(q) or c["id"] not in cc]
    auj, g7, g7p, rythme, p14 = date.today(), {}, {}, {}, {}
    for p in d["publications"]:  # views gained in 7 days per account, and the 7 before
        if p["etat"] != "supprimée" and p.get("gains"):
            g7[p["compte_id"]] = g7.get(p["compte_id"], 0) + somme_gains(p["gains"], auj, 0, 7)
            g7p[p["compte_id"]] = g7p.get(p["compte_id"], 0) + somme_gains(p["gains"], auj, 7, 14)
        if p["etat"] != "supprimée" and p["date_pub"]:  # posts per day, from 6 days ago to 7 days ahead
            age = (auj - date.fromisoformat(p["date_pub"])).days
            if -7 <= age <= 6:
                rythme.setdefault(p["compte_id"], [0] * 14)[6 - age] += 1
            if p["etat"] != "programmée" and 7 <= age < 14:
                p14[p["compte_id"]] = p14.get(p["compte_id"], 0) + 1
    fin = {}
    for p in d["publications"]:  # last scheduled post of each account
        if p["etat"] == "programmée" and p["date_pub"] and p["date_pub"] >= auj.isoformat():
            fin[p["compte_id"]] = max(fin.get(p["compte_id"], ""), p["date_pub"])
    for c in lignes:
        c["gain7"] = g7.get(c["id"], 0)
        c["gain7_prec"] = g7p.get(c["id"], 0)
        c["fin_prog"] = fin.get(c["id"])
        c["rythme"] = rythme.get(c["id"], [0] * 14)
        c["a_sec"] = a_sec(c, c["posts7"], p14.get(c["id"], 0), c["fin_prog"], auj)
    jamais = "0000"
    fac = {"alerte": lambda c: c.get("alertes") or ["aucune"],
           "plateforme": lambda c: c.get("plateforme", ""), "projet": lambda c: c.get("projet", ""),
           "statut": lambda c: c.get("statut", ""), "pays": lambda c: c.get("pays") or "", **plugins.ACCOUNT_FACETS}
    tris = {"abonnes": (lambda c: c["abonnes"] if c["abonnes"] is not None else -1, True),
            "delta": (lambda c: (c["delta7"] or {}).get("valeur", -10**9), True),
            "gain": (lambda c: c["gain7"], True),
            # schedule ending soonest first
            "prog": (lambda c: c["fin_prog"] or "", False),
            "pub": (lambda c: c["derniere_pub"] or jamais, True),
            "releve": (lambda c: c["dernier_releve"] or jamais, False),
            "nom": (lambda c: (c.get("identifiant") or c["id"]).lower(), False)}
    PLAT = {"tiktok": "TikTok", "youtube": "YouTube", "instagram": "Instagram"}
    # statuses are stored in French; only the group label is English
    STATUTS = {"actif": "Active", "en chauffe": "Warming up", "en pause": "Paused", "non recommandable": "Not recommended",
               "restreint": "Restricted", "banni": "Banned", "suspendu": "Suspended", "arrêté": "Stopped"}
    noms_p = {p["id"]: p["nom"] for p in d["projets"]}
    grp = {"plateforme": {"cle": lambda c: PLAT.get(c.get("plateforme"), c.get("plateforme") or "?")},
           "projet": {"cle": lambda c: noms_p.get(c.get("projet"), c.get("projet") or "No project")},
           "pays": {"cle": lambda c: c.get("pays") or "Country not set"},
           "statut": {"cle": lambda c: STATUTS.get(c.get("statut"), (c.get("statut") or "?").capitalize())},
           "mail": {"cle": lambda c: c.get("mail") or "Email not set"},
           **{name: {"cle": fn} for name, fn in plugins.ACCOUNT_GROUPS.items()}}
    r = requete(lignes, q, fac, lambda c: " ".join(str(c.get(k) or "") for k in ("id", "identifiant", "nom", "alias", "projet", "note", "mail")),
                tris, "abonnes", grp)
    r["projets"] = {p["id"]: {"nom": p["nom"], "couleur": p.get("couleur")} for p in d["projets"]}
    r["nb_masques"] = len(cc)
    return r


def mails(d, q):
    """Login address to the accounts using it (hidden ones included)."""
    par = {}
    for c in d["comptes"]:
        par.setdefault(c.get("mail") or "", []).append(leger_compte(c))
    groupes = [{"mail": m, "domaine": m.split("@")[-1].lower() if m else "", "comptes": sorted(cs, key=lambda c: (c["plateforme"], (c.get("identifiant") or c["id"]).lower())),
                "a_changer": sum(1 for c in cs if c.get("mail_a_changer"))} for m, cs in par.items()]
    # expected domain first, then the most shared, unknown last
    groupes.sort(key=lambda g: (g["mail"] == "", g["domaine"] != comptes_mod.DOMAINE_MAIL, -len(g["comptes"]), g["mail"]))
    return {"groupes": groupes, "domaine_cible": comptes_mod.DOMAINE_MAIL, "total": len(d["comptes"]),
            "a_changer": sum(g["a_changer"] for g in groupes),
            "projets": {p["id"]: {"nom": p["nom"], "couleur": p.get("couleur")} for p in d["projets"]}}


def un_compte(d, q):
    i = p1(q, "id")
    c = next((x for x in d["comptes"] if x["id"] == i), None)
    if not c:
        return None
    titres = {(x["projet"], x["id"]): x for x in d["contenus"]}
    pubs = []
    for p in d["publications"]:
        if p["compte_id"] == i:
            ct = titres.get((p["projet"], p["contenu"]))
            pubs.append(dict(p, titre=ct["titre"] if ct else p["contenu"], rendu=bool(ct and ct.get("rendu"))))
    pubs.sort(key=lambda p: (p["date_pub"] or "", p.get("heure_pub") or ""), reverse=True)
    alertes = [a for a in d["alertes"] if i in a.get("comptes", [])]
    ignorees = [a for a in d["alertes_ignorees"] if i in a.get("comptes", [])]
    # on an account page, ignoring only removes this account's cases
    alertes, ignorees = ([dict(a, faits=a.get("faits_par_compte", {}).get(i) or a["faits"]) for a in liste] for liste in (alertes, ignorees))
    auj = date.today()  # same computation as the home page
    c = dict(c, gain7=sum(somme_gains(p.get("gains") or {}, auj, 0, 7) for p in pubs if p["etat"] != "supprimée"))
    return {"compte": c, "publications": pubs, "lies": [], "alertes": alertes, "alertes_ignorees": ignorees,
            "projets": {p["id"]: {"nom": p["nom"], "couleur": p.get("couleur")} for p in d["projets"]}}


def sans_masques(d, q):
    """Content seen without the hidden accounts."""
    cc = caches(d)
    if avec_masques(q) or not cc:
        return d["contenus"]
    par = {}
    for p in d["publications"]:
        if p["compte_id"] not in cc:
            par.setdefault((p["projet"], p["contenu"]), []).append(p)
    out = []
    for c in d["contenus"]:
        mes = par.get((c["projet"], c["id"]), [])
        out.append(dict(c, publications=[p["plateforme"] for p in mes], comptes=sorted({p["compte_id"] for p in mes if p["compte_id"]}),
                        vues=sum(p["vues"] or 0 for p in mes) if any(p["vues"] is not None for p in mes) else None))
    return out


def contenus(d, q):
    fac = {"projet": lambda c: c["projet"], "plateforme": lambda c: c["publications"] or [""],
           "type": lambda c: c["type"], "statut": lambda c: c["statut"], "compte": lambda c: c.get("comptes") or [""],
           "origine": lambda c: "importé" if c.get("importe") else "dépôt", "format_video": lambda c: c.get("format_video") or ""}
    recent = lambda c: c.get("date_pub") or c.get("date_rendu") or c.get("date") or ""  # noqa: E731
    tris = {"recent": (recent, True), "vues": (lambda c: c["vues"] if c["vues"] is not None else -1, True),
            "cout": (lambda c: c["cout"] if c["cout"] is not None else -1, True), "titre": (lambda c: c["titre"].lower(), False)}
    cc, auj, g7 = caches(d), date.today(), {}
    for p in d["publications"]:  # views gained in 7 days per content item
        if p.get("gains") and (avec_masques(q) or p["compte_id"] not in cc):
            k = (p["projet"], p["contenu"]); g7[k] = g7.get(k, 0) + somme_gains(p["gains"], auj, 0, 7)
    lignes = [dict(c, gain7=g7.get((c["projet"], c["id"]), 0)) for c in sans_masques(d, q)]
    tris["gain"] = (lambda c: c["gain7"], True)
    r = requete(lignes, q, fac, lambda c: f"{c['titre']} {c['id']}", tris, "recent")
    r["noms_formats"] = {f["id"]: f["nom_en"] or f["nom"] for p in d["projets"] for f in formats_mod.lire(os.path.join(RACINE, p["id"]))}
    r["projets"] = {p["id"]: {"nom": p["nom"], "couleur": p.get("couleur")} for p in d["projets"]}
    r["noms_comptes"] = {c["id"]: c.get("identifiant") or c["id"] for c in d["comptes"]}
    return r


def publications(d, q):
    titres = {(x["projet"], x["id"]): x for x in d["contenus"]}
    lignes, cc = [], caches(d)
    nb_masquees = sum(1 for p in d["publications"] if p["compte_id"] in cc)
    for p in d["publications"]:
        if p["compte_id"] in cc and not avec_masques(q):
            continue
        ct = titres.get((p["projet"], p["contenu"]))
        g = p.get("gains", {})
        lignes.append({k: v for k, v in p.items() if k != "gains"} | dict(titre=ct["titre"] if ct else p["contenu"], rendu=bool(ct and ct.get("rendu")),
                           compte_id=p["compte_id"] or "", gain7=somme_gains(g, date.today(), 0, 7) if g else None))
    fac = {"projet": lambda p: p["projet"], "plateforme": lambda p: p["plateforme"], "compte": lambda p: p["compte_id"],
           "etat": lambda p: p["etat"]}
    tris = {"recent": (lambda p: (p["date_pub"] or "", p.get("heure_pub") or ""), True),
            "vues": (lambda p: p["vues"] if p["vues"] is not None else -1, True),
            "likes": (lambda p: p["likes"] if p["likes"] is not None else -1, True),
            "partages": (lambda p: p.get("partages") if p.get("partages") is not None else -1, True),
            "favoris": (lambda p: p.get("favoris") if p.get("favoris") is not None else -1, True),
            "releve": (lambda p: p["date_releve"] or "", False),
            "gain": (lambda p: p["gain7"] if p["gain7"] is not None else -1, True),
            # already online first, then scheduled ones
            "postes": (lambda p: (p["etat"] != "programmée", p["date_pub"] or "", p.get("heure_pub") or ""), True)}
    r = requete(lignes, q, fac, lambda p: f"{p['titre']} {p['contenu']} {p['compte']}", tris, "postes")
    r["projets"] = {p["id"]: {"nom": p["nom"], "couleur": p.get("couleur")} for p in d["projets"]}
    r["noms_comptes"] = {c["id"]: c.get("identifiant") or c["id"] for c in d["comptes"]}
    r["masques"] = sorted(cc)
    r["nb_masquees"] = nb_masquees
    return r


def un_contenu(d, q):
    pid, _, ident = p1(q, "c").partition(":")
    c = next((x for x in d["contenus"] if x["projet"] == pid and x["id"] == ident), None)
    if not c:
        return None
    pubs = [p for p in d["publications"] if p["projet"] == pid and p["contenu"] == ident]
    scripts = [{"id": r["id"], "nom": r["nom"], "langue": r["langue"], "mots": r["mots"]} for r in textes.liste_lignes(d)
               if r["contenu"] and r["contenu"]["projet"] == pid and r["contenu"]["id"] == ident]
    return {"contenu": c, "publications": pubs, "projet": next((p for p in d["projets"] if p["id"] == pid), {}),
            "noms_comptes": {x["id"]: x.get("identifiant") or x["id"] for x in d["comptes"]}, "scripts": scripts}


def formats_vue(d, q):
    """Project page: each video format, its content and figures per account."""
    pid = p1(q, "projet")
    fs = formats_mod.bilan(d, pid, age_min=entier(q, "age_min", 3, 0, 365))
    cc = caches(d)
    for f in fs:
        f.pop("description", None)
        f["comptes"] = [c for c in f["comptes"] if c["compte"] not in cc]
    return {"formats": fs, "noms_comptes": {c["id"]: c.get("identifiant") or c["id"] for c in d["comptes"]}}


def liste_scripts(d, q):
    """Scripts page: one script per line, newest first, full-text search and filters."""
    masques_p = set(d.get("projets_masques") or [])
    lignes = [r for r in textes.liste_lignes(d) if r["projet"] not in masques_p]
    projets_ = {p["id"]: p for p in d["projets"]}
    facettes = {"projet": lambda r: r["projet"], "langue": lambda r: r["langue"], "type": lambda r: r["format"],
                "alerte": lambda r: r["signalements"] or [AUCUN]}
    tris = {"recent": (lambda r: r["maj"], True), "mots": (lambda r: r["mots"], True), "titre": (lambda r: r["titre"].lower(), False),
            "duree": (lambda r: r["secondes"], True)}
    res = requete(lignes, q, facettes, lambda r: r["titre"] + " " + r["_texte"] + " " + r["chemin"], tris, "recent")
    mots = [m for m in guides.sans_accents(p1(q, "q").strip()).split() if len(m) > 1]
    for r in res["items"]:
        r["extraits"] = (guides.extraits(guides.plat(r["_voix"]), mots, n=2) or guides.extraits(guides.plat(r["_texte"]), mots, n=2)) if mots else []
    for r in lignes:
        r.pop("_texte", None)
        r.pop("_voix", None)
    res["projets"] = {k: {"nom": v.get("nom") or k, "couleur": v.get("couleur", "")} for k, v in projets_.items()}
    for k in {r["projet"] for r in lignes} - set(res["projets"]):
        res["projets"][k] = {"nom": k, "couleur": ""}
    res["cout_1000"] = textes.cout_voix()
    return res


def un_script(d, q):
    r = textes.un(d, q)
    if r is not None:
        pj = next((p for p in d["projets"] if p["id"] == r["projet"]), {})
        r["projet_nom"], r["projet_couleur"] = pj.get("nom") or r["projet"], pj.get("couleur", "")
    return r


VUES = {"resume": resume, "projets": projets, "comptes": liste_comptes, "compte": un_compte, "mails": mails, "contenus": contenus,
        "publications": publications, "contenu": un_contenu}
VUES.update({"scripts": liste_scripts, "script": un_script, "script-annexe": textes.annexe, "script-version": textes.version_git})
VUES.update({"calendrier": calendrier, "prochains": vue_prochains})
VUES.update({"styles": lambda d, q: styles.styles(d, q, visibles=visible(d))})  # art directions and formats (styles.py)
VUES.update({"formats": formats_vue})  # figures per video format
VUES.update({"guides": guides.liste, "guide": guides.un})
VUES.update({"reglages": reglages})  # Settings reads everything; other views go through visible()
