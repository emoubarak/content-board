import datetime as dt, io, json, os, unittest, urllib.error
from email.message import Message
from unittest import mock

from posts_helpers import NOW, Sandbox, approval, buffer, common

CFG = {"id": "t", "slots": [["wed", "15:30"], ["thu", "15:30"], ["fri", "15:30"]], "timezone": "Europe/London"}


def at(day, hour=15, minute=30):
    return dt.datetime(2030, 1, day, hour, minute, tzinfo=common.zone(CFG))


class Slots(unittest.TestCase):
    def test_week(self):
        self.assertEqual(common.week_slots(CFG, dt.date(2030, 1, 7)), [at(9), at(10), at(11)])

    def test_next_monday(self):
        self.assertEqual(common.next_monday(dt.date(2030, 1, 7)), dt.date(2030, 1, 14))
        self.assertEqual(common.next_monday(dt.date(2030, 1, 10)), dt.date(2030, 1, 14))

    def test_wanted_slot_kept(self):
        self.assertEqual(buffer.free_slot(CFG, at(9), set(), at(1)), at(9))

    def test_past_or_taken_moves_later_only(self):
        self.assertEqual(buffer.free_slot(CFG, at(9), set(), at(9, 15, 20)), at(10))   # less than 15 minutes ahead
        self.assertEqual(buffer.free_slot(CFG, at(9), {at(10)}, at(9, 15, 20)), at(11))


class MediaOnline(unittest.TestCase):
    def test_waits_until_the_url_serves_the_file_size(self):
        calls = []

        def fake_served(url, size):
            calls.append(url)
            return len(calls) >= 3   # a fallback page answers first, the real file after

        with mock.patch.object(buffer, "_served", fake_served):
            buffer.wait_online({"https://media.example.com/a.jpg": 10}, timeout=60, interval=0)
        self.assertEqual(calls, ["https://media.example.com/a.jpg"] * 3)

    def test_refuses_when_the_url_never_serves_the_file(self):
        with mock.patch.object(buffer, "_served", lambda url, size: False):
            with self.assertRaises(common.Refused):
                buffer.wait_online({"https://media.example.com/a.jpg": 10}, timeout=0, interval=0)


def limited(retry_after=None):
    headers = Message()
    if retry_after is not None:
        headers["Retry-After"] = retry_after
    return urllib.error.HTTPError(buffer.API, 429, "Too Many Requests", headers, None)


class RateLimit(unittest.TestCase):
    def run_call(self, side_effects):
        sleeps = []
        answer = io.BytesIO(json.dumps({"data": {"ok": True}}).encode())
        with mock.patch.dict(os.environ, {"BUFFER_API_KEY": "test"}), \
                mock.patch.object(buffer.urllib.request, "urlopen", side_effect=side_effects + [answer]) as urlopen, \
                mock.patch.object(buffer.time, "sleep", sleeps.append):
            try:
                result = buffer.call("query", {})
            except (urllib.error.HTTPError, common.Refused):
                result = None
        return result, urlopen, sleeps

    def test_429_is_retried_until_buffer_answers(self):
        result, urlopen, sleeps = self.run_call([limited("7"), limited()])
        self.assertEqual(result, {"data": {"ok": True}})
        self.assertEqual(urlopen.call_count, 3)
        self.assertEqual(sleeps, [7.0, 10.0])   # Retry-After first, then the 5s, 10s... back-off (second try)

    def test_429_gives_up_after_the_tries(self):
        _, urlopen, sleeps = self.run_call([limited()] * (buffer.RATE_LIMIT_TRIES + 2))
        self.assertEqual(urlopen.call_count, buffer.RATE_LIMIT_TRIES)
        self.assertEqual(sleeps, [5.0, 10.0, 20.0])

    def test_long_rate_limit_fails_at_once_instead_of_sleeping(self):
        # Buffer's daily window answers Retry-After in the thousands of seconds: sleeping it out would
        # only stall the caller (the scheduler runs again within the hour, the page holds a lock).
        result, urlopen, sleeps = self.run_call([limited("6948")])
        self.assertIsNone(result)
        self.assertEqual(urlopen.call_count, 1)
        self.assertEqual(sleeps, [])

    def test_other_http_errors_are_not_retried(self):
        error = urllib.error.HTTPError(buffer.API, 401, "Unauthorized", Message(), None)
        _, urlopen, sleeps = self.run_call([error])
        self.assertEqual(urlopen.call_count, 1)
        self.assertEqual(sleeps, [])


