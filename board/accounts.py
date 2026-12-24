"""Account registry, dated readings, matching of publications to accounts, and publishing alerts.

Files under <content root>/comptes: comptes.tsv (one line per account; `id` is stable, `alias` lists former names),
releves.tsv (one line per reading, never edited), alertes-ignorees.tsv. Login addresses are kept apart, outside git,
in contenu-secrets/comptes-mails.tsv."""
import config
import plugins
import storage
import csv, io, os, re
from datetime import date, datetime, timedelta

import offline as out_of_service
import former_names  # noqa: E402

ACCOUNT_COLS = ["id", "plateforme", "identifiant", "nom", "alias", "projet", "pays", "langue", "statut", "cree_le",
               "profil_agents", "appareil", "groupe", "monetisation", "url", "note", "masque", "lien_bio", "commentaires"]
READING_COLS = ["date", "compte", "abonnes", "likes", "vues_28j", "nb_posts", "sante", "source", "note"]
HEALTHY = {"ok", "aucun problème"}   # account check results without trouble
PROBLEM_STATUSES = {"non recommandable", "restreint", "banni", "suspendu"}
INACTIVE_STATUSES = {"arrêté", "en pause", "banni", "suspendu"}
MAIL_DOMAIN = config.get("BOARD_LOGIN_DOMAIN").lower()   # empty: login addresses are never flagged
PROJECT_MAIL_DOMAINS = dict(x.split(":", 1) for x in config.names("BOARD_LOGIN_DOMAINS_BY_PROJECT") if ":" in x)
MAX_READING_DAYS = 7     # read every account at least weekly
DORMANT_DAYS = 7
MAX_POSTS_PER_DAY = {"tiktok": 3, "youtube": 3}   # upper bound of posts per day
PACE_DAYS = 7         # days looked back for the pace alert, plus scheduled posts
RULES = ("rattachement", "releve", "probleme", "doublon", "rythme", "dormant", "hors_registre")
IGNORED_COLS = ["date", "regle", "fait", "action", "source"]
ID_POST = r"(?:\d{15,22}|[\w-]{11})(?![\w-])"   # TikTok ids have 19 digits, YouTube ids 11 characters
INSTAGRAM_GAP_H = 4    # minimum hours between two Instagram posts


def read_tsv(file_path):
    if not os.path.exists(file_path):
        return []
    try:
        with open(file_path, encoding="utf-8-sig", newline="") as f:
            text_value = f.read()
    except UnicodeDecodeError:
        with open(file_path, encoding="cp1252", errors="replace", newline="") as f:
            text_value = f.read()
    # csv splits on \\n only (splitlines would also split on U+2028)
    # QUOTE_NONE: a quote typed in a note is an ordinary character
    return [{k: (v if isinstance(v, str) else "").strip() for k, v in r.items() if k}
            for r in storage.rows(csv.DictReader(io.StringIO(text_value, newline=""), delimiter="\t", quoting=csv.QUOTE_NONE))]


def key_name(s):
    """Comparable form of a handle."""
    return re.sub(r"\s+", " ", (s or "").strip().lstrip("@").lower())


def handle_url(url):
    m = re.search(r"(?:tiktok\.com|instagram\.com|youtube\.com|x\.com|twitter\.com)/@?([\w.\-]+)", url or "")
    if m and m.group(1) not in ("shorts", "watch", "channel", "reel", "p", "video", "photo"):
        return key_name(m.group(1))
    m = re.search(r"youtube\.com/channel/([\w-]+)", url or "")
    return key_name(m.group(1)) if m else ""


def hidden_flag(c):
    """Hidden account: left out of lists and numbers, its page stays open."""
    return str(c.get("masque") or "").strip().lower() in ("oui", "1", "true", "x")


def projects_without_comments(root_dir):
    """Projects whose comment reading is switched off (last line of a project wins)."""
    state = {}
    for r in read_tsv(os.path.join(root_dir, "comptes", "projets-commentaires.tsv")):
        if r.get("projet"):
            state[r["projet"].strip()] = (r.get("commentaires") or "").strip().lower() == "non"
    return {p for p, is_cut in state.items() if is_cut}


