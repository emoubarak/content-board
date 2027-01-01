"""One sentence becomes a plan the person reads before anything is created: an order for an existing series, or a new series
that starts in practice. Also adds and edits projects.

    content-board plan "two more stories about the harbour this week"     prints the plan, creates nothing
    content-board plan --do "..."                                           and creates it

The sentence is read by the model engine of config.toml ([engine], see model_engine.py). Without one the page still offers the
series to choose from by hand.
"""
import argparse
import html
import html.parser
import ipaddress
import json
import os
import re
import socket
import sys
import unicodedata
import urllib.parse
import urllib.request

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import config  # noqa: E402
import model_engine  # noqa: E402
import scheduler  # noqa: E402
import series as series_mod  # noqa: E402
import storage  # noqa: E402
import today  # noqa: E402
from today import Refused, text_of  # noqa: E402

COLORS = ("#c9602c", "#1f9d5b", "#30b0c7", "#7b79f0", "#d0487a", "#b58a1b", "#4a7fd6", "#3fa796")
SYSTEM = """You turn one sentence from the owner of several content projects into a plan, as one JSON object and nothing around it.
Two kinds of plan:
{"kind": "order", "series": "<id of an existing series>", "text": "<what to make, for the agent that makes it>", "count": <1 to 10>, "say": "<one short sentence to the owner>"}
{"kind": "series", "project": "<project id>", "name": "<2 to 4 words>", "piece": "video|carousel|post|article", "maker": "<id of a maker, or empty>", "about": "<one sentence>",
 "instructions": "<what the agent does each time, step by step, 4 to 10 lines>", "when": "<systemd OnCalendar, for example Mon *-*-* 09:00>", "say": "<one short sentence to the owner>"}
Choose "order" when an existing series can make it. Choose "series" only for something regular that no series makes.
Use only ids from the lists. Never invent a fact, a figure or an account. "say" is in plain English, without dashes."""


def slug(text):
    flat = unicodedata.normalize("NFKD", text).encode("ascii", "ignore").decode().lower()
    return re.sub(r"[^a-z0-9]+", "-", flat).strip("-")[:48].strip("-")


def read_sentence(body):
    """What the model understood. Nothing is created."""
    text = text_of(body, "text", 1200, True)
    import studio
    view = studio.view()
    wanted = body.get("project") or None
    lines = ["Projects:", *(f"- {p['id']}: {p['name']}. {p['about']}" for p in view["projects"] if p.get("folder")), "Series:",
             *(f"- {s['id']} (project {s['project']}): {s['name']}. {s['about']} Formats: {', '.join(f['name'] for f in s['formats'] if f['state'] == 'Active') or 'free'}" for s in view["series"]),
             "Makers:", *(f"- {p['id']}: {p['name']}. {p['what']}" for p in view["connections"]["plugs"] if p["job"] == "make")]
    if wanted:
        lines.append(f"The owner is looking at the project {wanted}.")
    try:
        answer = model_engine.run(SYSTEM, "\n".join(lines) + f"\n\nThe sentence:\n{text}", "plan", 1500, 150)
        model_engine.check_limit(answer)
        plan = model_engine.parse_json(answer.stdout) if not answer.returncode else None
    except model_engine.UsageLimit as limit:
        raise Refused(f"your model reached its limit, back {limit.lim.get('heure') or 'later'}: choose a series yourself") from None
    except ValueError:
        raise Refused("the sentence was not understood: choose a series yourself") from None
    except (RuntimeError, OSError) as error:
        raise Refused(f"the sentence could not be read ({error}): choose a series yourself") from None
    except Exception as error:  # noqa: BLE001 : subprocess.TimeoutExpired and network errors
        raise Refused(f"the sentence could not be read ({type(error).__name__}): choose a series yourself") from None
    if not isinstance(plan, dict):
        raise Refused("the sentence was not understood: choose a series yourself")
    return {"plan": checked(plan, view)}


