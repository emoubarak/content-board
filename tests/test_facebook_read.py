"""Facebook readers on a fake Graph API: a scheduled Reel deleted and scheduled again keeps its old link in the registry
until the new one is attached, and that dead link is never read. No network."""
import contextlib, io, os, sys, unittest
from datetime import datetime
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import test_board  # noqa: E402,F401  (sets the temporary instance and the demo content)

import collect, comments_meta, comments_youtube, facebook_read as F, meta_api  # noqa: E402,E401

PAGE = {"id": "fb-x", "plateforme": "facebook", "identifiant": "Page X"}
DEAD, ALIVE, AGAIN = (f"https://www.facebook.com/reel/{n}" for n in (961, 222, 333))


def row(content, url, state, order, day="", hour=""):
    return {"projet": "trial", "contenu": content, "plateforme": "facebook", "compte": "fb-x", "compte_id": "fb-x", "url": url,
            "date_pub": day, "heure_pub": hour, "etat": state, "date_releve": "", "source": "test", "note": "", "ordre": order,
            **{x: None for x in collect.STATS}}


# the API schedules (1), Meta deletes it (2), scheduled again (3) and deleted (4), then taken over without a link (5)
REGISTRY = [
    row("ep05", "https://www.facebook.com/reel/111", "programmée", 1, "2030-11-20", "12:30"),
    row("ep05", "https://www.facebook.com/reel/111", "supprimée", 2),
    row("ep05", DEAD, "programmée", 3, "2030-11-24", "12:30"),
    row("ep05", DEAD, "supprimée", 4),
    row("ep05", "", "programmée", 5, "2030-11-24", "12:30"),
    row("ep06", ALIVE, "publiée", 6, "2030-11-20", "20:00"),
    row("ep07", AGAIN, "supprimée", 7),
    row("ep07", AGAIN, "publiée", 8, "2030-11-22", "18:00"),
]


def fake_get(table):
    def get(path, token, **params):
        if path in table:
            return table[path]
        raise RuntimeError(f"Meta 400: nonexisting field: {path}")
    return get


class DeletedLinks(unittest.TestCase):
    def setUp(self):
        self.posts = collect.merge_in(REGISTRY)
        for patch in (mock.patch.object(meta_api, "target", lambda c, env=None: ("fb", "P1", "token")),
                      mock.patch.object(F.T, "account_posts", lambda c: self.posts)):
            patch.start()
            self.addCleanup(patch.stop)

    def test_dead_link_is_not_read_and_the_released_reel_is_attached(self):
        out_at = datetime(2030, 11, 24, 12, 30).astimezone().isoformat()   # local time of this machine
        likes = lambda n: {"published": True, "likes": {"summary": {"total_count": n}}}  # noqa: E731
        table = {"P1/video_reels": {"data": [{"id": "999", "permalink_url": "/reel/999", "created_time": out_at, "published": True}]},
                 "P1/videos": {"data": [{"id": "222"}, {"id": "333"}]},
                 "P1": {"followers_count": 40, "fan_count": 41, "name": "Page X"},
                 "222": likes(3), "333": likes(2), "333/video_insights": {"data": []},
                 "222/video_insights": {"data": [{"name": "blue_reels_play_count", "values": [{"value": 120}]},
                                                 {"name": "post_video_social_actions", "values": [{"value": {}}]}]}}
        written, out = [], io.StringIO()
        with mock.patch.object(meta_api, "get", fake_get(table)), \
                mock.patch.object(F.T, "write", lambda c, res, source, trial: written.append(res) or 0), \
                contextlib.redirect_stdout(out):
            self.assertTrue(F.take_reading(PAGE, trial=True))
        posts = {F.reel_id(x["publication"]["url"]): x for x in written[0]["posts"]}
        self.assertEqual(set(posts), {"222", "333"})
        self.assertEqual((posts["222"]["vues"], posts["222"]["partages"], posts["333"]["partages"]), (120, 0, None))
        self.assertNotIn("unreadable", out.getvalue())
        self.assertIn("2/2 tracked Reels published and updated", out.getvalue())
        self.assertIn("(dry run) ledger.py publication trial ep05 --compte fb-x --url https://www.facebook.com/reel/999", out.getvalue())

    def test_comments_skip_the_dead_link(self):
        with mock.patch.object(meta_api, "get", fake_get({"222/comments": {"data": []}, "333/comments": {"data": []}})):
            archive = comments_meta.read_api(PAGE)
            self.assertEqual([p["id"] for p in archive["posts"]], ["222", "333"])
            self.assertEqual(archive["erreurs"], {})
            out = io.StringIO()
            with mock.patch.object(comments_youtube, "merge_in", lambda c, rows: ([], 0)), \
                    mock.patch.object(comments_youtube, "resume_text", lambda *a: None), contextlib.redirect_stdout(out):
                self.assertTrue(comments_meta.take_reading(PAGE, True))
        self.assertIn("2 published Reels read", out.getvalue())
        self.assertNotIn("961", out.getvalue())


if __name__ == "__main__":
    unittest.main()
