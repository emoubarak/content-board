"""Accounts that are temporarily down (disabled by the platform, under review, not found).

State lives in comptes/hors-service.json (keep it out of git), never in comptes.tsv. While an account is listed there the
registry reports it as suspended, the page raises it as an alert, and posts scheduled during the outage are not counted as
published. Entry: {"<account id>": {"depuis": "DD/MM/YYYY HH:MM", "raison": "..."}}. A publisher or a checker of your own
can call `changer(account_id, entry_or_None)`.
"""
import json, os, time
from datetime import datetime

import config
import former_names  # noqa: E402

ROOT = config.ROOT
STOPPED_SET = {"arrêté", "banni", "suspendu", "en pause"}


def file_path(root_dir=ROOT):
    return os.path.join(root_dir, "comptes", "hors-service.json")


def read_it(root_dir=ROOT):
    try:
        with open(file_path(root_dir), encoding="utf-8") as f:
            d = json.load(f)
        return d if isinstance(d, dict) else {}
    except (OSError, ValueError):
        return {}


def change_to(cid, entry_item):
    """Set (dict) or clear (None) the entry of an account, under the registry lock."""
    from ledger import lock_path
    with lock_path():
        d = read_it()
        former = d.pop(cid, None)
        if entry_item is None and former:   # the period is kept: posts planned during the outage do not turn into published ones
            d.setdefault("_arrets", {}).setdefault(cid, []).append([former["depuis"], time.strftime("%d/%m/%Y %H:%M")])
        if entry_item is not None:
            d[cid] = entry_item
        if entry_item is None and former is None:
            return None
        write(d)
    return former


def write(d):
    tmp = file_path() + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(d, f, ensure_ascii=False, indent=1)
    os.replace(tmp, file_path())


def apply_change(accounts_list, root_dir):
    """Called by the registry: an account that is down is shown as suspended (a status already stopped by hand is kept)."""
    d = read_it(root_dir)
    for c in accounts_list:
        if c.get("id") in d and c.get("statut") not in STOPPED_SET:
            c["hors_service"] = d[c["id"]].get("raison") or "down"
            c["hors_depuis"] = d[c["id"]].get("depuis") or ""
            c["statut"] = "suspendu"
        c["arrets"] = [(instant(a).isoformat(), instant(b).isoformat()) for a, b in d.get("_arrets", {}).get(c.get("id"), [])]
        if c.get("hors_depuis"):
            c["arrets"].append((instant(c["hors_depuis"]).isoformat(), datetime.max.isoformat()))


def instant(t):
    return datetime.strptime(t, "%d/%m/%Y %H:%M")


def during_stop(account, when_at):
    """A post planned at this time fell inside an outage of its account: it did not go out."""
    return any(a <= when_at.isoformat() <= b for a, b in (account or {}).get("arrets", []))


def marks(root_dir=ROOT):
    return {k: v for k, v in read_it(root_dir).items() if not k.startswith("_")}


former_names.install(__name__)
