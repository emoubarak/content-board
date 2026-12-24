#!/usr/bin/env python3
"""Optional (BOARD_AUTOCOMMIT): commit and push the registries that scripts append to, inside the content repository.
Only files of a fixed list whose old lines are intact are committed; never pull, rebase or force."""
import glob, json, os, subprocess, sys, time

ICI = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, ICI)
import config
import collect as collecte  # noqa: E402
import storage  # noqa: E402

RACINE = collecte.RACINE
BRANCHE = "main"
AUTEUR = (config.get("BOARD_COMMIT_AUTHOR", "Content board readings"), config.get("BOARD_COMMIT_EMAIL", "readings@content-board.invalid"))
AUTEUR_TABLEAU = ("Content board", config.get("BOARD_PAGE_COMMIT_EMAIL", "board@content-board.invalid"))   # commits of scripts edited from the page are pushed like the others
FIXES = ["comptes/releves.tsv", "comptes/comptes.tsv", "comptes/alertes-ignorees.tsv", "comptes/projets-masques.tsv", "comptes/projets-commentaires.tsv"]
PAR_PROJET = ["publications.tsv", "contenus.tsv", "importes.tsv", "essais-da.tsv", "projet.json"]
ETATS_EN_COURS = ["MERGE_HEAD", "CHERRY_PICK_HEAD", "REVERT_HEAD", "rebase-merge", "rebase-apply"]
DELAI_PUSH = int(os.environ.get("CONTENU_PUSH_DELAI") or 120)       # seconds (only changed by tests)
GH = os.environ.get("CONTENU_GH") or "gh"                           # a fake `gh` in tests
DEPOT_GH = config.get("BOARD_GH_REPO") or config.get("CONTENU_GH_REPO")
ETAT = os.path.join(RACINE, "comptes", ".commit-etat.json")         # ignored by git: refused passes and open issues
PASSAGES_AVANT_TICKET = 3
ECART_PASSAGES = float(os.environ.get("CONTENU_ECART_PASSAGES") or 600)   # two scripts of one routine count as one pass


def git(*args, timeout=60, octets=False):
    # literal paths: [ ] * ? are part of a name
    env = {**os.environ, "GIT_TERMINAL_PROMPT": "0", "LC_ALL": "C", "GIT_LITERAL_PATHSPECS": "1"}
    return subprocess.run(["git", "-C", RACINE, *args], capture_output=True, text=not octets, timeout=timeout, env=env)


def candidats():
    """Listed paths that exist on disk."""
    projets = sorted(os.path.basename(os.path.dirname(f)) for f in glob.glob(os.path.join(glob.escape(RACINE), "*", "projet.json")))
    chemins = FIXES + [f"{p}/{f}" for p in projets for f in PAR_PROJET]
    return [c for c in chemins if os.path.isfile(os.path.join(RACINE, c))]


def etats(chemins):
    """{path: 'XY'} of modified or new paths."""
    r = git("status", "--porcelain=v1", "-z", "--untracked-files=all", "--", *chemins, octets=True)
    if r.returncode:
        raise RuntimeError("git status: " + r.stderr.decode("utf-8", "replace").strip()[-200:])
    out = {}
    for e in r.stdout.split(b"\0"):
        if len(e) > 3:
            out[e[3:].decode("utf-8")] = e[:2].decode()
    return out


def lignes_ajoutees_tsv(ancien, nouveau):
    """(lines added, reason of refusal): previous lines must be intact and in order."""
    if b"\r" in nouveau or b"\0" in nouveau:
        return None, "carriage return or NUL in the file"
    try:
        nouvelles = nouveau.decode("utf-8").split("\n")
    except UnicodeDecodeError:
        return None, "the file is not UTF-8"
    if nouvelles[-1] != "":
        return None, "the file does not end with a newline"
    nouvelles.pop()
    anciennes = ancien.decode("utf-8").split("\n") if ancien else []
    if anciennes and anciennes[-1] == "":
        anciennes.pop()
    lignes, i = [], 0
    for l in nouvelles:
        if i < len(anciennes) and l == anciennes[i]:
            i += 1
        else:
            lignes.append(l)
    if i < len(anciennes):
        return None, "an existing line was changed or removed (not an append)"
    if not anciennes:            # new or empty file: the first line is the header
        if not lignes:
            return None, "empty new file"
        entete, lignes = lignes[0], lignes[1:]
    else:
        entete = anciennes[0]
    cols = entete.lstrip("\ufeff").split("\t")
    if len(cols) < 2:
        return None, "the header has no tab-separated columns"
    i_source = cols.index("source") if "source" in cols else None   # same word in both header languages
    for n, l in enumerate(lignes, 1):
        champs = l.split("\t")
        if len(champs) != len(cols):
            return None, f"added line {n} has {len(champs)} columns, the header has {len(cols)}"
        if i_source is not None and not champs[i_source].strip():
            return None, f"added line {n} has no source"
    return lignes, None


