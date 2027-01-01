#!/usr/bin/env python3
"""Write a synthetic content folder (fictional projects, accounts, posts and scripts): python3 demo/make_demo.py <folder>."""
import json, os, random, shutil, subprocess, sys
from datetime import date, timedelta


def tsv(path, rows):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8", newline="") as f:
        f.writelines("\t".join(str(v) for v in r) + "\n" for r in rows)


def js(path, data):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=1)


def main(root, today=None):
    today = today or date.today()
    day = lambda n: (today + timedelta(days=n)).isoformat()
    rnd = random.Random(7)
    accounts = [("tt-lantern", "tiktok", "@lantern.demo", "Lantern", "lantern-stories"),
                ("yt-lantern", "youtube", "@lanterndemo", "Lantern", "lantern-stories"),
                ("ig-lantern", "instagram", "@lantern.demo", "Lantern", "lantern-stories"),
                ("tt-orbit", "tiktok", "@orbit.demo", "Orbit", "orbit-facts"),
                ("yt-orbit", "youtube", "@orbitdemo", "Orbit", "orbit-facts")]
    head = ["id", "plateforme", "identifiant", "nom", "alias", "projet", "pays", "langue", "statut", "cree_le"]
    tsv(os.path.join(root, "comptes", "comptes.tsv"),
        [head] + [[i, p, h, n, "", pr, "US", "en", "actif", day(-90)] for i, p, h, n, pr in accounts])
    reads = [["date", "compte", "abonnes", "likes", "vues_28j", "nb_posts", "sante", "source", "note"]]
    for k, (i, *_) in enumerate(accounts):
        base = 200 + 150 * k
        for n in range(-28, 1, 7):
            base += rnd.randint(5, 90)
            reads.append([day(n), i, base, base * 6, base * 20, "", "ok", "demo", ""])
    tsv(os.path.join(root, "comptes", "releves.tsv"), reads)
    projects = {"lantern-stories": ("Lantern Stories", "#ff9f0a", ["the lighthouse keeper", "a map with no roads", "the night train",
                                                                   "seven paper boats", "the clock that ran late", "salt and lantern light"]),
                "orbit-facts": ("Orbit Facts", "#0a84ff", ["why the moon drifts away", "a day longer than a year", "rain made of glass",
                                                           "the loudest sound recorded"])}
    for pid, (name, colour, titles) in projects.items():
        base = os.path.join(root, pid)
        js(os.path.join(base, "projet.json"), {"nom": name, "couleur": colour, "description": "Fictional demo project",
                                               "contenus": [{"motif": "ep*/video.json", "type": "video"}],
                                               "registres": [{"fichier": "publications.tsv"}]})
        posts = [["contenu", "plateforme", "compte", "url", "date_pub", "etat", "vues", "likes", "date_releve", "source", "note"]]
        for n, title in enumerate(titles, 1):
            ep = f"ep{n:02d}-" + title.replace(" ", "-")
            js(os.path.join(base, ep, "video.json"), {"titre": title.capitalize()})
            with open(os.path.join(base, ep, "script-a-relire.txt"), "w", encoding="utf-8") as f:
                f.write(f"# Demo script\nH01 narrator | Tonight, {title}.\nA01 narrator | Nobody noticed at first.\nA02 narrator | Then everyone did.\n")
            if n == len(titles):
                continue  # the last one is still being prepared
            when = -3 * (len(titles) - n) + 4
            for i, platform, *rest in accounts:
                if rest[-1] != pid:
                    continue
                state = "programmée" if when > 0 else "publiée"
                first = rnd.randint(200, 4000)
                for read, views in ((day(when + 1), first), (day(0), first + rnd.randint(0, 3000))):
                    if state == "publiée" and read > day(0):
                        continue
                    posts.append([ep, platform, i, "", f"{day(when)} {10 + n:02d}:00", state,
                                  views if state == "publiée" else "", views // 12 if state == "publiée" else "",
                                  read if state == "publiée" else "", "demo", ""])
        tsv(os.path.join(base, "publications.tsv"), posts)
    tsv(os.path.join(root, "lantern-stories", "idees-retenues.tsv"),
        [["groupe", "ordre", "titre", "pitch", "format", "statut", "priorite", "source", "doc"],
         ["series", 1, "The harbour at dawn", "A quiet follow-up.", "short", "idea", 1, "demo", ""]])
    tsv(os.path.join(root, "lantern-stories", "formats.tsv"),
        [["id", "nom", "nom_en", "statut", "debut", "contenus", "reference", "description", "verdict"],
         ["slow", "Slow story", "Slow story", "actif", day(-30), "ep*", "", "One voice, still images.", ""]])
    tsv(os.path.join(root, "lantern-stories", "rattrapage.tsv"), [["ordre", "episode", "en", "note"], [1, "ep01", "", ""], [2, "ep02", "", ""]])
    js(os.path.join(root, "lantern-stories", "catchup.json"), {"columns": [["tt-lantern", "source"], ["yt-lantern", "source"]]})
    os.makedirs(os.path.join(root, "docs"), exist_ok=True)
    with open(os.path.join(root, "docs", "getting-started.md"), "w", encoding="utf-8") as f:
        f.write("# Getting started\n\nA guide is any Markdown file under `docs/`.\n")


