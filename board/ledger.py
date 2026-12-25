#!/usr/bin/env python3
"""Write into the registries of the board without editing the TSV files by hand. Commands (run with --help):
reading, publication, new-account, edit-account, unschedule, content, import-accounts, import-content, alert,
project-comments, project-hidden, style-test, check, commit. See docs/data.md.

Lines are never edited: each reading adds a dated line and the latest wins. No secret belongs in these files."""
import argparse, contextlib, csv, fcntl, json, os, re, shutil, sys
from datetime import date

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import cli
import config
import plugins
import collect as collector  # noqa: E402
import offline as out_of_service  # noqa: E402
import accounts as C  # noqa: E402
import storage  # noqa: E402
import former_names  # noqa: E402

ROOT = collector.ROOT
POST_COLS = ["contenu", "plateforme", "compte", "url", "date_pub", "etat", "vues", "likes", "commentaires", "favoris",
            "partages", "abonnes", "date_releve", "source", "note"]


SEPARATORS = re.compile(r"[\t\n\r\x0b\x0c\x1c\x1d\x1e\x85\u2028\u2029]+")


@contextlib.contextmanager
def lock_path():
    """One writer at a time on the registries."""
    os.makedirs(os.path.join(ROOT, "comptes"), exist_ok=True)
    with open(os.path.join(ROOT, "comptes", ".verrou"), "w") as f:
        fcntl.flock(f, fcntl.LOCK_EX)
        try:
            yield
        finally:
            fcntl.flock(f, fcntl.LOCK_UN)


def clean_one(v):
    return SEPARATORS.sub(" ", "" if v is None else str(v)).strip()


def add(file_path, columns, row, lock_it=True):
    """Append a line following the header of the file (columns by name, never by position)."""
    with (lock_path() if lock_it else contextlib.nullcontext()):
        fresh_one = not os.path.exists(file_path) or os.path.getsize(file_path) == 0
        header, end_ok = storage.stored(columns), True
        if not fresh_one:
            with open(file_path, encoding="utf-8-sig", newline="") as f:
                header = next(csv.reader(f, delimiter="\t", quoting=csv.QUOTE_NONE), header)
            missing_list = [k for k, v in row.items() if clean_one(v) and k not in storage.internal(header)]
            if missing_list:
                sys.exit(f"{os.path.relpath(file_path, ROOT)} has no column {', '.join(missing_list)}: add it to the "
                         "header before writing (nothing was written).")
            with open(file_path, "rb") as f:
                f.seek(-1, 2)
                end_ok = f.read(1) == b"\n"
        os.makedirs(os.path.dirname(file_path), exist_ok=True)
        with open(file_path, "a", encoding="utf-8", newline="") as f:
            if not end_ok:
                f.write("\n")
            if fresh_one:
                f.write(tsv_row(header))
            f.write(tsv_row([clean_one(row.get(c)) for c in storage.internal(header)]))


def fill_in(file_path, key_name, field_list):
    """Update in place the latest posting of (content, platform, account). False if no line matches."""
    with lock_path():
        if not os.path.exists(file_path):
            return False
        with open(file_path, encoding="utf-8-sig", newline="") as f:
            rows_list = f.read().split("\n")
        header = storage.internal(rows_list[0].split("\t"))
        if any(k not in header for k in ("contenu", "plateforme", "compte")) or any(
                clean_one(v) and k not in header for k, v in field_list.items()):
            return False
        pos = [header.index(k) for k in ("contenu", "plateforme", "compte")]
        found = None
        pub = [header.index(k) for k in ("url", "date_pub") if k in header]
        for i, l in enumerate(rows_list[1:], 1):
            v = l.split("\t")
            if len(v) >= len(header) and tuple(v[j] for j in pos) == tuple(key_name) and any(v[j] for j in pub):
                found = i  # the posting (URL or date), not a line of figures
        if found is None:
            return False
        v = rows_list[found].split("\t")
        for k, x in field_list.items():
            if clean_one(x) and (k == "etat" or not v[header.index(k)]):  # the origin already noted is kept
                v[header.index(k)] = clean_one(x)
        rows_list[found] = "\t".join(v)
        with open(file_path, "w", encoding="utf-8", newline="") as f:
            f.write("\n".join(rows_list))
        return True


def tsv_row(values_list):
    """One raw TSV line."""
    return "\t".join(values_list) + "\n"


def register():
    return C.Register(ROOT, collector.number)


def find_account(reg, name_value, platform=""):
    ids = reg.candidates(platform or "", name_value)
    if len(ids) == 1:
        return reg.per_id[ids[0]]
    if len(ids) > 1:
        sys.exit(f"\"{name_value}\" matches several accounts: " + ", ".join(f"{i} ({reg.per_id[i]['plateforme']})" for i in ids)
                 + ". Give the account id or --platform.")
    sys.exit(f"Unknown account: \"{name_value}\"{f' on {platform}' if platform else ''}. Known accounts: "
             + ", ".join(f"{c['id']} ({c['identifiant']})" for c in reg.accounts_list[:20])
             + (" …" if len(reg.accounts_list) > 20 else "") + "\nTo add one: ledger.py new-account …")


