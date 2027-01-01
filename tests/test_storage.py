"""Stored key names: both languages read the same, migration keeps every data line and round-trips."""
import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path[:0] = [os.path.join(REPO, "board"), os.path.join(REPO, "demo")]

import test_board  # noqa: E402,F401  (a temporary instance, never the one of this computer)
import make_demo  # noqa: E402
import storage  # noqa: E402

READ = """
import json, sys
sys.path.insert(0, sys.argv[1])
import api, collect
data = collect.collecter()
query = {"id": ["tt-lantern"], "projet": ["lantern-stories"]}
def clean(v):
    if isinstance(v, dict):
        return {k: clean(x) for k, x in v.items() if k != "genere"}
    return [clean(x) for x in v] if isinstance(v, (list, tuple)) else v
print(json.dumps(clean({"data": data, "views": {n: v(data, query) for n, v in list(api.VUES.items())}}), sort_keys=True, default=str))
"""


def contents(root):
    out = {}
    for folder, _, names in os.walk(root):
        if ".content-board-backup" in folder or ".git" in folder:
            continue
        for name in names:
            if name.endswith((".tsv", ".json")):
                with open(os.path.join(folder, name), "rb") as f:
                    out[os.path.relpath(os.path.join(folder, name), root)] = f.read()
    return out


class Storage(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix="content-board-keys-")
        self.root = os.path.join(self.tmp, "content")
        make_demo.main(self.root)
        self.env = dict(os.environ, HOME=self.tmp, BOARD_HOME=os.path.join(self.tmp, "instance"), BOARD_ROOT=self.root,
                        BOARD_STATE=os.path.join(self.tmp, "state"))
        self.env.pop("BOARD_STORAGE_KEYS", None)
        self.addCleanup(shutil.rmtree, self.tmp, ignore_errors=True)

    def run_board(self, *args, **env):
        done = subprocess.run([sys.executable, *args], capture_output=True, text=True, env=dict(self.env, **env))
        self.assertEqual(done.returncode, 0, done.stderr)
        return done.stdout

    def read(self):
        return json.loads(self.run_board("-c", READ, os.path.join(REPO, "board")))

    def header(self, name):
        with open(os.path.join(self.root, name), encoding="utf-8") as f:
            return f.readline().rstrip("\n").split("\t")

    def test_names_are_one_to_one(self):
        self.assertEqual(len(storage.FRENCH), len(storage.ENGLISH))
        self.assertEqual(len(storage.JSON_FRENCH), len(storage.JSON_ENGLISH))
        self.assertFalse(set(storage.FRENCH) & set(storage.ENGLISH))

    def test_every_column_list_of_the_code_survives_both_languages(self):
        import importlib
        os.environ.setdefault("BOARD_HOME", os.path.join(self.tmp, "instance"))
        lists = {}
        for name in ("accounts", "ledger", "collect", "formats", "styles", "comments_youtube", "tiktok_inbox"):
            for key, value in vars(importlib.import_module(name)).items():
                if ("COLS" in key or "FIELDS" in key) and isinstance(value, list) and value[0] in ("id", "date", "conversation", "contenu"):
                    lists[f"{name}.{key}"] = value
        self.assertIn("tiktok_inbox.MESSAGE_FIELDS", lists)
        for label, columns in lists.items():
            for language in ("en", "fr"):
                with self.subTest(label, language=language):
                    self.assertEqual(storage.internal(storage.stored(columns, language)), columns)

    def test_migration_keeps_data_reads_the_same_and_round_trips(self):
        before_bytes, before = contents(self.root), self.read()
        dry = storage.migrate(self.root, "en", out=lambda _: None)
        self.assertTrue(dry)
        self.assertEqual(contents(self.root), before_bytes)
        storage.migrate(self.root, "en", apply=True, out=lambda _: None)
        self.assertEqual(self.header("comptes/comptes.tsv")[:4], ["id", "platform", "handle", "name"])
        for name, raw in contents(self.root).items():
            if name.endswith(".tsv"):
                self.assertEqual(raw.split(b"\n")[1:], before_bytes[name].split(b"\n")[1:], name)
        self.assertEqual(self.read(), before)
        self.assertEqual(storage.migrate(self.root, "en", apply=True, out=lambda _: None), [])
        storage.migrate(self.root, "fr", apply=True, out=lambda _: None)
        for name, raw in contents(self.root).items():
            if name.endswith(".tsv"):
                self.assertEqual(raw, before_bytes[name], name)
            else:
                self.assertEqual(json.loads(raw), json.loads(before_bytes[name]), name)

    def test_writes_follow_the_language_of_the_file(self):
        ledger = os.path.join(REPO, "board", "ledger.py")
        storage.migrate(self.root, "en", apply=True, out=lambda _: None)
        header = self.header("comptes/releves.tsv")
        self.run_board("-I", ledger, "compte", "tt-lantern", "--abonnes", "4321", "--source", "test")
        self.run_board("-I", ledger, "edit-account", "tt-lantern", "--pays", "FR")
        self.assertEqual(self.header("comptes/releves.tsv"), header)
        self.assertIn("country", self.header("comptes/comptes.tsv"))
        self.assertNotIn("pays", self.header("comptes/comptes.tsv"))
        account = next(c for c in self.read()["data"]["comptes"] if c["id"] == "tt-lantern")
        self.assertEqual((account["abonnes"], account["pays"]), (4321, "FR"))

    def test_new_files_are_english_unless_asked(self):
        ledger = os.path.join(REPO, "board", "ledger.py")
        for language, expected in ((None, "project"), ("french", "projet")):
            with self.subTest(language):
                path = os.path.join(self.root, "comptes", "projets-masques.tsv")
                if os.path.exists(path):
                    os.remove(path)
                env = {"BOARD_STORAGE_KEYS": language} if language else {}
                self.run_board("-I", ledger, "project-hidden", "orbit-facts", "oui", "--source", "test", **env)
                self.assertEqual(self.header("comptes/projets-masques.tsv")[1], expected)


if __name__ == "__main__":
    unittest.main()
