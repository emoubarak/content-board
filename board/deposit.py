"""A finished video dropped in the page: it becomes a piece of its project, ready to plan.

It is stored like every other piece: <project>/drop-<day>-<words>/{video.json, legende.txt, rendu/<same name>.mp4}. The project
learns the pattern `drop-*` once, in its projet.json.
"""
import json
import os
import re
import shutil
from datetime import date

import config
import plan
import storage
import today

MAX, KEEP_FREE = 4 << 30, 5 << 30
PATTERN = {"motif": "drop-*/video.json", "type": "vidéo verticale", "rendus": ["{dossier}/rendu/*.mp4"]}


def receive(project, title, caption, stream, size):
    """Writes the file while it arrives; nothing stays behind when it stops halfway."""
    project = today.project_of({"project": project})
    title = today.text_of({"title": title}, "title", 160, True)
    caption = today.text_of({"caption": caption}, "caption", 5000)
    if not 0 < size <= MAX:
        raise today.Refused("this file is empty or larger than 4 GB")
    if shutil.disk_usage(config.ROOT).free - size < KEEP_FREE:
        raise today.Refused("not enough free space on the disk")
    words = "-".join(re.findall(r"[a-z0-9]+", plan.slug(title))[:6]) or "video"
    base, n = f"drop-{date.today().isoformat()}-{words}", 1
    while os.path.lexists(os.path.join(config.ROOT, project, base if n == 1 else f"{base}-{n}")):
        n += 1
    ident = base if n == 1 else f"{base}-{n}"
    folder = os.path.join(config.ROOT, project, ident)
    os.makedirs(os.path.join(folder, "rendu"))
    try:
        with open(os.path.join(folder, "rendu", ident + ".mp4"), "xb") as f:
            left, first = size, b""
            while left:
                block = stream.read(min(1 << 20, left))
                if not block:
                    raise today.Refused("the upload stopped before the end")
                if not first:
                    first = block
                    if first[4:8] != b"ftyp":
                        raise today.Refused("only MP4 and MOV videos are read")
                f.write(block)
                left -= len(block)
        if caption:
            with open(os.path.join(folder, "legende.txt"), "w", encoding="utf-8") as f:
                f.write(caption + "\n")
        with open(os.path.join(folder, "video.json"), "w", encoding="utf-8") as f:
            json.dump({"titre": title, "origine": "dropped in the page"}, f, ensure_ascii=False, indent=2)
        plan.change_sheet(project, learn)
    except BaseException:
        shutil.rmtree(folder, ignore_errors=True)
        raise
    return {"content": ident, "project": project}


def learn(sheet):
    key = "contents" if "contents" in sheet and "contenus" not in sheet else "contenus"
    known = storage.keys({key: sheet.get(key) or []}).get("contenus") or []
    if not any(c.get("motif") == PATTERN["motif"] for c in known):
        sheet.setdefault(key, []).append(dict(PATTERN))
