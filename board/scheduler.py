"""The scheduler that runs the series. Optional: without BOARD_SCHEDULER_URL every list is empty and nothing can be started.

Made for routines (https://github.com/mahdidaemon/routines), or any program with the same web API: GET /api/state (tasks,
runs, drafts), GET /api/media, POST /api/draft, /api/launch, /api/pause and /api/create with the X-Routines header.
A reading is kept a few seconds and refreshed in the background, so a page never waits on it twice.
"""
import json
import os
import re
import sys
import threading
import time
import urllib.error
import urllib.parse
import urllib.request

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import config  # noqa: E402

TTL = 15
FAILURES = ("echec", "delai", "interrompu")
PENDING = "a_valider"
_cache = {"t": 0, "d": {}, "error": ""}
_lock = threading.Lock()


class Refused(Exception):
    """The scheduler declined, with the reason to show."""


def url():
    return config.get("BOARD_SCHEDULER_URL").rstrip("/")


def enabled():
    return bool(url())


def _call(path, body=None, timeout=60, raw=False):
    data = None if body is None else json.dumps(body).encode()
    headers = {"X-Routines": "1", "Content-Type": "application/json"} if data else {}
    try:
        with urllib.request.urlopen(urllib.request.Request(url() + path, data, headers), timeout=timeout) as answer:
            content = answer.read()
            return (content, answer.headers.get("Content-Type", "")) if raw else json.loads(content)
    except urllib.error.HTTPError as error:
        try:
            with error:
                d = json.loads(error.read())
            reason = d.get("error") or d.get("erreur")
        except ValueError:
            reason = ""
        raise Refused(reason or f"the scheduler answered {error.code}") from None
    except (OSError, ValueError) as error:
        raise Refused(f"the scheduler does not answer ({type(error).__name__})") from None


def _read():
    try:
        d = _call("/api/state")
        _cache.update(d=d if isinstance(d, dict) else {}, error="", t=time.time())
    except Refused as error:   # the last good reading stays, with the reason it is old
        _cache.update(error=str(error), t=time.time())


def state(fresh=False):
    if not enabled():
        return {}
    if fresh or not _cache["t"]:
        with _lock:
            _read()
    elif time.time() - _cache["t"] > TTL and _lock.acquire(blocking=False):
        def work():
            try:
                _read()
            finally:
                _lock.release()
        threading.Thread(target=work, daemon=True).start()
    return _cache["d"]


def error():
    return _cache["error"] if enabled() else ""


def tasks():
    return {t["id"]: t for t in state().get("tasks", [])}


def runs(task):
    """Newest first."""
    return [r for r in state().get("runs", []) if r.get("task") == task]


def failed(run):
    return run.get("status") in FAILURES


def drafts():
    """What waits for a person, newest first."""
    return [d for d in state().get("drafts", []) if d.get("status") == PENDING]


def _changed(path, body):
    done = _call(path, body)
    state(fresh=True)
    return done


def decide(task, run, draft, action, text=None):
    body = {"task": task, "run": run, "id": str(draft), "action": action}
    return _changed("/api/draft", body if text is None else {**body, "text": text})


def launch(task):
    return _changed("/api/launch", {"id": task})


def pause(task, on):
    return _changed("/api/pause", {"id": task, "paused": bool(on)})


def create(sheet):
    """A new task. Returns its id."""
    return _changed("/api/create", {"sheet": sheet})["id"]


def media(task, run, name):
    if not all(re.fullmatch(r"[\w.-]+", x or "") for x in (task, run, name)):
        raise Refused("no such file")
    return _call("/api/media?" + urllib.parse.urlencode({"task": task, "run": run, "f": name}), raw=True)
