import json, os, sys, tempfile, textwrap, unittest
from unittest import mock

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "board"))
import plugins  # noqa: E402

PLUGIN = """
import plugins
plugins.ROUTES["/api/hello"] = lambda q: {"hello": (q.get("who") or ["world"])[0]}
plugins.SCRIPT_CHECKS["shout"] = ("has_shout", lambda text: "!" in text)
"""


class Plugins(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.addCleanup(plugins.ROUTES.pop, "/api/hello", None)
        self.addCleanup(plugins.SCRIPT_CHECKS.pop, "shout", None)
        self.addCleanup(plugins.FILES.clear)
        self.addCleanup(lambda: [sys.modules.pop(n) for n in list(sys.modules) if n.startswith("board_plugin_")])

    def write(self, name, text):
        with open(os.path.join(self.tmp.name, name), "w") as f:
            f.write(textwrap.dedent(text))

    def test_off_when_absent(self):
        with mock.patch.dict(os.environ, {"BOARD_PLUGINS": "", "BOARD_UI_SCRIPT": ""}):
            plugins.load()
            self.assertEqual((plugins.ROUTES, plugins.ACCOUNT_RULES, plugins.SCRIPT_CHECKS, plugins.FILES), ({}, [], {}, []))
            self.assertEqual(plugins.ui_script(), b"")

    def test_folder_fills_the_registries_and_serves_its_scripts(self):
        self.write("hello.py", PLUGIN)
        self.write("broken.py", "raise RuntimeError('no')")
        self.write("labels.js", "window.BOARD = {}")
        self.write("view.js", "window.BOARD.setup = []")
        env = {"BOARD_PLUGINS": self.tmp.name, "BOARD_UI_SCRIPT": os.path.join(self.tmp.name, "labels.js")}
        with mock.patch.dict(os.environ, env), mock.patch("sys.stderr"):
            plugins.load()
            plugins.load()   # a second call imports nothing again
            self.assertEqual(json.dumps(plugins.ROUTES["/api/hello"]({"who": ["you"]})), '{"hello": "you"}')
            self.assertEqual(len(plugins.FILES), 1)
            self.assertIn(b"window.BOARD.setup", plugins.ui_script())
