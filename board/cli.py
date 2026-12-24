"""Older spellings of commands and flags stay accepted: they are rewritten before argparse reads them, so that
--help only shows the English surface."""
import sys


def translate(argv=None, flags=None, commands=None):
    argv = list(sys.argv[1:] if argv is None else argv)
    if commands and argv and argv[0] in commands:
        argv[0] = commands[argv[0]]
    out = []
    for i, word in enumerate(argv):
        if word == "--":
            return out + argv[i:]
        name, sep, value = word.partition("=")
        out.append(flags[name] + sep + value if flags and name in flags else word)
    return out


def values(mapping):
    """argparse `type` for a stored value that also has an English spelling."""
    return lambda v: mapping.get(v, v)


# flags shared by the publishers
PUBLISHER = {"--compte": "--account", "--quand": "--when", "--legende": "--caption", "--fichier": "--video",
             "--essai": "--dry-run", "--file": "--queue"}
