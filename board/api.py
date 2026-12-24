"""Views of the board: each screen gets only what it shows, filtered, sorted and paged on the server.

Every view takes the data of collect.collecter() and the URL parameters."""
import os
from datetime import date, timedelta

from collect import ROOT
import accounts as accounts_mod
import plugins
import formats as formats_mod
import guides
import styles
import scripts as text_list
import former_names  # noqa: E402

MAX_PAGE = 2000


def p1(q, k, d=""):
    v = q.get(k)
    return (v[0] if isinstance(v, list) else v) if v else d


NONE_VALUE = "_aucun"  # empty value of a facet, filterable like the others


def ensemble(q, k):
    """Multi-value filter: ?plateforme=tiktok&plateforme=youtube."""
    return {v for v in (q.get(k, []) or []) if v != ""}


def values_list(v):
    vs = set(v) if isinstance(v, (list, set, tuple)) else {v}
    return {x if x not in ("", None) else NONE_VALUE for x in vs} or {NONE_VALUE}


def whole(q, k, d, mn=0, mx=10**9):
    try:
        return max(mn, min(mx, int(p1(q, k, d))))
    except ValueError:
        return d


def week(d):
    x = date.fromisoformat(d)
    return (x - timedelta(days=x.weekday())).isoformat()


def request_data(rows_list, q, facets, searched, sorts, default_sort, groups=None):
    """Filter (facets and search), count each facet without its own filter, sort, page."""
    filters = {k: ensemble(q, k) for k in facets}
    text_value = p1(q, "q").strip().lower()

    def passed(r, except_items=None):
        for k, s in filters.items():
            if k != except_items and s and not (values_list(facets[k](r)) & s):
                return False
        return not text_value or text_value in searched(r).lower()

    accounts_list = {}
    for k, get in facets.items():
        n = {}
        for r in rows_list:
            if passed(r, k):
                for x in values_list(get(r)):
                    n[x] = n.get(x, 0) + 1
        for x in filters[k]:  # a ticked value stays visible even at 0
            n.setdefault(x, 0)
        accounts_list[k] = n
    res = [r for r in rows_list if passed(r)]
    sort_key = p1(q, "tri", default_sort)
    key_name, reverse = sorts.get(sort_key, sorts[default_sort])
    res.sort(key=key_name, reverse=reverse)
    group_summary = None
    g = (groups or {}).get(p1(q, "groupe"))
    if g:  # group the whole result, largest group first
        sizes = {}
        for r in res:
            x = sizes.setdefault(g["cle"](r), {"cle": g["cle"](r), "n": 0, "abonnes": 0})
            x["n"] += 1
            x["abonnes"] += r.get("abonnes") or 0
        rank_no = {k: i for i, k in enumerate(sorted(sizes, key=lambda k: (-sizes[k]["n"], str(k))))}
        res.sort(key=lambda r: rank_no[g["cle"](r)])  # stable sort
        group_summary = {str(k): v for k, v in sizes.items()}
        for r in res:
            r["_groupe"] = g["cle"](r)
    offset, limit = whole(q, "offset", 0), whole(q, "limit", 60, 1, MAX_PAGE)
    return {"total": len(res), "offset": offset, "limit": limit, "items": res[offset:offset + limit],
            "facettes": accounts_list, "filtres": {k: sorted(v) for k, v in filters.items()}, "tri": sort_key, "groupes": group_summary}


_VISIBLE = {"src": None, "d": None}


def visible(d):
    """Data without the hidden projects; only the Settings view reads everything."""
    if _VISIBLE["src"] is d:
        return _VISIBLE["d"]
    hidden_projects = {p["id"] for p in d["projets"] if p.get("masque")}
    if not hidden_projects:
        v = d
    else:
        def of_project(c):
            if c.get("projet"):
                return c["projet"] in hidden_projects
            pp = set(c.get("projets_publies") or [])
            return bool(pp) and pp <= hidden_projects
        accounts_out = {c["id"] for c in d["comptes"] if of_project(c)}
        def alerts_list(items_list):
            out = []
            for a in items_list:
                cs = [i for i in a.get("comptes", []) if i not in accounts_out]
                if a.get("comptes") and not cs:
                    continue
                out.append(dict(a, comptes=cs))
            return out
        v_posts = [p for p in d["publications"] if p["projet"] not in hidden_projects and p.get("compte_id") not in accounts_out]
        per_c = {}
        for p in v_posts:
            per_c.setdefault(p["compte_id"], []).append(p)
        auj = date.today().isoformat()

        def without_hidden_projects(c):
            """Accounts that also posted for a hidden project: post figures recomputed on the visible posts."""
            if not set(c.get("projets_publies") or []) & hidden_projects:
                return c
            my_items = per_c.get(c["id"], [])
            viv = [p for p in my_items if p["etat"] != "supprimée"]
            dates = sorted(p["date_pub"] for p in viv if p["etat"] != "programmée" and p.get("date_pub") and p["date_pub"] <= auj)
            return dict(c, nb_publications=len(my_items), nb_vivantes=sum(1 for p in viv if p["etat"] != "programmée"),
                        vues_publications=sum(p["vues"] or 0 for p in my_items) if my_items else None,
                        posts7=sum(1 for j in dates if (date.today() - date.fromisoformat(j)).days < 7),
                        derniere_pub=dates[-1] if dates else None,
                        projets_publies=sorted({p["projet"] for p in my_items}))
        v = dict(d, projets=[dict(p, comptes=[i for i in p.get("comptes", []) if i not in accounts_out]) for p in d["projets"] if p["id"] not in hidden_projects],
                 contenus=[c for c in d["contenus"] if c["projet"] not in hidden_projects],
                 publications=v_posts,
                 comptes=[without_hidden_projects(c) for c in d["comptes"] if c["id"] not in accounts_out],
                 alertes=alerts_list(d["alertes"]), alertes_ignorees=alerts_list(d["alertes_ignorees"]))
    v = dict(v, projets_masques=sorted(hidden_projects))
    _VISIBLE.update(src=d, d=v)
    return v


