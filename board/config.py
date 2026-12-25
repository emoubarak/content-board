"""Every value that depends on the installation, read once from the environment and an optional instance file.

The instance folder (CONTENT_BOARD_HOME or BOARD_HOME, default ~/.config/content-board) may hold `instance.env`
(KEY=value lines), `config.toml` and `secrets.env`; `$VAR` and `~` are expanded and the real environment wins. See docs/instance.md for the list of settings.
"""
import os
import tomllib

CODE = os.path.dirname(os.path.abspath(__file__))


def _expand(value):
    return os.path.expanduser(os.path.expandvars(value.strip().strip('"').strip("'")))


# CONTENT_BOARD_HOME is the shared name of the instance folder; BOARD_HOME, the first one, keeps working.
HOME = _expand(os.environ.get("CONTENT_BOARD_HOME") or os.environ.get("BOARD_HOME") or "~/.config/content-board")
FILE = _expand(os.environ.get("CONTENT_BOARD_CONFIG") or os.path.join(HOME, "config.toml"))


def _load_lines(path):
    """KEY=value lines (instance.env, secrets.env). What is already set wins."""
    try:
        with open(path, encoding="utf-8") as f:
            for line in f:
                key, sep, value = line.partition("=")
                if sep and not line.lstrip().startswith("#"):
                    os.environ.setdefault(key.strip(), _expand(value))
    except FileNotFoundError:
        pass


ENGINE = {}


def _load_toml(path):
    """config.toml: `root = "..."` sets BOARD_ROOT; `host`, `port` and full BOARD_* names are taken as they are."""
    try:
        with open(path, "rb") as f:
            data = tomllib.load(f)
    except FileNotFoundError:
        return
    except (tomllib.TOMLDecodeError, OSError) as error:
        raise SystemExit(f"content-board: cannot read {path}: {error}") from error
    if isinstance(data.get("engine"), dict):   # [engine]: the model the owner chose, see model_engine.py
        ENGINE.update(data.pop("engine"))
    for key, value in data.items():
        name = key.upper()
        if name not in ("HOST", "PORT") and not name.startswith("BOARD_"):
            name = "BOARD_" + name
        if isinstance(value, list):
            value = ",".join(map(str, value))
        elif isinstance(value, bool):
            value = "1" if value else "0"
        os.environ.setdefault(name, _expand(str(value)))


if "CONTENT_BOARD_HOME" in os.environ:
    os.environ.setdefault("BOARD_HOME", HOME)
_load_lines(os.path.join(HOME, "instance.env"))
_load_toml(FILE)
_load_lines(os.path.join(HOME, "secrets.env"))


def get(key, default=""):
    return os.environ.get(key) or default


def flag(key):
    return get(key).lower() in ("1", "true", "yes", "on")


def names(key):
    return [x.strip() for x in get(key).split(",") if x.strip()]


# Folder holding the projects, the account registry and the guides.
ROOT = os.path.realpath(_expand(get("BOARD_ROOT", os.path.join(HOME, "content"))))   # media are resolved: so is the root
STATE = os.path.abspath(_expand(get("BOARD_STATE", os.path.join(HOME, "state"))))
CACHE = os.path.join(STATE, "cache")
HOST = get("HOST", "127.0.0.1")
PORT = int(get("PORT", "8430"))