def date_ok(d, with_time=False):
    if not d:
        return d
    day_value, time_of_day = collector.date_time(d)
    expected_one = day_value + (f" {time_of_day}" if time_of_day else "")
    if not day_value or (" " in d.strip() and not with_time) or (" " in d.strip() and not time_of_day) or d.strip() != expected_one:
        sys.exit(f"Invalid date: \"{d}\" (expected a real date, YYYY-MM-DD{' [HH:MM]' if with_time else ''})")
    return expected_one


def taken(reg, platform, identifier, except_items=None):
    """Is the handle already the current or a former handle of another account on the platform?"""
    k = C.key_name(identifier)
    return sorted(i for niv in (0, 2) for i in reg.niveaux[niv].get(k, {}).get(platform, set()) if i != except_items)


def cmd_reading(a):
    reg = register()
    c = find_account(reg, a.compte, a.plateforme or "")
    if all(v is None for v in (a.abonnes, a.likes, a.vues_28j, a.posts)) and not a.sante:
        sys.exit("Nothing to record: give at least --followers, --likes, --views-28d, --posts or --health.")
    row = {"date": date_ok(a.date, True) or date.today().isoformat(), "compte": c["id"], "abonnes": a.abonnes, "likes": a.likes,
             "vues_28j": a.vues_28j, "nb_posts": a.posts, "sante": a.sante or "", "source": a.source, "note": a.note or ""}
    add(os.path.join(ROOT, "comptes", "releves.tsv"), C.READING_COLS, row)
    print(f"Reading added: {c['id']} ({c['identifiant']}) on {row['date']}")


def cmd_post(a):
    project_dir = os.path.join(ROOT, a.projet)
    if not os.path.exists(os.path.join(project_dir, "projet.json")):
        sys.exit(f"Unknown project: {a.projet}")
    reg = register()
    c = find_account(reg, a.compte, a.plateforme or "")
    sheet = storage.keys(collector.read_json(os.path.join(project_dir, "projet.json")) or {})
    known_ones = {x["id"] for x in collector.content_list(a.projet, project_dir, sheet)}
    if a.contenu not in known_ones:
        sys.exit(f"Unknown content in {a.projet}: \"{a.contenu}\". Examples: " + ", ".join(sorted(known_ones)[:8]))
    if not any(r.get("fichier") == "publications.tsv" for r in sheet.get("registres", [])):
        sheet.setdefault("registres", []).append({"fichier": "publications.tsv"})
        if storage.is_english_project(collector.read_json(os.path.join(project_dir, "projet.json"))):
            sheet = storage.english_keys(sheet)
        with open(os.path.join(project_dir, "projet.json"), "w", encoding="utf-8") as f:
            json.dump(sheet, f, ensure_ascii=False, indent=2)
            f.write("\n")
    # stable account id: a handle change never splits a post in two
    row = {"contenu": a.contenu, "plateforme": c["plateforme"], "compte": c["id"], "url": a.url or "",
             "date_pub": date_ok(a.date_pub, True) or "", "etat": a.etat or "", "vues": a.vues, "likes": a.likes,
             "commentaires": a.commentaires, "favoris": a.favoris, "partages": a.partages, "abonnes": a.abonnes,
             "date_releve": date_ok(a.date_releve) or (date.today().isoformat() if any(
                 getattr(a, k) is not None for k in ("vues", "likes", "commentaires", "favoris", "partages", "abonnes")) else ""),
             "source": a.source, "note": a.note or ""}
    state_only = a.etat and not (a.url or a.date_pub or row["date_releve"])
    if state_only and fill_in(os.path.join(project_dir, "publications.tsv"), (a.contenu, c["plateforme"], c["id"]),
                               {"etat": a.etat, "source": a.source, "note": a.note}):
        print(f"Publication updated: {a.projet}/{a.contenu} on {c['identifiant']} ({c['plateforme']}) -> {a.etat}")
        if a.etat in ("publiée", "programmée") and not os.environ.get("RELEVE_SANS_TICKETS"):
            content_tickets(a.contenu, a.etat, "", "", c["identifiant"])
        return
    add(os.path.join(project_dir, "publications.tsv"), POST_COLS, row)
    print(f"Publication added: {a.projet}/{a.contenu} on {c['identifiant']} ({c['plateforme']})")
    if (a.etat or "") in ("publiée", "programmée") and not os.environ.get("RELEVE_SANS_TICKETS"):
        content_tickets(a.contenu, a.etat, a.url or "", row["date_pub"], c["identifiant"])


OPEN_CELL = re.compile(r"^\s*- \[ \] (.+)$", re.M)


