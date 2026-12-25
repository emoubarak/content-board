#!/usr/bin/env python3
"""Accounts that are temporarily down (disabled by the platform, under review, not found).

State lives in comptes/hors-service.json (keep it out of git), never in comptes.tsv. While an account is listed there the
registry reports it as suspended, the page raises it as an alert, and posts scheduled during the outage are not counted as
published. Entry: {"<account id>": {"depuis": "DD/MM/YYYY HH:MM", "raison": "..."}}. A publisher or a checker of your own
can call `changer(account_id, entry_or_None)`.

Instagram is detected and restored by itself (meta_probe.py). The other platforms are marked by hand:

    python3 board/offline.py status
    python3 board/offline.py check                               # probe the Instagram accounts now
    python3 board/offline.py mark <account> --reason "..." [--ticket N] [--auto]
    python3 board/offline.py restore <account>
"""
import json, os, sys, time
from datetime import datetime

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import config  # noqa: E402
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


def main(argv=None):
    import argparse
    import cli
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    s = ap.add_subparsers(dest="cmd", required=True)
    s.add_parser("status")
    s.add_parser("check")
    m = s.add_parser("mark")
    m.add_argument("account")
    m.add_argument("--reason", required=True)
    m.add_argument("--ticket", type=int)
    m.add_argument("--auto", action="store_true", help="let the probe detect the return (Instagram only)")
    r = s.add_parser("restore")
    r.add_argument("account")
    a = ap.parse_args(cli.translate(argv, {"--raison": "--reason"},
                                    {"etat": "status", "verifier": "check", "marquer": "mark", "retablir": "restore"}))
    if a.cmd == "check":
        import meta_probe
        meta_probe.go_past()
    if a.cmd in ("status", "check"):
        for cid, e in marks().items():
            print(f"{cid}: down since {e['depuis']} ({e['raison']})" + (f", issue #{e['ticket']}" if e.get("ticket") else ""))
        return
    import accounts
    import collect
    account = accounts.Register(ROOT, collect.number).per_id.get(a.account)
    if not account:
        sys.exit(f"Unknown account: {a.account}")
    if a.cmd == "mark":
        if a.account in read_it() or account.get("statut") in STOPPED_SET:
            sys.exit(f"{a.account} is already down or stopped.")
        change_to(a.account, {"depuis": time.strftime("%d/%m/%Y %H:%M"), "raison": a.reason, "auto": a.auto,
                              "ticket": a.ticket, "statut": account.get("statut")})
    elif change_to(a.account, None) is None:
        sys.exit(f"{a.account} was not marked down.")


former_names.install(__name__)

if __name__ == "__main__":
    main()
