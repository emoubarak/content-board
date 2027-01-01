"""The page's data, the Today queue, its buttons and the plans, on the demo content with a fake scheduler."""
import contextlib, glob, io, json, os, shutil, subprocess, sys, threading, time, unittest, urllib.error, urllib.request
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import test_board  # noqa: E402,F401  (sets the temporary instance and the demo content)
from test_series import PIECE, PROJECT, Base  # noqa: E402

import config, deliver, deposit, model_engine, plan, scheduler, series, server, studio, today  # noqa: E402,E401

DRAFT = {"id": "1", "task": "answers", "run": "r1", "kind": "Commentaire", "project": PROJECT, "account": "Orbit (TikTok)", "text": "Thanks", "title": "TikTok reply",
         "context": "", "link": "https://www.tiktok.com/@x", "thread": [{"from": "eux", "author": "@a", "text": "Nice"}]}


class Studio(Base):
    def setUp(self):
        super().setUp()
        sheet = os.path.join(config.ROOT, PROJECT, "projet.json")   # the demo has no renders: this one does, for the time of a test
        with open(sheet) as f:
            before = f.read()
        self.addCleanup(self.put, sheet, before)
        self.put(sheet, json.dumps({**json.loads(before), "contenus": [{"motif": "ep*/video.json", "type": "video", "rendus": ["{dossier}/rendu/*.mp4"]}]}))
        self.tasks, self.runs, self.drafts, self.sent = {"orbit-night": {"id": "orbit-night", "when_text": "every night", "next": 1, "paused": False}}, [], [], []
        for name, value in (("enabled", lambda: True), ("tasks", lambda: self.tasks), ("runs", lambda t: [r for r in self.runs if r["task"] == t]),
                            ("drafts", lambda: self.drafts), ("error", lambda: ""), ("decide", lambda *a: self.sent.append(a)),
                            ("launch", lambda t: self.sent.append(("launch", t))), ("pause", lambda t, on: self.sent.append(("pause", t, on))),
                            ("create", lambda sheet: self.sent.append(sheet) or "content-new")):
            p = mock.patch.object(scheduler, name, value)
            p.start()
            self.addCleanup(p.stop)
        env = mock.patch.dict(os.environ, {"BOARD_REVIEW_TASKS": "answers"})
        env.start()
        self.addCleanup(env.stop)
        with contextlib.suppress(FileNotFoundError):
            os.remove(today.later_file())
        studio._cache.update(t=0, d=None)

    def put(self, path, text):
        with open(path, "w") as f:
            f.write(text)

    def queue(self, kind=None):
        return [q for q in studio.build()["queue"] if kind in (None, q["kind"])]

    def act(self, do, **more):
        return today.act({"do": do, **more})

    def piece(self):
        return next((q for q in self.queue("approve") if q.get("content") == PIECE), None)


