"""A piece published another way then taken down between two delivery passes does not go out again. Throwaway content."""
import os
import sys
import unittest
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import test_board  # noqa: E402  (sets the temporary instance and the demo content)

import config, deliver, series, today  # noqa: E402,E401

PROJECT, PIECE = "orbit-facts", "ep90-taken-down"
TT, YT = "tt-orbit", "yt-orbit"


class TakenDown(unittest.TestCase):
    def setUp(self):
        folder = os.path.join(config.ROOT, PROJECT, PIECE)
        os.makedirs(os.path.join(folder, "rendu"), exist_ok=True)
        for name, text in (("video.json", '{"titre": "Taken down"}'), ("legende.txt", "A caption"), ("rendu/v.mp4", "render")):
            with open(os.path.join(folder, name), "w") as f:
                f.write(text)
        registry = os.path.join(config.ROOT, PROJECT, "publications.tsv")
        with open(registry, encoding="utf-8") as f:
            before = f.read()
        self.addCleanup(self.restore, registry, before)
        series.add(PROJECT, {"id": "nightly", "name": "Nightly", "contents": ["ep9*"], "publish": [{"account": TT}, {"account": YT}]})

    def restore(self, registry, before):
        with open(registry, "w", encoding="utf-8") as f:
            f.write(before)
        for path in (series.path_of(PROJECT), series.log_path(PROJECT)):
            if os.path.exists(path):
                os.remove(path)

    def register(self, state, *more):
        r = test_board.ledger("publication", PROJECT, PIECE, "--account", YT, "--source", "test", "--state", state, *more)
        self.assertEqual(r.returncode, 0, r.stderr)

    def another_way_then_taken_down(self):
        self.register("publiée", "--published", "2030-01-01 10:00")
        self.register("supprimée")

    def sent(self, **more):
        """Accounts the next delivery sends to."""
        seen = []
        with mock.patch.object(deliver, "publisher", lambda t, platform: lambda target, *a: seen.append(target["account"])):
            deliver.run(say=lambda line: None, **more)
        return seen

    def test_between_two_passes(self):
        series.approve(PROJECT, PIECE)
        self.another_way_then_taken_down()
        self.assertEqual(self.sent(), [TT])
        self.assertEqual(series.states(series.events(PROJECT), PIECE)[YT], "delivered")
        self.assertEqual(self.sent(), [])

    def test_a_dry_run_says_the_same(self):
        series.approve(PROJECT, PIECE)
        self.another_way_then_taken_down()
        lines = []
        deliver.run(dry_run=True, say=lines.append)
        self.assertEqual([YT in x for x in lines], [False])

    def test_taken_down_before_the_yes_goes_out(self):
        self.another_way_then_taken_down()
        series.approve(PROJECT, PIECE)
        self.assertEqual(self.sent(), [TT, YT])

    def test_published_again_and_taken_down_after_the_yes(self):
        self.another_way_then_taken_down()
        series.approve(PROJECT, PIECE)
        self.register("publiée", "--published", "2030-01-02 10:00")
        self.register("supprimée")
        self.assertEqual(self.sent(), [TT])

    def test_a_trusted_series(self):
        series.set_trust("nightly", "own")
        series.finish("nightly", PIECE)
        self.another_way_then_taken_down()
        series.finish("nightly", PIECE)
        self.assertEqual(self.sent(), [TT])

    def test_another_day_before_the_next_pass(self):
        series.approve(PROJECT, PIECE)
        self.another_way_then_taken_down()
        code, answer = today.act({"do": "move", "project": PROJECT, "content": PIECE, "date": "2099-01-01"})
        self.assertEqual(code, 200, answer)
        self.assertEqual(self.sent(), [TT])

    def test_ticked_by_hand_it_goes_again(self):
        series.approve(PROJECT, PIECE)
        self.another_way_then_taken_down()
        series.approve(PROJECT, PIECE, targets=[{"account": YT}])
        self.assertEqual(self.sent(), [YT])

    def test_finish_after_a_delivery_taken_down(self):
        series.approve(PROJECT, PIECE)
        self.assertIn("already approved", series.finish("nightly", PIECE))
        self.sent()
        self.register("supprimée", "--published", "2030-01-03 10:00")
        said = series.finish("nightly", PIECE)
        self.assertIn(f"taken down from {YT}: nothing more goes out", said)

    def test_the_answer_names_the_account_left_out(self):
        self.register("publiée", "--published", "2030-01-01 10:00")
        shown = today.act({"do": "look", "project": PROJECT, "content": PIECE})[1]["shown"]
        code, answer = today.act({"do": "approve_piece", "project": PROJECT, "content": PIECE, "shown": shown,
                                  "targets": [{"account": TT}, {"account": YT}]})
        self.assertEqual(code, 200, answer)
        self.assertRegex(answer["said"], r"Left out, it is already there: \S.* \(youtube\)$")


if __name__ == "__main__":
    unittest.main()
