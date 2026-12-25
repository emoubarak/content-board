"""Phone and TikTok preparation behaviours kept from the private scripts: no phone, no browser."""
import contextlib, io, json, os, subprocess, sys, tempfile, unittest
from datetime import datetime, timedelta
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import test_board  # noqa: E402,F401  (sets the temporary instance and the demo content)

import browser, phone_instagram as phone, tiktok_prepare as tiktok  # noqa: E402,E401

CAPTION = ("Geography quiz: she got 2/5 and became a penguin. Comment A, B or C to save her. Turn your own notes into a quiz at "
           "example.com #geography #geographyquiz #quiz #trivia #studytok")
READ = """Geography quiz: she got 2/5 and became a penguin.
Comment A, B or C to save her. Turn your own notes
into a quiz at example.com #geography
H#geographyquiz #quiz #trivia #studytok

= Poll © Prompt"""


class PhoneRules(unittest.TestCase):
    def entry(self, when, **more):
        return {"contenu": when, "compte": "ig", "quand": when, **more}

    def test_only_a_due_entry_is_taken_and_never_twice(self):
        now = phone.instant("2030-01-14 19:02")
        rows = [self.entry("2030-01-15 19:00"), self.entry("2030-01-14 19:00")]
        self.assertEqual(phone.to_do(rows, now), (rows[1], None))
        self.assertEqual(phone.to_do(rows, now - timedelta(minutes=3)), (None, None))
        for state in ("partage", "publiée", "bloquée"):
            self.assertEqual(phone.to_do([self.entry("2030-01-14 19:00", etat=state)], now), (None, None))

    def test_foreground_and_caption_checks(self):
        self.assertTrue(phone.free("com.sec.android.app.launcher"))
        self.assertTrue(phone.free("com.instagram.android"))
        self.assertFalse(phone.free("com.example.app"))
        self.assertEqual(phone.missing_words(CAPTION, READ), [])
        self.assertEqual(phone.missing_words(CAPTION, READ.replace("penguin", "pnguin")), ["penguin."])
        self.assertTrue(phone.missing_words(CAPTION, ""))
        self.assertTrue(phone.missing_words(CAPTION, "Old draft text left here " + READ))

    def test_links_and_thumbnail_date(self):
        output = ("ig: 3 posts; 2 recent posts missing from the records: https://www.instagram.com/reel/AAAAAAAAAA1/, "
                  "https://www.instagram.com/p/BBBBBBBBBB2/ (dry run: nothing written)")
        self.assertEqual(len(phone.links_of(output)), 2)
        self.assertEqual(phone.links_of("0 recent posts missing from the records (dry run: nothing written)"), set())
        self.assertEqual(phone.thumbnail_date("Unselected Video thumbnail created on December 16, 2030 10 PM"),
                         datetime(2030, 12, 16, 22, 0))
        self.assertIsNone(phone.thumbnail_date("Unselected Video thumbnail"))

    def test_thumbnail_date_with_minutes_and_narrow_space(self):
        self.assertEqual(phone.thumbnail_date("Video thumbnail created on December 16, 2030 10:05\u202fPM"),
                         datetime(2030, 12, 16, 22, 5))

    def test_a_silent_phone_is_woken_over_usb_or_mdns(self):
        calls, name = [], "adb-SERIAL._adb-tls-connect._tcp"

        def run(cmd, **kw):
            calls.append(cmd)
            out = ""
            if cmd[:2] == ["adb", "devices"]:
                out = f"{name} device product:x model:DEMO_1\n"
            elif cmd[-1] == "get-state" and ["adb", "-s", name, "tcpip", "5555"] in calls:
                out = "device\n"
            return subprocess.CompletedProcess(cmd, 0, out, "")

        with mock.patch.object(phone, "TEL", "phone:5555"), mock.patch.object(phone, "MODEL", "DEMO_1"), \
                mock.patch.object(phone.subprocess, "run", run), mock.patch.object(phone.time, "sleep"):
            phone.plug_in()
        self.assertIn(["adb", "-s", name, "tcpip", "5555"], calls)

    def test_adb_timeout_means_busy(self):
        with mock.patch.object(phone, "TEL", "serial"), \
                mock.patch.object(phone.subprocess, "run", side_effect=subprocess.TimeoutExpired("adb", 30)):
            with self.assertRaises(phone.Busy):
                phone.plug_in()
            with self.assertRaises(phone.Busy):
                phone.adb("shell", "true")


