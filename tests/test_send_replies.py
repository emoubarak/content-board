"""Sender of approved replies: journal, limits and each outcome, against fake APIs and a fake TikTok sender."""
import contextlib, io, json, os, sys, tempfile, time, types, unittest, urllib.error, urllib.request
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import test_board  # noqa: E402,F401  (sets the temporary instance and the demo content)

import send_replies as S  # noqa: E402

FB = {"id": "fb-x", "plateforme": "facebook", "identifiant": "Page X"}
IG = {"id": "ig-x", "plateforme": "instagram", "identifiant": "@page_x"}
YT = {"id": "yt-x", "plateforme": "youtube"}
TT = {"id": "tt-x", "plateforme": "tiktok", "identifiant": "@x"}
DOWN = {"id": "tt-down", "plateforme": "tiktok", "hors_service": "disabled"}
SETTINGS = {"limite": 150, "limite_messages": 600, "max_envois_heure": 10, "ecart_envoi_s": [0, 0], "ecart_ip_s": [0, 0]}


def draft(n, ref, text="Thanks", **more):
    return {"passage": "20300101-100000", "id": str(n), "ref": ref, "texte": text, **more}


class Base(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.tmp = tmp.name
        self.valid, self.pending, self.calls, self.posts, self.sent = [], [], [], [], []
        self.rows, self.statuses, self.outcome = {}, [], {}
        self.sender = types.SimpleNamespace(comment=self.tiktok("comment"), message=self.tiktok("message"), like=self.tiktok("like"))
        for target, name, value in (
                (S, "JOURNAL", os.path.join(self.tmp, "envois.jsonl")), (S, "LOCK", os.path.join(self.tmp, "envois.lock")),
                (S, "routines", self.routines), (S, "settings_of", lambda a: SETTINGS),
                (S, "comment_row", lambda a, i: self.rows.get(i)),
                (S, "set_comment_status", lambda a, i, s: self.statuses.append((a, i, s))),
                (S, "set_message_status", lambda a, c, t: self.statuses.append((a, c, "message"))),
                (S, "load_tiktok_sender", lambda: (self.sender, "") if self.sender else (None, "no TikTok sender (BOARD_TIKTOK_SENDER)")),
                (S.C, "Register", lambda *a: types.SimpleNamespace(per_id={c["id"]: c for c in (FB, IG, YT, TT, DOWN)})),
                (S.M, "target", lambda a: (a[:2], "PAGE", "token")), (S.M, "post", self.meta_post),
                (S.A, "access_token", lambda a: "token")):
            p = mock.patch.object(target, name, value)
            p.start()
            self.addCleanup(p.stop)
        env = mock.patch.dict(os.environ, {"BOARD_REPLY_ROUTINES": "routines.py", "ROUTINES_PASSAGE": self.tmp})
        env.start()
        self.addCleanup(env.stop)

    def routines(self, *args):
        self.calls.append(args)
        return json.dumps(self.valid if args[0] == "valides" else self.pending if args[0] == "attente" else [])

    def meta_post(self, path, token, **params):
        self.posts.append((path, params))
        if isinstance(self.outcome.get("meta"), Exception):
            raise self.outcome["meta"]
        return {"id": "new", "success": True}

    def tiktok(self, what):
        def call(account, ident, *args):
            ref = args[1] if what != "like" else args[0]
            text = args[0] if what != "like" else S.LIKE
            self.sent.append((what, ident, *args))
            if isinstance(self.outcome.get(what), Exception):
                raise self.outcome[what]
            S.log(ref, text, "tente")
            S.log(ref, text, "envoye")
        return call

    def run_main(self, *argv):
        with contextlib.redirect_stdout(io.StringIO()) as out:
            code = S.main(list(argv))
        return code, out.getvalue()

    def states(self):
        return [(x["ref"], x["etat"]) for x in S.journal()]

    def summary(self):
        with open(os.path.join(self.tmp, "bilan.json")) as f:
            return json.load(f)


class Meta(Base):
    def test_facebook_reply_and_links(self):
        self.rows = {"c3": {"id": "c3", "video": "111", "auteur": "Bob"}}
        self.valid = [draft(1, "fb-x|fbc|c3", "Thanks Bob!")]
        code, out = self.run_main()
        self.assertEqual(code, 0, out)
        self.assertEqual(self.posts, [("c3/comments", {"message": "Thanks Bob!"})])
        self.assertEqual(self.states(), [("fb-x|fbc|c3", "tente"), ("fb-x|fbc|c3", "envoye")])
        self.assertEqual(self.statuses, [("fb-x", "c3", "réponse envoyée")])
        self.assertIn(("publie", S.TASK, "20300101-100000", "1", "--lien", "https://www.facebook.com/reel/111?comment_id=new"), self.calls)
        self.assertEqual(self.summary(), {"a_verifier": 0, "envoyes": 1, "echecs": 0})

    def test_reply_to_a_reply_names_the_author(self):
        for row, account, expected in (
                ({"parent": "c1", "auteur": "Alice"}, FB, ("c1/comments", "Alice Thanks")),
                ({"parent": "c1", "auteur": "Facebook user"}, FB, ("c1/comments", "Thanks")),
                ({"parent": "i1", "auteur": "alice"}, IG, ("i1/replies", "@alice Thanks"))):
            self.posts.clear()
            self.rows = {"c4": {"id": "c4", **row}}
            self.assertEqual(S.send_meta(account, "c4", "Thanks"), "")
            self.assertEqual(self.posts, [(expected[0], {"message": expected[1]})])

    def test_refusal_is_retried_and_outage_is_not(self):
        self.valid = [draft(1, "fb-x|fbc|c3")]
        self.outcome["meta"] = RuntimeError("Meta 400: no such object")
        self.assertEqual(self.run_main()[0], 1)
        # a server refusal is journalled by the send and again by the run: it counts for two attempts
        self.assertEqual([s for _, s in self.states()], ["tente", "echec", "echec"])
        self.outcome["meta"] = RuntimeError("Meta 500: error")
        self.run_main()
        self.assertEqual(self.states()[-1][1], "tente")
        self.outcome["meta"] = None
        code, out = self.run_main()
        self.assertIn("TO CHECK by hand (send attempted", out)
        self.assertEqual((len(self.posts), code), (2, 0))

    def test_refused_twice_then_resume(self):
        self.valid = [draft(1, "fb-x|fbc|c3")]
        self.outcome["meta"] = S.M.MetaDown("token")
        self.run_main()
        self.run_main()
        code, out = self.run_main()
        self.assertEqual(len(self.posts), 2)
        self.assertIn("TO CHECK: 3 failed attempts", out)
        self.assertEqual(self.run_main("--reprendre", "fb-x|fbc|c3")[0], 0)
        self.outcome["meta"] = None
        self.run_main()
        self.assertEqual(self.states()[-1][1], "envoye")
        self.assertEqual(self.run_main("--resume", "fb-x|fbc|c3")[0], 1)

    def test_like_only(self):
        self.valid = [draft(1, "fb-x|fbc|c3", aimer=True, sans_reponse=True)]
        self.run_main()
        self.assertEqual(self.posts, [("c3/likes", {})])
        self.assertEqual([c[0] for c in self.calls if c[0] in ("aime", "publie")], ["aime", "publie"])
        self.assertEqual(self.states(), [("fb-x|fbc|c3#like", "tente"), ("fb-x|fbc|c3#like", "envoye")])


class YouTube(Base):
    def test_post_and_refusal(self):
        self.rows = {"c": {"id": "c", "parent": "top", "auteur": "ann", "video": "v"}}
        self.valid = [draft(1, "yt-x|yt|c")]
        seen = []

        def reply(req, timeout=None):
            seen.append(json.loads(req.data))
            return contextlib.closing(io.BytesIO(b'{"id": "n"}'))
        with mock.patch.object(urllib.request, "urlopen", reply):
            self.assertEqual(self.run_main()[0], 0)
        self.assertEqual(seen, [{"snippet": {"parentId": "top", "textOriginal": "@ann Thanks"}}])
        self.assertIn(("publie", S.TASK, "20300101-100000", "1", "--lien", "https://www.youtube.com/watch?v=v&lc=n"), self.calls)
        self.valid = [draft(2, "yt-x|yt|d")]
        error = urllib.error.HTTPError("u", 403, "quota", {}, io.BytesIO())
        with mock.patch.object(urllib.request, "urlopen", mock.Mock(side_effect=error)):
            self.assertEqual(self.run_main()[0], 1)
        self.assertEqual([s for r, s in self.states() if r == "yt-x|yt|d"], ["tente", "echec", "echec"])


class TikTok(Base):
    def test_comment_and_message(self):
        self.valid = [draft(1, "tt-x|ttc|a"), draft(2, "tt-x|ttm|Dina|@dina", nature="Message de suite")]
        code, out = self.run_main()
        self.assertEqual(code, 0, out)
        self.assertEqual(self.sent, [("comment", "a", "Thanks", "tt-x|ttc|a"),
                                     ("message", "Dina", "Thanks", "tt-x|ttm|Dina|@dina", "@dina", "2030-01-01 10:00", True)])
        self.assertEqual(self.statuses, [("tt-x", "a", "réponse envoyée"), ("tt-x", "Dina", "message")])

    def test_without_sender_nothing_is_counted(self):
        self.sender = None
        self.valid = [draft(1, "tt-x|ttc|a"), draft(2, "tt-x|ttc|b", aimer=True, sans_reponse=True)]
        code, out = self.run_main()
        self.assertEqual((code, self.states(), self.sent), (0, [], []))
        self.assertIn("postponed, no TikTok sender", out)
        self.assertIn("like left aside", out)

    def test_without_sender_nor_reply_settings(self):
        self.sender = None
        self.valid = [draft(1, "tt-x|ttc|a"), draft(2, "fb-x|fbc|c3")]
        with mock.patch.object(S, "settings_of", mock.Mock(side_effect=FileNotFoundError("replies.toml"))):
            code, out = self.run_main()
        self.assertEqual((code, len(self.posts)), (0, 1), out)

    def test_dry_run_writes_nothing(self):
        self.valid = [draft(1, "tt-x|ttc|a", aimer=True), draft(2, "fb-x|fbc|c3")]
        code, out = self.run_main("--essai")
        self.assertEqual((code, self.states(), self.sent, self.posts), (0, [], [], []))
        self.assertEqual({c[0] for c in self.calls}, {"valides", "attente"})
        self.assertEqual(out.count("would be sent"), 2)

    def test_skipped_cases(self):
        self.valid = [draft(1, "tt-x|ttc|long", "x" * 151), draft(2, "tt-down|ttc|a"), draft(3, "tt-x|ttc|done"),
                      draft(4, "nobody|ttc|a"), draft(5, "")]
        self.rows = {"done": {"id": "done", "statut": "réponse envoyée"}}
        code, out = self.run_main()
        for words in ("text too long", "account down (disabled)", "already answered", "unknown account or type", "has no reference"):
            self.assertIn(words, out)
        self.assertEqual((code, self.sent, self.states()), (0, [], []))

    def test_postponed_then_no_other_page(self):
        self.valid = [draft(1, "tt-x|ttc|a"), draft(2, "tt-x|ttc|b")]
        self.outcome["comment"] = S.Postponed("busy")
        code, out = self.run_main()
        self.assertEqual((code, len(self.sent), self.states()), (0, 1, []))
        self.assertEqual(out.count("asks to wait"), 2)

    def test_outdated_is_rejected(self):
        self.valid = [draft(1, "tt-x|ttm|Dina")]
        self.outcome["message"] = S.Outdated("the person wrote again")
        code, out = self.run_main()
        self.assertEqual((code, self.states()), (0, []))
        self.assertIn(("rejeter", S.TASK, "20300101-100000", "1"), self.calls)

    def test_three_failures_before_the_click(self):
        self.valid = [draft(1, "tt-x|ttc|a")]
        self.outcome["comment"] = RuntimeError("field did not open")
        for _ in range(3):
            self.assertEqual(self.run_main()[0], 1)
        self.assertEqual(self.states(), [("tt-x|ttc|a", "echec")] * 3)
        code, out = self.run_main()
        self.assertIn("TO CHECK: 3 failed attempts", out)
        self.assertEqual(len(self.sent), 3)

    def test_hourly_cap(self):
        for i in range(10):
            S.log(f"tt-x|ttc|old{i}", "t", "envoye")
        self.valid = [draft(1, "tt-x|ttc|a")]
        code, out = self.run_main()
        self.assertIn("limit of 10 TikTok replies per hour", out)
        self.assertEqual(self.sent, [])

    def test_gap_beyond_the_run(self):
        S.log("tt-x|ttc|old", "t", "envoye")
        self.valid = [draft(1, "tt-x|ttc|a")]
        with mock.patch.object(S, "settings_of", lambda a: dict(SETTINGS, ecart_envoi_s=[3000, 3000])), \
                mock.patch.object(time, "sleep") as sleep:
            code, out = self.run_main()
        self.assertEqual((self.sent, sleep.call_count), ([], 0))
        self.assertIn("20 min reached", out)

    def test_one_run_at_a_time(self):
        import fcntl
        with open(S.LOCK, "w") as other:
            fcntl.flock(other, fcntl.LOCK_EX)
            code, out = self.run_main()
        self.assertEqual((code, self.calls), (0, []))


class Journal(unittest.TestCase):
    def test_two_attempts_and_one_refusal_still_block(self):
        lines = [{"ref": "r", "texte": "t", "etat": e} for e in ("tente", "tente", "echec")]
        self.assertEqual(S.state_of("r", "t", lines), ("tente", 1))

    def test_postponed_attempt_counts_nowhere(self):
        lines = [{"ref": "tt-x|ttc|a", "texte": "t", "etat": e, "le": 100} for e in ("tente", "reporte")]
        self.assertEqual((S.tiktok_sends(lines), S.tiktok_send_count(lines, "tt-x", 0)), ([], 0))

    def test_a_conversation_goes_on(self):
        lines = [{"ref": "a|ttm|Dina", "texte": "first", "etat": "envoye"}]
        self.assertEqual(S.state_of("a|ttm|Dina", "second", lines), (None, 0))


class Gone(Base):
    def test_gone_comment_is_rejected_after_two_readings(self):
        self.rows = {"d": {"id": "d", "statut": "disparu", "releve": "2030-01-01"},
                     "p": {"id": "p", "statut": "disparu"}, "k": {"id": "k", "parent": "p"}}
        self.valid = [draft(1, "tt-x|ttc|d"), draft(2, "tt-x|ttc|k")]
        self.pending = [draft(3, "tt-x|ttc|d", "other", statut="a_valider")]
        with mock.patch.object(S.I, "json_readings_since", lambda a, m: 2):
            code, out = self.run_main()
        self.assertEqual([c[3] for c in self.calls if c[0] == "rejeter"], ["1", "2", "3"])
        self.assertEqual((code, self.sent, self.states()), (0, [], []))
        self.calls.clear()
        with mock.patch.object(S.I, "json_readings_since", lambda a, m: 1):
            code, out = self.run_main()
        self.assertFalse([c for c in self.calls if c[0] == "rejeter"])
        self.assertIn("rejected if still gone at the next one", out)


class Sender(unittest.TestCase):
    def test_loading(self):
        with mock.patch.dict(os.environ, {"BOARD_TIKTOK_SENDER": ""}):
            self.assertEqual(S.load_tiktok_sender()[0], None)
        with tempfile.NamedTemporaryFile("w", suffix=".py") as f:
            f.write("import nothing_here\n")
            f.flush()
            with mock.patch.dict(os.environ, {"BOARD_TIKTOK_SENDER": f.name}):
                module, why = S.load_tiktok_sender()
        self.assertEqual((module, "nothing_here" in why), (None, True))


if __name__ == "__main__":
    unittest.main()
