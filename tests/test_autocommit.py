"""Commits and issues happen only when switched on; `git` and `gh` run in temporary folders."""
import os, subprocess, sys, unittest
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import test_board  # noqa: E402  (sets the temporary instance and the demo content)

import autocommit  # noqa: E402
import accounts  # noqa: E402


class Switches(unittest.TestCase):
    def test_nothing_without_the_switch(self):
        with mock.patch.object(autocommit, "_auto", side_effect=AssertionError("committed")):
            self.assertTrue(autocommit.commit())

    def test_no_issue_without_the_switch(self):
        os.makedirs(os.path.join(test_board.collect.RACINE, "comptes"), exist_ok=True)
        with mock.patch.object(autocommit, "gh", side_effect=AssertionError("gh called")), mock.patch.object(autocommit, "ECART_PASSAGES", 0), mock.patch("builtins.print"):
            for _ in range(autocommit.PASSAGES_AVANT_TICKET + 1):
                autocommit.suivre({"push": "refused"})
            autocommit.suivre({})

    def test_commit_with_the_switch(self):
        root = test_board.collect.RACINE
        git = lambda *a: subprocess.run(["git", "-C", root, "-c", "user.name=t", "-c", "user.email=t@example.org", *a], check=True, capture_output=True, text=True).stdout  # noqa: E731
        git("init", "-q", "-b", "main")
        git("add", "-A")
        git("commit", "-qm", "start")
        with open(os.path.join(root, "comptes", "releves.tsv"), "a") as f:
            f.write("2030-01-01\ttt-orbit\t1\t1\t1\t1\tok\ttest\t\n")
        with mock.patch.dict(os.environ, {"BOARD_AUTOCOMMIT": "1"}):
            autocommit.commit(pousse=False)
        self.assertIn("Board readings", git("log", "-1", "--format=%s"))

    def test_login_check_is_for_chosen_platforms(self):
        with mock.patch.object(accounts, "DOMAINE_MAIL", "example.com"):
            self.assertTrue(accounts.mail_a_changer("tiktok", "a@example.org"))
            self.assertFalse(accounts.mail_a_changer("youtube", "a@example.org"))


if __name__ == "__main__":
    unittest.main()
