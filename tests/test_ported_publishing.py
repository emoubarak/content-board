"""Ledger and publisher behaviours kept from the private scripts: synthetic data, no network, no real account."""
import contextlib, io, json, os, subprocess, sys, tempfile, types, unittest
from datetime import datetime, timedelta
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import test_board  # noqa: E402,F401  (sets the temporary instance and the demo content)

import ledger, meta_api, plugins, posting, publish_meta, publish_youtube as Y  # noqa: E402,E401


class Tickets(unittest.TestCase):
    """Publishing closes a follow-up naming the content; a bug or a list with open boxes only gets a comment."""

    def replay(self, tickets, repo=""):
        calls = []

        def fake(cmd, **kw):
            calls.append(cmd)
            return subprocess.CompletedProcess(cmd, 0, json.dumps(tickets) if cmd[:3] == ["gh", "issue", "list"] else "", "")

        with mock.patch.object(subprocess, "run", fake), contextlib.redirect_stdout(io.StringIO()), \
                mock.patch.dict(os.environ, {"BOARD_TICKETS": "1", "BOARD_GH_REPO": repo}):
            ledger.content_tickets("2026-01-01-item", "programmée", "", "2026-01-08 18:00", "@demo")
        return calls

    def actions(self, ticket):
        return [c[2] for c in self.replay([ticket]) if c[2] in ("close", "comment")]

    def test_follow_up_is_closed(self):
        self.assertEqual(self.actions({"number": 1, "title": "Suivi : 2026-01-01-item", "body": "", "labels": []}), ["close"])

    def test_bug_quoting_the_content_stays_open(self):
        t = {"number": 2, "title": "Follow-up: window", "body": "content 2026-01-01-item", "labels": [{"name": "bug"}]}
        self.assertEqual(self.actions(t), ["comment"])

    def test_open_boxes_stay_open(self):
        t = {"number": 3, "title": "Follow-up: batch", "body": "- [ ] 2026-01-01-item\n- [ ] other", "labels": []}
        self.assertEqual(self.actions(t), ["comment"])

    def test_repository_is_named_when_set(self):
        t = {"number": 1, "title": "Follow-up: 2026-01-01-item", "body": "", "labels": []}
        for call in self.replay([t], "owner/board"):
            self.assertIn("owner/board", call)


