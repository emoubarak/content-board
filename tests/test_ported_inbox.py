"""TikTok comment register and message inbox kept from the private scripts: synthetic data, no browser, no send."""
import contextlib, io, json, os, shutil, subprocess, sys, tempfile, unittest
from datetime import datetime
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import test_board  # noqa: E402,F401  (sets the temporary instance and the demo content)

import send_replies as S, tiktok_inbox as I  # noqa: E402,E401
from test_send_replies import Base, draft  # noqa: E402

ACCOUNT = {"id": "tt-demo", "identifiant": "@demo"}
NOW = datetime(2030, 11, 21, 10, 0)
READING = "2030-11-21 10:00"

# A minimal page for the injected scripts, with its delays divided by 50.
CLOCK = "const _st = setTimeout; global.setTimeout = (f, ms) => _st(f, ms / 50); const clicks = [];\n"


def node(program):
    out = subprocess.run(["node", "-e", CLOCK + program], capture_output=True, text=True, timeout=60)
    if not out.stdout.strip():
        raise AssertionError(out.stderr[-500:])
    return json.loads(out.stdout.strip().splitlines()[-1])


@unittest.skipUnless(shutil.which("node"), "node absent")
class PageScripts(unittest.TestCase):
    def requests(self, appears_after_ms):
        page = """
        let shown = false;
        const entry = {children: {length: 0}, innerText: ' Demandes de messages ', closest: () => ({click: () => clicks.push('requests')})};
        const list = {querySelectorAll: () => shown ? [entry] : []};
        global.document = {querySelector: (s) => s.includes('conversation-list') ? list : null, body: list};
        """
        later = f"_st(() => {{ shown = true }}, {appears_after_ms} / 50);" if appears_after_ms is not None else ""
        return node(page + later + f"{I.REQUESTS_JS}.then(r => console.log(JSON.stringify([r, clicks])));")

    def test_requests_entry_is_waited_for(self):
        for delay in (0, 3000, 14000):
            with self.subTest(delay):
                self.assertEqual(self.requests(delay), ["ouvert", ["requests"]])
        self.assertEqual(self.requests(None), ["absent", []])

    def open(self, names, named_after_ms, wanted):
        page = """
        const row = () => { const n = {innerText: ''}; return {n, parentElement: null, scrollIntoView() {},
          click: () => clicks.push(n.innerText), querySelector: () => n}; };
        let rows = [];
        global.document = {querySelector: () => rows[0] || null, querySelectorAll: () => rows};
        global.getComputedStyle = () => ({overflowY: 'visible'});
        """
        names = json.dumps(names)
        return node(page + f"rows = {names}.map(row); _st(() => rows.forEach((l, i) => l.n.innerText = {names}[i]), {named_after_ms} / 50);"
                    f"{I.OPEN_JS}({json.dumps(wanted)}).then(r => _st(() => console.log(JSON.stringify([r, clicks])), 20));")

    def test_conversation_is_waited_for_while_rows_have_no_name(self):
        for delay in (0, 4000):
            with self.subTest(delay):
                self.assertEqual(self.open(["Ann", "Bob"], delay, "Ann"), ["ouvert", ["Ann"]])
        self.assertEqual(self.open(["Bob"], 0, "Ann"), ["introuvable", []])


class Folders(unittest.TestCase):
    """A temporary comment and message register."""

    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = folder.name
        self.comments = os.path.join(self.root, "comptes", "commentaires")
        self.messages = os.path.join(self.root, "comptes", "messages")
        os.makedirs(self.comments)
        for target, name, value in ((I, "ROOT", self.root), (I.Y, "FOLDER", self.comments), (I, "MESSAGES", self.messages)):
            patch = mock.patch.object(target, name, value)
            patch.start()
            self.addCleanup(patch.stop)