def ajout_projet_json(ancien, nouveau, base):
    """projet.json: accepted only if one entry is added to "registres"."""
    try:
        a = json.loads(ancien.decode("utf-8")) if ancien is not None else None
        n = json.loads(nouveau.decode("utf-8"))
    except ValueError:
        return None, "unreadable JSON"
    if a is None:
        return None, "new project.json (create it by hand)"
    if not isinstance(a, dict) or not isinstance(n, dict):
        return None, "projet.json is not a JSON object"
    a, n = storage.keys(a), storage.keys(n)
    reg_a, reg_n = a.get("registres") or [], n.get("registres") or []
    if reg_n[:len(reg_a)] != reg_a or len(reg_n) <= len(reg_a):
        return None, "projet.json changed beyond a new « registres » entry"
    if {k: v for k, v in n.items() if k != "registres"} != {k: v for k, v in a.items() if k != "registres"}:
        return None, "projet.json changed beyond a new « registres » entry"
    for e in reg_n[len(reg_a):]:
        if not isinstance(e, dict) or not os.path.isfile(os.path.join(base, str(e.get("fichier") or "/"))):
            return None, "the new « registres » entry points at a missing file"
    return [f"+{len(reg_n) - len(reg_a)} registre"], None


def examiner(chemin, xy):
    """(number of added lines | None, reason | None) for a listed file."""
    if "U" in xy or "D" in xy or xy in ("AA", "DD"):
        return None, f"state « {xy.strip()} » (conflict or deletion)"
    if xy[0] not in " ?" and xy[1] != " ":
        return None, "partly staged by another session (index and working tree differ)"
    complet = os.path.join(RACINE, chemin)
    avec_ancien = git("cat-file", "-e", f"HEAD:{chemin}").returncode == 0
    ancien = git("show", f"HEAD:{chemin}", octets=True).stdout if avec_ancien else None
    with open(complet, "rb") as f:
        nouveau = f.read()
    if chemin.endswith(".json"):
        lignes, raison = ajout_projet_json(ancien, nouveau, os.path.dirname(complet))
    else:
        lignes, raison = lignes_ajoutees_tsv(ancien, nouveau)
    return (len(lignes) if lignes is not None else None), raison


def message(comptes_lignes, source, quand):
    total = sum(n for n in comptes_lignes.values())
    fichiers = len(comptes_lignes)
    titre = (f"Board readings: {total} line{'s' if total > 1 else ''} in {fichiers} "
             f"file{'s' if fichiers > 1 else ''} ({quand})")
    corps = "\n".join(f"- {c} : +{n}" for c, n in sorted(comptes_lignes.items()))
    return f"{titre}\n\n{source}\n{corps}\n"


def etat_depot_ok():
    """None if committing is possible, else the reason."""
    if git("rev-parse", "--is-inside-work-tree").stdout.strip() != "true":
        raise RuntimeError(f"{RACINE} is not a git working tree")
    b = git("symbolic-ref", "--short", "-q", "HEAD").stdout.strip()
    if b != BRANCHE:
        return f"the current branch is « {b or 'detached HEAD'} », not {BRANCHE}"
    gitdir = git("rev-parse", "--absolute-git-dir").stdout.strip()
    for e in ETATS_EN_COURS:
        if os.path.exists(os.path.join(gitdir, e)):
            return f"a git operation is in progress ({e})"
    return None


