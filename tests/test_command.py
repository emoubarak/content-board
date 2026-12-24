"""The content-board command: settings from the instance folder, modules passed through."""
import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest

COMMAND = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "content-board")


class Command(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix="content-board-cmd-")
        self.addCleanup(shutil.rmtree, self.tmp, ignore_errors=True)
        self.env = {"PATH": os.environ["PATH"], "HOME": self.tmp}

    def run_command(self, *args, **env):
        return subprocess.run([sys.executable, COMMAND, *args], capture_output=True, text=True, env=dict(self.env, **env))

    def write(self, name, text):
        with open(os.path.join(self.tmp, name), "w", encoding="utf-8") as f:
            f.write(text)

    def test_old_and_new_settings(self):
        self.write("instance.env", "BOARD_ROOT=~/old\n")
        for variable in ("BOARD_HOME", "CONTENT_BOARD_HOME"):
            done = self.run_command("config", **{variable: self.tmp})
            self.assertEqual(json.loads(done.stdout)["root"], os.path.join(self.tmp, "old"), done.stderr)
        self.write("config.toml", 'port = 9999\ntimezone = "Europe/Paris"\n')
        self.write("secrets.env", "BOARD_GOOGLE_CLIENT_SECRET=hunter2\n")
        out = self.run_command("config", CONTENT_BOARD_HOME=self.tmp).stdout
        self.assertEqual(json.loads(out)["port"], 9999)
        self.assertNotIn("hunter2", out)

    def test_module_passthrough(self):
        done = self.run_command("migrate", CONTENT_BOARD_HOME=self.tmp, BOARD_ROOT=self.tmp)
        self.assertEqual(done.returncode, 0, done.stderr)
        self.assertIn("dry run", done.stdout)


if __name__ == "__main__":
    unittest.main()
