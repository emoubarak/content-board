"""Optional add-ons of an installation: every *.py of BOARD_PLUGINS (a folder) fills the registries below, every *.js
there is served to the page after BOARD_UI_SCRIPT. Loaded by the web server only, never by the publishers. With no
folder, every registry is empty and nothing changes. See docs/plugins.md."""
import importlib.util, os, sys, traceback

import config

ROUTES = {}             # "/api/<name>": fn(query) -> JSON value
ACCOUNT_ENRICHERS = []  # fn(account, row): add fields to an account, before the rules
ACCOUNT_RULES = []      # fn(ctx): add alerts, or extend the ones already raised (ctx["add"](rule, cases, fact, make=, who=); see accounts.place_it)
ACCOUNT_RULE_NAMES = [] # rule names the ledger accepts for "ignore this alert"
ACCOUNT_FACETS = {}     # "name": fn(account) -> value or list, a filter of the Accounts page
ACCOUNT_GROUPS = {}     # "name": fn(account) -> label, a grouping of the Accounts page
PROJECT_TABS = []       # (name, tab it follows, fn(project_id, data) -> bool)
IMPORT_CHECKS = []      # fn(row) -> problem text or None, run by `ledger.py import-accounts` before anything is written
SCRIPT_CHECKS = {}      # "name": (field, fn(spoken_text) -> bool), a flag of the Scripts page
FILES = []              # loaded .py files, watched by the server


def folder():
    p = config.get("BOARD_PLUGINS")
    return os.path.abspath(os.path.expandvars(os.path.expanduser(p))) if p else ""


def files(ext):
    d = folder()
    return sorted(os.path.join(d, n) for n in os.listdir(d) if n.endswith(ext)) if d and os.path.isdir(d) else []


def load():
    """Import each plugin once. A broken one is reported and skipped: the board still starts."""
    for path in files(".py"):
        name = "board_plugin_" + os.path.basename(path)[:-3].replace("-", "_")
        if name in sys.modules:
            continue
        try:
            spec = importlib.util.spec_from_file_location(name, path)
            module = importlib.util.module_from_spec(spec)
            sys.modules[name] = module
            spec.loader.exec_module(module)
            FILES.append(path)
        except Exception:  # noqa: BLE001
            sys.modules.pop(name, None)
            print(f"plugin {path} not loaded:\n{traceback.format_exc()}", file=sys.stderr, flush=True)


def ui_script():
    """The page labels of the installation, then the plugin scripts."""
    paths = [p for p in [config.get("BOARD_UI_SCRIPT")] if p and os.path.isfile(p)] + files(".js")
    out = []
    for p in paths:
        with open(p, "rb") as f:
            out.append(f.read())
    return b"\n;".join(out)
