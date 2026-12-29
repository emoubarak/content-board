"""TikTok Studio form and pages kept from the private scripts: synthetic data and drawn images, no browser."""
import json, os, shutil, subprocess, sys, tempfile, unittest
from datetime import datetime
from unittest import mock
from zoneinfo import ZoneInfo

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import test_board  # noqa: E402,F401  (sets the temporary instance and the demo content)

import tiktok_prepare as tiktok, tiktok_read  # noqa: E402,E401

try:
    from PIL import Image, ImageDraw, ImageFont
except ImportError:
    Image = None

PARIS, REUNION = ZoneInfo("Europe/Paris"), ZoneInfo("Indian/Reunion")


class AiLabel(unittest.TestCase):
    """The AI label asked by the publishing notes: a negative sentence ticks nothing, an explicit line wins."""

    HEAD = "Description :\nx\n\nPublication :\n"
    NEGATIVE = HEAD + ("- Réglage « Divulgation du contenu » > « Votre marque » activé.\n"
                       "- Photos réelles : pas d'étiquette « Contenu généré par IA ».\n")

    def label(self, notes, **more):
        return tiktok.settings_of(self.HEAD + notes, **more)[1]

    def test_negative_sentences(self):
        self.assertEqual(tiktok.settings_of(self.NEGATIVE), ("ta-marque", False))
        for line in ("- Contenu non généré par IA.", "- Ne pas cocher « Contenu généré par IA ».",
                     "- Sans étiquette IA : tournage réel.", "- Aucune étiquette « Contenu généré par IA »."):
            with self.subTest(line):
                self.assertFalse(self.label(line + "\n"))

    def test_affirmed_and_explicit(self):
        self.assertTrue(self.label("- Images générées par IA (étiquette « Contenu généré par IA » activée).\n"))
        self.assertTrue(self.label("- Vidéo montée, images générées par IA.\n"))
        self.assertTrue(self.label("- Pas d'IA dans le montage. Les images de décor sont générées par IA.\n"))
        self.assertFalse(self.label("- Étiquette IA : non.\n- Images générées par IA.\n"))
        self.assertTrue(self.label("- Étiquette IA : oui.\n- Photos réelles : pas d'étiquette « Contenu généré par IA ».\n"))
        self.assertTrue(self.label("Étiquette IA : oui\n"))

    def test_only_the_publishing_section_counts_and_the_option_forces(self):
        self.assertFalse(tiktok.settings_of("Description :\nCe post est généré par IA.\n\nPublication :\n- Rien à cocher.\n")[1])
        self.assertTrue(tiktok.settings_of(self.NEGATIVE, ai_flag=True)[1])


class StudioTime(unittest.TestCase):
    """Times are given in the board's zone, Studio schedules in the browser's one."""

    def setUp(self):
        patch = mock.patch.object(tiktok, "PARIS", PARIS)
        patch.start()
        self.addCleanup(patch.stop)

    def test_conversion_both_ways(self):
        self.assertEqual(tiktok.to_studio(datetime(2030, 11, 27, 21, 30), REUNION), datetime(2030, 11, 28, 0, 30))
        self.assertEqual(tiktok.de_studio("2030-11-28 00:30", REUNION), "2030-11-27 21:30")
        self.assertIsNone(tiktok.de_studio(None, REUNION))

    def test_zone_comes_from_the_exit_file_and_the_variable_forces_it(self):
        with tempfile.TemporaryDirectory() as folder, mock.patch.dict(os.environ, {"PUBLIER_FUSEAU_STUDIO": ""}):
            path = os.path.join(folder, "exit-tz.json")
            with mock.patch.object(tiktok, "EXIT_TZ", path):
                self.assertEqual(tiktok.studio_timezone(), PARIS)
                with open(path, "w") as f:
                    json.dump({"tz": "Indian/Reunion"}, f)
                self.assertEqual(tiktok.studio_timezone(), REUNION)
                os.environ["PUBLIER_FUSEAU_STUDIO"] = "Europe/Paris"
                self.assertEqual(tiktok.studio_timezone(), PARIS)

    def test_studio_check_compares_in_the_studio_zone(self):
        caption = "Every evening the lighthouse keeper counted the boats. One evening"
        when_at = tiktok.to_studio(datetime(2030, 11, 29, 21, 30), REUNION)
        read_on = tiktok.to_studio(datetime(2030, 11, 26, 12, 0), REUNION)
        found = tiktok.analyze_studio([], f"1:05\n{caption}\n30 nov., 00:30\nTout le monde", caption, when_at, read_on)
        self.assertTrue(found["a_l_heure"] and found["programme"])
        self.assertEqual(tiktok.de_studio(found["date_vue"], REUNION), "2030-11-29 21:30")


