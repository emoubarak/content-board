"""The phone module closes Instagram's push notification prompt before reading the screen."""
import os
import sys
import unittest
from unittest import mock

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "board"))
import test_board  # noqa: E402,F401  (a temporary instance, never the one of this computer)
import phone_instagram as phone  # noqa: E402

PUSH_PROMPT = """<?xml version='1.0' encoding='UTF-8' standalone='yes' ?>
<hierarchy rotation="0">
  <node text="Turn on push notifications?" resource-id="" class="android.widget.TextView" content-desc="" checkable="false" checked="false" bounds="[80,900][1000,1000]" />
  <node text="Not now" resource-id="" class="android.widget.Button" content-desc="" checkable="false" checked="false" bounds="[540,1800][900,1900]" />
</hierarchy>"""

PROFILE = """<?xml version='1.0' encoding='UTF-8' standalone='yes' ?>
<hierarchy rotation="0">
  <node text="" resource-id="com.instagram.android:id/profile_tab" class="android.widget.FrameLayout" content-desc="Profile" checkable="false" checked="false" bounds="[900,2100][1080,2300]" />
</hierarchy>"""


class PhonePushPrompt(unittest.TestCase):
    def test_push_prompt_is_dismissed_before_reading_the_screen(self):
        with mock.patch.object(phone, "adb", side_effect=[PUSH_PROMPT, PROFILE]) as adb, \
                mock.patch.object(phone, "touch_it") as tap:
            nodes = phone.screen()
        self.assertIsNotNone(phone.find(nodes, id="profile_tab"))
        tap.assert_called_once()
        self.assertEqual(tap.call_args.args[0]["texte"], "Not now")
        self.assertEqual((tap.call_args.args[0]["x"], tap.call_args.args[0]["y"]), (720, 1850))
        self.assertEqual(adb.call_count, 2)


if __name__ == "__main__":
    unittest.main()