def content_tickets(content_item, state, url, date_pub, account):
    """Optional (BOARD_TICKETS): publishing a content item closes its follow-up issues with `gh` and comments on the others."""
    if not config.flag("BOARD_TICKETS"):
        return
    import subprocess
    # named repository first: a content folder without a remote has none for gh to guess
    repo = ["--repo", config.get("BOARD_GH_REPO")] if config.get("BOARD_GH_REPO") else []
    try:
        r = subprocess.run(["gh", "issue", "list", *repo, "--state", "open", "--search", f'"{content_item}"', "--limit", "30",
                            "--json", "number,title,body,labels"], cwd=ROOT, capture_output=True, text=True, timeout=60)
        tickets = json.loads(r.stdout or "[]") if r.returncode == 0 else None
    except (OSError, ValueError, subprocess.SubprocessError):
        tickets = None
    if tickets is None:
        print(f"ALERT: open tickets about {content_item} could not be read (gh): check them by hand")
        return
    what = f"{'Published' if state == 'publiée' else 'Scheduled'} on {date_pub or '?'} on {account}" + (f" : {url}" if url else "")
    for t in tickets:
        if content_item not in (t.get("title", "") + "\n" + (t.get("body") or "")):
            continue
        rest_of = OPEN_CELL.findall(t.get("body") or "")
        # a follow-up with open boxes also tracks other items: comment, do not close
        # a bug report that quotes the content as an example stays open
        bug = any(l.get("name") == "bug" for l in t.get("labels") or [])
        tracking = t["title"].lower().startswith(("follow-up", "suivi")) and not rest_of and not bug
        body = (f"{what}.\n\n" + ("This follow-up is closed by the publication (`ledger.py publication`)." if tracking
                 else "This issue mentions this content: close it if it is no longer needed.")
                 + ("\n\nBoxes still open at publication time:\n" + "\n".join(f"- {x}" for x in rest_of) if rest_of else ""))
        cmd = (["gh", "issue", "close", str(t["number"]), *repo, "--reason", "completed", "--comment", body] if tracking
               else ["gh", "issue", "comment", str(t["number"]), *repo, "--body", body])
        ok = subprocess.run(cmd, cwd=ROOT, capture_output=True, text=True, timeout=60).returncode == 0
        print(f"Ticket #{t['number']} ({t['title'][:60]}) : {'closed' if tracking else 'commented'}" + ("" if ok else ": FAILED, do it by hand"))


def cmd_new_account(a):
    reg = register()
    if taken(reg, a.plateforme, a.identifiant):
        sys.exit(f"{a.identifiant} is already taken on {a.plateforme} (current or former handle): {', '.join(taken(reg, a.plateforme, a.identifiant))}")
    prefix_text = {"tiktok": "tt", "youtube": "yt", "instagram": "ig", "facebook": "fb", "x": "x"}.get(a.plateforme, a.plateforme[:2])
    base = f"{prefix_text}-" + re.sub(r"[^a-z0-9]+", "-", a.identifiant.lstrip("@").lower()).strip("-")
    ident, n = base, 2
    while ident in reg.per_id:
        ident, n = f"{base}-{n}", n + 1
    row = {"id": ident, "plateforme": a.plateforme, "identifiant": a.identifiant, "nom": a.nom or "", "alias": "",
             "projet": a.projet, "pays": a.pays or "", "langue": a.langue or "", "statut": a.statut,
             "cree_le": date_ok(a.cree_le) or "", "profil_agents": a.profil_agents or "", "appareil": a.appareil or "",
             "groupe": a.groupe or "", "monetisation": a.monetisation or "", "url": a.url or "", "note": a.note or ""}
    with lock_path():  # the free id is picked under the lock
        reg = register()
        ident, n = base, 2
        while ident in reg.per_id:
            ident, n = f"{base}-{n}", n + 1
        row["id"] = ident
        add(os.path.join(ROOT, "comptes", "comptes.tsv"), C.ACCOUNT_COLS, row, lock_it=False)
    print(f"Account added: {ident}")


ACCOUNT_STATUS_LIST = ["en chauffe", "actif", "en pause", "non recommandable", "restreint", "banni", "suspendu", "arrêté"]