class Homonyms(Folders):
    """Private messages: the displayed time tells a repeated message apart, the @ handle two same names."""

    def former(self):
        I.write_messages("tt-demo", [{"conversation": "Bob", "apercu": "Hello", "heure": "10:00", "statut": "répondu",
                                      "handle": "", "dernier": ""}])

    def merge(self, time_of_day):
        convs = [{"conversation": "Bob", "apercu": "Hello", "heure": time_of_day, "non_lu": False}]
        return I.merge_dom_messages("tt-demo", convs, {}, READING)

    def test_same_text_at_a_new_time_is_new(self):
        self.former()
        rows, new = self.merge("12:37")
        self.assertEqual((new, rows[0]["statut"], rows[0]["heure"]), (["Bob"], "à lire", "12:37"))

    def test_same_text_and_time_is_not(self):
        self.former()
        rows, new = self.merge("10:00")
        self.assertEqual((new, rows[0]["statut"]), ([], "répondu"))

    def test_two_conversations_under_one_name(self):
        def result(seen, *convs):
            handle, text = convs[-1][3], convs[-1][0]
            return {"commentaires": None, "demandes": 0, "vu": seen,
                    "messages": [{"conversation": "Alice", "apercu": t, "heure": h, "non_lu": False} for t, h, _, _ in convs],
                    "fils": {"Alice": {"handle": handle, "demande": False, "lu_le": seen,
                                       "messages": [{"qui": "eux", "type": "texte", "texte": text, "date": ""}]}}}

        first = ("Hello", "10:00", None, "@alice1")
        with contextlib.redirect_stdout(io.StringIO()):
            I.write(ACCOUNT, result("2030-11-20 10:00", first), trial=False)
            I.write(ACCOUNT, result(READING, first, ("Thanks", "12:00", None, "@alice2")), trial=False)
        rows = I.C.read_tsv(os.path.join(self.messages, "tt-demo.tsv"))
        self.assertEqual(sorted((r["handle"], r["apercu"]) for r in rows), [("@alice1", "Hello"), ("@alice2", "Thanks")])
        self.assertLessEqual({"@alice1", "@alice2"}, set(I.read_threads("tt-demo")))


def stamp(when):
    return int(datetime.strptime(when, "%Y-%m-%d %H:%M").timestamp())


def studio_page(*comments):
    """(cid, author, text, date[, reply count]) as Studio's comment list returns them."""
    body = {"comments": [{"commentId": c[0], "text": c[2], "user": {"uniqueId": c[1]}, "createTime": stamp(c[3]), "likeCount": 0,
                          "replyCount": c[4] if len(c) > 4 else 0, "item": {"itemId": "v1", "desc": "Caption", "commentCount": 9}}
                         for c in comments]}
    return {"url": "https://www.tiktok.com/tiktokstudio/api/commentsV2?x=1", "body": json.dumps(body)}


def thread_page(parent_cid, *replies, **more):
    body = {"comments": [{"cid": c, "text": t, "user": {"unique_id": a}, "create_time": stamp(d), "reply_to_reply_id": "0"}
                         for c, a, t, d in replies], **more}
    return {"url": f"https://www.tiktok.com/api/comment/list/reply/?comment_id={parent_cid}", "body": json.dumps(body)}


def row(ident, author, text, date, status, cid="", reading="2030-11-20 10:00", parent=""):
    return {"id": ident, "parent": parent, "video": "Caption", "contenu": "", "auteur": author, "auteur_chaine": "", "date": date,
            "maj": "", "likes": "0", "reponses": "0", "statut": status, "texte": text, "releve": reading, "cid": cid}


