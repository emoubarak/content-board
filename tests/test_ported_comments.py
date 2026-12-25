"""Comment switches and Facebook/Instagram comment reading kept from the private scripts: fake Graph API, no network."""
import contextlib, io, json, os, subprocess, sys, tempfile, unittest
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import test_board  # noqa: E402  (sets the temporary instance and the demo content)

import accounts as C, comments_meta as CM, comments_youtube as Y, send_replies as S  # noqa: E402,E401

FB = {"id": "fb-x", "plateforme": "facebook", "identifiant": "Page X"}
IG = {"id": "ig-x", "plateforme": "instagram", "identifiant": "@page_x"}


class Switches(unittest.TestCase):
    """Comments switched off per account (comptes.tsv) or per project (projets-commentaires.tsv)."""

    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = folder.name
        os.makedirs(os.path.join(self.root, "comptes"))
        os.makedirs(os.path.join(self.root, "alpha"))
        with open(os.path.join(self.root, "alpha", "projet.json"), "w") as f:
            json.dump({"id": "alpha", "nom": "Alpha"}, f)
        with open(os.path.join(self.root, "comptes", "comptes.tsv"), "w", encoding="utf-8") as f:
            f.write("id\tplateforme\tidentifiant\tnom\talias\tprojet\tstatut\n"
                    "yt-a\tyoutube\t@a\tA\t\talpha\tactif\nyt-b\tyoutube\t@b\tB\t\tbeta\tactif\n")

    def ledger(self, *args):
        return subprocess.run([sys.executable, "-I", os.path.join(test_board.REPO, "board", "ledger.py"), *args],
                              capture_output=True, text=True, env=dict(os.environ, BOARD_ROOT=self.root))

    def run_ok(self, *args):
        r = self.ledger(*args)
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)

    def accounts(self):
        return {c["id"]: c for c in C.read_tsv(os.path.join(self.root, "comptes", "comptes.tsv"))}

    def cut(self):
        return [bool(C.cut_comments(c, self.root)) for c in self.accounts().values()]

    def test_account_switch(self):
        for value, expected in (("non", [True, False]), ("oui", [False, False])):
            self.run_ok("modifier", "yt-a", "--commentaires", value)
            self.assertEqual(self.cut(), expected)

    def test_project_switch_last_line_wins(self):
        for value, projects, expected in (("non", {"alpha"}, [True, False]), ("oui", set(), [False, False])):
            self.run_ok("projet-commentaires", "alpha", value, "--source", "test")
            self.assertEqual((C.projects_without_comments(self.root), self.cut()), (projects, expected))

    def test_unknown_project_is_refused(self):
        self.assertNotEqual(self.ledger("projet-commentaires", "nope", "non", "--source", "test").returncode, 0)

    def test_readers_skip_them(self):
        self.run_ok("modifier", "yt-a", "--commentaires", "non")
        with mock.patch.object(Y, "ROOT", self.root), contextlib.redirect_stdout(io.StringIO()) as out:
            kept = Y.without_cuts(list(self.accounts().values()))
        self.assertEqual([c["id"] for c in kept], ["yt-b"])
        self.assertIn("yt-a: skipped", out.getvalue())


def post(url, content, state, **more):
    return {"url": url, "contenu": content, "etat": state, **more}


FB_POSTS = [post("https://www.facebook.com/reel/111", "ep01", "programmée"), post("https://www.facebook.com/reel/111", "ep01", "publiée"),
            post("https://www.facebook.com/reel/222", "ep02", "programmée", date_pub="2999-01-01 10:00"),
            post("https://www.facebook.com/reel/333", "ep03", "programmée", date_pub="2020-01-01 10:00")]
IG_POSTS = [post("https://www.instagram.com/reel/AbC_123/", "ep01", "publiée"), post("", "ep02", "publiée")]


def comment(ident, author, text, clock, **more):
    who = {"from": {"name": author, "id": "PAGE" if author == "Page X" else author}} if author else {}
    return {"id": ident, "message": text, "created_time": f"2030-11-24T{clock}:00+0000", **who, **more}


# filter=stream: a flat list, replies name their parent
FB_COMMENTS = [comment("c1", "Alice", "Great video\n !", "21:05", like_count=2, comment_count=1),
               comment("c2", "Page X", "Thanks!", "21:10", parent={"id": "c1"}),
               comment("c3", "Bob", "Does it work too?", "22:00", comment_count=0),
               comment("c4", "Alice", "Thanks again", "21:30", parent={"id": "c1"}),
               comment("c5", "Page X", "Our own comment", "21:00")]


def ig_comment(ident, author, clock, **more):
    return {"id": ident, "username": author, "text": "text", "timestamp": f"2030-11-24T{clock}:00+0000", **more}


IG_COMMENTS = [ig_comment("i1", "alice", "21:05", replies={"data": [ig_comment("i2", "Page_X", "21:10"), ig_comment("i3", "alice", "21:20")]}),
               ig_comment("i4", "bob", "22:00")]