def cmd_import_accounts(a):
    """Add several accounts at once from a TSV with a header: plateforme, identifiant, projet are required. All or nothing."""
    rows_list = C.read_tsv(a.fichier)
    if not rows_list:
        sys.exit(f"No line read from {a.fichier} (TSV with a header line).")
    projects = {os.path.basename(os.path.dirname(f)) for f in collector.glob.glob(os.path.join(ROOT, "*", "projet.json"))}
    plugins.load()
    allowed_ones = {"plateforme", "identifiant", "projet", "nom", "pays", "langue", "statut", "cree_le", "profil_agents", "appareil",
                "groupe", "monetisation", "url", "note"}
    unknown_names = sorted({k for r in rows_list for k in r if k and k not in allowed_ones})
    if unknown_names:
        sys.exit(f"Unknown column(s): {', '.join(unknown_names)} (allowed: {', '.join(sorted(allowed_ones))})")
    with lock_path():
        reg = register()
        seen, fresh_ones, issues_list = set(), [], []
        for k, r in enumerate(rows_list, start=2):
            r = {x: (v or "").strip() for x, v in r.items() if x}
            pf, ident = r.get("plateforme", "").lower(), r.get("identifiant", "")
            if not pf or not ident or not r.get("projet"):
                issues_list.append(f"line {k}: plateforme, identifiant and projet are required"); continue
            if r["projet"] not in projects:
                issues_list.append(f"line {k}: unknown project '{r['projet']}'"); continue
            if pf not in collector.PLATFORMS:
                issues_list.append(f"line {k}: unknown platform '{pf}' (known: {', '.join(collector.PLATFORMS)})"); continue
            status = r.get("statut") or "en chauffe"
            if status not in ACCOUNT_STATUS_LIST:
                issues_list.append(f"line {k}: status '{status}' (expected: {', '.join(ACCOUNT_STATUS_LIST)})"); continue
            problem = next(filter(None, (check(r) for check in plugins.IMPORT_CHECKS)), None)
            if problem:
                issues_list.append(f"line {k}: {problem}"); continue
            if taken(reg, pf, ident) or (pf, C.key_name(ident)) in seen:
                issues_list.append(f"line {k}: {ident} already exists on {pf}"); continue
            seen.add((pf, C.key_name(ident)))
            prefix_text = {"tiktok": "tt", "youtube": "yt", "instagram": "ig", "facebook": "fb", "x": "x"}.get(pf, pf[:2])
            base = f"{prefix_text}-" + re.sub(r"[^a-z0-9]+", "-", ident.lstrip("@").lower()).strip("-")
            ident_id, n = base, 2
            while ident_id in reg.per_id or ident_id in {x["id"] for x in fresh_ones}:
                ident_id, n = f"{base}-{n}", n + 1
            fresh_ones.append({"id": ident_id, "plateforme": pf, "identifiant": ident, "nom": r.get("nom", ""), "alias": "",
                          "projet": r["projet"], "pays": r.get("pays", "").upper(), "langue": r.get("langue", ""),
                          "statut": status, "cree_le": date_ok(r.get("cree_le")) or "" if r.get("cree_le") else "",
                          "profil_agents": r.get("profil_agents", ""), "appareil": r.get("appareil", ""), "groupe": r.get("groupe", ""),
                          "monetisation": r.get("monetisation", ""), "url": r.get("url", ""), "note": r.get("note", "")})
        if issues_list:
            sys.exit("Nothing written:\n- " + "\n- ".join(issues_list))
        if a.essai:
            print(f"Dry run: {len(fresh_ones)} account(s) would be added: " + ", ".join(x["id"] for x in fresh_ones))
            return
        for x in fresh_ones:
            add(os.path.join(ROOT, "comptes", "comptes.tsv"), C.ACCOUNT_COLS, x, lock_it=False)
    print(f"{len(fresh_ones)} account(s) added: " + ", ".join(x["id"] for x in fresh_ones))