class Register(Folders):
    """One row per Studio comment whatever the author's handle; a comment that left Studio is marked "disparu"."""

    def archive(self, moment, *pages, name="t1"):
        folder = os.path.join(self.root, "comptes", "releves-bruts", "tt-demo", f"{moment[:10]}-interactions-{name}")
        os.makedirs(folder)
        with open(os.path.join(folder, "meta.json"), "w") as f:
            json.dump({"moment": moment}, f)
        with open(os.path.join(folder, "studio.jsonl"), "w") as f:
            f.write("".join(json.dumps(p) + "\n" for p in pages))

    def read(self, register, *pages):
        I.Y.write("tt-demo", register)
        return I.read_studio(list(pages), NOW, "demo", register)

    def merged(self, register, *pages, moment=READING):
        rows, new, gone = I.merge_comments("tt-demo", self.read(register, *pages), moment)
        return {r["id"]: r["statut"] for r in rows}, rows, new, gone

    def test_changed_handle_keeps_the_row(self):
        former = [row("tt-old", "before", "There", "2030-11-03 12:52", "réponse envoyée", cid="c1")]
        page = studio_page(("c1", "after", "There", "2030-11-03 12:52"))
        self.assertNotEqual(I.read_studio([page], NOW, "demo")[0]["id"], "tt-old")
        states, rows, new, _ = self.merged(former, page)
        self.assertEqual((states, new, rows[0]["auteur"]), ({"tt-old": "réponse envoyée"}, 0, "after"))

    def test_gone_keeps_session_states_and_comes_back(self):
        self.archive("2030-11-19 10:00")
        register = [row("tt-b", "bea", "One", "2030-11-09 09:00", "à répondre", cid="b"),
                    row("tt-a", "al", "Two", "2030-11-10 10:00", "répondu ?", cid="a"),
                    row("tt-m", "max", "Three", "2030-11-10 11:00", "réponse envoyée", cid="m"),
                    row("tt-i", "ida", "Four", "2030-11-10 12:00", "ignoré", cid="i"),
                    row("tt-p", "pia", "Six", "2030-11-10 13:00", "réponse proposée", cid="p"),
                    row("tt-c", "cy", "Five", "2030-11-11 10:00", "à répondre", cid="c")]
        ends = (("b", "bea", "One", "2030-11-09 09:00"), ("c", "cy", "Five", "2030-11-11 10:00"))
        states, rows, _, gone = self.merged(register, studio_page(*ends))
        self.assertEqual((states, gone), ({"tt-a": "disparu", "tt-p": "disparu", "tt-m": "réponse envoyée", "tt-i": "ignoré",
                                           "tt-b": "à répondre", "tt-c": "à répondre"}, 2))
        page = studio_page(*ends, ("a", "al", "Two", "2030-11-10 10:00"))
        states, rows, _, _ = self.merged(rows, page)
        self.assertEqual(states["tt-a"], "à répondre")
        self.assertEqual(I.merge_comments("tt-demo", self.read(rows, page), "2030-11-19 10:00", register=rows)[2], 0)

    def test_a_missed_page_is_not_a_deletion(self):
        for absent, marked in ((I.MAX_HOLE, I.MAX_HOLE), (I.MAX_HOLE + 1, 0)):
            register = [row("tt-a0", "a0", "x", "2030-11-01 00:00", "à répondre")]
            register += [row(f"tt-x{k}", f"x{k}", "x", f"2030-11-02 {k:02d}:00", "à répondre") for k in range(absent)]
            register += [row("tt-z", "z", "x", "2030-11-10 00:00", "à répondre")]
            read = [{"id": "tt-a0", "_ts": stamp("2030-11-01 00:00")}, {"id": "tt-z", "_ts": stamp("2030-11-10 00:00")}]
            found = I.gone(read, register, READING, "2030-11-19 10:00")
            self.assertEqual(sum(len(v) for v in found.values()), marked)

    def test_readings_since_a_row_was_seen(self):
        for day, name in (("2030-11-19", "t1"), ("2030-11-21", "t2"), ("2030-11-22", "t3")):
            self.archive(f"{day} 10:00", name=name)
        self.assertEqual(I.json_readings_since("tt-demo", "2030-11-20 10:00"), 2)
        self.assertEqual(I.json_readings_since("tt-demo", "2030-11-21 10:00"), 1)

    def thread(self):
        parent = I.fingerprint("paul", "Question", "Caption")
        return parent, [row(parent, "paul", "Question", "2030-11-12 10:00", "répondu ?", cid="p1"),
                        row("tt-r1", "rita", "Thanks", "2030-11-12 11:00", "réponse proposée", cid="r1", parent=parent),
                        row("tt-r2", "remi", "Great", "2030-11-12 12:00", "à répondre", cid="r2", parent=parent)]

    def test_reply_keeps_its_row_after_a_handle_change(self):
        parent, register = self.thread()
        read = self.read(register, studio_page(("p1", "paul", "Question", "2030-11-12 10:00", 1)),
                         thread_page("p1", ("r1", "renamed", "Thanks", "2030-11-12 11:00")))
        self.assertEqual([(c["id"], c["auteur"], c["parent"]) for c in read if c.get("parent")], [("tt-r1", "renamed", parent)])

    def test_deleted_reply_needs_a_thread_read_in_full(self):
        self.archive("2030-11-19 10:00")
        _, register = self.thread()
        left = ("r2", "remi", "Great", "2030-11-12 12:00")
        for count, pages, expected in ((1, [thread_page("p1", left)], "disparu"), (2, [thread_page("p1", left)], "réponse proposée"),
                                       (1, [], "réponse proposée"), (1, [thread_page("p1", left, has_more=1)], "réponse proposée")):
            with self.subTest(count=count, pages=len(pages)):
                states = self.merged(register, studio_page(("p1", "paul", "Question", "2030-11-12 10:00", count)), *pages)[0]
                self.assertEqual(states["tt-r1"], expected)
                self.assertNotEqual(states["tt-r2"], "disparu")
        empty = studio_page(("p1", "paul", "Question", "2030-11-12 10:00", 0))
        states = self.merged(register, empty)[0]
        self.assertEqual((states["tt-r1"], states["tt-r2"]), ("disparu", "disparu"))
        older = [dict(r, releve="2030-11-18 10:00") if r["parent"] else r for r in register]   # seen before the first JSON reading
        self.assertEqual(self.merged(older, empty)[0]["tt-r1"], "réponse proposée")

    def test_which_threads_are_expanded(self):
        parent, register = self.thread()
        former = {r["id"]: r for r in register}
        studio = [{"commentId": "p1", "text": "Question", "user": {"uniqueId": "paul"}, "replyCount": 1, "item": {"desc": "Caption"}}]
        self.assertEqual(len(I.threads_to_expand(studio, former, {parent})), 1)   # fewer replies, one waiting
        calm = {k: dict(v, statut="dans le fil") if v["parent"] else v for k, v in former.items()}
        self.assertEqual(I.threads_to_expand(studio, calm, {parent}), [])
        studio[0]["replyCount"] = 3
        self.assertEqual(len(I.threads_to_expand(studio, calm, {parent})), 1)
        studio[0]["replyCount"] = 0
        self.assertEqual(I.threads_to_expand(studio, former, {parent}), [])

    def duplicates(self):
        old_id, new_id = I.fingerprint("before", "There", "Caption"), I.fingerprint("after", "There", "Caption")
        zoe = I.fingerprint("zoe", "Other", "Caption")
        with open(os.path.join(self.comments, "envois.jsonl"), "w") as f:
            f.write(json.dumps({"ref": f"tt-demo|ttc|{old_id}", "etat": "envoye"}) + "\n")
        self.archive("2030-11-19 10:00", studio_page(("c1", "before", "There", "2030-11-03 12:52"),
                                                     ("c9", "zoe", "Other", "2030-11-04 10:00")))
        self.archive(READING, studio_page(("c1", "after", "There", "2030-11-03 12:52")), name="t2")
        register = [row(old_id, "before", "There", "2030-11-03 12:52", "réponse envoyée", reading="2030-11-19 10:00"),
                    row(new_id, "after", "There", "2030-11-03 12:52", "à répondre", reading=READING),
                    row("tt-rep", "after", "Thanks", "2030-11-05 10:00", "à répondre", reading=READING, parent=new_id),
                    row(zoe, "zoe", "Other", "2030-11-04 10:00", "à répondre")]
        I.Y.write("tt-demo", register)
        return old_id, new_id

    def migrate(self, trial, waiting=()):
        return I.migrate_cid(ACCOUNT, trial=trial, journal=lambda m: None, waiting=waiting)

    def test_migration_merges_duplicates_once(self):
        old_id, new_id = self.duplicates()
        before, after, _ = self.migrate(True)
        self.assertEqual((len(before), len(after), len(I._register("tt-demo"))), (4, 3, 4))
        by_id = {r["id"]: r for r in after}
        self.assertNotIn(new_id, by_id)
        self.assertEqual((by_id[old_id]["statut"], by_id[old_id]["auteur"], by_id["tt-rep"]["parent"]),
                         ("réponse envoyée", "after", old_id))
        self.assertTrue(all(r.get("cid") for r in after if r["id"] != "tt-rep"))
        self.migrate(False)
        self.assertEqual(len(I._register("tt-demo")), 3)
        self.assertTrue(os.listdir(os.path.join(self.comments, "sauvegardes")))
        before, after, report = self.migrate(False)
        self.assertEqual((before, report), (after, []))

    def test_migration_never_merges_two_referenced_rows(self):
        register = [row("tt-m1", "before", "Same", "2030-11-03 10:00", "réponse proposée", cid="c7", reading="2030-11-19 10:00"),
                    row("tt-m2", "after", "Same", "2030-11-03 10:00", "à répondre", cid="c7", reading=READING),
                    row("tt-e1", "before", "Two", "2030-11-04 10:00", "réponse envoyée", cid="c8", reading="2030-11-19 10:00"),
                    row("tt-e2", "after", "Two", "2030-11-04 10:00", "réponse envoyée", cid="c8", reading=READING)]
        I.Y.write("tt-demo", register)
        with open(os.path.join(self.comments, "envois.jsonl"), "w") as f:
            f.write("".join(json.dumps({"ref": f"tt-demo|ttc|{i}", "etat": "envoye"}) + "\n" for i in ("tt-e1", "tt-e2")))
        _, after, report = self.migrate(True, waiting={"tt-m2"})
        by_id = {r["id"]: r for r in after}
        self.assertNotIn("tt-m1", by_id)
        self.assertEqual(by_id["tt-m2"]["statut"], "réponse proposée")
        self.assertTrue({"tt-e1", "tt-e2"} <= set(by_id))
        self.assertTrue(any("c8" in line and "NOT merged" in line for line in report))
        _, after, _ = self.migrate(True, waiting={"tt-m1", "tt-m2"})
        self.assertLessEqual({"tt-m1", "tt-m2"}, {r["id"] for r in after})


