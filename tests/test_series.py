"""Series, trust, approval of a piece and its delivery, on the demo content and a fake scheduler."""
import contextlib, http.server, io, json, os, shutil, sys, threading, unittest
from datetime import datetime
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import test_board  # noqa: E402,F401  (sets the temporary instance and the demo content)

import collect, config, deliver, posting, scheduler, series  # noqa: E402,E401

PROJECT = "orbit-facts"
PIECE = "ep90-made-tonight"
ENTRY = {"id": "orbit-nightly", "name": "Orbit nightly", "contents": ["ep9*"], "trust": "asks", "goal": 2, "task": "orbit-night",
         "publish": [{"account": "tt-orbit", "time": "19:00", "click": "Programmer", "words": "yes, schedule it"},
                     {"account": "yt-orbit", "time": "19:05"}]}


class Base(unittest.TestCase):
    def setUp(self):
        self.folder = os.path.join(config.ROOT, PROJECT, PIECE)
        os.makedirs(os.path.join(self.folder, "rendu"), exist_ok=True)
        self.write("video.json", json.dumps({"titre": "Made tonight"}))
        self.write("legende.txt", "A caption")
        self.write("rendu/v.mp4", "first render")
        self.forget()
        series.add(PROJECT, dict(ENTRY))
        self.addCleanup(self.forget)

    def forget(self):
        for p in (series.path_of(PROJECT), series.log_path(PROJECT)):
            with contextlib.suppress(FileNotFoundError):
                os.remove(p)

    def write(self, name, text):
        with open(os.path.join(self.folder, name), "w") as f:
            f.write(text)

    def series(self):
        return series.find("orbit-nightly")