class Calendar(unittest.TestCase):
    def test_month_header(self):
        for text_value, expected in (("Novembre / 2030", (2030, 11)), ("Décembre / 2030", (2030, 12)), ("Decembre / 2030", (2030, 12)),
                                     ("Décembre 2026", (2026, 12)), ("Décembre 2026 <. >", (2026, 12)),
                                     ("Janvier / 2031", (2031, 1)), ("Aout / 2030", (2030, 8)), ("Juillet / 2030", (2030, 7)),
                                     ("Juin / 2030", (2030, 6)), ("Novembre | 2030", (2030, 11)), ("< Novembre / 2030 >", (2030, 11)),
                                     ("29 déc. 2026", None), ("nothing", None), ("", None), (None, None)):
            with self.subTest(text_value):
                self.assertEqual(tiktok.read_month(text_value), expected)

    def test_months_to_advance(self):
        for shown, target, count in (((2030, 11), (2030, 11), 0), ((2030, 11), (2030, 12), 1), ((2030, 12), (2031, 1), 1),
                                     ((2030, 11), (2031, 2), 3), ((2030, 12), (2030, 11), -1)):
            self.assertEqual(tiktok.months_to_advance(shown, target), count)

    def test_day_aria_selector_matches_studio_datepicker(self):
        self.assertEqual(tiktok.day_label_aria(datetime.fromisoformat("2027-01-01")),
                         "Friday, January 1st, 2027")
        self.assertEqual(tiktok.day_selector_aria(datetime.fromisoformat("2026-11-29")),
                         "button.DatePicker__day[aria-label='Sunday, November 29th, 2026']")
        self.assertEqual(tiktok.ordinal(22), "22nd")

    def test_day_cell_index_in_a_sunday_first_grid(self):
        for day, expected in (("2027-01-01", 6), ("2027-01-31", 36), ("2026-12-29", 31), ("2027-02-01", 2),
                              ("2027-05-01", 7)):
            with self.subTest(day):
                self.assertEqual(tiktok.day_cell_index(datetime.fromisoformat(day)), expected)

    def test_day_in_a_sunday_first_grid(self):
        # December 2026 starts on a Tuesday, after two November days
        for day, row, column in (("2026-12-02", 3, 4), ("2026-12-01", 3, 3), ("2026-12-05", 3, 7), ("2026-12-06", 4, 1),
                                 ("2026-11-23", 6, 2), ("2026-11-01", 3, 1), ("2027-01-01", 3, 6)):
            with self.subTest(day):
                selector = tiktok.day_selector(datetime.fromisoformat(day))
                self.assertIn(f"nth-child({row})", selector)
                self.assertIn(f"nth-child({column}) .day.valid", selector)


class ImportPage(unittest.TestCase):
    """From the profile to Studio's upload page: "Importer" is clicked again until the address changes."""

    PROFILE = "https://www.tiktok.com/@demo"
    UPLOAD = "https://www.tiktok.com/tiktokstudio/upload?from=webapp&tab=video"

    class Task:
        def __init__(self, moves_at):
            self.moves_at, self.clicks, self.url, self.notes = moves_at, [], ImportPage.PROFILE, []

        def click(self, label, near=None, trials=1, waiting=2.0, first_of_many=False):
            self.clicks.append(label)
            if len(self.clicks) == self.moves_at:
                self.url = ImportPage.UPLOAD

        def page(self):
            return {"url": self.url}

        def note(self, text_value):
            self.notes.append(text_value)

    def setUp(self):
        patch = mock.patch.object(tiktok.time, "sleep")
        patch.start()
        self.addCleanup(patch.stop)

    def test_address(self):
        self.assertTrue(tiktok.on_import_page(self.UPLOAD))
        self.assertFalse(tiktok.on_import_page(self.PROFILE) or tiktok.on_import_page(None))

    def test_clicked_again_until_the_page_moves(self):
        for moves_at, notes in ((1, 0), (2, 1)):
            task = self.Task(moves_at)
            tiktok.open_import(task)
            self.assertEqual((task.clicks, len(task.notes)), (["Importer"] * moves_at, notes))

    def test_never_moves(self):
        task = self.Task(None)
        with self.assertRaises(tiktok.Gap) as failure:
            tiktok.open_import(task, clicks=3)
        self.assertEqual(task.clicks, ["Importer"] * 3)
        self.assertIn(self.PROFILE, str(failure.exception))