class Needed(Folders):
    """--needed tells a scheduler whether there is an account to read, with the very rules of a real pass."""

    def ask(self, *accounts, flags=("--needed",)):
        read = mock.Mock(return_value=True)
        with mock.patch.object(I.T, "targeted_accounts", lambda names, every: list(accounts)), \
                mock.patch.object(I.Y, "ROOT", self.root), \
                mock.patch.object(I, "take_reading", read), mock.patch.object(sys, "argv", ["tiktok_inbox.py", *flags, "tt-demo"]), \
                contextlib.redirect_stdout(io.StringIO()) as out:
            try:
                code = I.main()
            except SystemExit as stop:
                code = stop.code
        return code or 0, read.called, out.getvalue()

    def switch(self, state):
        with open(os.path.join(self.root, "comptes", "projets-commentaires.tsv"), "w") as f:
            f.write(f"date\tprojet\tcommentaires\tsource\n2030-01-01\tdemo\t{state}\ttest\n")

    def test_follows_the_comments_switch(self):
        account = {**ACCOUNT, "projet": "demo"}
        self.switch("non")
        code, read, out = self.ask(account)
        self.assertEqual((code, read), (I.NOTHING_TO_READ, False))
        self.assertIn("comments switched off for project demo", out)
        self.switch("oui")
        self.assertEqual(self.ask(account), (0, False, ""))
        self.assertEqual(self.ask(account, flags=())[:2], (0, True))

    def test_one_account_left_is_enough(self):
        down, off = {**ACCOUNT, "hors_service": "banned"}, {**ACCOUNT, "id": "tt-off", "commentaires": "non"}
        self.assertEqual(self.ask(down, off)[0], I.NOTHING_TO_READ)
        self.assertEqual(self.ask(down, off, {**ACCOUNT, "id": "tt-on"})[:2], (0, False))

    def test_a_real_pass_with_nothing_to_read_is_still_a_success(self):
        self.assertEqual(self.ask({**ACCOUNT, "commentaires": "non"}, flags=())[:2], (0, False))


