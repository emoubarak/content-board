"""Every value that depends on the installation, read once from the environment and an optional instance file.

BOARD_HOME (default ~/.config/content-board) may hold `instance.env` (KEY=value lines; `$VAR` and `~` are expanded and
the real environment wins). See docs/instance.md for the list of settings.
"""
import os

CODE = os.path.dirname(os.path.abspath(__file__))


def _expand(value):
    return os.path.expanduser(os.path.expandvars(value.strip().strip('"').strip("'")))


HOME = _expand(os.environ.get("BOARD_HOME") or "~/.config/content-board")
try:
    with open(os.path.join(HOME, "instance.env"), encoding="utf-8") as _f:
        for _line in _f:
            _key, _sep, _value = _line.partition("=")
            if _sep and not _line.lstrip().startswith("#"):
                os.environ.setdefault(_key.strip(), _expand(_value))
except FileNotFoundError:
    pass


def get(key, default=""):
    return os.environ.get(key) or default


def flag(key):
    return get(key).lower() in ("1", "true", "yes", "on")


def names(key):
    return [x.strip() for x in get(key).split(",") if x.strip()]


# Folder holding the projects, the account registry and the guides.
ROOT = os.path.abspath(_expand(get("BOARD_ROOT", os.path.join(HOME, "content"))))
STATE = os.path.abspath(_expand(get("BOARD_STATE", os.path.join(HOME, "state"))))
CACHE = os.path.join(STATE, "cache")
HOST = get("HOST", "127.0.0.1")
PORT = int(get("PORT", "8430"))