def cut_comments(c, root_dir, projects=None):
    """Why comments of this account are not read, "" when they are."""
    if str(c.get("commentaires") or "").strip().lower() in ("non", "0", "false"):
        return "comments switched off for this account"
    if c.get("projet") and c["projet"] in (projects if projects is not None else projects_without_comments(root_dir)):
        return f"comments switched off for project {c['projet']}"
    return ""


def read_mails(root_dir):
    """Login address of each account, from contenu-secrets/comptes-mails.tsv."""
    return {r["id"]: r for r in read_tsv(os.path.join(root_dir, "contenu-secrets", "comptes-mails.tsv")) if r.get("id") and r.get("mail")}


def studio_empty(text_value, links=()):
    """TikTok Studio of an account with nothing published yet: no post count, only the upload invitation."""
    return not links and any(x in (text_value or "") for x in ("Importe ta première vidéo", "Upload your first video"))


def mail_to_change(platform, mail, project=""):
    """The known login address is on neither the expected domain nor the project's own one."""
    if platform not in (config.names("BOARD_LOGIN_PLATFORMS") or ["tiktok"]):
        return False
    domains = {d for d in (MAIL_DOMAIN, PROJECT_MAIL_DOMAINS.get(project)) if d}
    return bool(domains) and bool(mail) and mail.lower().rsplit("@", 1)[-1] not in domains


def read_ignored(root_dir):
    """{rule: {ignored facts}}: the last line of each (rule, fact) decides."""
    state = {}
    for r in read_tsv(os.path.join(root_dir, "comptes", "alertes-ignorees.tsv")):
        if r.get("regle") and r.get("fait") and r.get("action") in ("ignorer", "rétablir"):
            state[(r["regle"], r["fait"])] = r["action"] == "ignorer"
    out = {}
    for (rule_item, fact), ign in state.items():
        if ign:
            out.setdefault(rule_item, set()).add(fact)
    return out


def covering(already, f):
    """Ignored facts covering this one. A fact is "key|value"; "n=N" is covered by an equal or larger number,
    "set=a,b" by a superset."""
    if f in already:
        return [f]
    key_name, _, val = f.rpartition("|")
    out = []
    for g in already:
        gcle, _, gval = g.rpartition("|")
        if gcle != key_name:
            continue
        if val.startswith("n=") and gval.startswith("n=") and val[2:].isdigit() and gval[2:].isdigit() \
                and int(gval[2:]) >= int(val[2:]):
            out.append(g)
        elif val.startswith("set=") and gval.startswith("set=") and set(val[4:].split(",")) <= set(gval[4:].split(",")):
            out.append(g)
    return sorted(out)


def coverage(already, rule_item, facts):
    """Ignored facts covering all facts of a case, [] if any is new."""
    if rule_item == "hors_registre" and facts:
        cid = facts[0].split("|")[0]
        ids = sorted(g for g in already if g.startswith(cid + "|id="))
        numbers = [g for g in already if g.startswith(cid + "|n=") and g[len(cid) + 3:].isdigit()]
        if facts[0].startswith(cid + "|id="):
            if all(f in already for f in facts):
                return list(facts)
            return sorted(g for g in numbers if int(g[len(cid) + 3:]) >= len(facts))
        n = int(facts[0][len(cid) + 3:])
        enough = sorted(g for g in numbers if int(g[len(cid) + 3:]) >= n)
        return enough or (ids if len(ids) >= n else [])
    everything = []
    for f in facts:
        c = covering(already, f)
        if not c:
            return []
        everything += c
    return sorted(set(everything))


def post_id_re(url):
    """Post id in a TikTok or YouTube link."""
    m = re.search(r"/(?:video|photo)/(\d{15,22})", url or "") or \
        re.search(r"(?:youtu\.be/|/shorts/|/live/|/embed/|[?&]v=)([\w-]{11})(?![\w-])", url or "")
    return m.group(1) if m else None