class Registry(unittest.TestCase):
    def test_state_alone_completes_the_existing_line(self):
        with tempfile.TemporaryDirectory() as root:
            path = os.path.join(root, "publications.tsv")
            cols = ledger.POST_COLS
            old = dict.fromkeys(cols, "")
            old.update({cols[0]: "e1", cols[1]: "tiktok", cols[2]: "tt-x", cols[3]: "https://t/1"})
            with open(path, "w", encoding="utf-8") as f:
                f.write("\t".join(cols) + "\n" + "\t".join(old[c] for c in cols) + "\n")
            with mock.patch.object(ledger, "ROOT", root):
                self.assertTrue(ledger.fill_in(path, ("e1", "tiktok", "tt-x"), {"etat": "publiée", "source": "t", "note": ""}))
                self.assertFalse(ledger.fill_in(path, ("e9", "tiktok", "tt-x"), {"etat": "publiée"}))
            with open(path, encoding="utf-8") as f:
                lines = f.read().split("\n")
        self.assertEqual(len(lines), 3)
        self.assertIn("publiée", lines[1])
        self.assertIn("https://t/1", lines[1])

    def test_stopped_account_loses_only_its_scheduled_posts(self):
        def post(account, item, state, auto, video):
            return {"projet": "p", "contenu": item, "plateforme": "youtube", "compte_id": account, "etat": state, "auto": auto,
                    "url": f"https://www.youtube.com/shorts/{video}", "date_pub": "2030-01-01", "heure_pub": "01:30"}

        posts = [post("yt-a", "e1", "publiée", True, "AAAAAAAAAAA"), post("yt-a", "e2", "programmée", False, "CCCCCCCCCCC"),
                 post("yt-a", "e3", "publiée", True, "DDDDDDDDDDD"), post("yt-b", "e1", "programmée", False, "BBBBBBBBBBB")]
        written = []
        with tempfile.TemporaryDirectory() as d, mock.patch.object(Y, "OUTPUTS", os.path.join(d, "s.jsonl")), \
                mock.patch.object(ledger.collector, "collect_all", lambda: {"publications": posts}), \
                mock.patch.object(ledger, "add", lambda _f, _c, row, **_k: written.append((row["contenu"], row["compte"]))):
            Y.write_queue([{"compte": "yt-a", "id": "AAAAAAAAAAA", "contenu": "e1", "quand": "2030-01-01 01:30"},
                           {"compte": "yt-b", "id": "BBBBBBBBBBB", "contenu": "e1", "quand": "2030-01-01 12:30"}], Y.OUTPUTS)
            self.assertEqual(ledger.unschedule_all("yt-a", "test"), 2)
            self.assertEqual([x["compte"] for x in Y.read_queue(Y.OUTPUTS)], ["yt-b"])
        self.assertEqual(written, [("e1", "yt-a"), ("e2", "yt-a")])

    def test_instance_import_check_refuses_the_whole_file(self):
        with tempfile.NamedTemporaryFile("w", suffix=".tsv", delete=False) as f:
            f.write("plateforme\tidentifiant\tprojet\ntiktok\t@checked.demo\torbit-facts\n")
        self.addCleanup(os.remove, f.name)
        args = types.SimpleNamespace(fichier=f.name, essai=True)
        with mock.patch.object(plugins, "IMPORT_CHECKS", [lambda row: "unknown profile"]), \
                mock.patch.object(plugins, "load"), contextlib.redirect_stdout(io.StringIO()), \
                self.assertRaises(SystemExit) as stop:
            ledger.cmd_import_accounts(args)
        self.assertIn("unknown profile", str(stop.exception))


class BioLinkCall(unittest.TestCase):
    """A content or caption that sends viewers to the bio link is refused only on an account without one."""

    def test_refusals(self):
        linked = {"id": "tt-a", "identifiant": "@a", "lien_bio": "https://example.org"}
        bare = {"id": "tt-b", "identifiant": "@b", "lien_bio": ""}
        with tempfile.TemporaryDirectory() as folder:
            with open(os.path.join(folder, "video.json"), "w") as f:
                json.dump({"cta_lien_bio": True}, f)
            self.assertIsNone(posting.refusal(linked, folder))
            self.assertIn("this video sends viewers", posting.refusal(bare, folder))
        for caption in ("Lien en bio", "link in my bio", "Lien dans ma bio"):
            self.assertIn("the caption sends viewers", posting.refusal(bare, None, caption))
            self.assertIsNone(posting.refusal(linked, None, caption))
        self.assertIsNone(posting.refusal(bare, None, "Follow for more"))