def cmd_edit_account(a):
    with lock_path():
        reg = register()
        c = find_account(reg, a.compte, a.plateforme or "")
        if a.identifiant and taken(reg, c["plateforme"], a.identifiant, except_items=c["id"]):
            sys.exit(f"{a.identifiant} is already taken on {c['plateforme']}: {', '.join(taken(reg, c['plateforme'], a.identifiant, except_items=c['id']))}")
        file_path = os.path.join(ROOT, "comptes", "comptes.tsv")
        rows_list = C.read_tsv(file_path)
        with open(file_path, encoding="utf-8-sig", newline="") as f:
            text_value = f.read()
        raw_value = [x.strip() for x in text_value.split("\n", 1)[0].rstrip("\r").split("\t")]
        file_language, header = storage.language(raw_value), storage.internal(raw_value)
        n_rows = sum(1 for l in text_value.split("\n")[1:] if l.strip())
        if n_rows != len(rows_list):  # doubtful read: rewriting would lose accounts
            sys.exit(f"comptes.tsv: {n_rows} lines in the file but {len(rows_list)} accounts read; nothing was rewritten.")
        field_list = {k: getattr(a, k) for k in ("identifiant", "nom", "statut", "projet", "pays", "langue", "profil_agents",
                                            "appareil", "groupe", "monetisation", "url", "note") if getattr(a, k) is not None}
        if a.lien_bio is not None:
            field_list["lien_bio"] = a.lien_bio.strip()
        if a.masque is not None:
            field_list["masque"] = "oui" if a.masque == "oui" else ""
        if a.commentaires is not None:
            field_list["commentaires"] = "non" if a.commentaires == "non" else ""
        if not field_list:
            sys.exit("Nothing to change.")
        hs = out_of_service.read_it().get(c["id"])
        if hs and field_list.get("statut") == "suspendu":   # the page's Undo sends back the derived status: never written
            field_list["statut"] = hs.get("statut") or "actif"
        if field_list.get("projet") and not os.path.exists(os.path.join(ROOT, field_list["projet"], "projet.json")):
            sys.exit(f"Unknown project: {field_list['projet']}")
        # a column missing from the header is added, else the value would be lost
        header += [k for k in field_list if k not in header]
        for l in rows_list:
            if l.get("id") != c["id"]:
                continue
            alias = [x for x in (l.get("alias") or "").split(";") if x.strip()]
            for k in ("identifiant", "nom"):
                if k in field_list and l.get(k) and l[k] != field_list[k] and l[k] not in alias and not a.sans_alias:
                    alias.append(l[k])
            new_ones = {C.key_name(field_list[k]) for k in ("identifiant", "nom") if field_list.get(k)}
            alias = [x for x in alias if C.key_name(x) not in new_ones]   # the current name is not a former one
            l.update(field_list)
            l["alias"] = ";".join(alias)
        tmp = file_path + ".tmp"
        with open(tmp, "w", encoding="utf-8", newline="") as f:
            f.write(tsv_row(storage.stored(header, file_language)))
            for l in rows_list:
                f.write(tsv_row([clean_one(l.get(k, "")) for k in header]))
        os.replace(tmp, file_path)
        # a new status is a new episode: ignored sanction alerts
        # of this account are restored
        if field_list.get("statut") and field_list["statut"] != c.get("statut"):
            ign = C.read_ignored(ROOT)
            to_restore = [("probleme", f) for f in ign.get("probleme", set()) if f.startswith(c["id"] + "|")] + \
                         [("cascade", f) for f in ign.get("cascade", set()) if f"={c['id']}:" in f or f",{c['id']}:" in f]
            for rule_item, f in sorted(to_restore):
                add(os.path.join(ROOT, "comptes", "alertes-ignorees.tsv"), C.IGNORED_COLS,
                        {"date": date.today().isoformat(), "regle": rule_item, "fait": f, "action": "rétablir",
                         "source": f"status of {c['id']} changed"}, lock_it=False)
        print(f"Account changed: {c['id']} ({', '.join(f'{k} = {v}' for k, v in field_list.items())})")
    if field_list.get("statut") == "arrêté" and c.get("statut") != "arrêté":
        unschedule_all(c["id"], "ledger.py edit-account (account stopped)")


def youtube_queue():
    """The optional YouTube publisher keeps a queue of pending releases; None when it is not installed."""
    try:
        import publish_youtube
        return publish_youtube
    except ImportError:
        return None


def unschedule_all(cid, source):
    """Stopped account: its scheduled posts are marked deleted in the registry. Nothing is cancelled on the platform."""
    PY = youtube_queue()
    outputs = PY.read_queue(PY.OUTPUTS) if PY else []
    ids = {x["id"] for x in outputs if x["compte"] == cid}
    n = 0
    for p in collector.collect_all()["publications"]:
        m = re.search(r"(?:v=|youtu\.be/|shorts/)([\w-]{11})", p.get("url") or "")
        if p.get("compte_id") == cid and (p["etat"] == "programmée" or (p.get("auto") and m and m.group(1) in ids)):
            add(os.path.join(ROOT, p["projet"], "publications.tsv"), POST_COLS,
                    {"contenu": p["contenu"], "plateforme": p["plateforme"], "compte": cid, "url": p.get("url") or "",
                     "etat": "supprimée", "source": source, "note": "account stopped: removed from the schedule"})
            print(f"  {p['contenu']} ({p['date_pub']} {p.get('heure_pub') or ''}): schedule removed")
            n += 1
    if ids:
        PY.write_queue([x for x in PY.read_queue(PY.OUTPUTS) if x["compte"] != cid], PY.OUTPUTS)
        print(f"  YouTube queue: {len(ids)} release(s) removed")
    return n


def cmd_unschedule(a):
    c = find_account(register(), a.compte)
    if c.get("statut") != "arrêté":
        sys.exit(f"{c['id']} is not stopped: nothing removed.")
    print(f"{c['id']} : {unschedule_all(c['id'], a.source)} scheduled post(s) removed")


def cmd_content(a):
    project_dir = os.path.join(ROOT, a.projet)
    sheet = storage.keys(collector.read_json(os.path.join(project_dir, "projet.json")))
    if not isinstance(sheet, dict):
        sys.exit(f"Unknown project: {a.projet}")
    known_ones = {x["id"] for x in collector.content_list(a.projet, project_dir, sheet)}
    if a.contenu not in known_ones:
        sys.exit(f"Unknown content in {a.projet}: \"{a.contenu}\". Examples: " + ", ".join(sorted(known_ones)[:8]))
    if a.statut == "programmée":
        sys.exit("\"programmée\" (scheduled) comes from the posts (ledger.py publication --state scheduled): it cannot be set by hand.")
    if a.statut and a.statut not in collector.CONTENT_STATUSES + [collector.DELIVERY]:
        sys.exit(f"Unknown status: \"{a.statut}\" (expected: {', '.join(collector.CONTENT_STATUSES)} or {collector.DELIVERY})")
    if all(v is None for v in (a.statut, a.titre, a.note)):
        sys.exit("Nothing to change: give --status, --title or --note.")
    row = {"date": date.today().isoformat(), "contenu": a.contenu, "statut": a.statut or "", "titre": a.titre or "",
             "note": a.note if a.note is not None else "", "source": a.source}
    if a.note == "":
        row["note"] = collector.DELIVERY   # empty note: no note
    add(os.path.join(project_dir, "contenus.tsv"), collector.SETTING_COLS, row)
    print(f"Content changed: {a.projet}/{a.contenu} (" + ", ".join(f"{k} = {row[k]}" for k in ("statut", "titre", "note") if row[k]) + ")")