class Schedule(Sandbox):
    def setUp(self):
        super().setUp()
        self.draft()

    def test_approved_text_is_sent_once(self):
        approval.edit(self.ref(), "The text the person corrected.")
        self.approve()
        self.schedule()
        self.schedule()
        self.assertEqual(len(self.buffer.created), 1)
        sent = self.buffer.created[0]
        self.assertEqual((sent["text"], sent["channelId"]), ("The text the person corrected.", "chan"))
        self.assertEqual(sent["dueAt"], "2030-01-10T10:00:00.000Z")
        self.assertTrue(sent["assets"][0]["image"]["url"].startswith("https://media.example.com/lanternfish/"))
        self.assertEqual(self.post()["buffer_post"], "B1")

    def test_carousel_asset_and_taken_slot(self):
        self.buffer.posts = [{"id": "X", "status": "scheduled", "dueAt": "2030-01-09T10:00:00.000Z"}]
        self.approve("carousel")
        self.schedule()
        sent = self.buffer.created[0]
        self.assertEqual(sent["dueAt"], "2030-01-10T10:00:00.000Z")
        self.assertIn("thumbnailUrl", sent["assets"][0]["document"])

    def test_refusal_stays_approved(self):
        self.approve()
        self.buffer.answer = "refuse"
        _, alerts = self.schedule()
        self.assertIn("nope", alerts[0])
        self.assertEqual(self.post()["status"], "approved")

    def test_unknown_outcome_is_not_retried(self):
        self.approve()
        self.buffer.answer = "crash"
        self.schedule()
        self.assertEqual(self.post()["status"], "sending")
        self.buffer.answer = "ok"
        _, alerts = self.schedule()
        self.assertEqual(self.buffer.created, [])
        self.assertIn("unknown", alerts[0])
        with self.assertRaises(common.Refused):
            approval.reopen(self.ref())
        approval.reopen(self.ref(), deleted=True)
        self.assertEqual(self.post()["status"], "pending")

    def test_reopened_post_replaces_a_draft_only(self):
        self.approve()
        self.schedule()
        approval.reopen(self.ref())
        approval.edit(self.ref(), "New wording.")
        self.approve()
        self.buffer.posts = [{"id": "B1", "status": "scheduled"}]
        _, alerts = self.schedule()
        self.assertEqual(len(self.buffer.created), 1)   # still live in Buffer: never two
        self.assertIn("not a draft", alerts[0])
        self.buffer.posts = [{"id": "B1", "status": "draft"}]
        self.schedule()
        self.schedule()
        self.assertEqual(len(self.buffer.created), 2)
        self.assertEqual(self.buffer.deleted, ["B1"])

    def test_sent_post_cannot_be_regenerated_or_edited(self):
        self.approve()
        self.schedule()
        with self.assertRaises(common.Refused):
            self.draft(regenerate=True)
        with self.assertRaises(common.Refused):
            approval.edit(self.ref(), "x")

    def test_nothing_approved_needs_no_buffer_call(self):
        # The hourly run spends none of Buffer's shared daily quota when there is nothing to send,
        # so a 429 there cannot fail a run that would only have answered "Nothing to schedule."
        with mock.patch.object(buffer, "call", side_effect=AssertionError("network")):
            done, alerts = self.schedule()
        self.assertEqual((done, alerts), ([], []))

    def test_buffer_failure_reported_once(self):
        self.approve()
        self.buffer.posts = [{"id": "E1", "status": "error", "error": {"message": "media"}}]
        self.assertIn("E1", self.schedule()[1][0])
        self.assertEqual(self.schedule()[1], [])

    def test_dry_run_needs_no_key_and_writes_nothing(self):
        self.approve()
        before = common.week_file("lanternfish", "2030-01-07").read_text()
        with mock.patch.dict("os.environ", {"BUFFER_API_KEY": ""}), \
                mock.patch.object(buffer, "call", side_effect=AssertionError("network")):
            done, _ = buffer.schedule("lanternfish", dry_run=True, now=NOW)
        self.assertIn("(dry run)", done[0])
        self.assertEqual(common.week_file("lanternfish", "2030-01-07").read_text(), before)


if __name__ == "__main__":
    unittest.main()
