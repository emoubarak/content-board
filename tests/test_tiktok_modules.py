"""The browser modules: off by default, and the final click is always refused."""
import os
import sys
import unittest
from unittest import mock

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "board"))
import test_board  # noqa: E402,F401  (a temporary instance, never the one of this computer)
import browser  # noqa: E402
import comments_youtube  # noqa: E402
import tiktok_prepare  # noqa: E402
import tiktok_read  # noqa: E402


class OffByDefault(unittest.TestCase):
    def test_no_browser_command_no_call(self):
        with mock.patch.object(browser, "ADMIN", ""), mock.patch("subprocess.run") as run:
            for call in (tiktok_read.admin, tiktok_prepare.admin):
                with self.assertRaisesRegex(RuntimeError, "BOARD_BROWSER_ADMIN"):
                    call("task", "list")
            run.assert_not_called()


class FinalClick(unittest.TestCase):
    def test_refused_before_reaching_the_browser(self):
        task = tiktok_prepare.Task("1", "/tmp", [])
        with mock.patch.object(tiktok_prepare, "admin") as admin:
            for label in ("Programmer", "Publier", "Poster", "Post", "Schedule", "Publish", "Partager", "Supprimer",
                          "Abandonner", "Brouillons", "Enregistrer"):
                with self.subTest(label=label), self.assertRaises(tiktok_prepare.Refusal):
                    task.click(label)
            admin.assert_not_called()

    def test_reader_dry_run_creates_nothing(self):
        with mock.patch.object(tiktok_read, "A_BLANC", True), mock.patch("subprocess.run") as run:
            with self.assertRaises(RuntimeError):
                tiktok_read.admin("task", "add", "p", "goal")
            run.assert_not_called()



class Comments(unittest.TestCase):
    def test_channel_of_the_token_is_checked_then_threads_are_read(self):
        import json
        import tempfile
        channel = "UC" + "a" * 22
        account = {"id": "yt-demo", "url": f"https://www.youtube.com/channel/{channel}"}
        with tempfile.NamedTemporaryFile("w", suffix=".json", delete=False) as f:
            json.dump({"chaine": channel}, f)
        self.addCleanup(os.remove, f.name)
        api = comments_youtube.A
        with mock.patch.object(api, "access_token", return_value="t"), mock.patch.object(api, "token_path", return_value=f.name), \
                mock.patch.object(api, "call", return_value={"items": []}):
            self.assertEqual(comments_youtube.read_api(account), {"threads": [], "replies": {}})