class EmptyStudio(unittest.TestCase):
    """A new account shows no "Publications N" in Studio: read as 0, not as an unreadable page."""

    EMPTY = ("Importer\nGÉRER\nAccueil\nPublications\nDonnées analytiques\nActions\nAucun message pour le moment\n"
             "Les vidéos que tu as publiées et programmées apparaîtront ici.\nImporte ta première vidéo")
    PROFILE = "\nDemo\ndemoapp\n0\nSuivis\n0\nFollowers\n0\nJ'aime\n"
    ACCOUNT = {"id": "tt-demo", "identifiant": "@demoapp"}

    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.folder = folder.name

    def read_page(self, text_value):
        output = os.path.join(self.folder, "s.jsonl")

        def fake(*args, **kwargs):
            with open(output, "w", encoding="utf-8") as f:
                f.write(json.dumps({"url": "x", "text": text_value, "links": []}))

        with mock.patch.object(tiktok, "admin", fake):
            return tiktok.read_studio("1", output)

    def analyze(self, known_posts):
        for name, value in (("profil", {"url": "x", "text": self.PROFILE}), ("studio", {"url": "x", "text": self.EMPTY, "links": []}),
                            ("meta", {"moment": "2030-01-01 18:20"})):
            with open(os.path.join(self.folder, name + (".json" if name == "meta" else ".jsonl")), "w", encoding="utf-8") as f:
                json.dump(value, f)
        with mock.patch.object(tiktok_read, "account_posts", lambda i: known_posts):
            return tiktok_read.analyze(self.ACCOUNT, self.folder)

    def test_new_account_is_zero(self):
        read = self.read_page(self.EMPTY)
        self.assertEqual((read["publications"], read["brouillons"]), (0, 0))
        self.assertEqual(tiktok_read.read_studio_list({"text": self.EMPTY, "links": []})["nb_posts"], 0)
        self.assertFalse(self.analyze([])["besoins"])

    def test_error_page_stays_unreadable(self):
        self.assertIsNone(self.read_page("Une erreur est survenue")["publications"])

    def test_empty_list_refused_when_posts_are_recorded(self):
        self.assertTrue(self.analyze([{"url": "https://www.tiktok.com/@demoapp/video/7000000000000000000"}])["besoins"])


class SoundGap(unittest.TestCase):
    """The sound read back in the form against the requested title and artist."""

    def read(self, title, artist="Someone"):
        return {"titre": title, "artiste": artist, "brut": []}

    def test_title(self):
        self.assertIsNone(tiktok.sound_gap(self.read("Harbour"), "Harbour"))
        for shown, asked in (("Harbourside", "Harbour"), ("Composer: Paper Boats", "Paper Boats"), ("Sometimes", "Time")):
            self.assertIn("pas posé", tiktok.sound_gap(self.read(shown), asked))
        self.assertIsNone(tiktok.sound_gap(self.read("oment of Silence"), "Moment of Silence"))   # first letter lost by the OCR
        self.assertIsNone(tiktok.sound_gap(self.read("Harbour piano songs"), "Harbour Piano"))

    def test_artist(self):
        read = self.read("Paper Boats (Symphonic Version)", "Demo Orchestra & Ann Example")
        self.assertIsNone(tiktok.sound_gap(read, "Paper Boats", "Ann Example"))
        self.assertIn("autre artiste", tiktok.sound_gap(self.read("Paper Boats", "Ann Example"), "Paper Boats", "Bob Sample"))
        self.assertIsNotNone(tiktok.sound_gap(self.read("Paper Boats", "Solomon"), "Paper Boats", "SOL"))   # not inside a word


def french_tesseract():
    if not shutil.which("tesseract"):
        return False
    return "fra" in subprocess.run(["tesseract", "--list-langs"], capture_output=True, text=True).stdout.split()


@unittest.skipUnless(Image and french_tesseract(), "Pillow or tesseract with French and English absent")
class SoundBlock(unittest.TestCase):
    """The "Son" block is cropped left of its "Remplacer" button and read alone (drawn capture)."""

    def test_title_and_artist_read_from_the_block(self):
        image = Image.new("RGB", (760, 300), "white")
        draw = ImageDraw.Draw(image)
        font = ImageFont.load_default(size=18)
        draw.text((180, 60), "Description of the post", fill="black", font=font)
        draw.text((180, 132), "Paper Boats", fill="black", font=font)
        draw.text((180, 162), "00:31 - Ann Example", fill="black", font=font)
        draw.text((390, 147), "Remplacer", fill="black", font=font)
        with tempfile.TemporaryDirectory() as folder:
            path = os.path.join(folder, "capture.png")
            image.save(path)
            _, rows_list = tiktok.ocr(path)
            read = tiktok.sound_block(path, rows_list)
        self.assertEqual((read["titre"], read["artiste"]), ("Paper Boats", "Ann Example"))


if __name__ == "__main__":
    unittest.main()