class AfterShare(unittest.TestCase):
    """The profile is opened by its address and reread until the post count goes up."""

    def gone(self, readings, **more):
        self.sent, self.pauses = [], []
        with mock.patch.object(phone, "sh", lambda c, waiting=0: self.sent.append(c)), mock.patch.object(phone, "capture"), \
                mock.patch.object(phone.time, "sleep", self.pauses.append), \
                mock.patch.object(phone, "read_posts", mock.Mock(side_effect=readings)):
            return phone.gone_flag(2, "x", **more)

    def test_count_refreshed(self):
        self.assertTrue(self.gone([2, 3]))
        self.assertIn("https://www.instagram.com/x/", self.sent[0])
        self.assertFalse([c for c in self.sent if "input tap" in c or "force-stop" in c])

    def test_one_failed_reading_or_a_slow_upload(self):
        self.assertTrue(self.gone([phone.Screen("idle"), 2, 2, 2, 3]))
        self.assertTrue(self.gone([2] * 18 + [3]))

    def test_never_gone_or_never_read(self):
        self.assertFalse(self.gone([2] * (phone.SENT_TRIES * 2)))
        self.assertEqual(len(self.pauses), phone.SENT_TRIES - 1)
        with self.assertRaises(phone.Screen):
            self.gone([phone.Screen("idle")] * phone.SENT_TRIES)

    def test_time_ceiling(self):
        clock = iter([0, 400, 725])
        with mock.patch.object(phone.time, "monotonic", lambda: next(clock)):
            self.assertFalse(self.gone([2, 2, 2, 2], trials=15, delai=720))
        self.assertEqual(len(self.pauses), 1)


class PhonePass(unittest.TestCase):
    NOW = "2030-01-14 19:02"

    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.written = []
        for name, value in {"FOLDER": folder.name, "FILE": os.path.join(folder.name, "file.jsonl"), "already": lambda *a: False,
                            "account_of": lambda c: {"identifiant": "@x"}, "files_list": lambda *a: ("v.mp4", "l"),
                            "file_away": lambda v: None, "reading": lambda *a: self.written.append(a) or True,
                            "new_link": lambda *a: "https://www.instagram.com/reel/N/"}.items():
            patch = mock.patch.object(phone, name, value)
            patch.start()
            self.addCleanup(patch.stop)
        phone.write_queue([{"projet": "p", "contenu": "c", "compte": "ig", "quand": "2030-01-14 19:00", "etat": "attente"}])

    def run_pass(self, publish):
        with mock.patch.object(phone, "publish_it", publish), mock.patch("builtins.print"):
            return phone.due_queue(phone.instant(self.NOW))

    def state(self):
        return phone.read_queue()[0]["etat"]

    def test_published_once(self):
        def publish(x, *a):
            phone.update_entry(x, etat="partage", absents=[])
            return True
        self.assertTrue(self.run_pass(publish))
        self.assertEqual(self.state(), "publiée")
        self.assertTrue(self.run_pass(mock.Mock(side_effect=AssertionError)))

    def test_cut_after_share_is_never_resent(self):
        def publish(x, *a):
            phone.update_entry(x, etat="partage")
            raise phone.Busy("unreachable")
        self.assertFalse(self.run_pass(publish))
        self.assertEqual(self.state(), "partage")
        self.assertTrue(self.run_pass(mock.Mock(side_effect=AssertionError)))

    def test_unreachable_counts_no_try(self):
        for _ in range(5):
            self.assertTrue(self.run_pass(mock.Mock(side_effect=phone.Busy("adb"))))
        self.assertEqual(self.state(), "attente")

    def test_a_connect_timeout_leaves_the_entry_waiting(self):
        timeout = subprocess.TimeoutExpired("adb", 30)
        with mock.patch.object(phone, "TEL", "phone:5555"), mock.patch.object(phone.subprocess, "run", side_effect=timeout):
            for _ in range(4):
                self.assertTrue(self.run_pass(phone.publish_it))
        self.assertEqual((self.state(), self.written), ("attente", []))

    def test_an_entry_removed_during_the_pass_is_not_shared(self):
        x = phone.read_queue()[0]
        phone.write_queue([])
        with self.assertRaises(phone.Screen):
            phone.update_entry(x, etat="partage")

    def test_three_tries_then_blocked(self):
        failing = mock.Mock(side_effect=phone.Screen("popup"))
        self.assertEqual([self.run_pass(failing) for _ in range(3)], [True, True, False])
        self.assertEqual(self.state(), "bloquée")
        self.assertIn("supprimée", self.written[-1])