def settings_map(d, q):
    """Settings page: hidden projects and accounts."""
    return {"projets": [{"id": p["id"], "nom": p["nom"], "couleur": p.get("couleur"), "statut": p.get("statut"), "masque": bool(p.get("masque")),
                         "commentaires_coupes": bool(p.get("commentaires_coupes")),
                         "contenus": sum(1 for c in d["contenus"] if c["projet"] == p["id"]),
                         "posts": sum(1 for x in d["publications"] if x["projet"] == p["id"]),
                         "comptes": sum(1 for c in d["comptes"] if c.get("projet") == p["id"])} for p in d["projets"]],
            "comptes_masques": [{"id": c["id"], "identifiant": c.get("identifiant") or c["id"], "plateforme": c.get("plateforme")} for c in d["comptes"] if c.get("masque")],
            "comptes_sans_commentaires": [{"id": c["id"], "identifiant": c.get("identifiant") or c["id"], "plateforme": c.get("plateforme"), "commentaires": "non"}
                                          for c in d["comptes"] if str(c.get("commentaires") or "").strip().lower() == "non"]}


def hidden_set(d):
    """Hidden accounts, left out unless ?masques=1."""
    return {c["id"] for c in d["comptes"] if c.get("masque")}


def with_hidden(q):
    return p1(q, "masques") == "1"


def light_account(c):
    s = [p for p in c["serie"] if p["abonnes"] is not None]
    return {k: v for k, v in c.items() if k != "serie"} | {"spark": [[p["date"], p["abonnes"]] for p in s[-20:]]}


def gain_total(gains, auj, start_at, end_value):
    """Views gained between `debut` (included) and `fin` (excluded) days ago."""
    t = 0
    for j, v in gains.items():
        try:
            age = (auj - date.fromisoformat(j)).days
        except ValueError:
            continue
        if start_at <= age < end_value:
            t += v
    return t


def followers_gained(c, auj, day_list):
    """Followers gained over the period; None without two readings."""
    s = [p for p in c.get("serie") or [] if p.get("abonnes") is not None and p.get("date")]
    if len(s) < 2:
        return None
    lim = (auj - timedelta(days=day_list)).isoformat()
    before = [p for p in s if p["date"] <= lim]
    base = before[-1] if before else s[0]
    return s[-1]["abonnes"] - base["abonnes"]