class Register:
    def __init__(self, root_dir, number):
        self.number = number
        self.accounts_list = [c for c in read_tsv(os.path.join(root_dir, "comptes", "comptes.tsv")) if c.get("id")]
        out_of_service.apply_change(self.accounts_list, root_dir)
        self.releves = read_tsv(os.path.join(root_dir, "comptes", "releves.tsv"))
        self.mail_list = read_mails(root_dir)   # never rewritten with comptes.tsv
        self.ignored = read_ignored(root_dir)
        self.per_id = {c["id"]: c for c in self.accounts_list}
        self.ids = {key_name(i): i for i in self.per_id}
        # three levels, safest first: current handle, then name and handle in the link, then former names
        # a recycled handle goes to the account that holds it today
        self.niveaux = [{}, {}, {}]
        for c in self.accounts_list:
            pl = c.get("plateforme", "")
            for niv, names_list in ((0, [c.get("identifiant")]), (1, [c.get("nom"), handle_url(c.get("url"))]),
                              (2, (c.get("alias") or "").split(";"))):
                for n in names_list:
                    if key_name(n):
                        self.niveaux[niv].setdefault(key_name(n), {}).setdefault(pl, set()).add(c["id"])

    def candidates(self, platform, name_value):
        """Accounts answering to this name, at the safest level found."""
        k = key_name(name_value)
        if not k:
            return []
        if k in self.ids and (not platform or self.per_id[self.ids[k]].get("plateforme") == platform):
            return [self.ids[k]]
        for idx in self.niveaux:
            per_platform = idx.get(k, {})
            found_ones = per_platform.get(platform, set()) if platform else set().union(*per_platform.values()) if per_platform else set()
            if found_ones:
                return sorted(found_ones)
        return []

    def resolve_it(self, platform, account, url):
        """Account id of a publication; None if unknown or ambiguous."""
        for e in (account, re.sub(r"\s*\(.*\)$", "", account or ""), handle_url(url)):
            c = self.candidates(platform, e)
            if len(c) == 1:
                return c[0]
        return None


MONTHS = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"]
STATUS_EN = {"actif": "active", "en chauffe": "warming up", "en pause": "paused", "non recommandable": "not recommended", "restreint": "restricted",
             "banni": "banned", "suspendu": "suspended", "arrêté": "stopped"}   # statuses are stored in French; display labels


def pl(n, one, more=None):
    """"1 account", "0 accounts", "3 accounts"."""
    return f"{n} {one if n == 1 else (more or one + 's')}"


def fr(d):
    """Date in alert texts ("21 Nov 2026")."""
    j = day_value(d)
    return f"{j.day} {MONTHS[j.month - 1]} {j.year}" if j else (d or "?")


def tiktok_created(url):
    """Local creation time of a TikTok post, read from its id."""
    m = re.search(r"tiktok\.com/@[^/]+/(?:video|photo)/(\d{15,20})", url or "")
    if not m:
        return None
    return datetime.fromtimestamp(int(m.group(1)) >> 32).strftime("%Y-%m-%d %H:%M")


def day_value(d):
    try:
        return date.fromisoformat((d or "")[:10])
    except ValueError:
        return None