class Queue(Studio):
    def test_the_view_is_plain_json(self):
        view = studio.build()
        json.dumps(view)
        self.assertEqual({p["id"] for p in view["projects"]}, {"lantern-stories", "orbit-facts"})
        card = view["series"][0]
        self.assertEqual((card["platforms"], card["paused"], card["when"]), (["tiktok", "youtube"], False, "every night"))
        self.assertTrue(all(p["stage"] in ("idea", "progress", "ready", "planned", "published", "aside") for p in view["pieces"]))

    def test_what_waits_in_short(self):
        d = studio.waiting()
        self.assertEqual(d["count"], len(self.queue()))
        self.assertIn({"kind": "approve", "project": "Orbit Facts", "title": "Made tonight"}, d["items"])

    def test_a_piece_is_approved_once_as_shown(self):
        q = self.piece()
        self.assertEqual((q["caption"], q["editable"], [t["account"] for t in q["targets"]]), ("A caption", True, ["tt-orbit", "yt-orbit"]))
        self.assertEqual(self.act("approve_piece", project=PROJECT, content=PIECE, shown="old")[0], 400)
        code, answer = self.act("approve_piece", project=PROJECT, content=PIECE, shown=q["shown"])
        self.assertEqual(code, 200, answer)
        self.assertIsNone(series.refusal(PROJECT, PIECE))
        self.assertIsNone(self.piece())

    def test_a_run_still_working_shows_nothing_until_it_is_finished(self):
        self.runs = [{"task": "orbit-night", "status": "en_cours", "run": "r1", "started": 1}]
        self.assertIsNone(self.piece())
        series.finish("orbit-nightly", PIECE)
        self.assertIsNotNone(self.piece())
        self.write("rendu/v.mp4", "the run makes it again")
        self.assertIsNone(self.piece())

    def test_a_trusted_series_asks_only_for_a_new_format(self):
        series.set_trust("orbit-nightly", "own")
        self.assertIn("Nobody said it was complete", self.piece()["why"])
        series.finish("orbit-nightly", PIECE)
        self.assertIsNone(self.piece())
        self.write("rendu/v.mp4", "changed afterwards")
        self.assertIn("changed since", self.piece()["why"])
        series.finish("orbit-nightly", PIECE, "first piece of a new format")
        self.assertIn("first piece of a new format", self.piece()["why"])

    def test_what_waits_keeps_waiting_when_the_trust_goes_up(self):
        series.finish("orbit-nightly", PIECE)
        self.assertEqual(self.act("trust", series="orbit-nightly", level="own")[0], 200)
        q = self.piece()
        self.assertIn("already waiting", q["why"])
        self.assertEqual(self.act("approve_piece", project=PROJECT, content=PIECE, shown=q["shown"])[0], 200)
        self.assertIsNone(self.piece())

    def test_a_piece_half_out_comes_back_when_it_changed(self):
        for level in ("asks", "own"):
            with self.subTest(level):
                self.write("rendu/v.mp4", "first for " + level)
                series.set_trust("orbit-nightly", level)
                series.approve(PROJECT, PIECE)
                series.log(PROJECT, "orbit-nightly", "delivered", content=PIECE, account="tt-orbit")
                series.log(PROJECT, "orbit-nightly", "blocked", content=PIECE, account="yt-orbit", why="no caption")
                online = [{"account": "tt-orbit", "platform": "tiktok", "date": "2031-01-01", "time": "19:00", "state": "planned"}]
                view = studio.view(True)
                card = lambda: today.waiting_pieces({**view, "pieces": [{**p, "posts": online, "stage": "planned"} if p["id"] == PIECE else {**p, "posts": online} for p in view["pieces"]]}, series.every())  # noqa: E731
                self.assertEqual(card(), [], "blocked: it has its own card")
                self.write("rendu/v.mp4", "repaired for " + level)
                self.assertIn("look at it again", self.act("retry", project=PROJECT, content=PIECE, account="yt-orbit")[1]["said"])
                self.assertEqual([[t["account"] for t in q["targets"]] for q in card()], [["yt-orbit"]])
                series.approve(PROJECT, PIECE)
                self.assertEqual(card(), [])

    def test_the_card_names_exactly_what_a_yes_sends(self):
        series.approve(PROJECT, PIECE)
        series.log(PROJECT, "orbit-nightly", "blocked", content=PIECE, account="yt-orbit", why="no caption")
        self.write("rendu/v.mp4", "repaired")
        q = self.piece()
        self.assertEqual([t["account"] for t in q["targets"]], ["tt-orbit"])
        self.assertTrue([x for x in studio.view(True)["queue"] if x["kind"] == "fix" and x.get("account") == "yt-orbit"])
        self.assertEqual(self.act("approve_piece", project=PROJECT, content=PIECE, shown=q["shown"])[0], 200)
        self.assertEqual(series.states(series.events(PROJECT), PIECE), {"yt-orbit": "blocked"})
        self.assertEqual(self.act("approve_piece", project=PROJECT, content=PIECE, shown=q["shown"], targets=[{"account": "yt-orbit"}])[0], 200)
        self.assertEqual(series.states(series.events(PROJECT), PIECE), {}, "ticked by hand, it goes again")

    def test_half_out_rejected_then_made_again_comes_back(self):
        online = [{"account": "tt-orbit", "platform": "tiktok", "date": "2031-01-01", "time": "19:00", "state": "planned"}]

        def cards():
            view = studio.view(True)
            view["pieces"] = [{**p, "posts": online, "stage": "planned"} if p["id"] == PIECE else p for p in view["pieces"]]
            mine = [q for q in today.waiting_pieces(view, series.every()) + today.repairs(view) if q.get("content") == PIECE]
            return [(q["kind"], [t["account"] for t in q.get("targets", [])] or q.get("account")) for q in mine]
        for blocked in (False, True):
            with self.subTest(blocked=blocked):
                self.write("rendu/v.mp4", f"first {blocked}")
                series.approve(PROJECT, PIECE, targets=[{"account": "tt-orbit"}, {"account": "yt-orbit"}])
                series.log(PROJECT, "orbit-nightly", "delivered", content=PIECE, account="tt-orbit")
                if blocked:
                    series.log(PROJECT, "orbit-nightly", "blocked", content=PIECE, account="yt-orbit", why="cut")
                self.assertEqual(self.act("reject_piece", project=PROJECT, content=PIECE, why="too dark")[0], 200)
                self.assertEqual(cards(), [], "a no needs nothing more")
                self.write("rendu/v.mp4", f"again {blocked}")
                if blocked:
                    self.assertEqual(cards(), [("fix", "yt-orbit")])
                    self.act("retry", project=PROJECT, content=PIECE, account="yt-orbit")
                self.assertEqual(cards(), [("approve", ["yt-orbit"])])

    def test_an_account_that_has_it_already_is_not_promised(self):
        q = self.piece()
        with mock.patch.object(series, "registry", return_value=({"yt-orbit"}, set())):
            code, answer = self.act("approve_piece", project=PROJECT, content=PIECE, shown=q["shown"], targets=[{"account": "yt-orbit"}])
            self.assertEqual(code, 400)
            self.assertIn("already on these accounts", answer["error"].lower())
            self.act("approve_piece", project=PROJECT, content=PIECE, shown=q["shown"], targets=[{"account": "yt-orbit"}, {"account": "tt-orbit"}])
        self.assertEqual([t["account"] for t in series.decision(PROJECT, PIECE)["targets"]], ["tt-orbit"])

    def test_try_again_on_what_was_handed_over_outside_today(self):
        series.broke_later(PROJECT, PIECE, "yt-orbit", "the phone gave up")
        self.assertTrue([q for q in studio.view(True)["queue"] if q["kind"] == "fix" and q.get("account") == "yt-orbit"])
        self.assertEqual(self.act("retry", project=PROJECT, content=PIECE, account="yt-orbit")[1]["said"], "Trying again")
        self.assertEqual([t["account"] for t in series.decision(PROJECT, PIECE)["targets"]], ["yt-orbit"])

    def test_the_day_chosen_comes_back_with_the_card(self):
        series.approve(PROJECT, PIECE, when="2031-03-03")
        self.write("rendu/v.mp4", "repaired")
        self.assertEqual(self.piece()["day"], "2031-03-03")
        series.approve(PROJECT, PIECE, when="2020-03-03")
        self.write("rendu/v.mp4", "repaired twice")
        self.assertEqual(self.piece()["day"], "", "a day that is over is not asked for again")

    def test_accounts_chosen_by_hand_stay_chosen(self):
        series.approve(PROJECT, PIECE, targets=[{"account": "yt-orbit", "time": "10:00"}])
        self.write("rendu/v.mp4", "repaired")
        q = self.piece()
        self.assertEqual([t["account"] for t in q["targets"]], ["yt-orbit"])
        self.assertEqual(self.act("approve_piece", project=PROJECT, content=PIECE, shown=q["shown"])[0], 200)
        self.assertEqual(series.decision(PROJECT, PIECE)["targets"], [{"account": "yt-orbit", "time": "10:00"}])

    def test_a_no_holds_for_a_trusted_series(self):
        series.set_trust("orbit-nightly", "own")
        series.finish("orbit-nightly", PIECE)
        self.assertEqual(self.act("reject_piece", project=PROJECT, content=PIECE, why="too dark")[0], 200)
        self.assertIn("rejected", series.refusal(PROJECT, PIECE))
        with self.assertRaisesRegex(series.Refused, "exactly the version.*too dark"):
            series.finish("orbit-nightly", PIECE)
        self.write("rendu/v.mp4", "made again")
        self.assertIn("Today", series.finish("orbit-nightly", PIECE))
        self.assertIn("you rejected its last version", self.piece()["why"])

    def test_the_caption_corrected_here_is_the_approved_one(self):
        self.write("legende.txt", "Title:\nA title\n\nDescription:\nOld words\n\nPublication:\nAI label: yes\n")
        q = self.piece()
        self.assertEqual((q["caption"], q["editable"]), ("Old words", True))
        self.assertEqual(self.act("approve_piece", project=PROJECT, content=PIECE, shown=q["shown"], caption="New words")[0], 200)
        with open(os.path.join(self.folder, "legende.txt")) as f:
            self.assertEqual(f.read(), "Title:\nA title\n\nDescription:\nNew words\n\nPublication:\nAI label: yes\n")
        self.assertIsNone(series.refusal(PROJECT, PIECE))
        self.assertEqual(series.streak(self.series()), 0, "corrected by hand is not approved without a correction")

    def test_a_rejection_becomes_a_rule_and_an_order(self):
        self.assertEqual(self.act("reject_piece", project=PROJECT, content=PIECE, why="Two hands on everyone", rule=True, redo=True)[0], 200)
        s = self.series()
        self.assertEqual(s["rules"][0]["text"], "Two hands on everyone")
        self.assertIn("Redo " + PIECE, s["orders"][0]["text"])
        self.assertIsNone(self.piece(), "not shown again as it is")
        self.write("rendu/v.mp4", "second render")
        self.assertIsNotNone(self.piece(), "the new render is")

    def test_practice_asks_for_trust_not_for_pieces(self):
        series.set_trust("orbit-nightly", "practice")
        self.assertIsNone(self.piece())
        q = self.queue("trust")[0]
        self.assertEqual((q["level"], q["count"]), ("asks", 1))
        self.assertEqual(self.act("trust", series="orbit-nightly", level=q["level"])[0], 200)
        self.assertEqual(self.series()["trust"], "asks")

    def test_trust_is_offered_when_earned(self):
        for n in range(2):
            series.log(PROJECT, "orbit-nightly", "approved", content=f"ep9{n}", by="you")
        self.assertEqual(self.queue("trust")[0]["level"], "own")

    def test_later_hides_a_card(self):
        key = self.piece()["id"]
        self.assertEqual(self.act("later", key=key)[0], 200)
        self.assertIsNone(self.piece())

    def test_a_blocked_publication_waits_for_a_retry(self):
        series.approve(PROJECT, PIECE)
        series.log(PROJECT, "orbit-nightly", "blocked", content=PIECE, account="tt-orbit", why="sign in again")
        q = next(q for q in self.queue("fix") if q.get("do") == "retry")
        self.assertEqual((q["text"], q["account"]), ("sign in again", "tt-orbit"))
        self.assertEqual(self.act("retry", project=PROJECT, content=PIECE, account="tt-orbit")[0], 200)
        self.assertFalse([q for q in self.queue("fix") if q.get("do") == "retry"])
        self.assertEqual(series.events(PROJECT)[-1]["event"], "retry")

    def test_replies(self):
        self.drafts = [DRAFT, {**DRAFT, "task": "something-else"}]
        q = self.queue("reply")
        self.assertEqual((len(q), len(q[0]["replies"]), q[0]["platforms"]), (1, 1, ["tiktok"]))
        self.assertEqual(self.act("reply", task="answers", run="r1", draft="1", action="approve", text="Thank you")[0], 200)
        self.assertEqual(self.sent, [("answers", "r1", "1", "approve", "Thank you")])
        self.assertEqual(self.act("reply", task="something-else", run="r1", draft="1", action="approve", text="x")[0], 400)

    def test_a_reply_keeps_every_choice_of_the_scheduler(self):
        self.drafts = [{**DRAFT, "title": "TikTok: reply to @a (too long: 178 chars)", "ref": "tt|ttc|1", "likeable": True, "limit": 150}]
        row = self.queue("reply")[0]["replies"][0]
        self.assertEqual((row["note"], row["talk"], row["likeable"], row["like"], row["limit"]), ("too long: 178 chars", True, True, False, 150))
        for action in ("like", "unlike", "like_only", "stop", "restore"):
            self.assertEqual(self.act("reply", task="answers", run="r1", draft="1", action=action)[0], 200)
        self.assertEqual([x[3] for x in self.sent], ["like", "unlike", "like_only", "stop", "restore"])
        for bad in ("publish", None, ["stop"]):
            self.assertEqual(self.act("reply", task="answers", run="r1", draft="1", action=bad)[0], 400)

    def test_growing_and_weak_formats(self):
        path = os.path.join(config.ROOT, PROJECT, "draw.json")
        self.addCleanup(os.remove, path)
        with open(path, "w") as f:
            json.dump({"formats": {"up": {"statut": "actif"}, "down": {"statut": "actif"}}}, f)
        series.change("orbit-nightly", lambda s: s.update(draw="draw.json"))
        numbers = [{"id": "up", "nom": "Up", "score": 850, "score_n": 2, "comptes": []}, {"id": "down", "nom": "Down", "score": 20, "score_n": 7, "comptes": []}]
        with mock.patch.object(studio.formats_mod, "summary", lambda d, p: numbers):
            self.assertEqual([(q["kind"], q["format"]) for q in self.queue() if q["kind"] in ("grow", "drop")], [("grow", "up"), ("drop", "down")])
            self.assertEqual(self.act("grow", series="orbit-nightly", format="up", count=3)[0], 200)
            self.assertEqual(self.act("drop", series="orbit-nightly", format="down")[0], 200)
            self.assertEqual(self.queue("grow") + self.queue("drop"), [])
        self.assertEqual(series.draw(self.series()), {"up": {"statut": "actif", "relance": 3}, "down": {"statut": "ecarte"}})

    def test_buttons_of_a_series(self):
        self.assertEqual(self.act("pause", series="orbit-nightly", paused=True)[0], 200)
        self.assertEqual(self.act("run", series="orbit-nightly")[0], 200)
        self.assertEqual(self.sent, [("pause", "orbit-night", True), ("launch", "orbit-night")])
        self.runs = [{"task": "orbit-night", "run": "r", "status": "en_cours"}]
        self.assertEqual(self.act("run", series="orbit-nightly")[0], 400)
        self.assertEqual(self.act("rule", series="orbit-nightly", text="No black bands")[0], 200)
        self.assertEqual(self.act("rule", series="orbit-nightly", text="No black bands", remove=True)[0], 200)
        self.assertEqual(self.series()["rules"], [])
        for bad in ({"do": "nope"}, {}, [], {"do": "trust", "series": "orbit-nightly", "level": "king"}, {"do": "trust", "series": "unknown", "level": "own"},
                    {"do": "retry", "project": "../x", "content": "y", "account": "z"}, {"do": "approve_piece", "project": PROJECT, "content": "nothing", "shown": "x"}):
            self.assertIn(today.act(bad)[0], (400, 404), bad)

    def test_move_until_it_leaves(self):
        series.approve(PROJECT, PIECE)
        self.assertEqual(self.act("move", project=PROJECT, content=PIECE, date="2031-05-01")[0], 200)
        self.assertEqual(series.decision(PROJECT, PIECE)["when"], "2031-05-01")
        self.write("rendu/v.mp4", "swapped")
        self.assertEqual(self.act("move", project=PROJECT, content=PIECE, date="2031-05-03")[0], 400, "another day is not another look")
        self.assertIn("changed since", series.refusal(PROJECT, PIECE))
        series.log(PROJECT, "orbit-nightly", "delivered", content=PIECE, account="tt-orbit")
        self.assertEqual(self.act("move", project=PROJECT, content=PIECE, date="2031-05-02")[0], 400)

    def test_an_agent_may_not_decide(self):
        key = self.piece()["id"]
        with mock.patch.dict(os.environ, {"DRAFTS_DIR": "/x"}), contextlib.redirect_stderr(io.StringIO()):
            self.assertEqual(today.main(["approve", key]), 2)
        with contextlib.redirect_stdout(io.StringIO()):
            self.assertEqual(today.main(["approve", key]), 0)
        self.assertIsNone(self.piece())