def pulse(d, q, accounts_list, posts_list, auj):
    """What moved over 7 or 28 days compared with the period before."""
    P = 28 if p1(q, "periode") == "28" else 7
    names_list = {c["id"]: c.get("identifiant") or c.get("nom") or c["id"] for c in d["comptes"]}
    titles = {(x["projet"], x["id"]): x["titre"] for x in d["contenus"]}
    renders = {(x["projet"], x["id"]) for x in d["contenus"] if x.get("rendu")}
    alive = [p for p in posts_list if p["etat"] != "supprimée"]
    group_by = p1(q, "par", "projet")
    day_list = {}
    for p in alive:
        key_name = p["projet"] if group_by == "projet" else p["plateforme"]
        for j, v in p.get("gains", {}).items():
            try:
                age = (auj - date.fromisoformat(j)).days
            except ValueError:
                continue
            if 0 <= age < max(P, 28):
                x = day_list.setdefault(j, {})
                x[key_name] = x.get(key_name, 0) + v
    def positions(p, a, b):
        if p["etat"] == "programmée" or not p["date_pub"]:
            return False
        age = (auj - date.fromisoformat(p["date_pub"])).days
        return a <= age < b
    top = []
    for p in alive:
        g = gain_total(p.get("gains", {}), auj, 0, P)
        if g > 0:
            top.append({"projet": p["projet"], "contenu": p["contenu"], "titre": titles.get((p["projet"], p["contenu"]), p["contenu"]),
                        "compte_id": p["compte_id"] or "", "plateforme": p["plateforme"], "date_pub": p["date_pub"], "url": p["url"],
                        "gain": g, "gain_prec": gain_total(p.get("gains", {}), auj, P, 2 * P), "vues": p["vues"],
                        "partages": p.get("partages"), "rendu": (p["projet"], p["contenu"]) in renders})
    top.sort(key=lambda x: -x["gain"])
    per_account = {}
    for p in alive:
        x = per_account.setdefault(p["compte_id"], {"gain": 0, "gain_prec": 0, "posts": 0, "posts_prec": 0, "fin_prog": None, "nb_prog": 0})
        x["gain"] += gain_total(p.get("gains", {}), auj, 0, P)
        x["gain_prec"] += gain_total(p.get("gains", {}), auj, P, 2 * P)
        x["posts"] += positions(p, 0, P)
        x["posts_prec"] += positions(p, P, 2 * P)
        if p["etat"] == "programmée" and p["date_pub"] and p["date_pub"] >= auj.isoformat():
            x["nb_prog"] += 1
            x["fin_prog"] = max(x["fin_prog"] or "", p["date_pub"])
    rows_list = []
    for c in accounts_list:
        x = per_account.get(c["id"], {"gain": 0, "gain_prec": 0, "posts": 0, "posts_prec": 0, "fin_prog": None, "nb_prog": 0})
        rows_list.append(light_account(c) | {"pouls": x | {"abonnes": followers_gained(c, auj, P)}})
    rows_list.sort(key=lambda c: (-c["pouls"]["gain"], -(c["abonnes"] or 0)))
    # findings are all computed
    findings = []
    active_ones = [c for c in rows_list if c.get("statut") in ("actif", "en chauffe")]
    for c in active_ones:  # schedule running out
        x = c["pouls"]
        if (x["posts"] or x["posts_prec"]) and (not x["fin_prog"] or x["fin_prog"] <= (auj + timedelta(days=1)).isoformat()):
            findings.append({"genre": "prog_fin", "compte": c["id"], "fin": x["fin_prog"]})
    # account stalling: half the views of the period before; the three biggest
    # drops spelled out, the others counted
    drops = sorted([c for c in active_ones if c["pouls"]["gain_prec"] >= 200 and c["pouls"]["gain"] < c["pouls"]["gain_prec"] / 2],
                     key=lambda c: c["pouls"]["gain"] / c["pouls"]["gain_prec"])
    for c in drops[:3]:
        findings.append({"genre": "cale", "compte": c["id"], "gain": c["pouls"]["gain"], "gain_prec": c["pouls"]["gain_prec"]})
    if len(drops) > 3:
        findings.append({"genre": "cale_autres", "comptes": [c["id"] for c in drops[3:]]})
    # account taking off: twice the views of the period before, which must exist;
    # three strongest
    rises = [c for c in active_ones if c["pouls"]["gain_prec"] >= 100 and c["pouls"]["gain"] >= max(500, 2 * c["pouls"]["gain_prec"])]
    for c in sorted(rises, key=lambda c: -c["pouls"]["gain"] / c["pouls"]["gain_prec"])[:3]:
        findings.append({"genre": "decolle", "compte": c["id"], "gain": c["pouls"]["gain"], "gain_prec": c["pouls"]["gain_prec"]})
    g_tot = sum(c["pouls"]["gain"] for c in rows_list)
    if top and g_tot:
        findings.append({"genre": "top_post", "part": round(100 * top[0]["gain"] / g_tot), **top[0]})
    return {
        "periode": P, "par": group_by,
        "gain": g_tot, "gain_prec": sum(c["pouls"]["gain_prec"] for c in rows_list),
        "abonnes": sum(c["pouls"]["abonnes"] or 0 for c in rows_list),
        "posts": sum(c["pouls"]["posts"] for c in rows_list), "posts_prec": sum(c["pouls"]["posts_prec"] for c in rows_list),
        "fin_prog": min((c["pouls"]["fin_prog"] for c in active_ones if c["pouls"]["fin_prog"]), default=None),
        "jours": [{"jour": k, "valeurs": v} for k, v in sorted(day_list.items())],
        # first 8 accounts that moved
        "top": top[:6], "comptes": [c for c in rows_list if c["pouls"]["gain"] or c["pouls"]["posts"] or c["pouls"]["nb_prog"]][:8],
        "nb_comptes": len(rows_list), "constats": findings,
        "noms_comptes": {k: v for k, v in names_list.items() if k in {x.get("compte") for x in findings} | {i for x in findings for i in x.get("comptes", [])} | {t["compte_id"] for t in top[:5]}},
        "dernier_releve": max((j for p in alive for j in p.get("gains", {})), default=None),
    }


def resume_text(d, q):
    cc = hidden_set(d)
    cs = d["contenus"]
    posts_list = [p for p in d["publications"] if p["compte_id"] not in cc]
    accounts_list = [c for c in d["comptes"] if c["id"] not in cc]
    auj = date.today()
    alive = [p for p in posts_list if p["etat"] != "supprimée"]
    active_ones = [c for c in accounts_list if c.get("statut") not in ("arrêté", "banni", "suspendu")]
    delta_list = [c["delta7"]["valeur"] for c in accounts_list if c.get("delta7")]
    # posts per week and per project or platform
    group_by = p1(q, "par", "projet")
    sem = {}
    for p in alive:
        if not p["date_pub"]:
            continue
        key_name = p["projet"] if group_by == "projet" else p["plateforme"]
        s = sem.setdefault(week(p["date_pub"]), {})
        s[key_name] = s.get(key_name, 0) + (1 if p1(q, "mesure", "nombre") == "nombre" else (p["vues"] or 0))
    moved = sorted([c for c in accounts_list if c.get("delta7")], key=lambda c: -c["delta7"]["valeur"])[:6]
    return {
        "genere": d["genere"],
        "kpis": {
            "comptes_actifs": len(active_ones), "comptes": len(accounts_list),
            "abonnes": sum(c["abonnes"] or 0 for c in accounts_list) if any(c["abonnes"] is not None for c in accounts_list) else None,
            "delta7": sum(delta_list) if delta_list else None,
            "pubs7": sum(1 for p in alive if p["etat"] != "programmée" and p["date_pub"] and (auj - date.fromisoformat(p["date_pub"])).days < 7),
            "mises_en_ligne": sum(1 for p in alive if p["etat"] != "programmée"),
            "programmees": sum(1 for p in alive if p["etat"] == "programmée"),
            "vues": sum(p["vues"] or 0 for p in posts_list),
            "prets": len(ready_ones(d)),
            "programmes": sum(1 for c in cs if c["statut"] == "programmée"),
            "en_preparation": sum(1 for c in cs if c["statut"] == "en préparation"),
            "cout": round(sum(p.get("cout_total") or 0 for p in d["projets"]), 2),
            "masques": len(cc),
        },
        "alertes": d["alertes"],
        "alertes_ignorees": d["alertes_ignorees"],
        "semaines": [{"semaine": k, "valeurs": v} for k, v in sorted(sem.items())],
        "par": group_by,
        "bouge": [light_account(c) for c in moved],
        "projets": projects(d, q)["items"],
        "noms_comptes": {c["id"]: c.get("identifiant") or c.get("nom") or c["id"] for c in accounts_list},
        "pouls": pulse(d, q, accounts_list, posts_list, auj),
        "prochains": next_ones(d, posts_list, auj),
        "prets": ready_ones(d)[:8],
        "a_sec": accounts_dry(accounts_list, posts_list, auj),
    }


