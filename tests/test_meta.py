"""Meta publisher and TikTok reader against a fake HTTP layer: no network, no real account."""
import contextlib, importlib.util, io, json, os, sys, time, unittest, urllib.error, urllib.parse, urllib.request
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import test_board  # noqa: E402,F401  (sets the temporary instance and the demo content)

import collect, meta_api, publish_meta as P, tiktok_api  # noqa: E402,E401

LATER = "2035-01-02 12:00"
ACCOUNTS = {"fb-lantern": ("fb", "LANTERN"), "ig-lantern": ("ig", "LANTERN")}


class Reply(io.BytesIO):
    def __init__(self, body):
        super().__init__(json.dumps(body).encode())


class Graph(unittest.TestCase):
    def setUp(self):
        root = collect.ROOT
        registry = os.path.join(root, "lantern-stories", "publications.tsv")
        accounts = os.path.join(root, "comptes", "comptes.tsv")
        for path in (registry, accounts):
            with open(path, encoding="utf-8") as f:
                self.addCleanup(self.restore, path, f.read())
        with open(accounts, "a", encoding="utf-8") as f:
            f.write("fb-lantern\tfacebook\tLantern\tLantern\t\tlantern-stories\tUS\ten\tactif\t2030-01-01\n")
        env = os.path.join(test_board.TMP, "meta.env")
        with open(env, "w") as f:
            f.write("META_USER_TOKEN_LONG=user\nMETA_FB_LANTERN_ID=PAGE\nMETA_FB_LANTERN_TOKEN=page\nMETA_IG_LANTERN_ID=IG\n")
        self.video = os.path.join(test_board.TMP, "reel.mp4")
        self.caption = os.path.join(test_board.TMP, "meta-caption.txt")
        with open(self.video, "wb") as f:
            f.write(b"0123456789")
        with open(self.caption, "w") as f:
            f.write("A lantern story. #night")
        for patch in (mock.patch.dict(meta_api.KEYS, ACCOUNTS, clear=True), mock.patch.object(meta_api, "ENV", env),
                      mock.patch.object(urllib.request, "urlopen", self.fake), mock.patch.object(meta_api.time, "sleep"),
                      mock.patch.object(P, "duree_s", lambda path: 20.0)):
            patch.start()
            self.addCleanup(patch.stop)
        P.write_queue([])
        self.sent, self.fail = [], None

    def restore(self, path, text):
        with open(path, "w", encoding="utf-8") as f:
            f.write(text)

    def fake(self, req, timeout=None):
        url = urllib.parse.urlsplit(req.full_url)
        query = dict(urllib.parse.parse_qsl(url.query))
        path = url.path.split("/", 2)[-1]
        self.sent.append((req.get_method(), url.netloc.split(".")[0], path, query, req.get_header("Authorization")))
        if self.fail:
            code, error = self.fail
            raise urllib.error.HTTPError(req.full_url, code, "x", {}, io.BytesIO(json.dumps({"error": error}).encode()))
        if url.netloc.startswith("rupload"):
            return Reply({"success": True})
        if path.endswith("video_reels"):
            return Reply({"video_id": "111", "upload_url": "https://rupload.facebook.com/up/111"} if query["upload_phase"] == "start"
                         else {"success": True})
        if path == "IG/media":
            return Reply({"id": "container"})
        if path == "IG/media_publish":
            return Reply({"id": "media"})
        if path == "container":
            return Reply({"status_code": "FINISHED"})
        if path == "media":
            return Reply({"permalink": "https://www.instagram.com/reel/XyZ/"})
        if path == "PAGE/photos":
            return Reply({"id": "ph%d" % (1 + sum(s[2] == path for s in self.sent[:-1]))})
        if path.startswith("ph"):
            return Reply({"images": [{"width": 1080, "source": "https://cdn.invalid/" + path}]})
        if path == "PAGE/feed":
            return Reply({"id": "1_2"})
        if path == "1_2":
            return Reply({"is_published": True, "message": "Two slides.", "attachments": {"data": [{"subattachments": {"data": [{}, {}]}}]}})
        raise AssertionError("unexpected request " + req.full_url)

    @unittest.skipUnless(importlib.util.find_spec("PIL"), "needs Pillow")
    def test_carousel_requests(self):
        from PIL import Image
        images = []
        for i in (1, 2):
            images.append(os.path.join(test_board.TMP, f"slide-{i}.jpg"))
            Image.new("RGB", (1080, 1350)).save(images[-1])
        self.assertIsNone(P.image_refusal(images))
        with mock.patch.object(P.time, "sleep"):
            state, link, difference = P.send_carousel({"id": "fb-lantern"}, images, "Two slides.")
            self.assertEqual((state, link, difference), ("publiée", "https://www.facebook.com/1/posts/2", None))
            self.assertEqual([s[2] for s in self.sent], ["PAGE/photos", "PAGE/photos", "PAGE/feed", "1_2"])
            self.sent.clear()
            self.fail = None
            state, container, _ = P.send_carousel({"id": "ig-lantern"}, images, "Two slides.", publish_it=False)
        self.assertEqual((state, container), ("ready", "container"))
        self.assertEqual([s[2] for s in self.sent],
                         ["PAGE/photos", "PAGE/photos", "ph1", "ph2", "IG/media", "IG/media", "IG/media", "container"])
        self.assertEqual(self.sent[-2][3], {"media_type": "CAROUSEL", "children": "container,container",
                                            "caption": "Two slides.", "is_ai_generated": "true"})

    def run_cli(self, *argv):
        out = io.StringIO()
        with contextlib.redirect_stdout(out), self.assertRaises(SystemExit) as end:
            P.main(list(argv))
        return end.exception.code, out.getvalue()

    def reel(self, accounts, *more):
        return self.run_cli("lantern-stories", "ep06-salt-and-lantern-light", "--account", accounts, "--video", self.video,
                            "--caption", self.caption, *more)

    def test_reel_requests(self):
        code, out = self.reel("fb-lantern,ig-lantern")
        self.assertEqual(code, 0, out)
        self.assertEqual([s[:4] for s in self.sent], [
            ("POST", "graph", "PAGE/video_reels", {"upload_phase": "start"}),
            ("POST", "rupload", "111", {}),
            ("POST", "graph", "PAGE/video_reels", {"upload_phase": "finish", "video_id": "111", "video_state": "PUBLISHED",
                                                    "description": "A lantern story. #night"}),
            ("POST", "graph", "IG/media", {"media_type": "REELS", "upload_type": "resumable", "caption": "A lantern story. #night",
                                           "is_ai_generated": "true", "share_to_feed": "true"}),
            ("POST", "rupload", "v25.0/container", {}),
            ("GET", "graph", "container", {"fields": "status_code,status"}),
            ("POST", "graph", "IG/media_publish", {"creation_id": "container"}),
            ("GET", "graph", "media", {"fields": "permalink"})])
        self.assertEqual({s[4] for s in self.sent[:3]}, {"OAuth page"})
        self.assertEqual(self.sent[4][4], "OAuth user")

    def test_french_flags_and_dry_run(self):
        code, out = self.run_cli("lantern-stories", "ep06-salt-and-lantern-light", "--compte", "fb-lantern", "--fichier", self.video,
                                 "--legende", self.caption, "--quand", LATER, "--essai")
        self.assertEqual((code, self.sent), (0, []), out)
        self.assertIn("would be scheduled on Meta", out)

    def test_instagram_is_queued_then_published(self):
        code, out = self.reel("ig-lantern", "--when", LATER)
        self.assertEqual((code, self.sent), (0, []), out)
        entry = P.read_queue()[0]
        self.assertEqual((entry["compte"], entry["quand"], entry["fait"], entry["ia"]), ("ig-lantern", LATER, False, True))
        entry["quand"] = time.strftime("%Y-%m-%d %H:%M", time.gmtime(time.time() - 300))
        P.write_queue([entry])
        code, out = self.run_cli("--file-echue")
        self.assertEqual(code, 0, out)
        self.assertIs(P.read_queue()[0]["fait"], True)
        self.assertEqual(self.sent[-2][2], "IG/media_publish")

    def test_refused_token_keeps_the_entry_without_counting(self):
        entry = {"compte": "ig-lantern", "projet": "lantern-stories", "contenu": "ep06-salt-and-lantern-light", "legende": "x",
                 "fichier": self.video, "quand": time.strftime("%Y-%m-%d %H:%M", time.gmtime(time.time() - 300)), "fait": False}
        P.write_queue([entry])
        self.fail = (401, {"code": 190, "message": "session invalidated"})
        code, _out = self.run_cli("--queue-due")
        kept = P.read_queue()[0]
        self.assertEqual((code, kept["fait"], kept["attente"], kept.get("essais")), (1, False, "jetons refusés", None))

    def test_a_noted_container_is_never_said_not_posted(self):
        entry = {"compte": "ig-lantern", "projet": "lantern-stories", "contenu": "ep06-salt-and-lantern-light", "legende": "x",
                 "fichier": self.video, "quand": time.strftime("%Y-%m-%d %H:%M", time.gmtime(time.time() - 300)), "fait": False}
        for holder, word, told in ((None, "refusé", 1), ("c-1", "à vérifier", 0)):
            with self.subTest(holder), mock.patch.object(P.T, "refusal", return_value="it changed"), \
                    mock.patch.object(P.T.series_mod, "broke_later") as today, mock.patch.object(P, "register_it") as written:
                P.write_queue([{**entry, **({"conteneur": holder} if holder else {})}])
                self.assertEqual(self.run_cli("--queue-due")[0], 1)
                self.assertEqual((P.read_queue()[0]["fait"], today.call_count, written.call_count), (word, told, told))

    def test_tiktok_reader_pages_through_public_posts(self):
        os.makedirs(tiktok_api.SECRET_DIR, exist_ok=True)
        with open(tiktok_api.file_path("tt-lantern"), "w") as f:
            json.dump({"access_token": "a", "access_expire": time.time() + 600}, f)
        calls = []

        def fake(req, timeout=None):
            calls.append((req.get_method(), req.full_url.split("?")[0].split("/v2/")[1], json.loads(req.data or b"null")))
            more = len(calls) == 2
            return Reply({"data": {"videos": [{"id": str(len(calls))}], "has_more": more, "cursor": 5}})

        with mock.patch.object(urllib.request, "urlopen", fake):
            self.assertEqual(len(tiktok_api.read_it({"id": "tt-lantern"})["videos"]), 2)
        self.assertEqual(calls, [("GET", "user/info/", None), ("POST", "video/list/", {"max_count": 20}),
                                 ("POST", "video/list/", {"max_count": 20, "cursor": 5})])


if __name__ == "__main__":
    unittest.main()