def conseil_push():
    return (f"By hand: commit or stash what is in progress, then cd {RACINE} && git pull --rebase && git push "
            "(nothing is pulled, rebased or stashed by the script).")


def pousser():
    """Push main only if every commit ahead comes from the board. Returns (status, message)."""
    en_avance = git("log", "--format=%h %ae", f"origin/{BRANCHE}..{BRANCHE}")
    if en_avance.returncode:
        return "failed", f"PUSH SKIPPED: cannot compare {BRANCHE} with origin/{BRANCHE} ({(en_avance.stderr or '').strip()[-120:]}). The commit stays local."
    commits = [l.split(" ", 1) for l in en_avance.stdout.strip().splitlines() if l.strip()]
    if not commits:
        return "ok", ""
    autres = [h for h, mail in commits if mail not in (AUTEUR[1], AUTEUR_TABLEAU[1])]
    if autres:
        return "skipped", (f"PUSH SKIPPED: {len(autres)} local commit(s) of another session are waiting ({', '.join(autres[:5])}); pushing "
                           f"{BRANCHE} would publish them. The registers commit stays local until they are pushed (their push carries it).")
    try:
        r = git("push", "origin", BRANCHE, timeout=DELAI_PUSH)
    except subprocess.TimeoutExpired:
        return "failed", (f"PUSH FAILED (no answer after {DELAI_PUSH} s). The commit is made and stays local ({len(commits)} waiting); "
                          f"the next pass tries again. {conseil_push()}")
    if r.returncode == 0:
        return "ok", f"pushed to origin/{BRANCHE}"
    sortie = (r.stderr or r.stdout).strip().splitlines()
    utiles = [l.strip() for l in sortie if not l.startswith("hint:") and ("rejected" in l or l.startswith(("error:", "fatal:", "remote:")))]
    detail = " ".join(utiles or sortie[-2:])[:300]
    return "refused", (f"PUSH REFUSED ({detail}). The commit is made and stays local ({len(commits)} waiting); "
                       f"the next pass tries again. {conseil_push()}")


def auto(argv, essai=False):
    """End of a reading script: commit then push."""
    return True if essai else commit(argv)


def commit(argv=None, a_blanc=False, pousse=True):
    """Commit then push. Never raises; True if all is pushed."""
    if not a_blanc and not config.flag("BOARD_AUTOCOMMIT"):
        return True
    if os.environ.get("CONTENU_SANS_COMMIT_AUTO") == "1":
        return True
    try:
        return _auto(argv, a_blanc, pousse)
    except Exception as e:      # the reading succeeded: a failure here must not fail it
        print(f"ALERT (auto-commit): the pass itself failed ({type(e).__name__}: {str(e)[:300]}); look at `git status` and the commits of {RACINE}.")
        return False


def _phase_commit(source, essai, chemins, problemes):
    """Under the lock: judge each listed file and commit the safe ones."""
    refus = etat_depot_ok()
    if refus:
        print(f"Auto-commit: skipped, {refus}.")
        problemes["repo"] = refus
        return False
    a_committer, a_ajouter = {}, []
    for c, xy in sorted(etats(chemins).items()):
        n, raison = examiner(c, xy)
        if raison:
            print(f"Auto-commit: left alone, {c}: {raison}.")
            problemes[c] = raison
        else:
            a_committer[c] = n
            if xy == "??":
                a_ajouter.append(c)
    if not a_committer:
        print("Auto-commit: nothing to commit." if not problemes else "Auto-commit: nothing safe to commit.")
    elif essai:
        for c, n in a_committer.items():
            print(f"Auto-commit (dry run): would commit {c} (+{n}).")
    else:
        if a_ajouter:
            r = git("add", "--", *a_ajouter)
            if r.returncode:
                raise RuntimeError("git add: " + r.stderr.strip()[-200:])
        msg = message(a_committer, source, time.strftime("%d/%m/%Y %H:%M"))
        r = git("-c", f"user.name={AUTEUR[0]}", "-c", f"user.email={AUTEUR[1]}", "commit", "-q", "-m", msg, "--", *a_committer)
        if r.returncode:
            raise RuntimeError("git commit: " + (r.stderr or r.stdout).strip()[-300:])
        sha = git("rev-parse", "--short", "HEAD").stdout.strip()
        print(f"Auto-commit {sha}: {sum(a_committer.values())} lines in " + ", ".join(f"{c} (+{n})" for c, n in sorted(a_committer.items())) + ".")
    return True