def post_cell(p, content_found):
    """One post in the calendar."""
    ct = content_found.get((p["projet"], p["contenu"])) or {}
    return {"projet": p["projet"], "contenu": p["contenu"], "titre": ct.get("titre") or p["contenu"], "rendu": bool(ct.get("rendu")),
            "plateforme": p["plateforme"], "compte_id": p["compte_id"] or "", "etat": p["etat"], "auto": p.get("auto"),
            "date": p["date_pub"], "heure": p.get("heure_pub") or "", "vues": p["vues"], "url": p.get("url") or ""}


def next_ones(d, posts_list, auj, day_list=7, cap=4):
    """Scheduled posts of the coming days, the first `cap` of each day."""
    end_value, content_found, group_by = (auj + timedelta(days=day_list)).isoformat(), {(x["projet"], x["id"]): x for x in d["contenus"]}, {}
    for p in posts_list:
        if p["etat"] == "programmée" and auj.isoformat() <= (p["date_pub"] or "") < end_value:
            group_by.setdefault(p["date_pub"], []).append(p)
    return {j: {"n": len(l), "items": [post_cell(p, content_found) for p in sorted(l, key=lambda p: p.get("heure_pub") or "")[:cap]]} for j, l in sorted(group_by.items())}


def upcoming_view(d, q):
    """"Next 7 days" of one project."""
    cc, pj = hidden_set(d), ensemble(q, "projet")
    return {"jours": next_ones(d, [p for p in d["publications"] if p["compte_id"] not in cc and (not pj or p["projet"] in pj)], date.today())}


def ready_ones(d, project=None):
    """Finished content with no post yet, newest first."""
    out = [{k: c.get(k) for k in ("projet", "id", "titre", "type", "date_rendu", "date")} | {"rendu": bool(c.get("rendu"))}
           for c in d["contenus"] if c["statut"] == "prête" and not c.get("publications") and (not project or c["projet"] in project)]
    return sorted(out, key=lambda c: c["date_rendu"] or c["date"] or "", reverse=True)


def run_dry(c, posts, previous_posts, schedule_end, auj):
    """Still posting (one post in 14 days) with nothing scheduled after tomorrow."""
    return bool(c.get("statut") in ("actif", "en chauffe") and (posts or previous_posts)
                and (not schedule_end or schedule_end <= (auj + timedelta(days=1)).isoformat()))


def accounts_dry(accounts_list, posts_list, auj):
    """Ids of those accounts."""
    nb, end_value = {}, {}
    for p in posts_list:
        if p["etat"] == "supprimée" or not p["date_pub"]:
            continue
        i, gap = p["compte_id"], (auj - date.fromisoformat(p["date_pub"])).days
        if p["etat"] == "programmée":
            if gap <= 0:
                end_value[i] = max(end_value.get(i, ""), p["date_pub"])
        elif 0 <= gap < 14:
            nb[i] = nb.get(i, 0) + 1
    return [c["id"] for c in accounts_list if run_dry(c, nb.get(c["id"], 0), 0, end_value.get(c["id"]), auj)]