def cmd_import(a):
    """Record published content that has no folder, into <project>/importes.tsv."""
    project_dir = os.path.join(ROOT, a.projet)
    sheet = storage.keys(collector.read_json(os.path.join(project_dir, "projet.json")))
    if not isinstance(sheet, dict):
        sys.exit(f"Unknown project: {a.projet}")
    if not re.fullmatch(r"[\w][\w./-]*", a.contenu):
        sys.exit(f"Identifier refused: \"{a.contenu}\" (letters, digits, - _ . / only)")
    already = {x["id"]: x for x in collector.content_list(a.projet, project_dir, sheet)}
    if a.contenu in already and not already[a.contenu].get("importe"):
        sys.exit(f"\"{a.contenu}\" is already a content item of {a.projet}: no need to import it.")
    if a.date and not date_ok(a.date):
        sys.exit(f"Unreadable date: \"{a.date}\" (expected: YYYY-MM-DD)")
    image = ""
    if a.image:
        src = os.path.realpath(a.image)
        if not os.path.isfile(src):
            sys.exit(f"Image not found: {a.image}")
        if not src.lower().endswith((".jpg", ".jpeg", ".png", ".webp")):
            sys.exit(f"Cover refused: {a.image} (.jpg, .png or .webp only)")
        dest_dir = os.path.join(project_dir, f"{a.projet}-importes")
        os.makedirs(dest_dir, exist_ok=True)
        dest = os.path.join(dest_dir, re.sub(r"[^\w.-]", "-", a.contenu) + os.path.splitext(src)[1].lower())
        if src != os.path.realpath(dest):
            shutil.copyfile(src, dest)
        image = os.path.relpath(dest, project_dir)
    row = {"id": a.contenu, "titre": a.titre, "type": a.type or "", "date": date_ok(a.date) or "", "image": image,
             "note": a.note or "", "source": a.source}
    add(os.path.join(project_dir, collector.IMPORTED_FILE), collector.IMPORTED_COLS, row)
    print(f"Content imported: {a.projet}/{a.contenu} ({a.type or 'type unchanged'}, {a.titre})")


def cmd_alert(a):
    plugins.load()
    rules = C.RULES + tuple(plugins.ACCOUNT_RULE_NAMES)
    if a.regle not in rules:
        sys.exit(f"Unknown rule: \"{a.regle}\" (expected: {', '.join(rules)})")
    facts = [clean_one(f) for f in a.fait if clean_one(f)]
    if not facts:
        sys.exit("No fact: give --fact (the \"faits\" field of the alert).")
    file_path = os.path.join(ROOT, "comptes", "alertes-ignorees.tsv")
    action = "rétablir" if a.retablir else "ignorer"
    with lock_path():
        for f in facts:
            add(file_path, C.IGNORED_COLS, {"date": date.today().isoformat(), "regle": a.regle, "fait": f,
                                              "action": action, "source": a.source}, lock_it=False)
    print(f"Alert {a.regle}: {len(facts)} case(s) {'restored' if a.retablir else 'ignored'}.")


HIDDEN_PROJECT_COLS = ["date", "projet", "masque", "source"]


def cmd_project_hidden(a):
    if not os.path.exists(os.path.join(ROOT, a.projet, "projet.json")) or a.projet.startswith((".", "-")) or "/" in a.projet:
        sys.exit(f"Unknown project: \"{a.projet}\" (a folder with a projet.json)")
    add(os.path.join(ROOT, "comptes", "projets-masques.tsv"), HIDDEN_PROJECT_COLS,
            {"date": date.today().isoformat(), "projet": a.projet, "masque": a.masque, "source": a.source})
    print(f"Project '{a.projet}': {'hidden' if a.masque == 'oui' else 'shown'}.")


PROJECT_COMMENT_COLS = ["date", "projet", "commentaires", "source"]


def cmd_project_comments(a):
    if not os.path.exists(os.path.join(ROOT, a.projet, "projet.json")) or a.projet.startswith((".", "-")) or "/" in a.projet:
        sys.exit(f"Unknown project: \"{a.projet}\" (a folder with a projet.json)")
    add(os.path.join(ROOT, "comptes", "projets-commentaires.tsv"), PROJECT_COMMENT_COLS,
            {"date": date.today().isoformat(), "projet": a.projet, "commentaires": a.commentaires, "source": a.source})
    print(f"Project '{a.projet}': comments and replies {'off' if a.commentaires == 'non' else 'on'}.")