def _auto(argv, essai, pousse):
    from ledger import verrou   # late import: ledger.py imports this module
    source = " ".join([os.path.basename(argv[0])] + argv[1:]) if argv else "ledger.py commit"
    chemins = candidats()
    problemes = {}              # key to reason, for this pass
    peut_pousser = True
    with verrou():
        try:
            peut_pousser = _phase_commit(source, essai, chemins, problemes)
        except Exception as e:  # git add or commit failed: nothing new is committed
            problemes["commit"] = f"{type(e).__name__}: {str(e)[:200]}"
            print(f"Auto-commit: the commit step failed ({problemes['commit']}); nothing new was committed by this pass, "
                  "the next pass tries again.")
    if pousse and not essai and peut_pousser:
        try:
            statut, info = pousser()
        except Exception as e:
            statut, info = "failed", f"PUSH FAILED ({type(e).__name__}: {str(e)[:200]}). The commit is made and stays local. {conseil_push()}"
        if info:
            print(f"Auto-commit: {info}")
        if statut != "ok":
            problemes["push"] = info
    if not essai:
        suivre(problemes, evalue_push=pousse and peut_pousser)
    return not problemes


# ---------- follow refusals: ALERT line each pass, issue at the third refused pass ----------

def lire_etat():
    try:
        with open(ETAT, encoding="utf-8") as f:
            d = json.load(f)
        return d if isinstance(d, dict) else {}
    except (OSError, ValueError):
        return {}


def ecrire_etat(etat):
    os.makedirs(os.path.dirname(ETAT), exist_ok=True)
    tmp = ETAT + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(etat, f, ensure_ascii=False, indent=1)
    os.replace(tmp, ETAT)


def titre_ticket(cle, depuis):
    if cle == "push":
        return f"Follow-up: readings committed but not pushed since {depuis}"
    if cle in ("commit", "repo"):
        return f"Follow-up: auto-commit of readings blocked ({cle}) since {depuis}"
    return f"Follow-up: registry {cle} not committed since {depuis}"


def conseil_ticket(cle):
    if cle == "push":
        return f"commit or tidy what is in progress in {RACINE}, then `git pull --rebase && git push` (the board never does)."
    if cle in ("commit", "repo"):
        return f"check `git status` and `git log origin/{BRANCHE}..{BRANCHE}` in {RACINE}, then run `ledger.py commit`."
    return f"check `git diff -- {cle}` in {RACINE}. If its lines are right: `git add {cle} && git commit`."


def gh(*args):
    env = {**os.environ, "GH_PROMPT_DISABLED": "1", "NO_COLOR": "1"}
    return subprocess.run([GH, *args], capture_output=True, text=True, timeout=45, env=env)


def ouvrir_ou_commenter(cle, e, passage):
    """Create the follow-up issue for this refusal, or comment on it once a day."""
    titre = titre_ticket(cle, e["depuis"])
    prefixe = titre.split(" since ")[0]
    aujourdhui = time.strftime("%d/%m/%Y")
    corps = (f"The auto-commit of the board (`autocommit.py`) could not handle `{cle}` {e['passages']} passes in a row, "
             f"since {e['depuis']}.\n\nLast reason: {e.get('raison', '')}\n\nTo do: {conseil_ticket(cle)}\n\n"
             "This issue closes itself when a pass succeeds.")
    numero = e.get("ticket")
    if not numero:
        r = gh("issue", "list", "--repo", DEPOT_GH, "--state", "open", "--search", f"\"{prefixe}\" in:title", "--json", "number,title", "--limit", "20")
        if r.returncode:
            print(f"ALERT (auto-commit): could not look for the ticket about {cle} ({(r.stderr or '').strip()[-150:]}).")
            return
        trouves = [x["number"] for x in json.loads(r.stdout or "[]") if str(x.get("title", "")).startswith(prefixe)]
        numero = trouves[0] if trouves else None
    if not numero:
        r = gh("issue", "create", "--repo", DEPOT_GH, "--title", titre, "--body", corps)
        if r.returncode:
            print(f"ALERT (auto-commit): could not create the ticket about {cle} ({(r.stderr or '').strip()[-150:]}).")
            return
        tail = (r.stdout.strip().splitlines() or [""])[-1].rstrip("/").rsplit("/", 1)[-1]
        e["ticket"], e["commente"] = int(tail) if tail.isdigit() else tail, aujourdhui
        print(f"ALERT (auto-commit): ticket {DEPOT_GH}#{e['ticket']} opened for {cle} ({e['passages']} passes in a row).")
        return
    e["ticket"] = numero
    if e.get("commente") != aujourdhui:
        r = gh("issue", "comment", str(numero), "--repo", DEPOT_GH, "--body",
               f"Still blocked at the pass of {time.strftime('%d/%m/%Y %H:%M')} ({e['passages']} passes): {e.get('raison', '')}")
        if r.returncode == 0:
            e["commente"] = aujourdhui
            print(f"ALERT (auto-commit): ticket {DEPOT_GH}#{numero} commented for {cle}.")