def series(root, today=None):
    """Two series and one piece of each waiting for a decision, for the first look at the page (not used by the tests)."""
    today = today or date.today()
    day = lambda n: f"{today + timedelta(days=n):%Y-%m-%d}"
    steps = {"find": {"tool": "Old almanacs"}, "write": {"tool": "Your model"}, "make": {"tool": "Still images and one voice"}, "check": {"tool": "Sound, length, words"}}
    for pid, ident, name, about, trust, accounts in (
            ("lantern-stories", "lantern-nightly", "Lantern nightly", "One quiet story a night.", "asks", ("tt-lantern", "yt-lantern")),
            ("orbit-facts", "orbit-weekly", "Orbit weekly", "One fact about the sky, every week.", "own", ("tt-orbit", "yt-orbit"))):
        js(os.path.join(root, pid, "series.json"), {"series": [{
            "id": ident, "name": name, "kind": "video", "about": about, "trust": trust, "goal": 5, "since": day(-1), "contents": ["night-*"],
            "accounts": list(accounts), "publish": [{"account": a, "time": "19:00"} for a in accounts], "steps": steps,
            "rules": [{"text": "No jump scare", "since": day(-6), "from": "your correction"}], "orders": []}]})
    base = os.path.join(root, "lantern-stories", "night-of-the-empty-station")
    js(os.path.join(base, "video.json"), {"titre": "The last train at the empty station"})
    with open(os.path.join(base, "caption.txt"), "w", encoding="utf-8") as f:
        f.write("The last train stopped. Nobody got off.\n#stories #night\n")
    os.makedirs(os.path.join(base, "rendu"), exist_ok=True)
    video = os.path.join(base, "rendu", "night-of-the-empty-station.mp4")
    if shutil.which("ffmpeg"):
        subprocess.run(["ffmpeg", "-v", "error", "-y", "-f", "lavfi", "-i", "gradients=s=540x960:c0=0x1a2340:c1=0xd98e4a:duration=4:speed=0.02", "-pix_fmt", "yuv420p", video], check=False)
    sheet = os.path.join(root, "lantern-stories", "projet.json")
    with open(sheet, encoding="utf-8") as f:
        kept = json.load(f)
    kept["contenus"].append({"motif": "night-*/video.json", "type": "video", "rendus": ["{dossier}/rendu/*.mp4"]})
    js(sheet, kept)


if __name__ == "__main__":
    if len(sys.argv) != 2:
        sys.exit(__doc__)
    main(sys.argv[1])
    series(sys.argv[1])
    print("demo content written to", sys.argv[1])