def checked(plan, view=None):
    """Only known fields and known ids go further, whoever wrote the plan."""
    kind = plan.get("kind")
    if kind == "order":
        s = series_mod.find(text_of(plan, "series", 80, True))
        try:
            count = max(1, min(10, int(plan.get("count") or 1)))
        except (TypeError, ValueError):
            count = 1
        return {"kind": "order", "series": s["id"], "name": s["name"], "project": s["project"], "trust": s["trust"], "text": text_of(plan, "text", 600, True), "count": count,
                "say": text_of(plan, "say", 300)}
    if kind == "series":
        project = today.project_of(plan)
        piece = plan.get("piece") if plan.get("piece") in series_mod.KINDS else "video"
        when = text_of(plan, "when", 80) or "Mon *-*-* 09:00"
        if not re.fullmatch(r"[\w*,./:~ -]+", when):
            raise Refused("unreadable schedule")
        maker = text_of(plan, "maker", 60)
        if maker and not os.path.isfile(os.path.join(config.ROOT, "plugs", os.path.basename(maker) + ".json")):
            maker = ""
        return {"kind": "series", "project": project, "name": text_of(plan, "name", 60, True), "piece": piece, "maker": maker, "about": text_of(plan, "about", 300),
                "instructions": text_of(plan, "instructions", 4000, True), "when": when, "say": text_of(plan, "say", 300)}
    raise Refused("the sentence was not understood: choose a series yourself")


def instructions(ident, plan, project):
    """What the scheduled task of a new series tells its agent."""
    board = os.path.join(os.path.dirname(HERE), "content-board")
    maker = ""
    if plan["maker"]:
        with open(os.path.join(config.ROOT, "plugs", plan["maker"] + ".json"), encoding="utf-8") as f:
            entry = json.load(f)
        maker = f"Maker: {entry.get('name')}. {entry.get('what', '')} How: {entry.get('use', '')}\n"
    return (f"First run `python3 -I {board} series brief {ident}` and follow it to the letter: it says what was asked for, the rules learned and how to hand over the piece.\n"
            f"You make one {plan['piece']} for the project in {os.path.join(config.ROOT, project)}.\n{maker}{plan['instructions']}\n"
            f"Deliver it in {os.path.join(config.ROOT, project)}/<date>-{ident}-<slug>/ : the render in rendu/, its caption in legende.txt, and video.json with \"titre\".\n"
            "No paid service. Check every picture and every figure before delivering. If a step is blocked, stop there and say exactly why.\n"
            "Then run the `series finish` command given by the brief. You never publish.")


def create(body):
    """Creates what the plan says: the person read it and agreed."""
    plan = checked(body.get("plan") if isinstance(body.get("plan"), dict) else {})
    if plan["kind"] == "order":
        s = series_mod.order(plan["series"], plan["text"], plan["count"])
        said = f"Next in line for {s['name']}"
        if body.get("now"):
            today.run({"series": s["id"]})
            said = f"{s['name']} is making it now"
        return {"said": said, "series": s["id"]}
    ident = base = slug(plan["name"])
    taken, n = {s["id"] for s in series_mod.every()}, 2
    if len(ident) < 2:
        raise Refused("give it a name")
    while ident in taken:
        ident, n = f"{base}-{n}", n + 1
    entry = {"id": ident, "name": plan["name"], "kind": plan["piece"], "about": plan["about"], "trust": "practice", "goal": series_mod.GOAL, "since": f"{today.date.today():%Y-%m-%d}",
             "contents": [f"20??-??-??-{ident}-*"], "accounts": [], "publish": [], "rules": [], "orders": [], "steps": {"plugs": [plan["maker"]]} if plan["maker"] else {}}
    watch(plan["project"], ident)
    if scheduler.enabled():   # the task first: a series without one would never make anything
        sheet = {"name": f"Content: {plan['name']}", "description": plan["about"] or plan["name"], "when": plan["when"], "instructions": instructions(ident, plan, plan["project"]),
                 "output": "resultat", "notify": "echec", "time_limit": 120}
        if config.get("BOARD_SERIES_ENGINE"):
            sheet["engine"] = config.get("BOARD_SERIES_ENGINE")
        entry["task"] = scheduler.create(sheet)
    s = series_mod.add(plan["project"], entry)
    return {"said": f"{s['name']} starts in practice: nothing is published", "series": s["id"]}


def sheet_path(project):
    return os.path.join(config.ROOT, project, "projet.json")


