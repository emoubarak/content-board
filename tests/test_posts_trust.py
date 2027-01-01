"""Approval from the page and trust of a series of written posts."""
import contextlib, io, json, unittest
from unittest import mock

from posts_helpers import NOW, Sandbox, approval, buffer, common, generate

from posts import cli, replies


class FromThePage(Sandbox):
    def setUp(self):
        super().setUp()
        self.draft()

    def shown(self, fmt="text"):
        cfg, _, path, _ = approval.locate(self.ref(fmt))
        week = json.loads(path.read_text())
        return approval.shown_hash(cfg, week, week["posts"][fmt])

    def test_approved_as_shown_is_sent(self):
        self.assertFalse(approval.approve_shown(self.ref(), self.shown(), self.post()["text"]))
        self.assertEqual(self.post()["approval"]["by"], "today")
        self.schedule()
        self.assertEqual(len(self.buffer.created), 1)

    def test_the_corrected_text_is_the_one_sent(self):
        self.assertTrue(approval.approve_shown(self.ref(), self.shown(), "My own words."))
        self.schedule()
        self.assertIn("My own words.", json.dumps(self.buffer.created[0]))

    def test_a_picture_swapped_since_is_refused(self):
        shown = self.shown()
        next((self.tmp / "data").rglob("image.jpg")).write_bytes(b"other picture")
        with self.assertRaises(common.Refused):
            approval.approve_shown(self.ref(), shown, "x")
        self.assertEqual(self.post()["status"], "pending")

    def test_an_empty_text_is_refused(self):
        with self.assertRaises(common.Refused):
            approval.approve_shown(self.ref(), self.shown(), "  ")

    def test_a_change_after_the_approval_still_voids_it(self):
        approval.approve_shown(self.ref(), self.shown(), self.post()["text"])
        approval.edit(self.ref(), "Another text.")
        self.schedule()
        self.assertEqual(self.buffer.created, [])


class Trust(Sandbox):
    def setUp(self):
        super().setUp()
        self.draft()

    def run_it(self, level, *args):
        real = buffer.schedule
        with mock.patch.object(common, "TEST_SERIES", {"lanternfish": {"trust": level}}), \
                mock.patch.object(buffer, "schedule", lambda name, dry_run=False: real(name, dry_run, now=NOW)), \
                contextlib.redirect_stdout(io.StringIO()) as out:
            cli.main(["schedule", "lanternfish", *args])
        return out.getvalue()

    def test_practice_sends_nothing_even_approved(self):
        self.approve()
        self.assertIn("In practice", self.run_it("practice"))
        self.assertEqual(self.buffer.created, [])

    def test_asks_sends_only_what_was_approved(self):
        self.run_it("asks")
        self.assertEqual(self.buffer.created, [])

    def test_own_sends_what_the_checks_accept(self):
        with mock.patch.object(approval, "open_findings", lambda cfg, week, fmt: [] if fmt == "text" else ["a figure has no source"]):
            self.run_it("own", "--dry-run")
            self.assertEqual(self.post()["status"], "pending")
            self.run_it("own")
        self.assertEqual(len(self.buffer.created), 1)
        self.assertEqual(self.post()["approval"]["by"], "trust")
        self.assertEqual(self.post("carousel")["status"], "pending")


class Learned(Sandbox):
    def test_rules_and_orders_reach_the_writer(self):
        asked = []

        def llm(prompt):
            asked.append(prompt)
            raise SystemExit
        with mock.patch.object(common, "TEST_SERIES", {"lanternfish": {"rules": [{"text": "No slogans"}], "orders": [{"text": "one post about fairs"}]}}), \
                mock.patch.object(generate, "llm", llm), self.assertRaises(SystemExit):
            generate.generate("lanternfish", NOW.date())
        self.assertIn("- No slogans\n", asked[0])
        self.assertIn("- Asked for this batch: one post about fairs\n", asked[0])


class Replies(Sandbox):
    def test_decide(self):
        ref = "lanternfish/reply/someone/1"
        common.write_json(replies.state_file("lanternfish"), {"drafts": {ref: {"text": "Hello", "status": "pending"}}})
        with self.assertRaises(common.Refused):
            replies.decide(ref, "approve", " ")
        replies.decide(ref, "approve", "Hi")
        d = replies.load("lanternfish")["drafts"][ref]
        self.assertEqual((d["text"], d["status"]), ("Hi", "approved"))
        with self.assertRaises(common.Refused):
            replies.decide(ref, "reject")


if __name__ == "__main__":
    unittest.main()