def calendar(d, q):
    """Calendar page: one account per row, one day per column, plus the ready content without a post."""
    auj = date.today()
    n = whole(q, "jours", 14, 1, 42)
    try:
        start_at = date.fromisoformat(p1(q, "debut"))
        day_list = [(start_at + timedelta(days=i)).isoformat() for i in range(n)]
    except (ValueError, OverflowError):  # unreadable date
        start_at = auj - timedelta(days=3)
        day_list = [(start_at + timedelta(days=i)).isoformat() for i in range(n)]
    inside, cc, pj, text_value = set(day_list), hidden_set(d), ensemble(q, "projet"), p1(q, "q").strip().lower()
    content_found = {(x["projet"], x["id"]): x for x in d["contenus"]}
    cells, end_value, nb, p7, p14 = {}, {}, {}, {}, {}
    for p in d["publications"]:
        i = p["compte_id"]
        if not i or i in cc or p["etat"] == "supprimée" or not p["date_pub"]:
            continue
        if p["date_pub"] in inside:
            cells.setdefault(i, {}).setdefault(p["date_pub"], []).append(post_cell(p, content_found))
        if p["etat"] == "programmée":
            if p["date_pub"] >= auj.isoformat():
                end_value[i], nb[i] = max(end_value.get(i, ""), p["date_pub"]), nb.get(i, 0) + 1
        else:
            age = (auj - date.fromisoformat(p["date_pub"])).days
            p7[i] = p7.get(i, 0) + (0 <= age < 7)
            p14[i] = p14.get(i, 0) + (7 <= age < 14)
    rows_list = []
    for c in d["comptes"]:
        if c["id"] in cc or (text_value and text_value not in f"{c.get('identifiant')} {c.get('nom')} {c['id']}".lower()):
            continue
        my_items = cells.get(c["id"], {})
        if not my_items and c.get("statut") not in ("actif", "en chauffe"):
            continue
        rows_list.append({k: c.get(k) for k in ("id", "identifiant", "nom", "plateforme", "projet", "statut", "langue")}
                      | {"jours": {j: sorted(v, key=lambda x: x["heure"]) for j, v in my_items.items()}, "fin_prog": end_value.get(c["id"]),
                         "nb_prog": nb.get(c["id"], 0), "a_sec": run_dry(c, p7.get(c["id"], 0), p14.get(c["id"], 0), end_value.get(c["id"]), auj)})
    per_project = {}
    for l in rows_list:
        per_project[l["projet"] or NONE_VALUE] = per_project.get(l["projet"] or NONE_VALUE, 0) + 1
    if pj:
        rows_list = [l for l in rows_list if (l["projet"] or NONE_VALUE) in pj]
    rows_list.sort(key=lambda l: (not l["jours"] and not l["a_sec"], not l["a_sec"], l["fin_prog"] or "9999", l["projet"] or "", l["identifiant"] or ""))
    offset, limit = whole(q, "offset", 0), whole(q, "limit", 60, 1, MAX_PAGE)
    pile, agenda, cap = ready_ones(d, pj), {}, whole(q, "agenda", 0, 0, 1000)
    if cap:  # phone layout: all accounts, day by day
        for j in day_list:
            l = sorted(({**p, "compte": c["identifiant"] or c["id"]} for c in rows_list for p in c["jours"].get(j, [])), key=lambda p: p["heure"])
            agenda[j] = {"n": len(l), "items": l[:cap]}
    return {"agenda": agenda, "debut": start_at.isoformat(), "jours": day_list, "aujourdhui": auj.isoformat(), "total": len(rows_list), "offset": offset, "limit": limit,
            "items": rows_list[offset:offset + limit], "a_sec": sum(l["a_sec"] for l in rows_list), "nb_prog": sum(l["nb_prog"] for l in rows_list),
            "prets": pile[:40], "nb_prets": len(pile), "facettes": {"projet": per_project},
            "projets": {p["id"]: {"nom": p["nom"], "couleur": p.get("couleur")} for p in d["projets"]}}


def project_sections(pid, d, with_scripts=None):
    """Tabs of a project page, according to what the project really has."""
    import media as media_files, catchup as catch_up  # noqa: E401
    existe = lambda f: os.path.exists(os.path.join(ROOT, pid, f))  # noqa: E731
    accounts_found = any(c.get("projet") == pid for c in d["comptes"])
    yes_value = {"calendrier": accounts_found, "contenus": any(c["projet"] == pid for c in d["contenus"]),
           "scripts": pid in (with_scripts if with_scripts is not None else {e["projet"] for e in text_list.catalog() if e["courant"]}),
           "idees": existe("idees-retenues.tsv"), "styles": bool(formats_mod.read_it(os.path.join(ROOT, pid)) or styles.read_it(pid)),
           "rattrapage": catch_up.available_flag(pid), "comptes": accounts_found,
           "musique": True, "lora": media_files.has_lora(pid)}
    out = [k for k, v in yes_value.items() if v]
    for name, after, shown in plugins.PROJECT_TABS:
        if shown(pid, d):
            names_list = list(yes_value)
            rank_no = sum(1 for k in out if k in names_list and names_list.index(k) <= names_list.index(after)) if after in names_list else len(out)
            out.insert(rank_no, name)
    return out


def projects(d, q):
    out = []
    with_scripts = {e["projet"] for e in text_list.catalog() if e["courant"]}
    cc, auj = hidden_set(d), date.today()
    for p in d["projets"]:
        cs = [c for c in d["contenus"] if c["projet"] == p["id"]]
        posts_list = [x for x in d["publications"] if x["projet"] == p["id"] and x["compte_id"] not in cc]
        my_accounts = [c for c in d["comptes"] if c["id"] in p.get("comptes", []) and c["id"] not in cc]
        current_ones = [c for c in my_accounts if c.get("projet") == p["id"]]
        status_list = {}
        for c in cs:
            status_list[c["statut"]] = status_list.get(c["statut"], 0) + 1
        out.append(dict(p, statuts=status_list, nb_contenus=len(cs),
                        vues=sum(x["vues"] or 0 for x in posts_list) or None,
                        # shares and saves of all its accounts (None: not read yet)
                        likes=sum(x.get("likes") or 0 for x in posts_list) if any(x.get("likes") is not None for x in posts_list) else None,
                        partages=sum(x.get("partages") or 0 for x in posts_list) if any(x.get("partages") is not None for x in posts_list) else None,
                        favoris=sum(x.get("favoris") or 0 for x in posts_list) if any(x.get("favoris") is not None for x in posts_list) else None,
                        releve=max((x["date_releve"] for x in posts_list if x["date_releve"]), default=None),
                        gain7=sum(gain_total(x.get("gains") or {}, auj, 0, 7) for x in posts_list if x["etat"] != "supprimée"),
                        gain7_prec=sum(gain_total(x.get("gains") or {}, auj, 7, 14) for x in posts_list if x["etat"] != "supprimée"),
                        nb_prog=sum(1 for x in posts_list if x["etat"] == "programmée"),
                        posts7=sum(1 for x in posts_list if x["etat"] not in ("programmée", "supprimée") and x["date_pub"] and 0 <= (auj - date.fromisoformat(x["date_pub"])).days < 7),
                        nb_comptes=len(current_ones), apercu_comptes=[{k: c.get(k) for k in ("id", "plateforme", "identifiant")} for c in current_ones[:6]],
                        comptes_passes=[c["id"] for c in my_accounts if c.get("projet") != p["id"]],
                        abonnes=sum(c["abonnes"] or 0 for c in current_ones) if current_ones else None,
                        sections=project_sections(p["id"], d, with_scripts)))
    order = {"actif": 0, "essais": 1, "en pause": 2, "arrêté": 3, "outil": 4, "erreur": 5}
    out.sort(key=lambda p: (order.get(p["statut"], 9), p["nom"].lower()))
    return {"items": out, "nb_masques": len(d.get("projets_masques") or [])}