def change_sheet(project, apply):
    with open(sheet_path(project), encoding="utf-8") as f:
        d = json.load(f)
    apply(d)
    tmp = f"{sheet_path(project)}.{os.getpid()}.tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(d, f, ensure_ascii=False, indent=2)
        f.write("\n")
    os.replace(tmp, sheet_path(project))


def watch(project, ident):
    """The board lists the folders this series will deliver."""
    def apply(d):
        key = "contents" if "contents" in d and "contenus" not in d else "contenus"
        known = storage.keys({key: d.get(key) or []}).get("contenus") or []
        if not any(c.get("motif") == "20*/video.json" for c in known):
            d.setdefault(key, []).append({"motif": f"20*-{ident}-*/video.json", "type": "vidéo verticale", "rendus": ["{dossier}/rendu/*"]})
    change_sheet(project, apply)


# ---- projects -----------------------------------------------------------------------------------------------------

class _Head(html.parser.HTMLParser):
    def __init__(self):
        super().__init__()
        self.title, self.meta, self.lang, self._in = "", {}, "", False

    def handle_starttag(self, tag, attrs):
        a = dict(attrs)
        if tag == "html":
            self.lang = (a.get("lang") or "")[:2]
        elif tag == "title":
            self._in = not self.title
        elif tag == "meta" and (a.get("name") or a.get("property")) and a.get("content"):
            self.meta.setdefault((a.get("name") or a.get("property")).lower(), a["content"].strip())

    def handle_endtag(self, tag):
        self._in = self._in and tag != "title"

    def handle_data(self, data):
        if self._in:
            self.title += data


def _public(url):
    """Only the open web is read: an address of this network is refused, redirects included."""
    u = urllib.parse.urlparse(url)
    if u.scheme not in ("http", "https") or not u.hostname or u.port not in (None, 80, 443):
        raise Refused("that is not a website")
    try:
        found = {x[4][0] for x in socket.getaddrinfo(u.hostname, None)}
    except OSError:
        raise Refused(f"{u.hostname} was not found") from None
    if not all(ipaddress.ip_address(x.split("%")[0]).is_global for x in found):
        raise Refused("that address is not public")
    return url


class _Redirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return super().redirect_request(req, fp, code, msg, headers, _public(newurl))


def read_site(body):
    """Name, description, colour and language of a website, or of one sentence when there is no site."""
    text = text_of(body, "text", 300, True)
    if " " in text or "." not in text:
        name = text.split(".")[0].split(",")[0][:40].strip()
        return {"site": {"name": name, "about": text, "color": free_color(), "language": "", "url": ""}}
    url = _public(text if "://" in text else "https://" + text)
    try:
        request = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0 (compatible; content-board)", "Accept": "text/html"})
        with urllib.request.build_opener(_Redirect).open(request, timeout=15) as answer:
            page = answer.read(400_000).decode(answer.headers.get_content_charset() or "utf-8", "replace")
    except (OSError, ValueError) as error:
        raise Refused(f"the site did not answer ({type(error).__name__})") from None
    head = _Head()
    head.feed(page)
    host = urllib.parse.urlparse(url).hostname.removeprefix("www.")
    color = head.meta.get("theme-color", "")
    parts = re.split(r"\s+[|·:–—-]\s+", html.unescape(" ".join(head.title.split())))   # noqa: RUF001 : separators found in titles
    name = head.meta.get("og:site_name") or next((p for p in parts if slug(p).replace("-", "") and slug(p).replace("-", "") in host.replace("-", "")), "") or host.split(".")[0].capitalize()
    gray = re.fullmatch(r"#([0-9a-fA-F]{2})([0-9a-fA-F]{2})([0-9a-fA-F]{2})", color)
    vivid = gray and max(int(x, 16) for x in gray.groups()) - min(int(x, 16) for x in gray.groups()) > 40
    return {"site": {"name": name[:40], "about": (head.meta.get("description") or head.meta.get("og:description") or "")[:300], "color": color if vivid else free_color(),
                     "language": head.lang, "url": url}}


def free_color():
    import studio
    used = {p["color"].lower() for p in studio.view()["projects"]}
    return next((c for c in COLORS if c not in used), COLORS[len(used) % len(COLORS)])


