"""Attempted Facebook/Instagram replies are checked through the Graph API before being reported."""
import os, sys, time, unittest
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import test_board  # noqa: E402,F401  (sets the temporary instance and the demo content)

import send_replies as S  # noqa: E402
from test_send_replies import Base, draft  # noqa: E402


class MetaReplyCheck(Base):
    def tente(self, ref, text, age=7200):
        S.log(ref, text, "tente")
        lines = S.journal()
        lines[-1]["le"] = time.time() - age
        with open(S.JOURNAL, "w", encoding="utf-8") as f:
            import json
            f.write("".join(json.dumps(x, ensure_ascii=False) + "\n" for x in lines))

    def fake_get(self, answer):
        calls = []

        def get(path, token, **params):
            calls.append((path, params))
            if isinstance(answer, Exception):
                raise answer
            return answer
        self.get_calls = calls
        return mock.patch.object(S.M, "get", get)

    def test_found_page_reply_is_sent_and_published(self):
        self.tente("fb-x|fbc|c3", "Thanks")
        self.rows = {"c3": {"id": "c3", "video": "111"}}
        self.valid = [draft(1, "fb-x|fbc|c3", "Thanks")]
        answer = {"data": [{"id": "r1", "message": "Thanks", "from": {"id": "PAGE"}}]}
        with self.fake_get(answer):
            code, out = self.run_main()
        self.assertEqual(code, 0, out)
        self.assertEqual(self.states()[-1], ("fb-x|fbc|c3", "envoye"))
        self.assertIn(("publie", S.TASK, "20300101-100000", "1", "--lien",
                       "https://www.facebook.com/reel/111?comment_id=r1"), self.calls)
        self.assertIn(("fb-x", "c3", "réponse envoyée"), self.statuses)
        self.assertNotIn("TO CHECK", out)
        self.assertEqual(self.get_calls[0][0], "c3/comments")

    def test_found_instagram_reply_reads_replies(self):
        self.tente("ig-x|igc|i1", "Merci")
        self.valid = [draft(1, "ig-x|igc|i1", "Merci")]
        answer = {"data": [{"id": "r2", "text": "Merci", "username": "page_x"}]}
        with self.fake_get(answer):
            code, out = self.run_main()
        self.assertEqual(code, 0, out)
        self.assertEqual(self.states()[-1], ("ig-x|igc|i1", "envoye"))
        self.assertEqual(self.get_calls[0][0], "i1/replies")

    def test_absent_after_an_hour_is_a_failure(self):
        self.tente("fb-x|fbc|c3", "Thanks")
        self.valid = [draft(1, "fb-x|fbc|c3", "Thanks")]
        with self.fake_get({"data": []}):
            code, out = self.run_main()
        self.assertEqual(self.states()[-1], ("fb-x|fbc|c3", "echec"))
        self.assertEqual(self.posts, [])
        self.assertNotIn("TO CHECK", out)
        code, out = self.run_main()
        self.assertEqual(self.states()[-1], ("fb-x|fbc|c3", "envoye"))
        self.assertEqual(len(self.posts), 1)

    def test_absent_before_an_hour_stays_attempted(self):
        self.tente("fb-x|fbc|c3", "Thanks", age=600)
        self.valid = [draft(1, "fb-x|fbc|c3", "Thanks")]
        with self.fake_get({"data": []}):
            code, out = self.run_main()
        self.assertEqual(self.states()[-1], ("fb-x|fbc|c3", "tente"))
        self.assertIn("TO CHECK by hand", out)

    def test_network_error_keeps_the_attempt(self):
        self.tente("fb-x|fbc|c3", "Thanks")
        self.valid = [draft(1, "fb-x|fbc|c3", "Thanks")]
        with self.fake_get(OSError("network down")):
            code, out = self.run_main()
        self.assertEqual(self.states()[-1], ("fb-x|fbc|c3", "tente"))
        self.assertIn("TO CHECK by hand", out)
        self.assertEqual(self.posts, [])


if __name__ == "__main__":
    unittest.main()
