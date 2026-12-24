"""YouTube publisher against a fake HTTP layer: no network, no real channel."""
import contextlib, io, json, os, sys, unittest, urllib.error, urllib.request
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import test_board  # noqa: E402,F401  (sets the temporary instance and the demo content)

import collect, publish_youtube as P, youtube_api  # noqa: E402,E401


class Reply(io.BytesIO):
    def __init__(self, body=None, headers=None):
        super().__init__(json.dumps(body or {}).encode())
        self.headers = headers or {}


class Publisher(unittest.TestCase):
    def setUp(self):
        registry = os.path.join(collect.ROOT, "orbit-facts", "publications.tsv")
        with open(registry) as f:
            before = f.read()
        self.addCleanup(lambda: open(registry, "w").write(before))
        os.makedirs(youtube_api.SECRET_DIR, exist_ok=True)
        with open(youtube_api.token_path("yt-orbit"), "w") as f:
            json.dump({"client_id": "i", "client_secret": "s", "refresh_token": "r"}, f)
        self.video = os.path.join(test_board.TMP, "v.mp4")
        self.caption = os.path.join(test_board.TMP, "caption.txt")
        with open(self.video, "wb") as f:
            f.write(b"0" * 10)
        with open(self.caption, "w") as f:
            f.write("A fact about orbits. #space")
        self.sent = []
        self.limit = False

    def fake(self, req, timeout=None):
        url = req.full_url
        self.sent.append((req.get_method(), url))
        if url == youtube_api.TOKEN:
            return Reply({"access_token": "a"})
        if "uploadType=resumable" in url:
            if self.limit:
                raise urllib.error.HTTPError(url, 400, "limit", {}, io.BytesIO(b"uploadLimitExceeded"))
            return Reply(headers={"Location": "https://upload.invalid/session"})
        if url == "https://upload.invalid/session":
            return Reply({"id": "abcdefghijk"})
        raise AssertionError("unexpected request " + url)

    def run_publish(self, *extra, content="ep04-the-loudest-sound-recorded"):
        args = P.parser().parse_args(P.cli.translate(["orbit-facts", content, "--compte", "yt-orbit", "--legende", self.caption, "--fichier", self.video, *extra], P.FLAGS))
        with mock.patch.object(urllib.request, "urlopen", self.fake), contextlib.redirect_stdout(io.StringIO()):
            return P.publish(args)

    def test_dry_run_sends_nothing(self):
        self.assertIs(self.run_publish("--essai"), True)
        self.assertEqual(self.sent, [])

    def test_already_posted_is_refused(self):
        self.assertIn("already posted", self.run_publish(content="ep01-why-the-moon-drifts-away"))
        self.assertEqual(self.sent, [])

    def test_unrecordable_upload_is_refused_before_sending(self):
        path = os.path.join(collect.ROOT, "orbit-facts", "publications.tsv")
        with open(path) as f:
            before = f.read()
        with open(path, "w") as f:
            f.write(before.replace("\tnote\n", "\n", 1))
        try:
            self.assertIn("lacks the columns", self.run_publish())
            self.assertEqual(self.sent, [])
        finally:
            with open(path, "w") as f:
                f.write(before)

    def test_own_check_can_refuse(self):
        with mock.patch.dict(os.environ, {"BOARD_PUBLISH_CHECK": "false"}):
            self.assertIn("REFUSED", self.run_publish("--essai"))

    def test_limit_queues_the_upload(self):
        self.limit = True
        self.assertIn("queued", self.run_publish("--quand", "2035-01-01 10:00"))
        self.assertEqual(P.read_queue()[0]["compte"], "yt-orbit")
        P.write_queue([])

    def test_retry_drops_what_is_not_a_limit(self):
        entry = {"compte": "yt-orbit", "projet": "orbit-facts", "contenu": "ep01-why-the-moon-drifts-away",
                 "fichier": self.video, "legende": self.caption, "titre": None, "quand": "2035-01-01 10:00"}
        P.write_queue([entry])
        with contextlib.redirect_stdout(io.StringIO()):
            self.assertFalse(P.retry_queue())     # already posted: never kept for another try
        self.assertEqual(P.read_queue(), [])

    def test_schedule_then_release(self):
        self.assertIs(self.run_publish("--quand", "2035-01-01 10:00"), True)
        self.assertEqual(P.read_queue(P.OUTPUTS)[0]["id"], "abcdefghijk")
        posted = [p for p in collect.collect_all()["publications"] if "abcdefghijk" in p["url"]]
        self.assertEqual(posted[0]["etat"], "programmée")
        calls = []
        with contextlib.redirect_stdout(io.StringIO()):
            self.assertTrue(P.release_due(now=P.instant("2035-01-01 10:01").timestamp(), change=lambda *a: calls.append(a) or ("private", "public")))
        self.assertEqual(calls, [("yt-orbit", "abcdefghijk", True)])
        self.assertEqual(P.read_queue(P.OUTPUTS), [])


if __name__ == "__main__":
    unittest.main()
