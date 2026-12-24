#!/usr/bin/env python3
"""Instagram outage probe: an account is marked down when the Graph API says it does not exist (code 100, subcode 33)
AND its Facebook Page, readable, has no linked Instagram account any more. Anything else (token, network, 5xx) changes
nothing. It is marked back when the Page has a readable Instagram account with the same handle. Run by the Meta queue,
or `python3 board/meta_probe.py` from a timer. With BOARD_TICKETS and BOARD_GH_REPO an issue follows the outage."""
import os, re, sys, time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import config  # noqa: E402
from offline import STOPPED_SET, change_to, read_it, marks  # noqa: E402
import former_names  # noqa: E402

ROOT = config.ROOT


def probe(account, M):
    """("ok" | "hors" (down) | "bloque" (readable, but Page not linked or another handle) | "inconnu" (unknown),
    reason, current id) of an Instagram account."""
    key_name = M.KEYS[account["id"]][1]
    try:
        _s, ident, token_value = M.target(account["id"])
        env = M.read_env()
        page = M.get(env[f"META_FB_{key_name}_ID"], env[f"META_FB_{key_name}_TOKEN"], fields="name,instagram_business_account")
    except Exception as e:  # noqa: BLE001 (token, network: no conclusion)
        return "inconnu", str(e)[:200], None
    linked = (page.get("instagram_business_account") or {}).get("id")
    try:
        read_value = M.get(linked or ident, token_value, fields="username")
    except Exception as e:  # noqa: BLE001
        missing_one = getattr(e, "code", None) == 100 and getattr(e, "sous_code", None) == 33
        if missing_one and not linked and page.get("name"):
            return "hors", "Instagram account missing from the Meta API and from its Facebook Page (disabled, or unlinked)", None
        return "inconnu", str(e)[:200], None
    expected_one = (account.get("identifiant") or "").lstrip("@").lower()
    if not linked or (expected_one and (read_value.get("username") or "").lower() != expected_one):
        return "bloque", f"read as @{read_value.get('username')}, linked to the Page: {'yes' if linked else 'no'}", None
    return "ok", "", linked


def ticket(account, entry_item):
    """Number of the issue opened for a down account, or None when BOARD_TICKETS is off."""
    import autocommit as V
    if not (config.flag("BOARD_TICKETS") and V.GH_REPO):
        return None
    r = V.gh("issue", "create", "--repo", V.GH_REPO, "--label", "bug", "--title",
             f"Follow-up: account {account['id']} down since {entry_item['depuis']}", "--body",
             f"{entry_item['raison']}\n\nReadings, comments and posts skip this account; the others go on. It resumes by itself "
             "as soon as the API reads it again (Page linked, same handle).\n\n"
             "- [ ] Open the app and the platform's mail, complete the check or the appeal\n"
             "- [ ] Schedule again the posts planned during the outage")
    m = re.search(r"/issues/(\d+)", r.stdout or "")
    if r.returncode or not m:
        raise RuntimeError((r.stderr or "no issue number").strip()[-150:])
    return int(m.group(1))


def comment_on(serial_no, text_value):
    import autocommit as V
    if not (config.flag("BOARD_TICKETS") and V.GH_REPO):
        return
    r = V.gh("issue", "comment", str(serial_no), "--repo", V.GH_REPO, "--body", text_value)
    if r.returncode:
        raise RuntimeError((r.stderr or "").strip()[-150:])


def go_past():
    """Probe the Instagram accounts that are active or were marked automatically. Never raises."""
    try:
        _move_on()
    except Exception as e:  # noqa: BLE001
        print(f"Down accounts: check failed ({type(e).__name__}: {str(e)[:200]})")


def _move_on():
    import collect as collector
    import accounts as C
    import meta_api as M
    reg = C.Register(ROOT, collector.number)
    d = read_it()
    for c in reg.accounts_list:
        cid = c["id"]
        e = d.get(cid)
        if M.KEYS.get(cid, ("",))[0] != "ig" or C.hidden_flag(c) or (e and not e.get("auto")) or (not e and c.get("statut") in STOPPED_SET):
            continue
        state, reason, linked = probe(c, M)
        if state == "hors" and not e:
            e = {"depuis": time.strftime("%d/%m/%Y %H:%M"), "raison": reason, "auto": True, "ticket": None}
            e["statut"] = c.get("statut")
            former = change_to(cid, e)
            if former:   # another pass marked it meanwhile: its entry (and its issue) stays
                change_to(cid, former)
                continue
            print(f"{cid}: DOWN, skipped until it comes back ({reason})")
        elif state == "ok" and e:
            key_name = M.KEYS[cid][1]
            if M.read_env().get(f"META_IG_{key_name}_ID") != linked:
                M.write_env({f"META_IG_{key_name}_ID": linked})
            change_to(cid, None)
            print(f"{cid}: BACK, readings and posts resume")
            if e.get("ticket"):
                try:
                    comment_on(e["ticket"], f"{cid} read again by the API on {time.strftime('%d/%m/%Y %H:%M')}: readings and posts resume. "
                              "Left: schedule again the posts planned during the outage, then close.")
                except Exception as err:  # noqa: BLE001
                    print(f"ALERT: {cid} is back but ticket #{e['ticket']} could not be commented ({str(err)[:150]})")
            continue
        elif e:
            print(f"{cid}: still down since {e['depuis']}, skipped" + (f" (ticket #{e['ticket']})" if e.get("ticket") else "")
                  + (f": {reason}" if reason and state != "hors" else ""))
            if state == "bloque" and e.get("ticket") and e.get("bloque") != reason:   # said once: a manual step may be missing
                try:
                    comment_on(e["ticket"], f"{cid} can be read by the API but is not resumed: {reason}. Link Instagram to the Facebook "
                              "Page (Meta Business Suite), or fix the handle in the registry.")
                    e["bloque"] = reason
                    change_to(cid, e)
                except Exception as err:  # noqa: BLE001
                    print(f"ALERT: ticket #{e['ticket']} could not be commented ({str(err)[:150]})")
        if e and not e.get("ticket"):   # gh failed: the next pass tries again
            try:
                e["ticket"] = ticket(c, e)
                change_to(cid, e)
            except Exception as err:  # noqa: BLE001
                print(f"ALERT: no ticket yet for {cid} ({str(err)[:150]}), tried again at the next pass")


former_names.install(__name__)

if __name__ == "__main__":
    go_past()
    for cid, e in marks().items():
        print(f"{cid}: down since {e['depuis']} ({e['raison']})" + (f", issue #{e['ticket']}" if e.get("ticket") else ""))