class GoneDrafts(Base):
    """A gone comment does not hide what the journal already says about its reply."""

    def test_attempted_stays_to_check_and_sent_is_only_marked(self):
        self.rows = {i: {"id": i, "statut": "disparu"} for i in ("tried", "done")}
        for state, ref in (("tente", "tried"), ("tente", "done"), ("envoye", "done")):
            S.log(f"tt-x|ttc|{ref}", "Thanks", state)
        self.valid = [draft(1, "tt-x|ttc|tried"), draft(2, "tt-x|ttc|done")]
        with mock.patch.object(S.I, "json_readings_since", lambda a, m: 2):
            code, out = self.run_main()
        self.assertIn("TO CHECK", out)
        self.assertEqual(([c[3] for c in self.calls if c[0] == "publie"], [c for c in self.calls if c[0] == "rejeter"], self.sent),
                         (["2"], [], []))

    def test_dry_run_announces_the_skip_and_rejects_nothing(self):
        self.rows = {"d": {"id": "d", "statut": "disparu"}}
        self.valid = [draft(1, "tt-x|ttc|d")]
        with mock.patch.object(S.I, "json_readings_since", lambda a, m: 2):
            code, out = self.run_main("--essai")
        self.assertIn("would be skipped and rejected", out)
        self.assertEqual((code, [c for c in self.calls if c[0] == "rejeter"], self.states()), (0, [], []))


if __name__ == "__main__":
    unittest.main()