class YouTubeReleases(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        for name, value in (("OUTPUTS", os.path.join(folder.name, "s.jsonl")), ("stopped_accounts", lambda: {"yt-stopped"})):
            patch = mock.patch.object(Y, name, value)
            patch.start()
            self.addCleanup(patch.stop)
        self.changed = []

    def queue(self, *videos, account="yt-a", when="2030-01-01 12:30"):
        Y.write_queue(Y.read_queue(Y.OUTPUTS) + [{"compte": account, "id": v, "contenu": "e", "quand": when} for v in videos], Y.OUTPUTS)

    def release(self, change=None):
        def public(account, video, shown):
            self.changed.append(video)
            return "private", "public"

        with contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(io.StringIO()):
            return Y.release_due(Y.instant("2030-01-01 13:00").timestamp(), change=change or public)

    def left(self):
        return [x["id"] for x in Y.read_queue(Y.OUTPUTS)]

    def test_only_due_videos_of_running_accounts(self):
        self.queue("AAA")
        self.queue("BBB", when="2030-01-02 12:30")
        self.queue("CCC", account="yt-stopped")
        self.assertTrue(self.release())
        self.assertEqual(self.changed, ["AAA"])
        self.assertEqual(sorted(self.left()), ["BBB", "CCC"])

    def test_a_video_has_one_release_time(self):
        with contextlib.redirect_stdout(io.StringIO()):
            for when in ("2035-01-03 12:30", "2035-01-01 12:30"):
                Y.convert("yt-a", "AAA", when, change=lambda *a: ("private", "private"))
        self.assertEqual([x["quand"] for x in Y.read_queue(Y.OUTPUTS)], ["2035-01-01 12:30"])

    def test_failure_stays_and_missing_video_leaves(self):
        self.queue("AAA")

        def broken(*_):
            raise OSError("network")

        self.assertFalse(self.release(broken))
        self.assertEqual(self.left(), ["AAA"])

        def gone(*_):
            raise LookupError("not found")

        self.assertTrue(self.release(gone))
        self.assertEqual(self.left(), [])

    def test_synthetic_label_follows_the_publishing_notes(self):
        head = "Description :\nx\n\nPublication :\n"
        self.assertTrue(Y.synthetic_of(head + "Étiquette IA : oui\n"))
        self.assertFalse(Y.synthetic_of(head + "Étiquette IA : oui\nYouTube IA : non\n"))
        self.assertFalse(Y.synthetic_of(""))
        self.assertFalse(Y.synthetic_of("Description :\nÉtiquette IA : oui\n"))

    def test_description_keeps_its_own_site_links(self):
        link = "https://example.org/?src=youtube"
        own = "Try it: https://example.org/quiz?src=yt-1"
        self.assertEqual(Y.description_of(own, link), own)
        self.assertEqual(Y.description_of("No link.", link), f"No link.\n\n{link}")
        self.assertEqual(Y.description_of("Take the test, link in bio.", link), f"Take the test: {link}")


class RefusedMetaToken(unittest.TestCase):
    """A refused token (401) counts no try: the entry waits for new tokens, and is "late" after 6 hours."""

    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        register = types.SimpleNamespace(per_id={"ig-demo": {"id": "ig-demo", "lien_bio": "x"}})
        self.start = datetime(2030, 1, 2, 15, 30, tzinfo=publish_meta.ZONE)
        for target, name, value in ((publish_meta, "FILE", os.path.join(folder.name, "file.jsonl")),
                                    (publish_meta.C, "Register", lambda *a: register),
                                    (publish_meta.T, "refusal", lambda *a: None),
                                    (publish_meta.T, "already_posted", lambda *a: []),
                                    (publish_meta, "register_it", lambda *a, **k: None)):
            patch = mock.patch.object(target, name, value)
            patch.start()
            self.addCleanup(patch.stop)
        publish_meta.write_queue([{"compte": "ig-demo", "projet": "p", "contenu": "c", "sorte": "carrousel",
                                   "fichiers": ["a.jpg"], "legende": "c", "dossier": folder.name,
                                   "quand": "2030-01-02 15:30", "fait": False}])

    def run_queue(self, send, minutes):
        out = io.StringIO()
        with mock.patch.object(publish_meta, "send_carousel", send), contextlib.redirect_stdout(out):
            ok = publish_meta._due_queue(False, now_time=self.start + timedelta(minutes=minutes))
        return ok, publish_meta.read_queue()[0]

    def test_waits_for_tokens_then_sends_or_gives_up(self):
        refused = mock.Mock(side_effect=meta_api.MetaDown("Meta 401: session has been invalidated"))
        for minutes in (0, 5, 10):
            ok, entry = self.run_queue(refused, minutes)
            self.assertFalse(ok)
        self.assertNotIn("essais", entry)
        self.assertFalse(entry["fait"])
        ok, entry = self.run_queue(mock.Mock(return_value=("publiée", "https://ig/p/1", None)), 15)
        self.assertTrue(ok)
        self.assertIs(entry["fait"], True)

    def test_late_after_six_hours(self):
        ok, entry = self.run_queue(mock.Mock(side_effect=meta_api.MetaDown("Meta 401")), 7 * 60)
        self.assertFalse(ok)
        self.assertEqual(entry["fait"], "en retard")


if __name__ == "__main__":
    unittest.main()