class Trust(Base):
    def test_a_piece_waits_for_an_approval(self):
        self.assertIn("asks first", series.refusal(PROJECT, PIECE))
        self.assertIn("asks first", posting.refusal({"id": "tt-orbit"}, self.folder, "x"))
        series.approve(PROJECT, PIECE)
        self.assertIsNone(series.refusal(PROJECT, PIECE))
        self.assertIsNone(posting.refusal({"id": "tt-orbit"}, self.folder, "x"))

    def test_a_new_render_or_caption_voids_the_approval(self):
        for name in ("rendu/v.mp4", "legende.txt"):
            with self.subTest(name):
                series.approve(PROJECT, PIECE)
                self.write(name, "changed " + name)
                self.assertIn("changed since", series.refusal(PROJECT, PIECE))

    def test_working_files_may_come_and_go(self):
        sheet = os.path.join(config.ROOT, PROJECT, "projet.json")
        with open(sheet) as f:
            before = f.read()
        self.addCleanup(lambda: open(sheet, "w").write(before))
        with open(sheet, "w") as f:
            json.dump({**json.loads(before), "contenus": [{"motif": "ep*/video.json", "rendus": ["{dossier}/rendu/*.mp4"], "exclure_rendus": ["raw.mp4"]}]}, f)
        self.write("rendu/raw.mp4", "before the grain")
        series.approve(PROJECT, PIECE)
        os.remove(os.path.join(self.folder, "rendu", "raw.mp4"))
        self.assertIsNone(series.refusal(PROJECT, PIECE))
        self.write("rendu/other.mp4", "a file that could go out")
        self.assertIn("changed since", series.refusal(PROJECT, PIECE))
        os.remove(os.path.join(self.folder, "rendu", "other.mp4"))

    def test_what_was_shown_is_what_is_approved(self):
        shown = series.fingerprint(PROJECT, PIECE)
        self.write("legende.txt", "swapped")
        with self.assertRaises(series.Refused):
            series.approve(PROJECT, PIECE, shown=shown)
        self.assertIsNone(series.decision(PROJECT, PIECE))

    def test_practice_never_publishes_even_when_approved(self):
        series.approve(PROJECT, PIECE)
        series.set_trust("orbit-nightly", "practice")
        self.assertIn("practice", series.refusal(PROJECT, PIECE))

    def test_own_publishes_and_other_content_is_free(self):
        series.set_trust("orbit-nightly", "own")
        self.assertIsNone(series.refusal(PROJECT, PIECE))
        series.set_trust("orbit-nightly", "asks")
        self.assertIsNone(series.refusal(PROJECT, "ep01-something-else"))

    def test_older_than_the_series_is_free(self):
        series.change("orbit-nightly", lambda s: s.update(since="2030-01-01"))
        self.assertIsNone(series.refusal(PROJECT, PIECE, "2029-12-31"))
        self.assertIsNotNone(series.refusal(PROJECT, PIECE, "2030-01-01"))

    def test_an_unknown_level_asks(self):
        path = series.path_of(PROJECT)
        with open(path) as f:
            text = f.read().replace('"asks"', '"onw"')
        with open(path, "w") as f:
            f.write(text)
        self.assertEqual(self.series()["trust"], "asks")

    def test_a_broken_file_refuses(self):
        for path in (series.log_path(PROJECT), series.path_of(PROJECT)):
            with open(path, "w") as f:
                f.write("{broken")
            self.assertIn("cannot be read", posting.series_refusal(self.folder))

    def test_two_failed_runs_lower_it(self):
        series.set_trust("orbit-nightly", "own")
        late = datetime.now().timestamp() + 60
        failed = lambda r: r["status"] == "echec"  # noqa: E731
        self.assertIsNone(series.settle(self.series(), [{"status": "echec", "started": late}, {"status": "ok", "started": late}], failed))
        self.assertIsNone(series.settle(self.series(), [{"status": "echec", "started": 1}] * 2, failed), "runs before the level was set")
        runs = [{"status": "en_cours", "started": late}, {"status": "echec", "started": late}, {"status": "echec", "started": late}]
        self.assertEqual(series.settle(self.series(), runs, failed)["level"], "asks")

    def test_it_goes_back_up_when_earned(self):
        failed = lambda r: False  # noqa: E731
        series.approve(PROJECT, PIECE)
        series.approve(PROJECT, PIECE)
        self.assertEqual(series.streak(self.series()), 1, "one piece counts once")
        series.log(PROJECT, "orbit-nightly", "approved", content="ep91-by-trust", by="trust")
        self.assertEqual(series.streak(self.series()), 1, "nobody looked at it")
        series.log(PROJECT, "orbit-nightly", "approved", content="ep92-other", by="you")
        self.assertEqual(series.streak(self.series()), 2)
        self.assertIsNone(series.settle(self.series(), [], failed), "offered, not taken")
        series.change("orbit-nightly", lambda s: s.update(auto_up=True))
        self.assertEqual(series.settle(self.series(), [], failed)["level"], "own")

    def test_what_counts_as_one_more(self):
        series.change("orbit-nightly", lambda s: s.update(counts=["ep9*"], contents=["ep9*", "en9*"]))
        for content in ("ep91-a", "en91-a", "ep92-b", "en92-b"):
            series.log(PROJECT, "orbit-nightly", "approved", content=content, by="you")
        self.assertEqual(series.streak(self.series()), 2, "a translation is not one more piece")
        week = {**self.series(), "posts": "orbit"}
        history = [{"event": "approved", "content": f"orbit/{w}/{k}", "by": "you", "at": "x"} for w in ("2030-01-07", "2030-01-14") for k in ("text", "image")]
        self.assertEqual(series.streak(week, history), 2, "a week of posts counts once")

    def test_except_leaves_some_out(self):
        series.change("orbit-nightly", lambda s: s.update({"except": ["ep90-*"]}))
        self.assertIsNone(series.refusal(PROJECT, PIECE))
        self.assertIsNone(series.owner(PROJECT, PIECE))
        self.assertIsNotNone(series.owner(PROJECT, "ep91-other"))

    def test_a_caption_kept_in_the_script_is_part_of_the_piece(self):
        os.remove(os.path.join(self.folder, "legende.txt"))
        self.write("script.md", "Description: one")
        self.addCleanup(os.remove, os.path.join(self.folder, "script.md"))
        series.approve(PROJECT, PIECE)
        self.write("script.md", "Description: two")
        self.assertIn("changed since", series.refusal(PROJECT, PIECE))

    def test_only_the_approved_files_go_out(self):
        other = os.path.join(config.ROOT, "elsewhere.mp4")
        with open(other, "w") as f:
            f.write("something else")
        self.addCleanup(os.remove, other)
        piece, mine = (PROJECT, PIECE), os.path.join(self.folder, "rendu", "v.mp4")
        ask = lambda *files: posting.refusal({"id": "yt-orbit"}, os.path.dirname(other), "x", piece, files)  # noqa: E731
        self.assertIn("asks first", ask(other), "the series decides, wherever the file is")
        series.approve(PROJECT, PIECE)
        self.assertIsNone(ask(mine, None))
        self.assertIn("elsewhere.mp4 is not part of the piece", ask(other))
        series.set_trust("orbit-nightly", "own")
        self.assertIsNone(ask(other))

    def test_a_day_chosen_by_hand_survives_the_next_finish(self):
        series.approve(PROJECT, PIECE, when="2031-03-03", targets=[{"account": "yt-orbit"}])
        series.set_trust("orbit-nightly", "own")
        self.assertIn("already approved", series.finish("orbit-nightly", PIECE))
        self.assertIn("already approved", series.finish("orbit-nightly", PIECE, "a new format"), "asking again does not undo a yes")
        self.assertEqual(series.decision(PROJECT, PIECE)["when"], "2031-03-03")

    def test_changed_after_it_was_finished(self):
        series.set_trust("orbit-nightly", "own")
        series.finish("orbit-nightly", PIECE)
        self.assertIsNone(series.refusal(PROJECT, PIECE))
        self.write("rendu/v.mp4", "changed afterwards")
        self.assertIn("changed since it was finished", series.refusal(PROJECT, PIECE))
        self.assertIn("goes out", series.finish("orbit-nightly", PIECE))
        self.assertIsNone(series.refusal(PROJECT, PIECE))

    def test_a_correction_starts_the_count_again(self):
        series.approve(PROJECT, PIECE)
        series.reject(PROJECT, PIECE, "an arm is missing")
        series.approve(PROJECT, PIECE)
        self.assertEqual(series.streak(self.series()), 1)

    def test_a_run_may_not_raise_its_own_trust(self):
        with mock.patch.dict(os.environ, {"DRAFTS_DIR": "/x"}), contextlib.redirect_stderr(io.StringIO()), contextlib.redirect_stdout(io.StringIO()):
            self.assertEqual(series.main(["trust", "orbit-nightly", "own"]), 2)
            self.assertEqual(series.main(["trust", "orbit-nightly", "practice"]), 0)