class Plans(Studio):
    def engine(self, answer, code=0):
        return mock.patch.object(model_engine, "run", lambda *a, **k: model_engine.Result(code, answer if isinstance(answer, str) else json.dumps(answer)))

    def test_an_order(self):
        with self.engine({"kind": "order", "series": "orbit-nightly", "text": "Two moons", "count": 2, "say": "ok", "extra": "ignored"}):
            code, answer = self.act("plan", text="two moons please")
        self.assertEqual((code, answer["plan"]["count"]), (200, 2))
        self.assertEqual(self.series()["orders"], [], "nothing is created before the yes")
        self.assertEqual(self.act("create", plan=answer["plan"], now=True)[0], 200)
        self.assertEqual(self.series()["orders"][0]["text"], "Two moons")
        self.assertIn(("launch", "orbit-night"), self.sent)

    def test_a_new_series_starts_in_practice(self):
        made = {"kind": "series", "project": PROJECT, "name": "Fact of the week", "piece": "post", "maker": "../../x", "instructions": "Write one fact.", "when": "Mon *-*-* 09:00"}
        with self.engine("Here it is:\n```json\n" + json.dumps(made) + "\n```"):
            p = self.act("plan", text="one fact a week")[1]["plan"]
        self.assertEqual(p["maker"], "")
        code, answer = self.act("create", plan=p)
        self.assertEqual((code, answer.get("series")), (200, "fact-of-the-week"), answer)
        s = series.find("fact-of-the-week")
        self.assertEqual((s["trust"], s["task"]), ("practice", "content-new"))
        self.assertIn("series brief fact-of-the-week", self.sent[-1]["instructions"])

    def test_what_the_model_may_not_do(self):
        for answer in ("no idea", {"kind": "series", "project": "unknown", "name": "x", "instructions": "y"}, {"kind": "order", "series": "unknown", "text": "x"},
                       {"kind": "series", "project": PROJECT, "name": "x", "instructions": "y", "when": "$(reboot)"}, {"kind": "delete"}, []):
            with self.subTest(answer), self.engine(answer):
                self.assertEqual(self.act("plan", text="x")[0], 400)
        with mock.patch.object(model_engine, "run", lambda *a, **k: model_engine.Result(model_engine.LIMIT, "", '[m] usage-limit {"heure": "21:50"}')):
            self.assertIn("limit, back 21:50", self.act("plan", text="two more")[1]["error"])
        with self.engine("", 1):
            self.assertIn("choose a series yourself", self.act("plan", text="x")[1]["error"])

    def test_projects(self):
        self.addCleanup(shutil.rmtree, os.path.join(config.ROOT, "cafe-nuage"), True)
        code, answer = self.act("add_project", name="Café Nuage", about="Coffee", color="#112233", url="https://cafe.example", voice="Warm")
        self.assertEqual((code, answer.get("project")), (200, "cafe-nuage"), answer)
        self.assertEqual(self.act("add_project", name="Cafe nuage")[0], 400)
        self.assertEqual(self.act("edit_project", project="cafe-nuage", voice="Short", sources=["a", " "])[0], 200)
        found = next(p for p in studio.build()["projects"] if p["id"] == "cafe-nuage")
        self.assertEqual((found["name"], found["voice"], found["sources"], found["color"]), ("Café Nuage", "Short", ["a"], "#112233"))

    def test_only_the_open_web_is_read(self):
        for url in ("http://127.0.0.1", "localhost.localdomain", "http://192.168.1.1/", "file://x.y/etc", "https://example.com:8080"):
            with self.subTest(url):
                self.assertEqual(self.act("read_site", text=url)[0], 400)
        site = self.act("read_site", text="A podcast about old trains")[1]["site"]
        self.assertEqual(site["about"], "A podcast about old trains")


