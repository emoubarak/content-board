"""The phone module: off without a serial, stops before Share on the unexpected, never sends an entry twice."""
import os
import subprocess
import sys
import tempfile
import unittest
from datetime import datetime, timedelta
from unittest import mock

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "board"))
import test_board  # noqa: E402,F401  (a temporary instance, never the one of this computer)
import phone_instagram as phone  # noqa: E402


class Phone(unittest.TestCase):
    def setUp(self):
        folder = tempfile.mkdtemp()
        for name, value in (("DOSSIER", folder), ("FILE", os.path.join(folder, "file.jsonl"))):
            patch = mock.patch.object(phone, name, value)
            patch.start()
            self.addCleanup(patch.stop)

    def entry(self, **more):
        when = (datetime.now(phone.PARIS) - timedelta(minutes=1)).strftime("%Y-%m-%d %H:%M")
        return dict({"projet": "demo", "contenu": "c1", "compte": "ig-demo", "quand": when, "etat": "attente"}, **more)

    def test_off_without_a_serial(self):
        with mock.patch.object(phone, "TEL", ""), mock.patch("subprocess.run") as run:
            with self.assertRaises(SystemExit) as stop:
                phone.adb("devices")
        self.assertIn("BOARD_PHONE_ADB", str(stop.exception))
        run.assert_not_called()

    def test_unexpected_screen_never_reaches_share(self):
        with mock.patch.object(phone, "brancher"), mock.patch.object(phone, "premier_plan", return_value=""), \
                mock.patch.object(phone, "liens_absents", return_value=set()), \
                mock.patch.object(phone, "preparer", side_effect=phone.Screen("unexpected")), \
                mock.patch.object(phone, "capture"), mock.patch.object(phone, "abandonner"), \
                mock.patch.object(phone, "ranger"), mock.patch.object(phone, "toucher") as tap:
            with self.assertRaises(phone.Screen):
                phone.publish_it(self.entry(), "v.mp4", "caption", "demo", True)
        tap.assert_not_called()

    def test_entry_whose_share_was_tapped_is_never_sent_again(self):
        phone.write_queue([self.entry(etat="partage")])
        with mock.patch.object(phone, "publier") as publish:
            self.assertFalse(phone.due_queue())
            self.assertTrue(phone.due_queue())
        publish.assert_not_called()

    def test_entry_too_late_is_blocked(self):
        late = (datetime.now(phone.PARIS) - phone.MAX_DELAY - timedelta(hours=1)).strftime("%Y-%m-%d %H:%M")
        phone.write_queue([self.entry(quand=late)])
        with mock.patch.object(phone, "publier") as publish, mock.patch.object(phone, "releve", return_value=True):
            self.assertFalse(phone.due_queue())
        publish.assert_not_called()
        self.assertEqual(phone.read_queue()[0]["etat"], "bloquée")

    def test_a_post_the_phone_gave_up_on_is_told_to_today(self):
        import series
        with mock.patch.object(phone, "releve", return_value=True), mock.patch.object(series, "broke_later") as told:
            phone.write_queue([self.entry()])
            phone.block_it(phone.read_queue()[0], "caption typed wrong")
        told.assert_called_once_with("demo", "c1", "ig-demo", "caption typed wrong")

    def test_a_connect_timeout_still_tries_the_usb_wake(self):
        expired = subprocess.TimeoutExpired("adb connect", 30)
        answered = mock.Mock(stdout="device\n")
        with mock.patch.object(phone, "TEL", "phone:5555"), \
                mock.patch.object(phone, "_wake_tcpip", return_value=True) as wake, \
                mock.patch.object(phone.subprocess, "run", side_effect=[expired, mock.Mock(), answered]) as run:
            phone.plug_in()
        wake.assert_called_once_with()
        self.assertEqual(run.call_count, 3)

    def test_a_connect_timeout_without_a_wake_is_busy(self):
        expired = subprocess.TimeoutExpired("adb connect", 30)
        with mock.patch.object(phone, "TEL", "phone:5555"), \
                mock.patch.object(phone, "_wake_tcpip", return_value=False), \
                mock.patch.object(phone.subprocess, "run", side_effect=expired):
            with self.assertRaises(phone.Busy) as busy:
                phone.plug_in()
        self.assertIn("délai dépassé", str(busy.exception))

    def test_caption_missing_retries_at_native_scale(self):
        caption = "Quiz at cardemio.com #animals #animalfacts #quiz"
        ocr_2x = "Quiz at cardemio.com #animals Hanimalfacts #quiz"
        ocr_1x = "Quiz at cardemio.com #animals #animalfacts #quiz"
        with mock.patch.object(phone, "read_block", side_effect=[ocr_2x, ocr_1x]) as rb:
            self.assertEqual(phone.caption_missing(caption, "2-legende.png"), [])
        self.assertEqual(rb.call_count, 2)
        self.assertEqual(rb.call_args_list[1].kwargs, {"scale": 1})

        with mock.patch.object(phone, "read_block", side_effect=[ocr_2x, ocr_2x]):
            self.assertEqual(phone.caption_missing(caption, "2-legende.png"), ["#animalfacts"])


if __name__ == "__main__":
    unittest.main()