class Orders(Base):
    def test_brief_and_gate(self):
        series.add_rule("orbit-nightly", "Two hands on everyone")
        series.add_rule("orbit-nightly", "two hands on everyone")
        series.order("orbit-nightly", "Country shapes", 2)
        text = series.brief(self.series())
        for part in ("waits for a person", "series finish orbit-nightly", "Never schedule or publish", "ORDER (2 left): Country shapes", "- Two hands on everyone"):
            self.assertIn(part, text)
        self.assertEqual(len(self.series()["rules"]), 1)
        with contextlib.redirect_stdout(io.StringIO()):
            self.assertEqual(series.main(["gate", "orbit-nightly"]), 10)
        series.order_done("orbit-nightly")
        self.assertEqual(series.order_done("orbit-nightly")["orders"], [])

    def test_finish(self):
        say = lambda *a: series.finish("orbit-nightly", PIECE, *a)  # noqa: E731
        self.assertIn("Today", say())
        self.assertIsNone(series.decision(PROJECT, PIECE), "the run never approves its own piece")
        series.set_trust("orbit-nightly", "own")
        self.assertIn("goes out", say())
        self.assertIsNotNone(series.approved(self.series(), PIECE))
        series.set_trust("orbit-nightly", "asks")
        self.assertIsNone(series.approved(self.series(), PIECE), "an approval by trust ends with it")
        self.assertIn("asks first", series.refusal(PROJECT, PIECE))
        series.set_trust("orbit-nightly", "own")
        self.assertIn("Today", say("first piece of a new format"))
        self.assertIn("asks first", series.refusal(PROJECT, PIECE), "whatever the trust")
        series.approve(PROJECT, PIECE)
        self.assertIsNone(series.refusal(PROJECT, PIECE))
        for wrong in ("ep01-something-else", "ep99-missing"):
            with self.subTest(wrong), self.assertRaises(series.Refused):
                series.finish("orbit-nightly", wrong)

    def test_draw(self):
        path = os.path.join(config.ROOT, PROJECT, "draw.json")
        self.addCleanup(os.remove, path)
        with open(path, "w") as f:
            json.dump({"publication_auto": False, "categories": {"a": 3, "b": 1}, "formats": {
                "one": {"statut": "actif", "categorie": "a"}, "two": {"statut": "a_valider", "categorie": "b"}, "three": {"statut": "actif", "categorie": "b"}}}, f)
        series.change("orbit-nightly", lambda s: s.update(draw="draw.json"))
        self.assertEqual(series.shares(self.series()), {"one": 75, "three": 25})
        series.set_draw("orbit-nightly", "two", statut="actif")
        self.assertEqual(series.shares(self.series())["two"], 12)
        with open(path) as f:
            self.assertTrue(json.load(f)["publication_auto"])
        series.set_draw("orbit-nightly", "one", statut="ecarte")
        series.set_draw("orbit-nightly", "two", statut="ecarte")
        with self.assertRaises(series.Refused):
            series.set_draw("orbit-nightly", "three", statut="ecarte")
        series.change("orbit-nightly", lambda s: s.update(draw="../../outside.json"))
        self.assertIsNone(series.draw_path(self.series()))