class Routes(Studio):
    def setUp(self):
        super().setUp()
        self.http = server.ThreadingHTTPServer(("127.0.0.1", 0), server.Management)
        threading.Thread(target=self.http.serve_forever, daemon=True).start()
        self.addCleanup(self.http.server_close)
        self.addCleanup(self.http.shutdown)
        self.base = f"http://127.0.0.1:{self.http.server_port}"

    def call(self, path, body=None, **headers):
        data = None if body is None else json.dumps(body).encode()
        headers = {"Content-Type": "application/json", "X-Tableau": "1", "Origin": self.base, **{k.replace("_", "-"): v for k, v in headers.items()}} if data else {}
        try:
            with urllib.request.urlopen(urllib.request.Request(self.base + path, data, headers)) as r:
                return r.status, r.read()
        except urllib.error.HTTPError as error:
            with error:
                return error.code, error.read()

    def test_pages_and_data(self):
        for path in ("/", "/classic", "/studio.js", "/studio.css"):
            self.assertEqual(self.call(path)[0], 200, path)
        self.assertIn("queue", json.loads(self.call("/api/studio")[1]))

    def test_buttons_are_guarded(self):
        key = {"do": "later", "key": "x"}
        self.assertEqual(self.call("/api/studio", key)[0], 200)
        self.assertEqual(self.call("/api/studio", key, X_Tableau="0")[0], 403)
        self.assertEqual(self.call("/api/studio", key, Origin="https://elsewhere.example")[0], 403)

    def test_no_file_outside(self):
        for path in ("/post-media/../../etc/passwd", "/post-media/a/%2e%2e/x", "/avatar/../x", "/thumb/zz", "/draft-media?task=a&run=b&f=../c"):
            self.assertEqual(self.call(path)[0], 404, path)

    def test_an_old_reading_is_given_at_once(self):
        studio.view()
        with mock.patch.object(studio, "build", lambda fresh, quick=False: time.sleep(.3) or {"new": True}):
            studio.forget()
            self.assertTrue(studio.view()["stale"])
            time.sleep(.6)
            self.assertTrue(studio.view()["new"])