def add_project(body):
    name, about, color = text_of(body, "name", 60, True), text_of(body, "about", 300), text_of(body, "color", 7)
    url = text_of(body, "url", 300)
    ident = slug(name)
    if not ident:
        raise Refused("give it a name")
    folder = os.path.join(config.ROOT, ident)
    if os.path.exists(os.path.join(folder, "projet.json")):
        raise Refused(f"{name} already exists")
    if os.path.exists(folder):
        raise Refused(f"a folder is already called {ident}: choose another name")
    if url and not re.match(r"https?://", url):
        raise Refused("unreadable address")
    os.makedirs(folder)
    d = {"nom": name, "description": about, "statut": "actif", "couleur": color if re.fullmatch(r"#[0-9a-fA-F]{6}", color) else free_color(),
         "voice": text_of(body, "voice", 2000), "sources": [url] if url else [], "contenus": [{"motif": "20*/video.json", "type": "vidéo verticale", "rendus": ["{dossier}/rendu/*"]}],
         "plateformes": [{"plateforme": "site", "compte": urllib.parse.urlparse(url).hostname, "url": url}] if url else [], "registres": [{"fichier": "publications.tsv"}]}
    with open(os.path.join(folder, "projet.json"), "w", encoding="utf-8") as f:
        json.dump(d, f, ensure_ascii=False, indent=2)
        f.write("\n")
    return {"said": f"{name} is here", "project": ident}


def edit_project(body):
    project = today.project_of(body)
    values = {}
    for key, name, limit in (("voice", "voice", 4000), ("about", "description", 400), ("name", "nom", 60)):
        if key in body:
            values[name] = text_of(body, key, limit, key == "name")
    if "color" in body:
        values["couleur"] = text_of(body, "color", 7, True)
        if not re.fullmatch(r"#[0-9a-fA-F]{6}", values["couleur"]):
            raise Refused("unreadable colour")
    if "sources" in body:
        if not isinstance(body["sources"], list) or len(body["sources"]) > 40 or not all(isinstance(x, str) and len(x) < 400 for x in body["sources"]):
            raise Refused("unreadable sources")
        values["sources"] = [x.strip() for x in body["sources"] if x.strip()]
    if not values:
        raise Refused("nothing to change")
    change_sheet(project, lambda d: d.update(values))
    return "Saved"


def edit_series(body):
    """Name, accounts and hours of a series."""
    ident = text_of(body, "series", 80, True)
    values = {}
    if "name" in body:
        values["name"] = text_of(body, "name", 60, True)
    if "auto_up" in body:
        values["auto_up"] = bool(body["auto_up"])
    if "publish" in body:
        import accounts as registry
        import collect
        known = registry.Register(config.ROOT, collect.number).per_id
        rows = body["publish"]
        if not isinstance(rows, list) or not all(isinstance(r, dict) and r.get("account") in known and re.fullmatch(r"([01]\d|2[0-3]):[0-5]\d", str(r.get("time") or "")) for r in rows):
            raise Refused("choose an account and an hour")
        old = {t["account"]: t for t in series_mod.find(ident).get("publish", [])}   # the options of each account stay
        values["publish"] = [{**old.get(r["account"], {}), "account": r["account"], "time": r["time"]} for r in rows]
        values["accounts"] = [r["account"] for r in rows]
    if not values:
        raise Refused("nothing to change")
    series_mod.change(ident, lambda s: s.update(values))
    return "Saved"


today.ACTIONS.update(plan=read_sentence, create=create, read_site=read_site, add_project=add_project, edit_project=edit_project, edit_series=edit_series)


def main(argv=None):
    ap = argparse.ArgumentParser(prog="content-board plan", description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("sentence")
    ap.add_argument("--project")
    ap.add_argument("--do", action="store_true", help="create it at once")
    a = ap.parse_args(argv)
    try:
        plan = read_sentence({"text": a.sentence, "project": a.project})["plan"]
        print(json.dumps(plan, ensure_ascii=False, indent=1))
        if a.do:
            print(create({"plan": plan})["said"])
    except (Refused, series_mod.Refused, scheduler.Refused) as error:
        print(f"refused: {error}", file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    sys.exit(main())