class Sound(unittest.TestCase):
    """The "Use" click is aimed at the requested artist when the sound is written "Title | Artist"."""

    class FakeTask:
        def __init__(self):
            self.clicks = []

        def click(self, label, near=None, trials=1, waiting=2.0):
            self.clicks.append((label, near))

        def type_text(self, text_value, field_name=None):
            pass

        def note(self, text_value):
            pass

    def near_of_use(self, sound):
        task = self.FakeTask()
        with mock.patch.object(tiktok.time, "sleep"), self.assertRaises(tiktok.Gap):
            tiktok.add_sound(task, sound)
        return [near for label, near in task.clicks if label == "Use"]

    def test_use_is_near_the_artist_else_the_title(self):
        self.assertEqual(self.near_of_use("Time | Hans Zimmer"), ["Hans Zimmer"])
        self.assertEqual(self.near_of_use("Time"), ["Time"])


HEAD = "Ma légende : une erreur est survenue à Khartoum\nVérifications\nVérification de contenu simple\n"
ERROR = HEAD + "Une erreur est survenue. Merci de réessayer plus tard. Réessayer\nProgrammer"
RUNNING = HEAD + "Vérification en cours. Cela peut prendre 10 minutes.\nProgrammer"
PASSED = HEAD + "Aucun problème constaté\nProgrammer"
NONE = "Paramètres\nQuand publier\nProgrammer"


class FakeAdmin:
    def __init__(self, texts=(PASSED,), dialog=None, click_code=0, page_code=0):
        self.texts, self.dialog, self.click_code, self.page_code = list(texts), dialog, click_code, page_code
        self.calls = []

    def __call__(self, cmd, **kw):
        args = cmd[1:]
        self.calls.append(args)
        code, out = 0, {}
        if args[0] == "click":
            code = self.click_code
        elif args[0] == "page" and "--text" in args:
            out = {"text": self.texts.pop(0) if len(self.texts) > 1 else self.texts[0]}
        elif args[0] == "page":
            code, out = self.page_code, {"dialog": self.dialog}
        return subprocess.CompletedProcess(cmd, code, json.dumps(out), "no visible button" if code else "")

    def clicks(self):
        return [a[2] for a in self.calls if a[0] == "click"]