class Deposit(unittest.TestCase):
    """A finished video dropped in the page."""
    MP4 = b"\0\0\0\x18ftypmp42" + b"x" * 4000

    def setUp(self):
        self.project = PROJECT
        self.sheet = os.path.join(config.ROOT, self.project, "projet.json")
        with open(self.sheet, encoding="utf-8") as f:
            before = f.read()

        def restore():
            with open(self.sheet, "w", encoding="utf-8") as f:
                f.write(before)
            for folder in self.folders():
                shutil.rmtree(folder)
        self.addCleanup(restore)
        self.addCleanup(studio.forget)

    def folders(self):
        return glob.glob(os.path.join(config.ROOT, self.project, "drop-*"))

    def send(self, title, body, caption="", size=None):
        return deposit.receive(self.project, title, caption, io.BytesIO(body), size or len(body))

    def test_it_becomes_a_piece_with_its_caption(self):
        made = self.send("Été <b>à Paris</b>", self.MP4, "Hello\n#one")
        again = self.send("Été <b>à Paris</b>", self.MP4)
        self.assertRegex(made["content"], r"^drop-\d{4}-\d\d-\d\d-ete-b-a-paris-b$")
        self.assertEqual(again["content"], made["content"] + "-2")
        view = studio.build()
        piece = next(p for p in view["pieces"] if p["id"] == made["content"])
        self.assertEqual((piece["stage"], piece["kind"], piece["title"]), ("ready", "video", "Été <b>à Paris</b>"))
        self.assertEqual(today.caption(self.project, made["content"])[0], "Hello\n#one")
        with open(self.sheet, encoding="utf-8") as f:
            self.assertEqual(f.read().count("drop-*"), 1)
        code, answer = today.act({"do": "look", "project": self.project, "content": made["content"]})
        self.assertEqual((code, answer["shown"]), (200, series.fingerprint(self.project, made["content"], piece["render"])))

    def test_nothing_stays_when_it_fails(self):
        for body, size in ((b"<html>not a video</html>", None), (self.MP4, len(self.MP4) + 10), (b"", 5)):
            with self.assertRaises(today.Refused):
                self.send("Broken", body, size=size)
        with self.assertRaises(today.Refused):
            deposit.receive("../x", "a", "", io.BytesIO(self.MP4), len(self.MP4))
        with self.assertRaises(today.Refused):
            self.send("", self.MP4)
        self.assertEqual(self.folders(), [])


if __name__ == "__main__":
    unittest.main()
