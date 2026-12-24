#!/usr/bin/env python3
"""Instagram outage probe: an account is marked down when the Graph API says it does not exist (code 100, subcode 33)
AND its Facebook Page, readable, has no linked Instagram account any more. Anything else (token, network, 5xx) changes
nothing. It is marked back when the Page has a readable Instagram account with the same handle. Run by the Meta queue,
or `python3 board/meta_probe.py` from a timer. With BOARD_TICKETS and BOARD_GH_REPO an issue follows the outage."""
import os, re, sys, time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import config  # noqa: E402
from offline import ARRETES, changer, lire, marques  # noqa: E402

RACINE = config.ROOT


def sonder(compte, M):
    """("ok" | "hors" (down) | "bloque" (readable, but Page not linked or another handle) | "inconnu" (unknown),
    reason, current id) of an Instagram account."""
    cle = M.CLES[compte["id"]][1]
    try:
        _s, ident, jeton = M.cible(compte["id"])
        env = M.lire_env()
        page = M.get(env[f"META_FB_{cle}_ID"], env[f"META_FB_{cle}_TOKEN"], fields="name,instagram_business_account")
    except Exception as e:  # noqa: BLE001 (token, network: no conclusion)
        return "inconnu", str(e)[:200], None
    relie = (page.get("instagram_business_account") or {}).get("id")
    try:
        lu = M.get(relie or ident, jeton, fields="username")
    except Exception as e:  # noqa: BLE001
        absent = getattr(e, "code", None) == 100 and getattr(e, "sous_code", None) == 33
        if absent and not relie and page.get("name"):
            return "hors", "Instagram account missing from the Meta API and from its Facebook Page (disabled, or unlinked)", None
        return "inconnu", str(e)[:200], None
    attendu = (compte.get("identifiant") or "").lstrip("@").lower()
    if not relie or (attendu and (lu.get("username") or "").lower() != attendu):
        return "bloque", f"read as @{lu.get('username')}, linked to the Page: {'yes' if relie else 'no'}", None
    return "ok", "", relie


def ticket(compte, entree):
    """Number of the issue opened for a down account, or None when BOARD_TICKETS is off."""
    import autocommit as V
    if not (config.flag("BOARD_TICKETS") and V.DEPOT_GH):
        return None
    r = V.gh("issue", "create", "--repo", V.DEPOT_GH, "--label", "bug", "--title",
             f"Follow-up: account {compte['id']} down since {entree['depuis']}", "--body",
             f"{entree['raison']}\n\nReadings, comments and posts skip this account; the others go on. It resumes by itself "
             "as soon as the API reads it again (Page linked, same handle).\n\n"
             "- [ ] Open the app and the platform's mail, complete the check or the appeal\n"
             "- [ ] Schedule again the posts planned during the outage")
    m = re.search(r"/issues/(\d+)", r.stdout or "")
    if r.returncode or not m:
        raise RuntimeError((r.stderr or "no issue number").strip()[-150:])
    return int(m.group(1))


def commenter(numero, texte):
    import autocommit as V
    if not (config.flag("BOARD_TICKETS") and V.DEPOT_GH):
        return
    r = V.gh("issue", "comment", str(numero), "--repo", V.DEPOT_GH, "--body", texte)
    if r.returncode:
        raise RuntimeError((r.stderr or "").strip()[-150:])


def passer():
    """Probe the Instagram accounts that are active or were marked automatically. Never raises."""
    try:
        _passer()
    except Exception as e:  # noqa: BLE001
        print(f"Down accounts: check failed ({type(e).__name__}: {str(e)[:200]})")


def _passer():
    import collect as collecte
    import accounts as C
    import meta_api as M
    reg = C.Registre(RACINE, collecte.nombre)
    d = lire()
    for c in reg.comptes:
        cid = c["id"]
        e = d.get(cid)
        if M.CLES.get(cid, ("",))[0] != "ig" or C.masque(c) or (e and not e.get("auto")) or (not e and c.get("statut") in ARRETES):
            continue
        etat, raison, relie = sonder(c, M)
        if etat == "hors" and not e:
            e = {"depuis": time.strftime("%d/%m/%Y %H:%M"), "raison": raison, "auto": True, "ticket": None}
            e["statut"] = c.get("statut")
            ancien = changer(cid, e)
            if ancien:   # another pass marked it meanwhile: its entry (and its issue) stays
                changer(cid, ancien)
                continue
            print(f"{cid}: DOWN, skipped until it comes back ({raison})")
        elif etat == "ok" and e:
            cle = M.CLES[cid][1]
            if M.lire_env().get(f"META_IG_{cle}_ID") != relie:
                M.ecrire_env({f"META_IG_{cle}_ID": relie})
            changer(cid, None)
            print(f"{cid}: BACK, readings and posts resume")
            if e.get("ticket"):
                try:
                    commenter(e["ticket"], f"{cid} read again by the API on {time.strftime('%d/%m/%Y %H:%M')}: readings and posts resume. "
                              "Left: schedule again the posts planned during the outage, then close.")
                except Exception as err:  # noqa: BLE001
                    print(f"ALERT: {cid} is back but ticket #{e['ticket']} could not be commented ({str(err)[:150]})")
            continue
        elif e:
            print(f"{cid}: still down since {e['depuis']}, skipped" + (f" (ticket #{e['ticket']})" if e.get("ticket") else "")
                  + (f": {raison}" if raison and etat != "hors" else ""))
            if etat == "bloque" and e.get("ticket") and e.get("bloque") != raison:   # said once: a manual step may be missing
                try:
                    commenter(e["ticket"], f"{cid} can be read by the API but is not resumed: {raison}. Link Instagram to the Facebook "
                              "Page (Meta Business Suite), or fix the handle in the registry.")
                    e["bloque"] = raison
                    changer(cid, e)
                except Exception as err:  # noqa: BLE001
                    print(f"ALERT: ticket #{e['ticket']} could not be commented ({str(err)[:150]})")
        if e and not e.get("ticket"):   # gh failed: the next pass tries again
            try:
                e["ticket"] = ticket(c, e)
                changer(cid, e)
            except Exception as err:  # noqa: BLE001
                print(f"ALERT: no ticket yet for {cid} ({str(err)[:150]}), tried again at the next pass")


if __name__ == "__main__":
    passer()
    for cid, e in marques().items():
        print(f"{cid}: down since {e['depuis']} ({e['raison']})" + (f", issue #{e['ticket']}" if e.get("ticket") else ""))
