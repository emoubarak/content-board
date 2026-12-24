"""Accounts that are temporarily down (disabled by the platform, under review, not found).

State lives in comptes/hors-service.json (keep it out of git), never in comptes.tsv. While an account is listed there the
registry reports it as suspended, the page raises it as an alert, and posts scheduled during the outage are not counted as
published. Entry: {"<account id>": {"depuis": "DD/MM/YYYY HH:MM", "raison": "..."}}. A publisher or a checker of your own
can call `changer(account_id, entry_or_None)`.
"""
import json, os, time
from datetime import datetime

import config

RACINE = config.ROOT
ARRETES = {"arrêté", "banni", "suspendu", "en pause"}


def chemin(racine=RACINE):
    return os.path.join(racine, "comptes", "hors-service.json")


def lire(racine=RACINE):
    try:
        with open(chemin(racine), encoding="utf-8") as f:
            d = json.load(f)
        return d if isinstance(d, dict) else {}
    except (OSError, ValueError):
        return {}


def changer(cid, entree):
    """Set (dict) or clear (None) the entry of an account, under the registry lock."""
    from ledger import verrou
    with verrou():
        d = lire()
        ancien = d.pop(cid, None)
        if entree is None and ancien:   # the period is kept: posts planned during the outage do not turn into published ones
            d.setdefault("_arrets", {}).setdefault(cid, []).append([ancien["depuis"], time.strftime("%d/%m/%Y %H:%M")])
        if entree is not None:
            d[cid] = entree
        if entree is None and ancien is None:
            return None
        ecrire(d)
    return ancien


def ecrire(d):
    tmp = chemin() + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(d, f, ensure_ascii=False, indent=1)
    os.replace(tmp, chemin())


def appliquer(comptes, racine):
    """Called by the registry: an account that is down is shown as suspended (a status already stopped by hand is kept)."""
    d = lire(racine)
    for c in comptes:
        if c.get("id") in d and c.get("statut") not in ARRETES:
            c["hors_service"] = d[c["id"]].get("raison") or "down"
            c["hors_depuis"] = d[c["id"]].get("depuis") or ""
            c["statut"] = "suspendu"
        c["arrets"] = [(instant(a).isoformat(), instant(b).isoformat()) for a, b in d.get("_arrets", {}).get(c.get("id"), [])]
        if c.get("hors_depuis"):
            c["arrets"].append((instant(c["hors_depuis"]).isoformat(), datetime.max.isoformat()))


def instant(t):
    return datetime.strptime(t, "%d/%m/%Y %H:%M")


def pendant_arret(compte, quand):
    """A post planned at this time fell inside an outage of its account: it did not go out."""
    return any(a <= quand.isoformat() <= b for a, b in (compte or {}).get("arrets", []))


def marques(racine=RACINE):
    return {k: v for k, v in lire(racine).items() if not k.startswith("_")}
