"""A piece published another way, then taken down before any delivery pass saw it, does not go out again."""
import os, sys, unittest
from datetime import date, timedelta

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import test_series  # noqa: E402  (sets the temporary instance and the demo content)

import series, today  # noqa: E402,E401

PIECE, PROJECT = test_series.PIECE, test_series.PROJECT


class TakenDown(test_series.Base):
    # the fake publishers and the registry helper of the delivery tests, without running those tests again
    python, click, run_it, sent, registry = (getattr(test_series.Delivery, n) for n in ("python", "click", "run_it", "sent", "registry"))

    def setUp(self):
        super().setUp()
        self.calls, self.answers, self.clicks = [], {}, []
        for target, name, value in ((test_series.deliver, "python", self.python), (test_series.deliver.subprocess, "run", self.click)):
            p = test_series.mock.patch.object(target, name, value)
            p.start()
            self.addCleanup(p.stop)
        env = test_series.mock.patch.dict(os.environ, {"BOARD_BROWSER_ADMIN": "/bin/browser"})
        env.start()
        self.addCleanup(env.stop)

    def elsewhere_then_removed(self):
        self.registry(("yt-orbit", "publiée"), ("yt-orbit", "supprimée"))

    def only_tiktok_goes(self):
        self.run_it()
        self.assertEqual([e["account"] for e in series.events(PROJECT) if e["event"] == "delivered" and e.get("by") != "registry"], ["tt-orbit"])

    def test_between_two_passes(self):
        series.approve(PROJECT, PIECE)
        self.elsewhere_then_removed()
        self.assertEqual([x for x in self.run_it(dry_run=True)[1] if "yt-orbit" in x], [])
        self.only_tiktok_goes()

    def test_after_a_yes_by_trust(self):
        series.set_trust("orbit-nightly", "own")
        series.finish("orbit-nightly", PIECE)
        self.elsewhere_then_removed()
        series.finish("orbit-nightly", PIECE)   # another yes by trust must not forget the removal
        self.only_tiktok_goes()

    def test_another_day_chosen_before_the_pass(self):
        series.approve(PROJECT, PIECE)
        self.elsewhere_then_removed()
        with self.assertRaisesRegex(today.Refused, "already on its platforms"):   # as when a pass had noted it
            today.move({"project": PROJECT, "content": PIECE, "date": f"{date.today() + timedelta(days=3):%Y-%m-%d}"})
        self.only_tiktok_goes()

    def test_taken_down_before_the_yes_goes_out(self):
        self.elsewhere_then_removed()
        series.approve(PROJECT, PIECE)
        self.run_it()
        self.assertEqual(self.sent(), [("delivered", "tt-orbit"), ("delivered", "yt-orbit")])

    def test_finish_does_not_promise_what_will_not_go_out(self):
        series.approve(PROJECT, PIECE)
        self.run_it()
        self.registry(("tt-orbit", "supprimée"), ("yt-orbit", "supprimée"))
        self.assertIn("nothing more goes out", series.finish("orbit-nightly", PIECE))

    def test_a_ticked_account_left_out_is_named(self):
        self.registry(("yt-orbit", "publiée"))
        said = today.approve_piece({"project": PROJECT, "content": PIECE, "shown": today.look({"project": PROJECT, "content": PIECE})["shown"],
                                    "targets": [{"account": "tt-orbit"}, {"account": "yt-orbit"}]})
        self.assertIn("already on yt-orbit", said)


if __name__ == "__main__":
    unittest.main()