class Delivery(Base):
    def setUp(self):
        super().setUp()
        self.calls, self.answers, self.clicks = [], {}, []
        for target, name, value in ((deliver, "python", self.python), (deliver.subprocess, "run", self.click)):
            p = mock.patch.object(target, name, value)
            p.start()
            self.addCleanup(p.stop)
        env = mock.patch.dict(os.environ, {"BOARD_BROWSER_ADMIN": "/bin/browser"})
        env.start()
        self.addCleanup(env.stop)

    def python(self, script, *args, timeout=0):
        self.calls.append((script, *args))
        return self.answers.get(script, (0, "form filled: tâche browsie #4242"))

    def click(self, command, **_):
        self.clicks.append(command)
        return mock.Mock(returncode=0, stdout="", stderr="")

    def run_it(self, now="2031-03-01 12:00", **more):
        lines = []
        wrong = deliver.run(now=datetime.fromisoformat(now), say=lines.append, **more)
        return wrong, lines

    def sent(self):
        return [(e["event"], e.get("account")) for e in series.events(PROJECT) if e["event"] in ("delivered", "blocked")]

    def test_nothing_without_an_approval(self):
        self.assertEqual(self.run_it(), (False, []))
        series.approve(PROJECT, PIECE)
        series.reject(PROJECT, PIECE)
        self.assertEqual(self.run_it(), (False, []))
        self.assertEqual(self.calls, [])

    def test_each_account_once_then_never_again(self):
        series.approve(PROJECT, PIECE)
        self.assertFalse(self.run_it()[0])
        self.assertEqual(self.sent(), [("delivered", "tt-orbit"), ("delivered", "yt-orbit")])
        self.assertEqual([c[0] for c in self.calls], ["tiktok_prepare.py", "tiktok_prepare.py", "publish_youtube.py"])
        self.assertIn("2031-03-01 19:00", self.calls[0])
        self.assertEqual(self.clicks, [["/bin/browser", "click", "4242", "Programmer", "--final", "yes, schedule it"]])
        self.run_it()
        self.assertEqual(len(self.calls), 3)

    def test_a_trusted_series_goes_out_alone_until_it_loses_its_trust(self):
        series.set_trust("orbit-nightly", "own")
        series.finish("orbit-nightly", PIECE)
        series.set_trust("orbit-nightly", "asks")
        self.assertEqual(self.run_it(), (False, []))
        series.set_trust("orbit-nightly", "own")
        self.run_it()
        self.assertEqual(self.sent(), [("delivered", "tt-orbit"), ("delivered", "yt-orbit")])

    def test_too_late_today_is_tomorrow_and_the_day_asked_for_wins(self):
        series.approve(PROJECT, PIECE)
        self.run_it("2031-03-01 18:50")
        self.assertIn("2031-03-02 19:00", self.calls[0])
        self.calls.clear()
        with self.assertRaisesRegex(series.Refused, "no account left"):
            series.approve(PROJECT, PIECE, when="2031-03-05")
        series.approve(PROJECT, PIECE, when="2031-03-05", targets=[{"account": "tt-orbit", "time": "19:00"}])
        self.run_it()
        self.assertIn("2031-03-05 19:00", self.calls[0])

    def test_one_a_day_on_each_account(self):
        other = os.path.join(config.ROOT, PROJECT, "ep91-second")
        shutil.copytree(self.folder, other)
        self.addCleanup(shutil.rmtree, other)
        days = lambda: [e["when"][:10] for e in series.events(PROJECT) if e["event"] == "delivered" and e["account"] == "yt-orbit"]  # noqa: E731
        series.approve(PROJECT, PIECE)
        series.approve(PROJECT, "ep91-second")
        self.run_it()
        self.assertEqual(days(), ["2031-03-01", "2031-03-02"])
        for content in (PIECE, "ep91-second"):
            series.log(PROJECT, "orbit-nightly", "retry", content=content, account="yt-orbit")
            series.approve(PROJECT, content, when="2031-03-05")
        self.run_it()
        self.assertEqual(days()[2:], ["2031-03-05", "2031-03-06"], "the same day asked for twice")

    def test_an_account_added_later_takes_only_the_next_pieces(self):
        for level in ("asks", "own"):
            with self.subTest(level):
                self.write("rendu/v.mp4", "made for " + level)
                with contextlib.suppress(FileNotFoundError):
                    os.remove(series.log_path(PROJECT))
                series.change("orbit-nightly", lambda s: s.update(trust="asks", publish=[{"account": "yt-orbit", "time": "19:00"}]))
                series.approve(PROJECT, PIECE)
                if level == "own":
                    series.reject(PROJECT, PIECE)
                    series.log(PROJECT, "orbit-nightly", "approved", content=PIECE, by=series.TRUST, hash=series.fingerprint(PROJECT, PIECE), accounts=["yt-orbit"])
                    series.set_trust("orbit-nightly", "own")
                series.change("orbit-nightly", lambda s: s["publish"].append({"account": "tt-orbit", "time": "18:00"}))
                self.calls.clear()
                self.run_it()
                self.assertEqual([t["account"] for t in series.targets_of(series.decision(PROJECT, PIECE), [self.series()])], ["yt-orbit"])
                self.assertEqual({e["account"] for e in series.events(PROJECT) if e["event"] == "delivered"}, {"yt-orbit"})
                self.assertEqual(series.goes_to(self.series(), PIECE, series.events(PROJECT)), [], "nothing more, whatever the series has now")

    def registry(self, *rows):
        """Lines of publications.tsv for the piece: (account, state)."""
        path = os.path.join(config.ROOT, PROJECT, "publications.tsv")
        with open(path, encoding="utf-8") as f:
            before = f.read()
        self.addCleanup(lambda: open(path, "w", encoding="utf-8").write(before))
        head = before.split("\n")[0].split("\t")
        fr = {"content": "contenu", "account": "compte", "state": "etat", "status": "etat"}
        with open(path, "a", encoding="utf-8") as f:
            for account, state in rows:
                row = {"contenu": PIECE, "compte": account, "etat": state}
                f.write("\t".join(row.get(h, row.get(fr.get(h, h), "")) for h in head) + "\n")

    def test_what_the_registry_has_is_not_part_of_a_yes(self):
        self.registry(("yt-orbit", "publiée"))
        self.assertEqual(series.registry(PROJECT, PIECE), ({"yt-orbit"}, set()))
        series.approve(PROJECT, PIECE)
        self.assertEqual(series.decision(PROJECT, PIECE)["accounts"], ["tt-orbit"])
        self.registry(("yt-orbit", "supprimée"))   # taken down by hand later
        self.assertEqual(series.registry(PROJECT, PIECE), (set(), {"yt-orbit"}))
        self.run_it()
        self.assertEqual(self.sent(), [("delivered", "tt-orbit")])

    def test_posted_another_way_after_the_yes_then_taken_down(self):
        series.approve(PROJECT, PIECE, when="2031-03-20")
        self.answers["publish_youtube.py"] = self.answers["tiktok_prepare.py"] = (75, "offline")
        self.registry(("yt-orbit", "publiée"))
        self.run_it()
        self.registry(("yt-orbit", "supprimée"))
        self.answers.clear()
        self.run_it()
        self.assertEqual([e["account"] for e in series.events(PROJECT) if e["event"] == "delivered" and e.get("by") != "registry"], ["tt-orbit"])

    def test_taken_down_then_rejected_the_next_version_is_offered(self):
        series.approve(PROJECT, PIECE)
        self.run_it()
        self.registry(("yt-orbit", "supprimée"), ("tt-orbit", "publiée"))
        self.write("rendu/v.mp4", "changed")
        self.assertIn("taken down from yt-orbit", series.finish("orbit-nightly", PIECE), "no new version was asked for")
        series.reject(PROJECT, PIECE)
        self.write("rendu/v.mp4", "made again")
        self.assertIn("waits in Today", series.finish("orbit-nightly", PIECE))
        self.assertEqual(self.run_it(), (False, []), "never without a yes")
        series.approve(PROJECT, PIECE)
        self.run_it()
        self.assertEqual([a for e, a in self.sent()], ["tt-orbit", "yt-orbit", "yt-orbit"])
        self.run_it()
        self.assertEqual(len(self.sent()), 3)

    def test_an_account_chosen_by_hand_outlives_a_no(self):
        series.approve(PROJECT, PIECE, targets=[{"account": "fb-orbit", "time": "10:00"}])
        series.reject(PROJECT, PIECE)
        self.assertEqual([t["account"] for t in series.goes_to(self.series(), PIECE, series.events(PROJECT))], ["tt-orbit", "yt-orbit", "fb-orbit"])

    def test_a_no_forgets_neither_what_is_out_nor_what_is_blocked(self):
        series.approve(PROJECT, PIECE)
        series.log(PROJECT, "orbit-nightly", "delivered", content=PIECE, account="tt-orbit")
        series.log(PROJECT, "orbit-nightly", "blocked", content=PIECE, account="yt-orbit", why="cut")
        series.reject(PROJECT, PIECE)
        self.write("rendu/v.mp4", "made again")
        series.approve(PROJECT, PIECE)
        self.assertEqual(series.states(series.events(PROJECT), PIECE), {"tt-orbit": "delivered", "yt-orbit": "blocked"})
        self.assertEqual(self.run_it(), (False, []))
        series.approve(PROJECT, PIECE, targets=[{"account": "tt-orbit", "time": "19:00"}])
        self.run_it()
        self.assertEqual(self.sent()[-1], ("delivered", "tt-orbit"), "ticked by hand, it goes out again")

    def test_a_publication_that_breaks_later_can_be_tried_again(self):
        series.approve(PROJECT, PIECE)
        self.run_it()
        series.broke_later(PROJECT, PIECE, "yt-orbit", "the phone gave up")
        self.assertEqual(series.states(series.events(PROJECT), PIECE)["yt-orbit"], "blocked")
        self.write("rendu/v.mp4", "same piece, repaired")
        series.set_trust("orbit-nightly", "own")
        series.reject(PROJECT, PIECE)
        self.write("rendu/v.mp4", "made again")
        series.approve(PROJECT, PIECE)
        self.assertIn("already approved", series.finish("orbit-nightly", PIECE))
        series.log(PROJECT, "orbit-nightly", "retry", content=PIECE, account="yt-orbit")
        self.run_it()
        self.assertEqual(self.sent()[-1], ("delivered", "yt-orbit"))

    def test_what_breaks_after_a_second_yes_can_be_tried_again(self):
        series.approve(PROJECT, PIECE)
        series.log(PROJECT, "orbit-nightly", "delivered", content=PIECE, account="yt-orbit")
        self.write("rendu/v.mp4", "repaired")
        series.approve(PROJECT, PIECE)
        self.assertEqual(series.decision(PROJECT, PIECE)["accounts"], ["tt-orbit"])
        self.run_it()
        series.broke_later(PROJECT, PIECE, "yt-orbit", "the queue ran too late")
        series.log(PROJECT, "orbit-nightly", "retry", content=PIECE, account="yt-orbit")
        self.write("rendu/v.mp4", "repaired twice")
        self.assertEqual([t["account"] for t in series.goes_to(self.series(), PIECE, series.events(PROJECT))], ["yt-orbit"])
        series.approve(PROJECT, PIECE)
        self.run_it()
        self.assertEqual([a for e, a in self.sent() if e == "delivered"], ["yt-orbit", "tt-orbit", "yt-orbit"])

    def test_finish_says_when_the_series_has_no_account(self):
        series.change("orbit-nightly", lambda s: s.update(publish=[]))
        self.assertIn("no account", series.finish("orbit-nightly", PIECE))

    def test_another_yes_does_not_send_a_blocked_account_again(self):
        series.approve(PROJECT, PIECE)
        series.log(PROJECT, "orbit-nightly", "blocked", content=PIECE, account="yt-orbit", why="cut after Share")
        self.write("rendu/v.mp4", "repaired")
        series.approve(PROJECT, PIECE)
        sent = lambda: [e["account"] for e in series.events(PROJECT) if e["event"] == "delivered"]  # noqa: E731
        self.run_it()
        self.assertEqual(sent(), ["tt-orbit"])
        series.log(PROJECT, "orbit-nightly", "retry", content=PIECE, account="yt-orbit")
        self.run_it()
        self.assertEqual(sent(), ["tt-orbit", "yt-orbit"])

    def test_a_piece_changed_after_the_yes_waits_for_another_look(self):
        series.approve(PROJECT, PIECE)
        self.write("rendu/v.mp4", "swapped")
        self.assertEqual(self.run_it(), (False, []))
        self.assertEqual(self.calls, [])

    def test_busy_waits_and_a_failure_is_never_retried_alone(self):
        series.approve(PROJECT, PIECE)
        self.answers = {"tiktok_prepare.py": (1, "@x a déjà une tâche en cours"), "publish_youtube.py": (1, "REFUSED: no caption")}
        self.assertTrue(self.run_it()[0])
        self.assertEqual(self.sent(), [("blocked", "yt-orbit")])
        self.answers = {}
        self.run_it()
        self.assertEqual(self.sent(), [("blocked", "yt-orbit"), ("delivered", "tt-orbit")])
        series.log(PROJECT, "orbit-nightly", "retry", content=PIECE, account="yt-orbit")
        self.run_it()
        self.assertEqual(self.sent()[-1], ("delivered", "yt-orbit"))

    def test_no_final_click_without_the_words(self):
        series.change("orbit-nightly", lambda s: s.update(publish=[{"account": "tt-orbit"}]))
        series.approve(PROJECT, PIECE)
        self.assertTrue(self.run_it()[0])
        self.assertEqual(self.clicks, [])
        self.assertIn("final click is yours", series.events(PROJECT)[-1]["why"])

    def test_practice_and_dry_run_send_nothing(self):
        series.approve(PROJECT, PIECE)
        self.assertEqual(len(self.run_it(dry_run=True)[1]), 2)
        series.set_trust("orbit-nightly", "practice")
        self.run_it()
        self.assertEqual(self.calls, [])

    def test_a_chosen_account_without_a_series(self):
        self.forget()
        with self.assertRaises(series.Refused):
            series.approve(PROJECT, PIECE)
        series.approve(PROJECT, PIECE, targets=[{"account": "yt-orbit", "time": "10:00"}], when="2031-04-01")
        self.run_it()
        self.assertEqual(self.sent(), [("delivered", "yt-orbit")])
        self.assertIn("2031-04-01 10:00", self.calls[0])