def cmd_style_test(a):
    import styles  # noqa: E402
    if not os.path.exists(os.path.join(ROOT, a.projet, "formats.tsv")) or a.projet.startswith((".", "-")) or "/" in a.projet:
        sys.exit(f"Unknown project, or without formats.tsv: \"{a.projet}\"")
    add(os.path.join(ROOT, a.projet, styles.TESTS), styles.TEST_COLS,
            {"date": date.today().isoformat(), "format": a.format, "da": a.da, "statut": a.statut, "deja": a.deja or "0", "note": a.note or "", "source": a.source})
    print(f"Style test {a.format} x {a.da}: {a.statut}.")


def cmd_check(_a):
    d = collector.collect_all()
    issues_list = [al for al in d["alertes"] + d["alertes_ignorees"] if al["regle"] == "rattachement"]
    for al in issues_list:
        print(f"- {al['titre']} : {al['detail']}")
    print(f"{len(d['comptes'])} accounts, {len(d['publications'])} publications, "
          f"{sum(1 for p in d['publications'] if p['compte_id'])} matched to an account.")
    sys.exit(1 if issues_list else 0)


def cmd_commit(a):
    import autocommit as committer
    sys.exit(0 if committer.commit(None, dry_run_flag=a.essai, pushed=not a.sans_push) else 1)


# English spelling of the stored values accepted on the command line
YES_NO = {"yes": "oui", "no": "non"}
STATES = {"published": "publiée", "scheduled": "programmée", "private": "privée", "deleted": "supprimée"}
ACCOUNT_STATUSES = {"warming-up": "en chauffe", "active": "actif", "paused": "en pause", "not-recommended": "non recommandable",
                    "restricted": "restreint", "banned": "banni", "suspended": "suspendu", "stopped": "arrêté"}
TEST_STATES = {"planned": "prévu", "removed": "retiré"}

COMMANDS = {"compte": "reading", "nouveau-compte": "new-account", "modifier": "edit-account", "retirer-programmes": "unschedule",
            "contenu": "content", "importer-comptes": "import-accounts", "importer": "import-content", "alerte": "alert",
            "projet-commentaires": "project-comments", "projet-masque": "project-hidden", "essai": "style-test", "verifier": "check"}
FLAGS = {"--compte": "--account", "--plateforme": "--platform", "--abonnes": "--followers", "--vues-28j": "--views-28d",
         "--sante": "--health", "--date-pub": "--published", "--etat": "--state", "--vues": "--views",
         "--commentaires": "--comments", "--favoris": "--favorites", "--partages": "--shares", "--date-releve": "--reading-date",
         "--identifiant": "--handle", "--projet": "--project", "--nom": "--name", "--pays": "--country", "--langue": "--language",
         "--cree-le": "--created", "--profil-agents": "--agent-profile", "--appareil": "--device", "--groupe": "--group",
         "--monetisation": "--monetization", "--statut": "--status", "--lien-bio": "--bio-link", "--masque": "--hidden",
         "--sans-alias": "--no-alias", "--sans-push": "--no-push", "--titre": "--title", "--fait": "--fact",
         "--retablir": "--restore", "--deja": "--done", "--essai": "--dry-run"}


def stored(mapping, label):
    """A choice kept in French in the files, also accepted and shown in English."""
    return {"choices": list(mapping.values()), "type": cli.values(mapping), "metavar": label,
            "help": ", ".join(mapping)}


