"""TikTok Studio with published posts: no "Publications N" counter, the listed rows give the count."""
import json
import os
import sys
import tempfile
import unittest
from unittest import mock

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "board"))
import test_board  # noqa: E402,F401  (a temporary instance, never the one of this computer)

import tiktok_read  # noqa: E402

POST = "https://www.tiktok.com/@demoapp/video/7000000000000000001"
ACCOUNT = {"id": "tt-demo", "identifiant": "@demoapp"}
PROFILE = "\nDemo\n0\nFollowers\n0\nJ'aime\n"
STUDIO_TEXT = "GÉRER\nAccueil\nPublications\nBrouillons\nTout le monde\n3 vues\n"


class StudioRows(unittest.TestCase):
    def test_rows_give_the_count_when_the_counter_is_missing(self):
        page = {"text": STUDIO_TEXT, "links": [{"u": POST}, {"u": POST}]}
        res = tiktok_read.read_studio_list(page)
        self.assertEqual((res["nb_posts"], res["posts_vus"]), (1, [POST, POST]))

    def test_page_with_a_listed_post_is_readable(self):
        with tempfile.TemporaryDirectory() as folder:
            with open(os.path.join(folder, "profil.jsonl"), "w", encoding="utf-8") as f:
                f.write(json.dumps({"url": "x", "text": PROFILE}) + "\n")
            with open(os.path.join(folder, "studio.jsonl"), "w", encoding="utf-8") as f:
                f.write(json.dumps({"url": "x", "text": STUDIO_TEXT, "links": [{"u": POST}],
                                    "scroll_end": "bas"}) + "\n")
            with mock.patch.object(tiktok_read, "account_posts", lambda i: []):
                res = tiktok_read.analyze(ACCOUNT, folder)
        self.assertEqual(res["besoins"], [])
        self.assertEqual(res["nb_posts"], 1)
        self.assertEqual(res["non_suivis"], [POST])

    def test_page_without_counter_or_rows_still_needs_the_list(self):
        with tempfile.TemporaryDirectory() as folder:
            with open(os.path.join(folder, "profil.jsonl"), "w", encoding="utf-8") as f:
                f.write(json.dumps({"url": "x", "text": PROFILE}) + "\n")
            with open(os.path.join(folder, "studio.jsonl"), "w", encoding="utf-8") as f:
                f.write(json.dumps({"url": "x", "text": "Une erreur est survenue", "links": []}) + "\n")
            with mock.patch.object(tiktok_read, "account_posts", lambda i: []):
                res = tiktok_read.analyze(ACCOUNT, folder)
        self.assertTrue(res["besoins"])


if __name__ == "__main__":
    unittest.main()