class Scheduler(unittest.TestCase):
    def setUp(self):
        seen = self.seen = []

        class Fake(http.server.BaseHTTPRequestHandler):
            def answer(self, d, code=200):
                data = json.dumps(d).encode()
                self.send_response(code)
                self.send_header("Content-Length", str(len(data)))
                self.end_headers()
                self.wfile.write(data)

            def do_GET(self):
                self.answer({"tasks": [{"id": "a"}], "runs": [{"task": "a", "status": "echec"}, {"task": "b", "status": "ok"}],
                             "drafts": [{"id": "1", "status": "a_valider"}, {"id": "2", "status": "approuve"}]})

            def do_POST(self):
                body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
                seen.append((self.path, self.headers.get("X-Routines"), body))
                self.answer({"error": "no such task"}, 400) if body.get("id") == "nope" else self.answer({"ok": True, "id": "new"})

            def log_message(self, *_):
                pass

        self.server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Fake)
        threading.Thread(target=self.server.serve_forever, daemon=True).start()
        self.addCleanup(self.server.server_close)
        self.addCleanup(self.server.shutdown)
        env = mock.patch.dict(os.environ, {"BOARD_SCHEDULER_URL": f"http://127.0.0.1:{self.server.server_port}/"})
        env.start()
        self.addCleanup(env.stop)
        scheduler._cache.update(t=0, d={}, error="")
        self.addCleanup(scheduler._cache.update, t=0, d={}, error="")

    def test_reads_and_acts(self):
        self.assertEqual(list(scheduler.tasks()), ["a"])
        self.assertTrue(scheduler.failed(scheduler.runs("a")[0]))
        self.assertEqual([d["id"] for d in scheduler.drafts()], ["1"])
        scheduler.decide("a", "r", 1, "approve", "text")
        self.assertEqual(self.seen[-1], ("/api/draft", "1", {"task": "a", "run": "r", "id": "1", "action": "approve", "text": "text"}))
        self.assertEqual(scheduler.create({"name": "x"}), "new")
        with self.assertRaisesRegex(scheduler.Refused, "no such task"):
            scheduler.launch("nope")
        with self.assertRaises(scheduler.Refused):
            scheduler.media("a", "r", "../secret")

    def test_down_keeps_the_last_reading(self):
        scheduler.state()
        self.server.shutdown()
        self.server.server_close()
        scheduler.state(fresh=True)
        self.assertEqual(list(scheduler.tasks()), ["a"])
        self.assertIn("does not answer", scheduler.error())

    def test_without_a_scheduler(self):
        with mock.patch.dict(os.environ, {"BOARD_SCHEDULER_URL": ""}):
            self.assertEqual((scheduler.tasks(), scheduler.drafts(), scheduler.error()), ({}, [], ""))


if __name__ == "__main__":
    unittest.main()
