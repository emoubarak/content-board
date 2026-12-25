"""YouTube reader on synthetic answers: no network, no real channel, nothing written outside the temporary instance."""
import contextlib, io, json, os, shutil, sys, tempfile, unittest
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import test_board  # noqa: E402,F401  (sets the temporary instance and the demo content)

import publish_youtube, youtube_api, youtube_read as R  # noqa: E402,E401

CID = "UC" + "a" * 22
ACCOUNT = {"id": "yt-orbit", "plateforme": "youtube", "url": f"https://www.youtube.com/channel/{CID}"}


def post(content, video, state="publiée", **more):
    return {"projet": "orbit-facts", "contenu": content, "url": f"https://www.youtube.com/watch?v={video}", "etat": state,
            "date_pub": "2030-01-01 12:00", "date_releve": "", "vues": None, "likes": None, "commentaires": None,
            "partages": None, "favoris": None, "abonnes": None, **more}


def studio_page(rows, ids, total=None):
    text = "\n".join(f"{duration}\n{title}\n—\n{visibility}\n15 oct. 2030\nPubliée\n{views}\n0"
                     for duration, title, visibility, views in rows)
    return {"final_url": f"https://studio.youtube.com/channel/{CID}/videos/upload",
            "text": text + f"\n1 à {total or len(rows)} sur {total or len(rows)}",
            "links": [{"u": f"https://studio.youtube.com/video/{i}/edit", "t": r[0]} for i, r in zip(ids, rows)]}


class Visibility(unittest.TestCase):
    def test_video_waiting_for_its_release_is_scheduled_not_private(self):
        queue = os.path.join(tempfile.mkdtemp(), "sorties.jsonl")
        self.addCleanup(shutil.rmtree, os.path.dirname(queue))
        publish_youtube.write_queue([{"compte": "yt-orbit", "id": "AAA", "contenu": "x", "quand": "2030-01-01 12:00"}], queue)
        with mock.patch.object(publish_youtube, "OUTPUTS", queue):
            private = lambda i, **st: R.studio_visibility({"id": i, "status": {"privacyStatus": "private", **st}})  # noqa: E731
            self.assertEqual(private("AAA"), "Programmée")
            self.assertEqual(private("BBB"), "Privée")
            self.assertEqual(private("CCC", publishAt="2030-01-01T11:00:00Z"), "Programmée")


class Studio(unittest.TestCase):
    def test_rows_are_paired_with_their_links(self):
        res = R.read_studio_list(studio_page([("1:12", "One", "Privée", 4), ("0:30", "Two", "Publique", 9)],
                                             ["a" * 11, "b" * 11]), CID)
        self.assertEqual([(v["id"], v["visibilite"], v["vues"], v["date"]) for v in res["videos"]],
                         [("a" * 11, "Privée", 4, "2030-10-15"), ("b" * 11, "Publique", 9, "2030-10-15")])
        self.assertTrue(res["complet"])

    def test_doubt_fails_the_list(self):
        page = studio_page([("1:12", "One", "Privée", 4)], ["a" * 11])
        page["links"][0]["t"] = "9:99"
        self.assertFalse(R.read_studio_list(page, CID)["lisible"])
        self.assertFalse(R.read_studio_list(studio_page([("1:12", "One", "Privée", 4)], ["a" * 11], total=2), CID)["lisible"])
        self.assertFalse(R.read_studio_list({"final_url": "https://accounts.google.com/x", "text": ""}, CID)["lisible"])


class Api(unittest.TestCase):
    def setUp(self):
        self.raw = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.raw)
        public, private = "p" * 11, "q" * 11
        files = {
            "meta": {"moment": "2030-02-01 08:00", "passage": "api"},
            "videos": [{"id": public, "status": {"privacyStatus": "public"}, "statistics": {"viewCount": "7", "likeCount": "2"},
                        "contentDetails": {"duration": "PT12M36S"}},
                       {"id": private, "status": {"privacyStatus": "private"}, "statistics": {"viewCount": "1"},
                        "contentDetails": {"duration": "PT30S"}}],
            "uploads": [{"contentDetails": {"videoId": v}, "status": {"privacyStatus": s}, "snippet": {"title": "t"}}
                        for v, s in ((public, "public"), (private, "private"), ("z" * 11, "public"))],
            "analytics": {"columnHeaders": [{"name": "video"}, {"name": "shares"}], "rows": [[public, 3]]},
            "channel": {"items": [{"statistics": {"subscriberCount": "2000"}}]}}
        for name, value in files.items():
            with open(os.path.join(self.raw, name + ".json"), "w", encoding="utf-8") as f:
                json.dump(value, f)
        self.posts = [post("public-one", public), post("private-one", private, "privée")]
        self.videos = files["videos"]

    def test_public_and_private_parts(self):
        self.assertTrue(R.is_api(self.raw))
        res = R.analyze_api(ACCOUNT, self.raw, self.posts)
        self.assertEqual([(x["publication"]["contenu"], x["vues"], x["visibilite"]) for x in res["posts"]], [("private-one", 1, "Privée")])
        pub = res["public"]
        self.assertEqual((pub["abonnes"], pub["arrondi"], pub["nb_posts"], pub["absents"]), (2000, True, 2, ["z" * 11]))
        self.assertEqual([(x["vues"], x["likes"], x["partages"], x["commentaires"]) for x in pub["posts"]], [(7, 2, 3, None)])
        self.assertEqual(R.long_videos(self.videos), {"p" * 11})

    def test_replay_writes_figures_not_state(self):
        res = R.analyze_api(ACCOUNT, self.raw, [post("private-one", "q" * 11, "publiée")])
        for replay, has_state in ((False, True), (True, False)):
            out = io.StringIO()
            with contextlib.redirect_stdout(out):
                self.assertEqual(R.write_private(ACCOUNT, res, "s", True, replay=replay), 1)
            self.assertEqual("--etat privée" in out.getvalue(), has_state)

    def test_token_of_another_channel_is_refused(self):
        os.makedirs(youtube_api.SECRET_DIR, exist_ok=True)
        with open(youtube_api.token_path("yt-orbit"), "w") as f:
            json.dump({"client_id": "i", "client_secret": "s", "refresh_token": "r", "chaine": "UC" + "b" * 22}, f)
        with mock.patch.object(youtube_api, "access_token", lambda i: "t"), mock.patch.object(youtube_api, "call") as call:
            with self.assertRaises(youtube_api.ApiUnavailable):
                youtube_api.read_channel(ACCOUNT, ["p" * 11])
        call.assert_not_called()

    def test_api_only_never_falls_back(self):
        with mock.patch.object(R, "API_ONLY", True), mock.patch.object(R, "read_via_api", side_effect=youtube_api.ApiUnavailable("quota")), \
                mock.patch.object(R, "read_public") as public, contextlib.redirect_stdout(io.StringIO()):
            self.assertFalse(R.take_reading(ACCOUNT))
        public.assert_not_called()


if __name__ == "__main__":
    unittest.main()