class MetaComments(unittest.TestCase):
    def read(self, account, posts, table):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        target = ("fb", "PAGE", "token") if account is FB else ("ig", "IGID", "token")

        def get(path, token, **params):
            if path not in table:
                raise RuntimeError(f"Meta 404: {path} unknown")
            return table[path](params) if callable(table[path]) else table[path]

        with mock.patch.object(CM.M, "target", lambda a: target), mock.patch.object(CM.M, "get", get), \
                mock.patch.object(CM.T, "account_posts", lambda a: posts):
            archive = CM.read_api(account)
        for name, value in (("posts", archive["posts"]), ("commentaires", archive["commentaires"]),
                            ("meta", {"moment": "2030-11-24 23:00", "proprio": archive["proprio"]})):
            with open(os.path.join(folder.name, name + ".json"), "w") as f:
                json.dump(value, f)
        return folder.name, archive

    def states(self, account, folder):
        return {r["id"]: r["statut"] for r in CM.analyze(account, folder)}

    def test_facebook_states(self):
        folder, archive = self.read(FB, FB_POSTS, {"111/comments": {"data": FB_COMMENTS}, "333/comments": {"data": []}})
        self.assertEqual([p["id"] for p in archive["posts"]], ["111", "333"])   # published once, or scheduled and due
        self.assertEqual(self.states(FB, folder), {"c1": "répondu", "c2": "de la chaîne", "c3": "à répondre", "c4": "à répondre",
                                                   "c5": "de la chaîne"})
        rows = {r["id"]: r for r in CM.analyze(FB, folder)}
        self.assertEqual((rows["c4"]["parent"], rows["c1"]["texte"]), ("c1", "Great video !"))
        self.assertEqual((rows["c1"]["video"], rows["c1"]["contenu"], rows["c1"]["date"]), ("111", "ep01", "2030-11-24 21:05"))

    def test_facebook_masked_visitor_and_our_masked_reply(self):
        data = [comment("v", "", "Question?", "21:00", comment_count=1), comment("r", "", "Answer", "21:05", parent={"id": "v"})]
        folder, _ = self.read(FB, FB_POSTS, {"111/comments": {"data": data}})
        first = CM.analyze(FB, folder)[0]
        self.assertEqual((first["auteur"], first["auteur_chaine"]), ("Facebook user", ""))
        with mock.patch.object(CM, "fb_sent", lambda: {"r"}):
            self.assertEqual(self.states(FB, folder), {"v": "répondu", "r": "de la chaîne"})

    def test_facebook_pagination(self):
        pages = {None: {"data": FB_COMMENTS[:2], "paging": {"cursors": {"after": "A"}, "next": "u"}}, "A": {"data": FB_COMMENTS[2:]}}
        _, archive = self.read(FB, FB_POSTS, {"111/comments": lambda p: pages[p.get("after")]})
        self.assertEqual(len(archive["commentaires"]["111"]), 5)

    def test_instagram_states(self):
        table = {"IGID": {"username": "page_x"}, "IGID/media": {"data": [{"id": "m9", "permalink": IG_POSTS[0]["url"]}]},
                 "m9/comments": {"data": IG_COMMENTS}}
        folder, archive = self.read(IG, IG_POSTS, table)
        self.assertEqual([(p["id"], p["media"]) for p in archive["posts"]], [("AbC_123", "m9")])   # the post without link is left out
        self.assertEqual(self.states(IG, folder), {"i1": "répondu", "i2": "de la chaîne", "i3": "à répondre", "i4": "à répondre"})
        self.assertEqual({r["id"]: r["parent"] for r in CM.analyze(IG, folder)}["i3"], "i1")

    def test_instagram_media_not_found(self):
        _, archive = self.read(IG, IG_POSTS, {"IGID": {"username": "page_x"}, "IGID/media": {"data": []}})
        self.assertIn("AbC_123", archive["erreurs"])

    def test_manual_state_survives_a_new_reading(self):
        folder, _ = self.read(FB, FB_POSTS, {"111/comments": {"data": FB_COMMENTS}})
        with tempfile.TemporaryDirectory() as t, mock.patch.object(Y, "FOLDER", t):
            Y.write("fb-x", [dict(r, statut="ignoré") if r["id"] == "c3" else r for r in CM.analyze(FB, folder)])
            rows, new = Y.merge_in("fb-x", CM.analyze(FB, folder))
        self.assertEqual((new, {r["id"]: r["statut"] for r in rows}["c3"]), (0, "ignoré"))


class MetaSend(unittest.TestCase):
    def test_no_confirmation_is_a_failure(self):
        with mock.patch.object(S.M, "target", lambda a: ("fb", "PAGE", "token")), mock.patch.object(S.M, "post", lambda *a, **k: {}), \
                mock.patch.object(S, "comment_row", lambda a, i: {"id": "c3"}), self.assertRaises(RuntimeError):
            S.send_meta(FB, "c3", "x")


if __name__ == "__main__":
    unittest.main()