def account_list(d, q):
    cc = hidden_set(d)
    rows_list = [light_account(c) for c in d["comptes"] if with_hidden(q) or c["id"] not in cc]
    auj, g7, g7p, pace, p14 = date.today(), {}, {}, {}, {}
    for p in d["publications"]:  # views gained in 7 days per account, and the 7 before
        if p["etat"] != "supprimée" and p.get("gains"):
            g7[p["compte_id"]] = g7.get(p["compte_id"], 0) + gain_total(p["gains"], auj, 0, 7)
            g7p[p["compte_id"]] = g7p.get(p["compte_id"], 0) + gain_total(p["gains"], auj, 7, 14)
        if p["etat"] != "supprimée" and p["date_pub"]:  # posts per day, from 6 days ago to 7 days ahead
            age = (auj - date.fromisoformat(p["date_pub"])).days
            if -7 <= age <= 6:
                pace.setdefault(p["compte_id"], [0] * 14)[6 - age] += 1
            if p["etat"] != "programmée" and 7 <= age < 14:
                p14[p["compte_id"]] = p14.get(p["compte_id"], 0) + 1
    end_value = {}
    for p in d["publications"]:  # last scheduled post of each account
        if p["etat"] == "programmée" and p["date_pub"] and p["date_pub"] >= auj.isoformat():
            end_value[p["compte_id"]] = max(end_value.get(p["compte_id"], ""), p["date_pub"])
    for c in rows_list:
        c["gain7"] = g7.get(c["id"], 0)
        c["gain7_prec"] = g7p.get(c["id"], 0)
        c["fin_prog"] = end_value.get(c["id"])
        c["rythme"] = pace.get(c["id"], [0] * 14)
        c["a_sec"] = run_dry(c, c["posts7"], p14.get(c["id"], 0), c["fin_prog"], auj)
    never = "0000"
    fac = {"alerte": lambda c: c.get("alertes") or ["aucune"],
           "plateforme": lambda c: c.get("plateforme", ""), "projet": lambda c: c.get("projet", ""),
           "statut": lambda c: c.get("statut", ""), "pays": lambda c: c.get("pays") or "", **plugins.ACCOUNT_FACETS}
    sorts = {"abonnes": (lambda c: c["abonnes"] if c["abonnes"] is not None else -1, True),
            "delta": (lambda c: (c["delta7"] or {}).get("valeur", -10**9), True),
            "gain": (lambda c: c["gain7"], True),
            # schedule ending soonest first
            "prog": (lambda c: c["fin_prog"] or "", False),
            "pub": (lambda c: c["derniere_pub"] or never, True),
            "releve": (lambda c: c["dernier_releve"] or never, False),
            "nom": (lambda c: (c.get("identifiant") or c["id"]).lower(), False)}
    PLATFORM_LABELS = {"tiktok": "TikTok", "youtube": "YouTube", "instagram": "Instagram"}
    # statuses are stored in French; only the group label is English
    STATUSES = {"actif": "Active", "en chauffe": "Warming up", "en pause": "Paused", "non recommandable": "Not recommended",
               "restreint": "Restricted", "banni": "Banned", "suspendu": "Suspended", "arrêté": "Stopped"}
    p_names = {p["id"]: p["nom"] for p in d["projets"]}
    grp = {"plateforme": {"cle": lambda c: PLATFORM_LABELS.get(c.get("plateforme"), c.get("plateforme") or "?")},
           "projet": {"cle": lambda c: p_names.get(c.get("projet"), c.get("projet") or "No project")},
           "pays": {"cle": lambda c: c.get("pays") or "Country not set"},
           "statut": {"cle": lambda c: STATUSES.get(c.get("statut"), (c.get("statut") or "?").capitalize())},
           "mail": {"cle": lambda c: c.get("mail") or "Email not set"},
           **{name: {"cle": fn} for name, fn in plugins.ACCOUNT_GROUPS.items()}}
    r = request_data(rows_list, q, fac, lambda c: " ".join(str(c.get(k) or "") for k in ("id", "identifiant", "nom", "alias", "projet", "note", "mail")),
                sorts, "abonnes", grp)
    r["projets"] = {p["id"]: {"nom": p["nom"], "couleur": p.get("couleur")} for p in d["projets"]}
    r["nb_masques"] = len(cc)
    return r