class ContentCheck(unittest.TestCase):
    """TikTok's content check before the final click, and its "publish anyway?" dialog."""

    def fake(self, **more):
        admin = FakeAdmin(**more)
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        for target, name, value in ((tiktok.subprocess, "run", admin), (tiktok.time, "sleep", lambda *_: None),
                                    (browser, "require", lambda: None)):
            patch = mock.patch.object(target, name, value)
            patch.start()
            self.addCleanup(patch.stop)
        silent = contextlib.redirect_stdout(io.StringIO())
        silent.__enter__()
        self.addCleanup(silent.__exit__, None, None, None)
        return admin, tiktok.Task("12", folder.name, [])

    def test_states(self):
        cases = [(ERROR, "erreur"), (RUNNING, "en_cours"), (PASSED, "ok"), (NONE, "absente"), ("", "illisible"), (None, "illisible"),
                 (HEAD, "inconnu"), (PASSED.replace(" ", "\u00a0"), "ok"),
                 ("Vérifications\nVérification de contenu simple\nProgrammer Enregistrer le brouillon", "inconnu"),
                 ("Vérification de contenu simple\nà Une erreur est survenue, Merci de lus tard. Réessayer", "erreur"),
                 ("Vérification de contenu simple [©]\nC Vérification en cours. Cela prendra environ 10 minutes.", "en_cours"),
                 ("Vérifications\nDroits d'auteur\nAucun problème constaté\nVérification de contenu simple\nUne erreur est survenue",
                  "erreur")]
        for text_value, state in cases:
            with self.subTest(text=text_value):
                self.assertEqual(tiktok.check_state(text_value), state)

    def test_passed_without_a_click(self):
        admin, task = self.fake()
        self.assertEqual(tiktok.wait_for_check(task), ("ok", 0))
        self.assertEqual(admin.clicks(), [])

    def test_error_is_retried(self):
        for texts in ([ERROR, RUNNING, PASSED], [RUNNING, ERROR, PASSED], [NONE, ERROR, PASSED]):
            admin, task = self.fake(texts=texts)
            self.assertEqual(tiktok.wait_for_check(task), ("ok", 1))

    def test_section_gone_or_never_seen(self):
        _, task = self.fake(texts=[RUNNING, NONE])
        self.assertEqual(tiktok.wait_for_check(task), ("absente", 0))
        admin, task = self.fake(texts=[NONE])
        self.assertEqual(tiktok.wait_for_check(task), ("introuvable", 0))
        self.assertEqual(len([x for x in admin.calls if "--text" in x]), tiktok.CHECK_SEARCH + 1)

    def test_seen_only_on_the_capture_is_never_taken_as_passed(self):
        admin, task = self.fake(texts=[NONE])
        self.assertEqual(tiktok.wait_for_check(task, ERROR), ("illisible", 1))
        self.assertEqual(admin.clicks(), ["Réessayer"])

    def test_lasting_error_is_bounded_and_reported(self):
        admin, task = self.fake(texts=[ERROR])
        state, retries = tiktok.wait_for_check(task)
        self.assertEqual((state, retries), ("erreur", tiktok.CHECK_RETRIES))
        self.assertEqual(len([x for x in admin.calls if "--text" in x]), tiktok.CHECK_READS + 1)
        self.assertIn("jamais « Publier maintenant »", tiktok.check_alert(state, "Programmer"))
        self.assertEqual(tiktok.check_alert("ok", "Programmer"), "")
        _, task = self.fake(texts=[ERROR], click_code=1)
        self.assertEqual(tiktok.wait_for_check(task), ("erreur", 0))

    def test_publish_now_is_never_clicked(self):
        admin, task = self.fake()
        for label in ("Publier maintenant", "Programmer", "Annuler"):
            with self.assertRaises(tiktok.Refusal):
                task.click(label)
        self.assertEqual(admin.calls, [])

    def test_check_of_a_scheduled_post_names_the_open_dialog(self):
        admin, _ = self.fake(dialog="Continuer à publier ?")
        studio = {"needs": None, "publications": 1, "cartes": [], "texte": ""}
        with mock.patch.object(tiktok, "read_studio", lambda *a, **k: studio), tempfile.TemporaryDirectory() as folder:
            code, message = tiktok._check(None, {}, datetime(2030, 12, 27, 21), "a caption long enough to be recognised", "13",
                                          folder, datetime(2030, 12, 24, 12), {"preparation": "2344"})
        self.assertEqual(code, 2)
        self.assertIn("Continuer à publier ?", message)
        self.assertIn("pas encore programmé", message)
        self.assertEqual(admin.clicks(), [])

    def test_open_dialog_is_reported_not_clicked(self):
        admin, _ = self.fake(dialog="Continuer à publier ?\nAnnuler\nPublier maintenant")
        self.assertIn("jamais « Publier maintenant »", tiktok.dialog_alert("2344"))
        self.assertEqual(admin.clicks(), [])
        self.assertEqual(tiktok.dialog_alert(None), "")
        for more in ({"dialog": None}, {"dialog": "Other"}, {"page_code": 1}):
            self.fake(**more)
            self.assertEqual(tiktok.dialog_alert("2344"), "")


if __name__ == "__main__":
    unittest.main()
