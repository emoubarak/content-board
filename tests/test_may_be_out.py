"""A publication that may already be out: a card in Today, two answers, and nothing goes out twice. Throwaway content."""
import os
import sys
import unittest
from datetime import datetime, timedelta
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import test_board  # noqa: E402  (sets the temporary instance and the demo content)

import config, deliver, phone_instagram as phone, publish_meta, series, studio, today  # noqa: E402,E401

PROJECT, PIECE, ACCOUNT = "lantern-stories", "ep90-maybe-out", "ig-lantern"


class MayBeOut(unittest.TestCase):
    def setUp(self):
        self.folder = os.path.join(config.ROOT, PROJECT, PIECE)
        os.makedirs(os.path.join(self.folder, "rendu"), exist_ok=True)
        for name, text in (("video.json", '{"titre": "Maybe out"}'), ("legende.txt", "A caption"), ("rendu/v.mp4", "render")):
            with open(os.path.join(self.folder, name), "w") as f:
                f.write(text)
        registry = os.path.join(config.ROOT, PROJECT, "publications.tsv")
        with open(registry) as f:
            before = f.read()
        self.addCleanup(self.restore, registry, before)
        series.add(PROJECT, {"id": "nightly", "name": "Nightly", "contents": ["ep9*"], "publish": [{"account": ACCOUNT, "time": "19:00", "with": "phone"}]})
        series.approve(PROJECT, PIECE)
        series.log(PROJECT, "nightly", "delivered", content=PIECE, account=ACCOUNT)
        self.when = (datetime.now(phone.PARIS) - timedelta(minutes=1)).strftime("%Y-%m-%d %H:%M")
        self.register("--state", "programmée", "--published", self.when)

    def restore(self, registry, before):
        with open(registry, "w") as f:
            f.write(before)
        for path in (series.path_of(PROJECT), series.log_path(PROJECT), phone.FILE, publish_meta.FILE):
            if os.path.exists(path):
                os.remove(path)

    def register(self, *more):
        r = test_board.ledger("publication", PROJECT, PIECE, "--account", ACCOUNT, "--source", "test", *more)
        self.assertEqual(r.returncode, 0, r.stderr)

    def phone_taps_share(self):
        """A pass of the phone that taps Share, then sees no new post on the profile."""
        phone.write_queue([{"projet": PROJECT, "contenu": PIECE, "compte": ACCOUNT, "quand": self.when, "etat": "attente"}])

        def tapped(x, *args):
            phone.update_entry(x, etat="partage", absents=[])
            return False
        with mock.patch.object(phone, "publish_it", tapped), mock.patch.object(phone, "account_of", lambda a: {"identifiant": "@x"}), \
                mock.patch.object(phone, "files_list", lambda *a: ("v.mp4", "caption")), mock.patch("builtins.print"):
            self.assertFalse(phone.due_queue())

    def cards(self):
        return [q for q in studio.build()["queue"] if q["kind"] == "fix" and q.get("content") == PIECE]

    def act(self, do):
        return today.act({"do": do, "project": PROJECT, "content": PIECE, "account": ACCOUNT})

    def sent(self):
        """What the next delivery would send."""
        seen = []
        with mock.patch.object(deliver, "publisher", lambda t, platform: lambda target, *a: seen.append(target["account"])):
            deliver.run(say=lambda line: None)
        return seen

    def assert_card(self):
        [card] = self.cards()
        self.assertEqual((card["do"], card["account"], card["title"]), ("unsure", ACCOUNT, "May be out on @lantern.demo"))
        self.assertEqual(card["link"], "https://www.instagram.com/lantern.demo/")

    def test_the_phone_and_it_is_there(self):
        self.phone_taps_share()
        self.assert_card()
        self.assertEqual(self.sent(), [])
        self.assertEqual(self.act("retry")[0], 400)
        self.assertEqual(self.act("there")[0], 200)
        self.assertEqual(self.cards(), [])
        self.assertEqual(series.states(series.events(PROJECT), PIECE), {ACCOUNT: "delivered"})
        self.assertEqual(self.act("not_there")[0], 400, "an old page does not send it")
        self.assertEqual(self.sent(), [])

    def test_the_phone_and_it_is_not_there(self):
        self.phone_taps_share()
        code, answer = self.act("not_there")
        self.assertEqual(code, 200, answer)
        self.assertEqual(series.registry(PROJECT, PIECE), (set(), {ACCOUNT}))
        self.assertEqual(phone.read_queue(), [], "the phone takes it again")
        self.assertEqual(self.cards(), [])
        self.assertEqual(self.act("not_there")[0], 400)
        self.assertEqual(self.sent(), [ACCOUNT])
        self.assertEqual(self.sent(), [])

    def test_a_noted_container_cut_or_refused(self):
        entry = {"projet": PROJECT, "contenu": PIECE, "compte": ACCOUNT, "quand": self.when, "fait": False, "conteneur": "C1"}
        publish_meta.give_up(entry, None, "refusé", "the entry was refused")
        self.assertEqual(entry["fait"], "à vérifier")
        self.assert_card()
        self.assertEqual(self.sent(), [])
        self.assertEqual(self.act("not_there")[0], 200)
        self.assertEqual(self.cards(), [])
        self.assertEqual(self.sent(), [ACCOUNT])
        self.assertEqual(self.sent(), [])

    def test_a_container_that_cannot_be_told(self):
        publish_meta.write_queue([{"projet": PROJECT, "contenu": PIECE, "compte": ACCOUNT, "quand": self.when, "fait": False,
                                   "conteneur": "C1", "fichier": "v.mp4", "legende": "x"}])
        with mock.patch.object(publish_meta.T, "refusal", return_value=None), \
                mock.patch.object(publish_meta, "resume_it", side_effect=publish_meta.Blocked("container C1 ERROR")), mock.patch("builtins.print"):
            publish_meta._due_queue(False, now_time=datetime.now(publish_meta.ZONE) + timedelta(days=1))
        self.assert_card()

    def test_no_yes_sends_it_again(self):
        self.phone_taps_share()
        self.register("--state", "supprimée")   # even with its registry line taken out by hand
        with self.assertRaises(series.Refused):
            series.approve(PROJECT, PIECE)
        series.approve(PROJECT, PIECE, targets=[{"account": ACCOUNT}])
        self.assertEqual(self.sent(), [])

    def test_a_link_found_by_a_reading_ends_it(self):
        old, new = "https://www.instagram.com/reel/OLD/", "https://www.instagram.com/reel/NEW/"
        self.register("--state", "supprimée", "--url", old, "--published", self.when)
        self.register("--state", "programmée", "--published", self.when)
        self.phone_taps_share()
        self.assert_card()   # the link of the post taken down before does not count
        self.register("--state", "publiée", "--url", new, "--published", self.when)
        self.assertEqual(self.cards(), [])
        self.assertEqual(self.sent(), [])
        self.assertEqual(series.states(series.events(PROJECT), PIECE), {ACCOUNT: "delivered"})


if __name__ == "__main__":
    unittest.main()