def mail_list(d, q):
    """Login address to the accounts using it (hidden ones included)."""
    group_by = {}
    for c in d["comptes"]:
        group_by.setdefault(c.get("mail") or "", []).append(light_account(c))
    groups = [{"mail": m, "domaine": m.split("@")[-1].lower() if m else "", "comptes": sorted(cs, key=lambda c: (c["plateforme"], (c.get("identifiant") or c["id"]).lower())),
                "a_changer": sum(1 for c in cs if c.get("mail_a_changer"))} for m, cs in group_by.items()]
    # expected domain first, then the most shared, unknown last
    groups.sort(key=lambda g: (g["mail"] == "", g["domaine"] != accounts_mod.MAIL_DOMAIN, -len(g["comptes"]), g["mail"]))
    return {"groupes": groups, "domaine_cible": accounts_mod.MAIL_DOMAIN, "total": len(d["comptes"]),
            "a_changer": sum(g["a_changer"] for g in groups),
            "projets": {p["id"]: {"nom": p["nom"], "couleur": p.get("couleur")} for p in d["projets"]}}


def one_account(d, q):
    i = p1(q, "id")
    c = next((x for x in d["comptes"] if x["id"] == i), None)
    if not c:
        return None
    titles = {(x["projet"], x["id"]): x for x in d["contenus"]}
    posts_list = []
    for p in d["publications"]:
        if p["compte_id"] == i:
            ct = titles.get((p["projet"], p["contenu"]))
            posts_list.append(dict(p, titre=ct["titre"] if ct else p["contenu"], rendu=bool(ct and ct.get("rendu"))))
    posts_list.sort(key=lambda p: (p["date_pub"] or "", p.get("heure_pub") or ""), reverse=True)
    alerts_list = [a for a in d["alertes"] if i in a.get("comptes", [])]
    ignored = [a for a in d["alertes_ignorees"] if i in a.get("comptes", [])]
    # on an account page, ignoring only removes this account's cases
    alerts_list, ignored = ([dict(a, faits=a.get("faits_par_compte", {}).get(i) or a["faits"]) for a in items_list] for items_list in (alerts_list, ignored))
    auj = date.today()  # same computation as the home page
    c = dict(c, gain7=sum(gain_total(p.get("gains") or {}, auj, 0, 7) for p in posts_list if p["etat"] != "supprimée"))
    return {"compte": c, "publications": posts_list, "lies": [], "alertes": alerts_list, "alertes_ignorees": ignored,
            "projets": {p["id"]: {"nom": p["nom"], "couleur": p.get("couleur")} for p in d["projets"]}}


def without_hidden(d, q):
    """Content seen without the hidden accounts."""
    cc = hidden_set(d)
    if with_hidden(q) or not cc:
        return d["contenus"]
    group_by = {}
    for p in d["publications"]:
        if p["compte_id"] not in cc:
            group_by.setdefault((p["projet"], p["contenu"]), []).append(p)
    out = []
    for c in d["contenus"]:
        my_items = group_by.get((c["projet"], c["id"]), [])
        out.append(dict(c, publications=[p["plateforme"] for p in my_items], comptes=sorted({p["compte_id"] for p in my_items if p["compte_id"]}),
                        vues=sum(p["vues"] or 0 for p in my_items) if any(p["vues"] is not None for p in my_items) else None))
    return out


def content_list(d, q):
    fac = {"projet": lambda c: c["projet"], "plateforme": lambda c: c["publications"] or [""],
           "type": lambda c: c["type"], "statut": lambda c: c["statut"], "compte": lambda c: c.get("comptes") or [""],
           "origine": lambda c: "importé" if c.get("importe") else "dépôt", "format_video": lambda c: c.get("format_video") or ""}
    recent = lambda c: c.get("date_pub") or c.get("date_rendu") or c.get("date") or ""  # noqa: E731
    sorts = {"recent": (recent, True), "vues": (lambda c: c["vues"] if c["vues"] is not None else -1, True),
            "cout": (lambda c: c["cout"] if c["cout"] is not None else -1, True), "titre": (lambda c: c["titre"].lower(), False)}
    cc, auj, g7 = hidden_set(d), date.today(), {}
    for p in d["publications"]:  # views gained in 7 days per content item
        if p.get("gains") and (with_hidden(q) or p["compte_id"] not in cc):
            k = (p["projet"], p["contenu"]); g7[k] = g7.get(k, 0) + gain_total(p["gains"], auj, 0, 7)
    rows_list = [dict(c, gain7=g7.get((c["projet"], c["id"]), 0)) for c in without_hidden(d, q)]
    sorts["gain"] = (lambda c: c["gain7"], True)
    r = request_data(rows_list, q, fac, lambda c: f"{c['titre']} {c['id']}", sorts, "recent")
    r["noms_formats"] = {f["id"]: f["nom_en"] or f["nom"] for p in d["projets"] for f in formats_mod.read_it(os.path.join(ROOT, p["id"]))}
    r["projets"] = {p["id"]: {"nom": p["nom"], "couleur": p.get("couleur")} for p in d["projets"]}
    r["noms_comptes"] = {c["id"]: c.get("identifiant") or c["id"] for c in d["comptes"]}
    return r