def suivre(problemes, evalue_push=True):
    """Count refused passes; open an issue at the third, close it when the problem is gone."""
    from ledger import verrou
    maintenant, aujourdhui = time.time(), time.strftime("%d/%m/%Y")
    with verrou():
        ancien = lire_etat()
        nouveau, resolus = {}, []
        for cle, e in ancien.items():
            if cle in problemes:
                continue
            if cle == "push" and not evalue_push:   # nothing to say about the push
                nouveau[cle] = e
            else:
                resolus.append((cle, e))
        for cle, raison in problemes.items():
            e = ancien.get(cle) or {"depuis": aujourdhui, "passages": 0, "dernier": 0, "ticket": None, "commente": ""}
            if maintenant - e.get("dernier", 0) >= ECART_PASSAGES:
                e["passages"], e["dernier"] = e.get("passages", 0) + 1, maintenant
            e["raison"] = str(raison)[:300]
            nouveau[cle] = e
        ecrire_etat(nouveau)
    for cle, e in nouveau.items():
        if cle not in problemes:
            continue
        quoi = {"push": "the registers commit is NOT pushed", "commit": "the commit step is FAILING",
                "repo": "committing is BLOCKED"}.get(cle, f"{cle} is NOT committed")
        print(f"ALERT (auto-commit): {quoi}, since {e['depuis']} (pass {e['passages']}"
              + (f", ticket #{e['ticket']}" if e.get("ticket") else f", a ticket opens at pass {PASSAGES_AVANT_TICKET}") + f"): {e['raison'][:160]}")
        if config.flag("BOARD_TICKETS") and e["passages"] >= PASSAGES_AVANT_TICKET:
            try:
                ouvrir_ou_commenter(cle, e, e["passages"])
            except Exception as err:   # gh missing or failing: retried next pass
                print(f"ALERT (auto-commit): ticket step failed for {cle} ({type(err).__name__}: {str(err)[:150]}).")
    for cle, e in resolus:
        if config.flag("BOARD_TICKETS") and e.get("ticket") and e.get("passages", 0) >= PASSAGES_AVANT_TICKET:
            try:
                r = gh("issue", "close", str(e["ticket"]), "--repo", DEPOT_GH, "--comment",
                       f"Solved: the pass of {time.strftime('%d/%m/%Y %H:%M')} committed/pushed again `{cle}`.")
                print(f"Auto-commit: {cle} is fine again, ticket {DEPOT_GH}#{e['ticket']} closed." if r.returncode == 0
                      else f"ALERT (auto-commit): {cle} is fine again but ticket #{e['ticket']} could not be closed.")
            except Exception as err:
                print(f"ALERT (auto-commit): {cle} is fine again but closing ticket #{e['ticket']} failed ({type(err).__name__}).")
    with verrou():   # issue numbers noted earlier
        courant = lire_etat()
        for cle, e in nouveau.items():
            if cle in problemes and cle in courant:
                courant[cle].update({k: e[k] for k in ("ticket", "commente") if k in e})
        ecrire_etat(courant)