def parser():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sp = ap.add_subparsers(dest="cmd", required=True, metavar="command")
    n = lambda s: collector.number(s) if collector.number(s) is not None else sys.exit(f"Unreadable number: {s}")  # noqa: E731

    def command(name, func, help_text):
        p = sp.add_parser(name, help=help_text, description=help_text)
        p.set_defaults(f=func)
        return p

    def pos(p, dest, label, **kw):
        p.add_argument(dest, metavar=label, **kw)

    def opt(p, flag, dest, **kw):
        p.add_argument(flag, dest=dest, **kw)

    c = command("reading", cmd_reading, "add a reading of an account's figures")
    pos(c, "compte", "account")
    opt(c, "--platform", "plateforme")
    opt(c, "--date", "date")
    for flag, dest in (("--followers", "abonnes"), ("--likes", "likes"), ("--views-28d", "vues_28j"), ("--posts", "posts")):
        opt(c, flag, dest, type=n)
    opt(c, "--health", "sante")
    opt(c, "--source", "source", required=True)
    opt(c, "--note", "note")

    p = command("publication", cmd_post, "record a post or its figures")
    pos(p, "projet", "project")
    pos(p, "contenu", "content")
    opt(p, "--account", "compte", required=True)
    opt(p, "--platform", "plateforme")
    opt(p, "--url", "url")
    opt(p, "--published", "date_pub")
    opt(p, "--state", "etat", **stored(STATES, "STATE"))
    for flag, dest in (("--views", "vues"), ("--likes", "likes"), ("--comments", "commentaires"), ("--favorites", "favoris"),
                       ("--shares", "partages"), ("--followers", "abonnes")):
        opt(p, flag, dest, type=n)
    opt(p, "--reading-date", "date_releve")
    opt(p, "--source", "source", required=True)
    opt(p, "--note", "note")

    account_fields = (("--name", "nom"), ("--country", "pays"), ("--language", "langue"), ("--agent-profile", "profil_agents"),
                      ("--device", "appareil"), ("--group", "groupe"), ("--monetization", "monetisation"), ("--url", "url"),
                      ("--note", "note"))
    k = command("new-account", cmd_new_account, "add an account to the registry")
    opt(k, "--platform", "plateforme", required=True, choices=["tiktok", "youtube", "instagram", "facebook", "x", "linkedin"])
    opt(k, "--handle", "identifiant", required=True)
    opt(k, "--project", "projet", required=True)
    opt(k, "--created", "cree_le")
    for flag, dest in account_fields:
        opt(k, flag, dest)
    opt(k, "--status", "statut", default="en chauffe", **stored(ACCOUNT_STATUSES, "STATUS"))

    m = command("edit-account", cmd_edit_account, "change fields of an account")
    pos(m, "compte", "account")
    opt(m, "--platform", "plateforme")
    opt(m, "--handle", "identifiant")
    opt(m, "--project", "projet")
    for flag, dest in account_fields:
        opt(m, flag, dest)
    opt(m, "--status", "statut", **stored(ACCOUNT_STATUSES, "STATUS"))
    opt(m, "--bio-link", "lien_bio", help='bio link URL of the account, "" to remove')
    opt(m, "--hidden", "masque", **stored(YES_NO, "YES_NO"))
    opt(m, "--comments", "commentaires", **stored(YES_NO, "YES_NO"))
    opt(m, "--no-alias", "sans_alias", action="store_true", help="undo: the replaced handle or name is not added to alias")

    rp = command("unschedule", cmd_unschedule, "mark the scheduled posts of a stopped account as deleted")
    pos(rp, "compte", "account")
    opt(rp, "--source", "source", required=True)

    t = command("content", cmd_content, "set the status, title or note of a content item")
    pos(t, "projet", "project")
    pos(t, "contenu", "content")
    for flag, dest in (("--status", "statut"), ("--title", "titre"), ("--note", "note")):
        opt(t, flag, dest)
    opt(t, "--source", "source", required=True)

    ic = command("import-accounts", cmd_import_accounts, "add several accounts from a TSV file, all or nothing")
    pos(ic, "fichier", "file")
    opt(ic, "--dry-run", "essai", action="store_true", help="check and show what would be added")

    i = command("import-content", cmd_import, "record published content that has no folder")
    pos(i, "projet", "project")
    pos(i, "contenu", "content")
    opt(i, "--title", "titre", required=True)
    opt(i, "--type", "type", help="carrousel, vidéo, short (empty: vidéo, or the imported type)")
    for flag in ("date", "image", "note"):
        opt(i, f"--{flag}", flag)
    opt(i, "--source", "source", required=True)

    al = command("alert", cmd_alert, "ignore or restore cases of an alert")
    pos(al, "regle", "rule")
    opt(al, "--fact", "fait", action="append", default=[])
    opt(al, "--restore", "retablir", action="store_true")
    opt(al, "--source", "source", required=True)

    pm = command("project-hidden", cmd_project_hidden, "hide or show a project")
    pos(pm, "projet", "project")
    pm.add_argument("masque", **stored(YES_NO, "yes|no"))
    opt(pm, "--source", "source", required=True)

    pc = command("project-comments", cmd_project_comments, "turn the comments of a project on or off")
    pos(pc, "projet", "project")
    pc.add_argument("commentaires", **stored(YES_NO, "yes|no"))
    opt(pc, "--source", "source", required=True)

    es = command("style-test", cmd_style_test, "plan or remove a test of a format in an art direction")
    for dest, label in (("projet", "project"), ("format", "format"), ("da", "art_direction")):
        pos(es, dest, label)
    es.add_argument("statut", **stored(TEST_STATES, "planned|removed"))
    opt(es, "--done", "deja")
    opt(es, "--note", "note")
    opt(es, "--source", "source", required=True)

    command("check", cmd_check, "check that every post is matched to an account")

    cm = command("commit", cmd_commit, "commit the registries of the content repository (BOARD_AUTOCOMMIT)")
    opt(cm, "--dry-run", "essai", action="store_true", help="show what would be committed")
    opt(cm, "--no-push", "sans_push", action="store_true", help="commit without pushing")
    return ap


def main(argv=None):
    a = parser().parse_args(cli.translate(argv, FLAGS, COMMANDS))
    a.f(a)


former_names.install(__name__)

if __name__ == "__main__":
    main()