def compute(register, publications, today_date=None):
    """Add the latest figures, weekly change, pace and series to each account, and return the alerts."""
    auj = today_date or date.today()
    alerts_list = []
    series = {}
    # time of the latest reading per account and day
    reading_moment = {}
    for r in register.releves:
        d = (r.get("date") or "").strip()
        if len(d) >= 16 and r.get("compte"):
            reading_moment[(r["compte"], d[:10])] = max(reading_moment.get((r["compte"], d[:10]), ""), d[:16])
    for r in sorted(register.releves, key=lambda r: r.get("date", "")):
        if r.get("compte") not in register.per_id:   # see the unmatched alert below
            continue
        if not day_value(r.get("date")):
            continue
        series.setdefault(r["compte"], []).append(r)

    posts_per_account = {}
    for p in publications:
        if p.get("compte_id"):
            posts_per_account.setdefault(p["compte_id"], []).append(p)

    out = []
    for c in register.accounts_list:
        s = series.get(c["id"], [])
        pts = [{"date": r["date"][:10], "abonnes": register.number(r.get("abonnes")), "likes": register.number(r.get("likes")),
                "vues_28j": register.number(r.get("vues_28j")), "nb_posts": register.number(r.get("nb_posts")),
                "sante": r.get("sante", ""), "source": r.get("source", ""),
                # the reading listed the whole platform: exact posts missing from the registry
                "absents": (lambda m: None if not m else [] if m.group(1) == "aucun" else m.group(1).split())(
                    re.search(rf"posts absents des registres : (aucun|{ID_POST}(?: {ID_POST})*)", r.get("note") or ""))} for r in s]
        last = {}
        for p in pts:  # last known value of each measure, with its date
            for k in ("abonnes", "likes", "vues_28j", "nb_posts"):
                if p[k] is not None:
                    last[k] = (p[k], p["date"])
            if p["nb_posts"] is not None:
                last["absents_np"] = p["absents"]  # None if that line did not read the whole list
            if p["sante"]:
                last["sante"] = (p["sante"], p["date"])
        health_since = None   # first reading of the current run of failed checks
        for p in pts:
            if p["sante"]:
                health_since = None if p["sante"].lower() in HEALTHY else (health_since or p["date"])
        per_date = {}
        for p in pts:  # two readings the same day: the last one wins
            if p["abonnes"] is not None:
                per_date[p["date"]] = p
        ab = [per_date[d] for d in sorted(per_date)]
        delta7 = None
        if len(ab) > 1 and (auj - day_value(ab[-1]["date"])).days <= MAX_READING_DAYS:
            end_value = day_value(ab[-1]["date"])
            ref = [p for p in ab[:-1] if day_value(p["date"]) <= end_value - timedelta(days=7)]
            base = ref[-1] if ref else ab[0]
            delta7 = {"valeur": ab[-1]["abonnes"] - base["abonnes"], "depuis": base["date"]}
        my_items = posts_per_account.get(c["id"], [])
        alive = [p for p in my_items if p["etat"] not in ("supprimée",)]
        # past posts only: scheduled ones count neither for the pace nor against "dormant"
        post_dates = sorted(p["date_pub"] for p in alive if p["etat"] != "programmée" and day_value(p.get("date_pub")) and day_value(p["date_pub"]) <= auj)
        latest_post = post_dates[-1] if post_dates else None
        posts7 = sum(1 for d in post_dates if (auj - day_value(d)).days < 7)
        last_reading = pts[-1]["date"] if pts else None
        # posts counted by the platform that no registry knows (posted before, or by hand),
        # compared with the publications already out at the time of the reading
        np_, np_date = last.get("nb_posts", (None, None))
        np_moment = reading_moment.get((c["id"], np_date)) if np_date else None

        def reading_before(p):  # out before the reading: to the hour when known, else to the day
            if not day_value(p.get("date_pub")) or not np_date:
                return True
            if np_moment and p.get("heure_pub"):
                return f'{p["date_pub"]} {p["heure_pub"]}' <= np_moment
            return day_value(p["date_pub"]) <= day_value(np_date)
        # TikTok Studio also counts private and scheduled posts;
        # a TikTok post exists as soon as its id is created
        # (the first 32 bits are the time). YouTube without sign-in only shows public videos.
        if c.get("plateforme") == "youtube":
            tracked = sum(1 for p in my_items if p["etat"] == "publiée" and reading_before(p))
        elif c.get("plateforme") == "tiktok":
            def already_created(p):
                created = tiktok_created(p.get("url"))
                if not created or not np_date:
                    return reading_before(p)
                return created <= np_moment if np_moment and len(np_moment) > 10 else created[:10] <= np_date
            tracked = sum(1 for p in my_items if p["etat"] in ("publiée", "privée", "programmée") and already_created(p))
        else:
            tracked = sum(1 for p in my_items if p["etat"] in ("publiée", "privée") and reading_before(p))
        unregistered = max(0, int(np_) - tracked) if np_ is not None else None
        encore = None
        if last.get("absents_np") is not None:  # that line read the whole list
            links = {i for p in my_items if (i := post_id_re(p.get("url")))}
            encore = [i for i in last["absents_np"] if i not in links]  # imported since: no longer missing
            accounts_by = ("publiée",) if c.get("plateforme") == "youtube" else ("publiée", "privée", "programmée")
            without_link = sum(1 for p in my_items if p["etat"] in accounts_by and not p.get("url") and reading_before(p))
            unregistered = max(0, len(encore) - without_link)  # a line without a link may be one of them
        views = sum(p["vues"] or 0 for p in my_items)
        out.append(dict(c, abonnes=last.get("abonnes", (None, None))[0], abonnes_date=last.get("abonnes", (None, None))[1],
                        likes=last.get("likes", (None,))[0], vues_28j=last.get("vues_28j", (None,))[0],
                        sante=last.get("sante", ("",))[0], sante_depuis=health_since, delta7=delta7, serie=pts, nb_publications=len(my_items),
                        nb_vivantes=sum(1 for p in alive if p["etat"] != "programmée"), vues_publications=views if my_items else None, posts7=posts7,
                        derniere_pub=latest_post, dernier_releve=last_reading,
                        posts_plateforme=np_, posts_plateforme_date=np_date, posts_hors_registre=unregistered,
                        posts_absents=sorted(encore) if encore else None,
                                                projets_publies=sorted({p["projet"] for p in my_items}), masque=hidden_flag(c),
                        mail=register.mail_list.get(c["id"], {}).get("mail", ""),
                        mail_a_changer=mail_to_change(c.get("plateforme"), register.mail_list.get(c["id"], {}).get("mail", ""), c.get("projet"))))
        for enrich in plugins.ACCOUNT_ENRICHERS:
            enrich(out[-1], c)

    # hidden accounts skip routine reminders but not the warnings
    all_of = out
    visible_ones = [c for c in all_of if not c["masque"]]
    c_name = lambda c: (c.get("identifiant") or c["id"]) + (" (hidden)" if c["masque"] else "")  # noqa: E731
    active_ones = [c for c in visible_ones if c.get("statut") not in INACTIVE_STATUSES]
    id_name = lambda i: register.per_id.get(i, {}).get("identifiant") or i  # noqa: E731

    # each alert carries its facts; an ignored fact leaves the alert,
    # a new case brings it back
    ignored = []

    def place_it(rule_item, items, fact, faire=None, qui=lambda x: [x["id"]], make=None, who=None):
        """fact(x): fact(s) of a case; make(cases): the alert; who(x): its accounts (`faire` and `qui` are the older
        names of `make` and `who`)."""
        faire, qui = make or faire, who or qui
        already = register.ignored.get(rule_item, set())
        keep_it, set_aside = [], []
        for x in items:
            fs = fact(x)
            fs = [fs] if isinstance(fs, str) else list(fs)
            cv = coverage(already, rule_item, fs)
            (set_aside if cv else keep_it).append((x, cv or fs))
        for items_list, dest in ((keep_it, alerts_list), (set_aside, ignored)):
            if items_list:
                fpc = {}
                for x, fs in items_list:
                    for i in qui(x):
                        fpc.setdefault(i, set()).update(fs)
                dest.append(dict(faire([x for x, _ in items_list]), faits=sorted({f for _, fs in items_list for f in fs}),
                                 faits_par_compte={i: sorted(v) for i, v in fpc.items()}))

    # readings of accounts missing from comptes.tsv
    unknown_ones = [r for r in register.releves if r.get("compte") not in register.per_id]
    place_it("rattachement", unknown_ones, lambda r: f"releve|{r.get('compte')}|{r.get('date')}", qui=lambda r: [],
          faire=
          lambda rs: {"niveau": "attention", "regle": "rattachement", "titre": f"{pl(len(rs), 'update')} for an unknown account",
                      "detail": "comptes/releves.tsv: " + "; ".join(f"\"{r.get('compte')}\" of {fr(r.get('date'))}" for r in rs[:6])
                                + ": not in comptes.tsv", "comptes": []})
    # weekly reading
    # an account created less than a week ago is not late yet
    fresh_one = lambda c: day_value(c.get("cree_le")) and (auj - day_value(c["cree_le"])).days <= MAX_READING_DAYS  # noqa: E731
    steps_read = [c for c in active_ones if (not c["dernier_releve"] and not fresh_one(c))
                   or (c["dernier_releve"] and (auj - day_value(c["dernier_releve"])).days > MAX_READING_DAYS)]
    place_it("releve", steps_read, lambda c: f"{c['id']}|{c['dernier_releve'] or 'jamais'}",
          lambda cs: {"niveau": "attention", "regle": "releve", "titre": f"{pl(len(cs), 'account')} not updated for more than {MAX_READING_DAYS} days",
                      "detail": "Followers, views and the account check must be updated every week (rule 10 of the health report).",
                      "comptes": [c["id"] for c in cs]})
    # status in trouble
    touched = [c for c in out if c.get("statut") in PROBLEM_STATUSES or (c.get("sante") and c["sante"].lower() not in HEALTHY)]
    pb = lambda c: c.get("statut") if c.get("statut") in PROBLEM_STATUSES else c.get("sante")  # noqa: E731
    # one episode: the status, or the check result and the day it started
    episode = lambda c: (f"{c['statut']}@{c['hors_depuis']}" if c.get("hors_depuis") else c["statut"] if c.get("statut") in PROBLEM_STATUSES  # noqa: E731
                         else f"{c.get('sante')}@{c.get('sante_depuis') or '?'}").replace(",", " ").replace("|", " ")
    def problem(cs):
        names_list = ", ".join(f"{c_name(c)} ({STATUS_EN.get(pb(c), pb(c))})" for c in cs[:5])
        return {"niveau": "grave", "regle": "probleme", "titre": f"{pl(len(cs), 'account')} sanctioned or in trouble",
                "detail": f"{names_list}{' …' if len(cs) > 5 else ''}.",
                "comptes": [c["id"] for c in cs]}
    place_it("probleme", touched, lambda c: f"{c['id']}|{episode(c)}", problem)
    for rule in plugins.ACCOUNT_RULES:
        rule({"add": place_it, "accounts": out, "troubled": touched, "episode": episode, "count": pl,
              "raised": alerts_list + ignored})
    # same content on several accounts of one platform
    per_content = {}
    for p in publications:
        if p.get("compte_id") and p["etat"] != "supprimée":
            per_content.setdefault((p["projet"], p["contenu"], p["plateforme"]), set()).add(p["compte_id"])
    twins = [(k, v) for k, v in per_content.items() if len(v) > 1]
    place_it("doublon", twins, lambda kv: "|".join(kv[0]) + "|set=" + ",".join(sorted(kv[1])), qui=lambda kv: sorted(kv[1]),
          faire=
          lambda ds: {"niveau": "grave", "regle": "doublon", "titre": f"{pl(len(ds), 'content item')} posted on several accounts of the same platform",
                      "detail": "Not allowed on the three platforms: each account needs its own variant (rule 2). "
                                + "; ".join(f"{k[1]} ({k[2]})" for k, _ in ds[:8]),
                      "comptes": sorted({i for _, v in ds for i in v})})
    # pace: the last 7 days and the scheduled posts
    start_at = auj - timedelta(days=PACE_DAYS - 1)
    too_much = []
    for c in visible_ones:
        per_day = {}
        for p in posts_per_account.get(c["id"], []):
            j = day_value(p.get("date_pub"))
            if j and j >= start_at and p["etat"] in ("publiée", "programmée"):
                per_day.setdefault(p["date_pub"][:10], []).append(p)
        mx = MAX_POSTS_PER_DAY.get(c.get("plateforme"))
        for d, ps in sorted(per_day.items()):
            future = day_value(d) > auj or any(p["etat"] == "programmée" for p in ps)
            hours = sorted(p["heure_pub"] for p in ps if p.get("heure_pub"))
            if mx and len(ps) > mx:
                when_at = " at " + ", ".join(hours) if len(hours) == len(ps) else ""
                too_much.append((c["id"], d, f"{len(ps)} posts {'planned ' if future else ''}on {fr(d)}{when_at}", f"n={len(ps)}"))
            if c.get("plateforme") == "instagram":
                for a, b in zip(hours, hours[1:]):
                    try:
                        gap = (datetime.strptime(b, "%H:%M") - datetime.strptime(a, "%H:%M")).seconds / 3600
                    except ValueError:
                        continue
                    if gap < INSTAGRAM_GAP_H:
                        too_much.append((c["id"], d, f"two posts {'planned ' if future else ''}{gap:.1f} h apart on {fr(d)} ({a} and {b})", f"{a}-{b}"))
    place_it("rythme", too_much, lambda t: f"{t[0]}|{t[1]}|{t[3]}", qui=lambda t: [t[0]], faire=
          lambda ts: {"niveau": "attention", "regle": "rythme", "titre": f"Posting too often on {pl(len({t[0] for t in ts}), 'account')}",
                      "detail": "; ".join(f"{id_name(t[0])}: {t[2]}" for t in ts[:6]) + (" …" if len(ts) > 6 else "")
                                + ". Guideline: TikTok and YouTube, 1 to 3 posts a day; Instagram, no two posts a few hours apart (rule 7).",
                      "comptes": sorted({t[0] for t in ts})})
    # dormant accounts
    dormant = [c for c in active_ones if c.get("statut") == "actif" and (not c["derniere_pub"] or (auj - day_value(c["derniere_pub"])).days > DORMANT_DAYS)]
    place_it("dormant", dormant, lambda c: f"{c['id']}|{c['derniere_pub'] or 'aucune'}",
          lambda cs: {"niveau": "info", "regle": "dormant", "titre": f"{pl(len(cs), 'active account')} with no post for more than {DORMANT_DAYS} days",
                      "detail": "Or with no post recorded in the records at all.", "comptes": [c["id"] for c in cs]})
    # posts the platform shows and no registry follows (fact: their ids when read,
    # else their number)
    holes = [c for c in visible_ones if c.get("posts_hors_registre")]
    place_it("hors_registre", holes, lambda c: [f"{c['id']}|id={i}" for i in c["posts_absents"]] if c.get("posts_absents")
          else f"{c['id']}|n={c['posts_hors_registre']}",
          lambda cs: {"niveau": "info", "regle": "hors_registre",
                      "titre": f"{pl(sum(c['posts_hors_registre'] for c in cs), 'live post')} missing from the records",
                      "detail": "The platform counts more than the records do (posts from before this board, made by hand or by the client): "
                                + "; ".join(f"{c_name(c)}: {c['posts_hors_registre']} out of {c['posts_plateforme']} at the update of {fr(c['posts_plateforme_date'])}" for c in cs[:6])
                                + ". To add them: ledger.py import-content, then ledger.py publication.",
                      "comptes": [c["id"] for c in cs]})
    # publications without a known account
    orphan_rows = [p for p in publications if not p.get("compte_id")]
    place_it("rattachement", orphan_rows, lambda p: f"pub|{p['plateforme']}|{p['compte'] or p['url'] or '?'}", qui=lambda p: [],
          faire=
          lambda ps: {"niveau": "attention", "regle": "rattachement", "titre": f"{pl(len(ps), 'post')} attached to no known account",
                      "detail": "Add the account to comptes/comptes.tsv, or its former name in the alias column: "
                                + "; ".join(sorted({f"{p['plateforme']} \"{p['compte'] or p['url'] or '?'}\"" for p in ps})[:6]),
                      "comptes": []})
    order = {"grave": 0, "attention": 1, "info": 2}
    alerts_list.sort(key=lambda a: order[a["niveau"]])
    ignored.sort(key=lambda a: order[a["niveau"]])
    for c in all_of:  # each account knows its open alerts
        c["alertes"] = sorted({a["regle"] for a in alerts_list if c["id"] in a["comptes"]})
    return all_of, alerts_list, ignored


former_names.install(__name__)
