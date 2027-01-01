"""The TikTok readers accept a French or an English interface. Synthetic page text only."""
import os
import sys
import unittest
from datetime import datetime

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "board"))
import test_board  # noqa: E402,F401  (a temporary instance, never the one of this computer)

import accounts  # noqa: E402
import tiktok_inbox as inbox  # noqa: E402
import tiktok_read as read  # noqa: E402

NOW = datetime(2030, 3, 10, 12, 0)


class Languages(unittest.TestCase):
    def test_profile(self):
        for likes, followers in (("J'aime", "abonnés"), ("Likes", "Followers")):
            page = {"text": f"x\n12\n{followers}\n34\n{likes}\n"}
            self.assertEqual((read.read_profile(page)["abonnes"], read.read_profile(page)["likes"]), (12, 34))

    def test_studio_list(self):
        for word in ("Publications", "Posts"):
            self.assertEqual(read.read_studio_list({"text": f"a\n{word} 3\n"})["nb_posts"], 3)
        for text in ("Importe ta première vidéo", "Upload your first video"):
            self.assertTrue(accounts.studio_empty(text))

    def test_analytics_and_unknown_visibility(self):
        url = "https://www.tiktok.com/tiktokstudio/analytics/7000000000000000001"
        french = read.read_analytics({"url": url, "text": "\nPublié le 02/03/2030\n10\n2\n1\n0\n3\n"})
        english = read.read_analytics({"url": url, "text": "\nPosted on 03/02/2030\n10\n2\n1\n0\n3\n"})
        self.assertEqual((french["vues"], french["date_pub"], french["public"]), (10, "2030-03-02", True))
        self.assertEqual((english["vues"], english["date_pub"], english["public"]), (10, None, None))
        self.assertIsNone(read.read_state(english, {"etat": "privée"}))

    def test_comments_text(self):
        for head, ago, more, reply in (("Date du commentaire", "il y a 3 j", "Afficher 2 réponses", "Répondre"),
                                       ("Comment date", "3d ago", "View 2 replies", "Reply")):
            text = "\n".join([head, "someone", "·", ago, "great video", "5", more, reply, "the caption"])
            (comment,) = inbox.read_comments(text, NOW)
            self.assertEqual((comment["texte"], comment["likes"], comment["reponses"], comment["date"][:10]),
                             ("great video", 5, 2, "2030-03-07"))

    def test_messages_text(self):
        for requests, when in (("Tu as reçu 2 demandes", "hier"), ("You have 2 message requests", "Yesterday")):
            conversations, count = inbox.read_messages("\n".join([requests, "Messages", "Sam", "hello", when]))
            self.assertEqual((count, conversations[0]["conversation"]), (2, "Sam"))


if __name__ == "__main__":
    unittest.main()
