#!/usr/bin/env python3
"""Optional embeddings to compare texts by meaning (duplicate comments). Any OpenAI-compatible /v1/embeddings endpoint,
set with `BOARD_EMBEDDINGS_URL` and `BOARD_EMBEDDINGS_MODEL`; without it nothing is called and only exact texts match.

Vectors are kept on disk (SQLite, one per hashed text: sha256 of the model and the text), so a text already seen never
calls the model again. No failure is fatal: if the server does not answer, `vectors` returns None (one try per process,
not one delay per text) and the caller keeps its behaviour without embeddings.

    python3 board/embeddings.py "text one" "text two"      # cosine of two texts
"""
import hashlib
import json
import math
import os
import sqlite3
import struct
import sys
import urllib.request

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import config  # noqa: E402

URL = config.get("BOARD_EMBEDDINGS_URL")
MODEL = config.get("BOARD_EMBEDDINGS_MODEL")
CACHE = os.path.expanduser(config.get("BOARD_EMBEDDINGS_CACHE") or os.path.join(config.CACHE, "embeddings.sqlite"))
MAX_CHARS = 3000   # about 1000 tokens: well under the 2048 of small embedding models
BATCH = 32         # texts per call
TIMEOUT = 60       # seconds: the first call may load the model

_state = {"down": False}
_base = {}


def _connect():
    if CACHE not in _base:
        os.makedirs(os.path.dirname(CACHE), exist_ok=True)
        b = sqlite3.connect(CACHE, timeout=30)
        b.execute("create table if not exists vecteurs(cle text primary key, dim integer, v blob)")
        _base[CACHE] = b
    return _base[CACHE]


def key(text_value):
    return hashlib.sha256(f"{MODEL}\0{text_value}".encode()).hexdigest()


def _read(c):
    try:
        r = _connect().execute("select dim, v from vecteurs where cle=?", (c,)).fetchone()
    except sqlite3.Error:
        return None
    return list(struct.unpack(f"{r[0]}f", r[1])) if r else None


def _write(c, v):
    try:
        b = _connect()
        b.execute("insert or replace into vecteurs values(?,?,?)", (c, len(v), struct.pack(f"{len(v)}f", *v)))
        b.commit()
    except sqlite3.Error:
        pass   # unreadable or locked cache: the vector still serves this time


def _normalize(v):
    n = math.sqrt(sum(x * x for x in v)) or 1.0
    return [x / n for x in v]


def _call(texts):
    req = urllib.request.Request(URL, data=json.dumps({"model": MODEL, "input": texts}).encode(),
                                 headers={"content-type": "application/json"})
    with urllib.request.urlopen(req, timeout=TIMEOUT) as r:
        d = json.load(r)["data"]
    d = sorted(d, key=lambda x: x.get("index", 0))
    if len(d) != len(texts):
        raise ValueError("unexpected number of vectors")
    return [_normalize(x["embedding"]) for x in d]


def available():
    """True while no call failed in this process."""
    return not _state["down"]


def vectors(texts):
    """One normalised vector per text (same order), or None when a vector had to be computed and the server is not there.
    An empty text has no vector (None at its place)."""
    clean = [(t or "").strip()[:MAX_CHARS] for t in texts]
    out, missing = [None] * len(clean), {}
    for i, t in enumerate(clean):
        if not t:
            continue
        v = _read(key(t)) if URL else None
        if v is not None:
            out[i] = v
        else:
            missing.setdefault(t, []).append(i)
    if missing:
        if _state["down"] or not URL:
            return None
        todo = list(missing)
        try:
            for k in range(0, len(todo), BATCH):
                chunk = todo[k:k + BATCH]
                for t, v in zip(chunk, _call(chunk)):
                    _write(key(t), v)
                    for i in missing[t]:
                        out[i] = v
        except Exception as e:  # noqa: BLE001 : server off, model absent, unreadable answer: no other try in this process
            _state["down"] = True
            print(f"[embeddings] unavailable ({str(e)[:100]}): going on without embeddings", file=sys.stderr)
            return None
    return out


def cosine(a, b):
    return sum(x * y for x, y in zip(a, b))


def group(vs, threshold):
    """Groups of indices whose cosine with the FIRST of the group reaches the threshold (no chaining: "A close to B close
    to C" does not put A with C). Input order kept, a None vector stays alone."""
    groups = []
    for i, v in enumerate(vs):
        if v is not None:
            for g in groups:
                if vs[g[0]] is not None and cosine(v, vs[g[0]]) >= threshold:
                    g.append(i)
                    break
            else:
                groups.append([i])
        else:
            groups.append([i])
    return groups


if __name__ == "__main__":
    if len(sys.argv) != 3:
        sys.exit(__doc__)
    found = vectors(sys.argv[1:])
    print("unavailable" if not found else f"{cosine(*found):.3f}")
