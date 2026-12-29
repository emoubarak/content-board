"""Optional bridge to browsie (https://github.com/mahdidaemon/browsie) for the browser-driven modules.
Off until BOARD_BROWSER_ADMIN names its `bin/admin` command."""
import os

import config

ADMIN = os.path.expanduser(config.get("BOARD_BROWSER_ADMIN"))
# browsie data folder (task files, state.db) and machine-wide folder (exit-tz.json)
HOME = os.path.expanduser(config.get("BOARD_BROWSER_HOME") or config.get("BROWSIE_HOME")
                          or os.path.dirname(os.path.dirname(ADMIN)))
DATA = os.path.join(HOME, "data")
SHARED = os.path.expanduser(config.get("BROWSIE_SHARED") or "~/.local/share/browsie")
OFF = ("Browser modules are off: set BOARD_BROWSER_ADMIN to the `bin/admin` command of browsie "
       "(https://github.com/mahdidaemon/browsie), in instance.env. See docs/modules.md.")


def require():
    if not ADMIN or not os.path.exists(ADMIN):
        raise RuntimeError(OFF)
    return ADMIN