def publications(d, q):
    titles = {(x["projet"], x["id"]): x for x in d["contenus"]}
    rows_list, cc = [], hidden_set(d)
    hidden_count = sum(1 for p in d["publications"] if p["compte_id"] in cc)
    for p in d["publications"]:
        if p["compte_id"] in cc and not with_hidden(q):
            continue
        ct = titles.get((p["projet"], p["contenu"]))
        g = p.get("gains", {})
        rows_list.append({k: v for k, v in p.items() if k != "gains"} | dict(titre=ct["titre"] if ct else p["contenu"], rendu=bool(ct and ct.get("rendu")),
                           compte_id=p["compte_id"] or "", gain7=gain_total(g, date.today(), 0, 7) if g else None))
    fac = {"projet": lambda p: p["projet"], "plateforme": lambda p: p["plateforme"], "compte": lambda p: p["compte_id"],
           "etat": lambda p: p["etat"]}
    sorts = {"recent": (lambda p: (p["date_pub"] or "", p.get("heure_pub") or ""), True),
            "vues": (lambda p: p["vues"] if p["vues"] is not None else -1, True),
            "likes": (lambda p: p["likes"] if p["likes"] is not None else -1, True),
            "partages": (lambda p: p.get("partages") if p.get("partages") is not None else -1, True),
            "favoris": (lambda p: p.get("favoris") if p.get("favoris") is not None else -1, True),
            "releve": (lambda p: p["date_releve"] or "", False),
            "gain": (lambda p: p["gain7"] if p["gain7"] is not None else -1, True),
            # already online first, then scheduled ones
            "postes": (lambda p: (p["etat"] != "programmée", p["date_pub"] or "", p.get("heure_pub") or ""), True)}
    r = request_data(rows_list, q, fac, lambda p: f"{p['titre']} {p['contenu']} {p['compte']}", sorts, "postes")
    r["projets"] = {p["id"]: {"nom": p["nom"], "couleur": p.get("couleur")} for p in d["projets"]}
    r["noms_comptes"] = {c["id"]: c.get("identifiant") or c["id"] for c in d["comptes"]}
    r["masques"] = sorted(cc)
    r["nb_masquees"] = hidden_count
    return r


def one_content(d, q):
    pid, _, ident = p1(q, "c").partition(":")
    c = next((x for x in d["contenus"] if x["projet"] == pid and x["id"] == ident), None)
    if not c:
        return None
    posts_list = [p for p in d["publications"] if p["projet"] == pid and p["contenu"] == ident]
    scripts = [{"id": r["id"], "nom": r["nom"], "langue": r["langue"], "mots": r["mots"]} for r in text_list.row_list(d)
               if r["contenu"] and r["contenu"]["projet"] == pid and r["contenu"]["id"] == ident]
    return {"contenu": c, "publications": posts_list, "projet": next((p for p in d["projets"] if p["id"] == pid), {}),
            "noms_comptes": {x["id"]: x.get("identifiant") or x["id"] for x in d["comptes"]}, "scripts": scripts}


def formats_view(d, q):
    """Project page: each video format, its content and figures per account."""
    pid = p1(q, "projet")
    fs = formats_mod.summary(d, pid, min_age=whole(q, "age_min", 3, 0, 365))
    cc = hidden_set(d)
    for f in fs:
        f.pop("description", None)
        f["comptes"] = [c for c in f["comptes"] if c["compte"] not in cc]
    return {"formats": fs, "noms_comptes": {c["id"]: c.get("identifiant") or c["id"] for c in d["comptes"]}}


def script_list(d, q):
    """Scripts page: one script per line, newest first, full-text search and filters."""
    hidden_p = set(d.get("projets_masques") or [])
    rows_list = [r for r in text_list.row_list(d) if r["projet"] not in hidden_p]
    projects_found = {p["id"]: p for p in d["projets"]}
    facets = {"projet": lambda r: r["projet"], "langue": lambda r: r["langue"], "type": lambda r: r["format"],
                "alerte": lambda r: r["signalements"] or [NONE_VALUE]}
    sorts = {"recent": (lambda r: r["maj"], True), "mots": (lambda r: r["mots"], True), "titre": (lambda r: r["titre"].lower(), False),
            "duree": (lambda r: r["secondes"], True)}
    res = request_data(rows_list, q, facets, lambda r: r["titre"] + " " + r["_texte"] + " " + r["chemin"], sorts, "recent")
    words = [m for m in guides.strip_accents(p1(q, "q").strip()).split() if len(m) > 1]
    for r in res["items"]:
        r["extraits"] = (guides.excerpts(guides.flat(r["_voix"]), words, n=2) or guides.excerpts(guides.flat(r["_texte"]), words, n=2)) if words else []
    for r in rows_list:
        r.pop("_texte", None)
        r.pop("_voix", None)
    res["projets"] = {k: {"nom": v.get("nom") or k, "couleur": v.get("couleur", "")} for k, v in projects_found.items()}
    for k in {r["projet"] for r in rows_list} - set(res["projets"]):
        res["projets"][k] = {"nom": k, "couleur": ""}
    res["cout_1000"] = text_list.voice_cost()
    return res


def one_script(d, q):
    r = text_list.one(d, q)
    if r is not None:
        pj = next((p for p in d["projets"] if p["id"] == r["projet"]), {})
        r["projet_nom"], r["projet_couleur"] = pj.get("nom") or r["projet"], pj.get("couleur", "")
    return r


VIEWS = {"resume": resume_text, "projets": projects, "comptes": account_list, "compte": one_account, "mails": mail_list, "contenus": content_list,
        "publications": publications, "contenu": one_content}
VIEWS.update({"scripts": script_list, "script": one_script, "script-annexe": text_list.extra_file, "script-version": text_list.git_version})
VIEWS.update({"calendrier": calendar, "prochains": upcoming_view})
VIEWS.update({"styles": lambda d, q: styles.styles(d, q, visible_ones=visible(d))})  # art directions and formats (styles.py)
VIEWS.update({"formats": formats_view})  # figures per video format
VIEWS.update({"guides": guides.items_list, "guide": guides.one})
VIEWS.update({"reglages": settings_map})  # Settings reads everything; other views go through visible()


former_names.install(__name__)
