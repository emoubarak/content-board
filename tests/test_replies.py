"""Reply drafting: sorting, exits, guards, usage limit, engine, duplicates and keywords. Synthetic data, no network."""
import io
import json
import os
import sys
import tempfile
import time
import unittest
from contextlib import redirect_stdout
from unittest import mock

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "board"))

with mock.patch.dict(os.environ, {"BOARD_HOME": tempfile.mkdtemp(), "BOARD_ROOT": os.environ.get("BOARD_ROOT") or tempfile.mkdtemp()}):
    import embeddings as E
    import model_engine as M
    import replies as R
    import reply_context as X

# A stand-in for a command line agent: logs each call, answers sorting, drafting and shortening.
FAKE = r'''#!/usr/bin/env python3
import json, os, sys
if sys.argv[1:] == ["--probe"]:
    print(os.environ.get("FAKE_PROBE", "big")); sys.exit(0)
request = sys.argv[-1]
head, data = request.split("\n\n", 1)
data = json.loads(data)
sorting = '"relevant"' in head
with open(os.environ["FAKE_CALLS"], "a") as f:
    f.write(json.dumps({"sort": sorting, "argv": sys.argv[1:-1], "refs": [x["ref"] for x in data],
                        "exits": [x["ref"] for x in data if x.get("exit")]}) + "\n")
mode = os.environ.get("FAKE_MODE", "")
if mode == "limit":
    print("[fake.py] usage-limit " + json.dumps({"libelle": "5-hour limit", "reprise": 2e9, "heure": "21:55"}), file=sys.stderr); sys.exit(4)
if mode == "unknown" or (mode == "sort-down" and sorting):
    print("boom", file=sys.stderr); sys.exit(2)
print("[fake.py] small", file=sys.stderr)
if sorting:
    verdicts = json.loads(os.environ["FAKE_VERDICTS"])
    print(json.dumps({"elements": [dict(verdicts[x["ref"]], ref=x["ref"]) for x in data if x["ref"] in verdicts]}))
else:
    text = os.environ.get("FAKE_TEXT") or "Thanks for sharing. The test is in bio."
    print("```json\n" + json.dumps({"replies": [{"ref": x["ref"], "reply": True, "category": "testimony", "language": "en", "text": text,
                                                 "why": "w", "track": "test"} for x in data]}) + "\n```")
'''


def item(n, text="He has done this to me for ten years.", likes=0, video="v1", author=None, **kw):
    x = {"ref": f"a|ttc|{n}", "type": "comment", "auteur": author or f"@p{n}", "texte": text, "video": "",
         "_ligne": {"id": str(n), "video": video, "likes": str(likes), "reponses": "0", "date": "2026-01-01 08:00"}}
    x.update(kw)
    return x


def v(type_="testimony", relevant=True, exit_name="test", violence=False):
    return R.verdict({"relevant": relevant, "type": type_, "exit": exit_name, "violence": violence, "subject": "other", "reason": "r"})


SORTED = {"tri": "x", "brouillons_max": 3, "redirections_part": 0.25, "sorties": ["test", "book", "story"], "ou_lien": "in bio",
          "personnage": "the narrator"}
BASE = {"limite": 150, "limite_messages": 600, "voix": "Voice.", "regles": [], "regles_messages": [], "langue_recherche": "en",
        "liens_permis": [], "contexte_texte": "", "age_max_jours": 7, "age_max_jours_mots_cles": 14}


class Verdicts(unittest.TestCase):
    def test_no_exit_under_violence_or_help(self):
        self.assertEqual(v(violence=True)["exit"], "")
        self.assertEqual(v(type_="help")["exit"], "")
        self.assertEqual(v(exit_name="none")["exit"], "")

    def test_doubt_is_safe(self):
        base = {"relevant": True, "type": "testimony", "exit": "story"}
        for violence in ("true", None):
            self.assertEqual(R.verdict(dict(base, violence=violence))["exit"], "")
        self.assertEqual(R.verdict(base)["exit"], "")
        self.assertEqual(R.verdict(dict(base, violence=False))["exit"], "story")

    def test_type_that_is_not_a_string(self):
        for value in (["help"], {"a": 1}, None, 3):
            self.assertEqual(R.verdict({"type": value, "violence": False})["type"], "other")

    def test_unknown_values_and_other_spellings(self):
        x = R.verdict({"relevant": "maybe", "type": "thing", "subject": "x", "exit": "link", "violence": False})
        self.assertEqual((x["relevant"], x["type"], x["label"], x["subject"], x["exit"]), (False, "other", "other", "other", ""))
        x = R.verdict({"pertinent": "oui", "type": "temoignage", "fond": "true", "violence": False})
        self.assertEqual((x["relevant"], x["type"], x["label"], x["substance"]), (True, "testimony", "temoignage", True))


class Selection(unittest.TestCase):
    def test_priority_and_cap(self):
        items = [item(1), item(2, likes=2), item(3, likes=10), item(4), item(5, likes=5), item(6), item(7), item(8)]
        items[7]["ref"] = "a|ttm|conv"   # private message: outside sorting
        verdicts = {"a|ttc|1": v("question"), "a|ttc|2": v(), "a|ttc|3": v("discussion"), "a|ttc|4": v("help"), "a|ttc|5": v(),
                    "a|ttc|6": v("emoji", relevant=False)}
        chosen, aside, postponed = R.select(dict(SORTED, redirections_part=0, priorites=["aide", "temoignage", "question"]), items, verdicts, [])
        self.assertEqual([x["ref"] for x in chosen], ["a|ttm|conv", "a|ttc|4", "a|ttc|5", "a|ttc|2"])
        self.assertEqual([x["ref"] for x, _ in aside], ["a|ttc|6"])
        self.assertEqual([x["ref"] for x in postponed], ["a|ttc|1", "a|ttc|3"])

    def test_criteria_and_share_per_video(self):
        items = [item(n, video="v1") for n in range(1, 5)] + [item(5, video="v2"), item(6, video="v1"),
                                                              item(7, video="v1", fil={"commentaire": "c", "notre_reponse": "r"}), item(8)]
        verdicts = {f"a|ttc|{n}": v("question") for n in range(1, 6)}
        verdicts["a|ttc|1"] = dict(v(), substance=True)
        verdicts["a|ttc|6"], verdicts["a|ttc|7"], verdicts["a|ttc|8"] = v("help"), v("discussion"), v("disagreement")
        chosen, aside, postponed = R.select(dict(SORTED, selection="criteres", part_video=0.10, redirections_part=0), items, verdicts, [], 4,
                                            {"v1": [20, 1], "v2": [3, 0]})
        self.assertEqual(sorted(x["ref"] for x in chosen), ["a|ttc|1", "a|ttc|5", "a|ttc|6", "a|ttc|7"])
        self.assertEqual(sorted(x["ref"] for x, w in aside if w.get("share_reached")), ["a|ttc|2", "a|ttc|3", "a|ttc|4"])
        self.assertEqual(sorted(x["ref"] for x, w in aside if not w.get("share_reached")), ["a|ttc|8"])
        self.assertEqual(postponed, [])

    def test_liked_threshold(self):
        with tempfile.TemporaryDirectory() as d, mock.patch.object(R.Y, "FOLDER", d):
            day = time.strftime("%Y-%m-%d")
            rows = ["id\tparent\tlikes\tstatut\tdate"] + [f"{n}\t\t{n}\tà répondre\t{day}" for n in range(20)]
            rows += [f"x\t\t500\tde la chaîne\t{day}", f"y\t1\t500\tà répondre\t{day}", "z\t\t500\tà répondre\t2020-01-01"]
            with open(os.path.join(d, "c.tsv"), "w") as f:
                f.write("\n".join(rows) + "\n")
            self.assertEqual(R.liked_threshold("c"), 18)
            self.assertEqual(R.liked_threshold("none"), 2)


class Exits(unittest.TestCase):
    def grant(self, chosen, log=(), **r):
        R.grant_exits(dict(SORTED, **r), chosen, list(log))
        return [x["ref"] for x, _ in chosen if x.get("sortie")]

    def test_quota_post_and_person(self):
        chosen = [(item(n, video=f"v{n}"), v()) for n in range(4)]
        self.assertEqual(self.grant(chosen), ["a|ttc|0"])
        self.assertEqual(chosen[0][0]["sortie"], {"sortie": "test", "sujet": "other", "ou": "in bio", "qui": "the narrator"})
        self.assertEqual(self.grant([(item(n, video=f"v{n}"), v()) for n in range(3)]), [])
        self.assertEqual(self.grant([(item(n, video="v3"), v()) for n in range(8)]), ["a|ttc|0", "a|ttc|2"])
        log = [{"le": time.time() - 600, "post": "v8", "auteur": "@p1", "sortie": "test"}] + \
              [{"le": time.time() - 3600 * k, "post": "v0", "auteur": f"@j{k}", "sortie": ""} for k in range(2, 12)]
        self.assertEqual(self.grant([(item(1, video="v2"), v())], log), [])
        log[0]["auteur"] = "Facebook user"
        self.assertEqual(self.grant([(item(1, video="v2", author="Facebook user"), v())], log), ["a|ttc|1"])
        self.assertEqual(self.grant([(item(n, video=f"v{n}"), v(violence=True)) for n in range(4)]), [])
        self.assertEqual(self.grant([(item(n, video=f"v{n}"), v()) for n in range(4)], sorties=[]), [])

    def test_ungranted_exit_removed(self):
        self.assertEqual(R.without_exit("That was heavy. The test is in bio 👇"), "That was heavy.")
        self.assertEqual(R.without_exit("You stood up 😏 You can tell your story, the link is in bio."), "You stood up 😏")
        self.assertEqual(R.without_exit("Courage. There is a test for that. Link in bio 👇"), "Courage.")
        help_line = "You are not alone. Please reach out, the numbers are on the website (link in bio)."
        self.assertEqual(R.without_exit(help_line), help_line)

    def test_price_and_help_number(self):
        self.assertEqual(R.without_price("Courage. The full test is $7.90."), "Courage.")
        quoted = "Paying $100,000 for his treatment is brutal."
        self.assertEqual(R.without_price(quoted), quoted)
        self.assertEqual(R.without_help_number("I hear you. Call or text 988, they are there."), "I hear you.")
        url = "The test is here: https://example.org/a?src=dm"
        self.assertEqual(R.without_help_number(url), url)

    def test_no_question_under_a_testimony(self):
        self.assertEqual(R.guard_testimony("That is a lot. What did it feel like?", {"category": "testimony"}), "That is a lot.")
        kept = "Two suppliers match. What quantity?"
        self.assertEqual(R.guard_testimony(kept, {"category": "keyword"}), kept)
        self.assertEqual(R.guard_testimony("Fine. Who is it?", {"category": "question", "track": "test"}, {"trame": True}), "Fine.")

    def test_links_and_allowed_list(self):
        self.assertEqual(R.without_links("See (https://x.com/a) for Next.js, ok"), ("See for Next.js, ok", ["https://x.com/a"]))
        self.assertEqual(R.off_list("go to sub.example.org or wa.me/15550001111", ["example.org", "wa.me/15550001111"]), [])
        self.assertEqual(R.off_list("go to evil.com or +1 555 999 8888", ["example.org"]), ["evil.com", "+1 555 999 8888"])


class Keywords(unittest.TestCase):
    def test_keyword(self):
        self.assertEqual(X.keyword("Marché du jean", {"marche"}), "marche")
        self.assertEqual(X.keyword("nice project", {"visa"}), "")
        self.assertEqual(X.keyword("Check list", set(), ["CHECKLIST"]), "checklist")
        self.assertEqual(X.calls("Comment FACTORY or VISA below."), [("Comment FACTORY or VISA below.", "FACTORY"), ("Comment FACTORY or VISA below.", "VISA")])
        self.assertEqual(X.unknown_names("Try Southern Maple Garment", ["Northern Maple Garment"]), ["Try Southern Maple Garment"])


AXES = {"a": [1.0, 0.0], "a2": [0.99, 0.1], "b": [0.0, 1.0]}


class Embeddings(unittest.TestCase):
    def setUp(self):
        self.calls = []

        def call(texts):
            self.calls.append(list(texts))
            return [E._normalize(AXES[t.split()[0]]) for t in texts]
        d = tempfile.mkdtemp()
        for p in (mock.patch.object(E, "URL", "http://test.invalid"), mock.patch.object(E, "CACHE", os.path.join(d, "v.sqlite")),
                  mock.patch.object(E, "_base", {}), mock.patch.object(E, "_state", {"down": False}), mock.patch.object(E, "_call", call)):
            p.start()
            self.addCleanup(p.stop)

    def test_cache_and_duplicates(self):
        E.vectors(["a one", "b one", "a one"])
        E._base.clear()
        E.vectors(["b one", "a one"])
        self.assertEqual(self.calls, [["a one", "b one"]])
        x = {"auteur": "ana", "texte": "a long enough sentence here"}
        self.assertEqual(R.near_duplicate(x, {}, {"ana": [("a2 other long enough sentence", "r1")]}), ("copy", "r1"))
        self.assertEqual(R.near_duplicate(x, {"ana": ["a2 one long enough sentence"]}, {}), ("sent", None))
        self.assertIsNone(R.near_duplicate(x, {}, {"ana": [("b quite another meaning here", "r")]}))
        self.assertIsNone(R.near_duplicate(x, {}, {"bob": [("a long enough sentence here", "r")]}))

    def test_down_or_not_configured(self):
        with mock.patch.object(E, "_call", side_effect=OSError("refused")), mock.patch("sys.stderr"):
            self.assertIsNone(E.vectors(["a one"]))
            self.assertFalse(E.available())
        with mock.patch.object(E, "URL", ""):
            self.assertIsNone(E.vectors(["a two"]))
        self.assertEqual(self.calls, [])


class Edges(unittest.TestCase):
    def test_grouping_does_not_chain(self):
        vs = [[1.0, 0.0], [0.8, 0.6], [0.0, 1.0], None]
        self.assertEqual(E.group(vs, 0.75), [[0, 1], [2], [3]])
        self.assertEqual(E.group(vs, 0.9), [[0], [1], [2], [3]])

    def test_no_call_without_something_to_compare(self):
        with mock.patch.object(E, "_call", side_effect=AssertionError), mock.patch.object(E, "URL", "http://test.invalid"):
            self.assertEqual(E.vectors(["", "   "]), [None, None])
            sentence = "a long enough sentence here"
            for author, text, sent in (("Facebook user", sentence, {"Facebook user": [sentence]}), ("ana", "a \U0001F44D", {"ana": ["a \U0001F4AF"]}),
                                       ("ana", sentence, {"bob": [sentence]})):
                self.assertIsNone(R.near_duplicate({"auteur": author, "texte": text}, sent, {}))

    def test_no_second_try_after_an_outage(self):
        with tempfile.TemporaryDirectory() as d, mock.patch.object(E, "URL", "http://test.invalid"), \
                mock.patch.object(E, "CACHE", os.path.join(d, "v.sqlite")), mock.patch.object(E, "_base", {}), \
                mock.patch.object(E, "_state", {"down": True}), mock.patch.object(E, "_call") as call:
            self.assertIsNone(E.vectors(["b two"]))
        call.assert_not_called()

    def test_keyword_is_a_whole_word_in_a_short_comment(self):
        self.assertEqual(X.keyword("Marcher", {"marche"}), "")
        self.assertEqual(X.keyword("Marcher", set(), ["MARCH\u00c9"]), "")
        self.assertEqual(X.keyword("march\u00e9 " + "word " * 12, set(), ["MARCH\u00c9"]), "")
        self.assertFalse(X.is_keyword("and about the march\u00e9 of fakes", {"marche"}))
        self.assertTrue(X.is_keyword("and about the march\u00e9 of fakes", set(), ["MARCH\u00c9"]))

    def test_no_cap_and_keyword_outside_sorting(self):
        items = [item(n) for n in range(8)]
        chosen, _, postponed = R.select(dict(SORTED, brouillons_max=0), items, {x["ref"]: v() for x in items}, [])
        self.assertEqual((len(chosen), postponed), (8, []))
        asked = item(1, mot_cle="VISA")
        self.assertEqual(R.select(SORTED, [asked], {}, [])[0], [asked])

    def test_help_number_before_a_period(self):
        self.assertEqual(R.without_help_number("You are not alone. Call 911."), "You are not alone.")
        kept = "After 39 years, 911,5 km further."
        self.assertEqual(R.without_help_number(kept), kept)


class Engine(unittest.TestCase):
    def env(self, **values):
        clean = {k: "" for k in os.environ if k.startswith("BOARD_ENGINE")}
        p = mock.patch.dict(os.environ, dict(clean, **values))
        p.start()
        self.addCleanup(p.stop)

    def test_no_default(self):
        self.env()
        with mock.patch.object(M.config, "ENGINE", {}):
            self.assertEqual(M.settings(), {})
            with self.assertRaises(RuntimeError):
                M.run("s", "p", "draft")

    def test_stdin_and_config_table(self):
        self.env()
        with mock.patch.object(M.config, "ENGINE", {"type": "command", "command": ["cat"]}):
            self.assertEqual(M.run("rules", "question", "draft").stdout, "rules\n\nquestion")

    def test_local_command_by_probe(self):
        self.env(BOARD_ENGINE="echo far {prompt}", BOARD_ENGINE_LOCAL="echo near {prompt}", BOARD_ENGINE_PROBE="echo small",
                 BOARD_ENGINE_LOCAL_SORT="small,big", BOARD_ENGINE_LOCAL_DRAFT="big")
        self.assertEqual(M.run("s", "p", "sort").stdout, "near s\n\np\n")
        self.assertEqual(M.run("s", "p", "draft").stdout, "far s\n\np\n")

    def test_endpoint(self):
        self.env(BOARD_ENGINE_URL="http://test.invalid/v1", BOARD_ENGINE_MODEL="m")
        answer = io.BytesIO(json.dumps({"choices": [{"message": {"content": "```json\n{\"a\": 1}\n```"}}]}).encode())
        with mock.patch("urllib.request.urlopen", return_value=answer):
            p = M.run("s", "p", "draft")
        self.assertEqual((M.parse_json(p.stdout), p.by, p.tag), ({"a": 1}, "m", "endpoint"))
        with mock.patch("urllib.request.urlopen", side_effect=M.urllib.error.HTTPError("u", 429, "slow", {}, None)):
            p = M.run("s", "p", "draft")
        with self.assertRaises(M.UsageLimit):
            M.check_limit(p)


class Board(unittest.TestCase):
    """A temporary content folder."""

    def setUp(self):
        self.root = tempfile.mkdtemp()
        comments, messages = os.path.join(self.root, "comptes", "commentaires"), os.path.join(self.root, "comptes", "messages")
        os.makedirs(comments)
        os.makedirs(messages)
        for p in (mock.patch.object(R, "ROOT", self.root), mock.patch.object(R.Y, "FOLDER", comments),
                  mock.patch.object(R.I, "MESSAGES", messages), mock.patch.object(X, "ROOT", self.root),
                  mock.patch.object(X, "RAW", os.path.join(self.root, "comptes", "releves-bruts")),
                  mock.patch.object(X, "_captions", {}), mock.patch.object(X, "_covers", {}),
                  mock.patch.object(R.Y, "REPLIES", ""), mock.patch.object(E, "URL", "")):
            p.start()
            self.addCleanup(p.stop)
        self.write("comptes/comptes.tsv", "id\tplateforme\tidentifiant\tprojet\na\ttiktok\t@a\tp\n")

    def write(self, name, text):
        os.makedirs(os.path.dirname(os.path.join(self.root, name)), exist_ok=True)
        with open(os.path.join(self.root, name), "w", encoding="utf-8") as f:
            f.write(text)

    def rows(self, path, cols, *rows):
        self.write(path, "\n".join(["\t".join(cols)] + ["\t".join(str(r.get(c, "")) for c in cols) for r in rows]) + "\n")

    def test_settings_in_both_languages(self):
        self.write("comptes/reponses.toml", '[defaut]\nlimite = 150\nregles = ["one"]\n[tris.s]\nselection = "criteres"\ncriteres = ["c"]\n'
                                            '[comptes.a]\ntri = "s"\nrules = ["two"]\nvoice = "V"\nmax_age_days = 3\n')
        r = R.settings("a")
        self.assertEqual((r["regles"], r["voix"], r["age_max_jours"], r["selection"], r["age_max_jours_mots_cles"]),
                         (["one", "two"], "V", 3, "criteres", 14))
        self.assertIs(R.reglages, R.settings)

    def stopped_and_pending(self, pending=(), stopped=()):
        for p in (mock.patch.object(R.Y, "pending_drafts", lambda: [{"ref": r} for r in pending]),
                  mock.patch.object(R.Y, "stopped_tracking", lambda a: {"fils": set(stopped), "conversations": set()})):
            p.start()
            self.addCleanup(p.stop)

    def test_pending_draft_and_stopped_thread(self):
        """A comment back to "to answer" while its draft still waits takes its state back, with no second draft."""
        self.stopped_and_pending(pending=["a|ttc|back"], stopped=["quiet"])
        row = {"date": time.strftime("%Y-%m-%d %H:%M"), "statut": "à répondre"}
        self.rows("comptes/commentaires/a.tsv", ["id", "parent", "auteur", "date", "statut", "texte"],
                  dict(row, id="back", auteur="@b", texte="one"), dict(row, id="quiet", auteur="@q", texte="two"),
                  dict(row, id="ok", auteur="@o", texte="three"))
        handled = {}
        items = R.to_handle({"id": "a", "plateforme": "tiktok"}, dict(BASE, mots_cles=[]), handled)
        self.assertEqual([x["ref"] for x in items], ["a|ttc|ok"])
        self.assertEqual(handled, {"a|ttc|back": "réponse proposée", "a|ttc|quiet": "ignoré"})

    def test_facebook_and_instagram_refs_links_and_urls(self):
        row = {"id": "c3", "video": "111", "auteur": "Bob", "date": time.strftime("%Y-%m-%d %H:%M"), "statut": "à répondre", "texte": "Hi there"}
        self.rows("comptes/commentaires/a.tsv", list(row), row)
        for platform, kind, address in (("facebook", "fbc", "https://www.facebook.com/reel/111?comment_id=c3"),
                                        ("instagram", "igc", "https://www.instagram.com/reel/111/")):
            account = {"id": "a", "plateforme": platform}
            items = R.to_handle(account, dict(BASE, mots_cles=[]), {})
            self.assertEqual((items[0]["ref"], R.link(account, items[0])), (f"a|{kind}|c3", address))
        for kind in ("fbc", "igc", "ttc"):
            self.assertEqual(R.sent_length({"ref": f"x|{kind}|1"}, "Here: https://example.org/a ok", BASE)[0], len("Here: ok"))

    def test_shared_post_by_cover_and_prepared_reply(self):
        caption = "Five questions before you pay. Comment CHECKLIST and get it."
        cover = "0123456789abcdef0123456789abcdef"
        in_message = f'url("https://h/tos/{cover}~tplv-photo.jpeg?x=1")'
        in_api = f"https://h/tos/{cover}~tplv-cover:640:0:q70.webp?y=2"
        self.assertEqual((X.cover_key(in_message), X.cover_key(in_api), X.cover_key("")), (cover, cover, ""))
        body = json.dumps({"comments": [{"item": {"desc": "another post", "coverUrl": ["https://h/t/abcdefabcdefabcdef12~x.webp"]}}]})
        self.write("comptes/releves-bruts/a/2026-01-01-x/studio.jsonl", json.dumps({"url": "u", "body": body}) + "\n")
        self.write("comptes/releves-bruts/a/2026-01-01-api-x/videos.json", json.dumps([{"id": "1", "title": caption, "cover_image_url": in_api}]))
        self.assertEqual(X.post_by_cover("a", cover), caption)
        self.assertEqual(X.post_by_cover("a", "abcdefabcdefabcdef12"), "another post")
        self.assertEqual(X.post_by_cover("a", "unknown000000000000"), "")
        self.write("sheet.md", "# Replies\n\n## No office needed\n\nWord: **ADDRESS**\n\n```\nText a\n```\n\n"
                               "## Five questions before you pay\n\nMot : **CHECKLIST**\n\n```\nHere it is.\nTell me more.\n```\n")
        prepared = X.prepared_replies(["sheet.md", "missing.md"])
        self.assertEqual([w for _, w, _ in prepared], ["ADDRESS", "CHECKLIST"])
        self.assertEqual(X.prepared_reply(prepared, "checklist", caption), "Here it is. Tell me more.")
        self.assertEqual(X.prepared_reply(prepared, "VISA"), "")

    def test_items_to_handle(self):
        now = time.strftime("%Y-%m-%d %H:%M")
        cols = ["id", "parent", "video", "contenu", "auteur", "date", "likes", "reponses", "statut", "texte"]
        row = {"date": now, "statut": "à répondre", "video": "v"}
        self.rows("comptes/commentaires/a.tsv", cols,
                  dict(row, id="ok", auteur="@u", texte="Nice one"), dict(row, id="gone", auteur="@g", texte="x", statut="disparu"),
                  dict(row, id="orphan", parent="gone", auteur="@o", texte="y"),
                  dict(row, id="sent", auteur="@s", texte="Same words", statut="réponse envoyée"),
                  dict(row, id="again", auteur="@s", texte="Same words"))
        self.write("comptes/releves-bruts/a/2026-01-01-api-x/videos.json",
                   json.dumps([{"id": "1", "title": "Comment CHECKLIST and get it", "cover_image_url": "https://h/p/abcdefabcdefabcdef~x.jpg"}]))
        self.rows("comptes/messages/a.tsv", ["conversation", "apercu", "heure", "statut", "change_le"],
                  {"conversation": "Bob", "statut": "à lire", "change_le": now}, {"conversation": "Ann", "statut": "à lire", "change_le": now})
        self.write("comptes/messages/a.fils.json", json.dumps({
            "Bob": {"lu_le": now, "messages": [{"qui": "eux", "date": now, "type": "texte", "texte": "Checklist, please."},
                                               {"qui": "eux", "date": now, "type": "video", "texte": "@z", "couverture": "abcdefabcdefabcdef"}]},
            "Ann": {"lu_le": now, "messages": [{"qui": "nous", "date": now, "type": "texte", "texte": "hello"}]}}))
        handled = {}
        items = R.to_handle({"id": "a", "identifiant": "@a", "plateforme": "tiktok"}, dict(BASE, mots_cles=[], messages=True,
                            age_max_jours_messages=7), handled)
        self.assertEqual([x["ref"] for x in items], ["a|ttc|ok", "a|ttm|Bob"])
        self.assertEqual((items[1]["mot_cle"], items[1]["post_partage"]), ("CHECKLIST", "Comment CHECKLIST and get it"))
        self.assertEqual((handled["a|ttc|again"], handled["a|ttm|Ann"]), ("ignoré", "répondu"))
        self.assertEqual(R.wire(items[1])["keyword"], "CHECKLIST")


class Run(unittest.TestCase):
    """A whole run with a stand-in engine; registries and the item list are stubbed."""

    def run_board(self, items, reglages, verdicts=None, mode="", dry=False, accounts=("a",), text=""):
        d = tempfile.mkdtemp()
        fake = os.path.join(d, "fake.py")
        with open(fake, "w") as f:
            f.write(FAKE)
        os.chmod(fake, 0o755)
        env = {"FAKE_CALLS": os.path.join(d, "calls.jsonl"), "FAKE_MODE": mode, "FAKE_VERDICTS": json.dumps(verdicts or {}), "FAKE_TEXT": text,
               "BOARD_ENGINE": f"{fake} -s {{system}} {{prompt}}", "BOARD_ENGINE_LOCAL": "", "BOARD_REPLY_TEXTS": "",
               "ROUTINES_PASSAGE": "" if dry else d}
        updates = []
        register = mock.Mock(accounts_list=[{"id": i, "identifiant": "@" + i, "plateforme": "tiktok"} for i in accounts])
        with mock.patch.dict(os.environ, env), mock.patch.object(R.C, "Register", lambda *a: register), \
                mock.patch.object(R.Y, "file_path", lambda c: fake), mock.patch.object(R, "settings", lambda c: dict(reglages)), \
                mock.patch.object(R, "to_handle", lambda c, r, t: [dict(x, ref=x["ref"].replace("a|", c["id"] + "|")) for x in items]), \
                mock.patch.object(R, "update_registries", lambda c, t: updates.append(dict(t))), \
                mock.patch.object(R, "EXIT_LOG", os.path.join(d, "sorties.jsonl")), redirect_stdout(io.StringIO()) as out:
            with self.assertRaises(SystemExit) as e:
                R.main([])

        def read(name, default):
            path = os.path.join(d, name)
            if not os.path.exists(path):
                return default
            with open(path) as f:
                return json.load(f) if name.endswith(".json") else [json.loads(x) for x in f]
        return {"code": e.exception.code, "out": out.getvalue(), "updates": updates, "drafts": read("brouillons.json", []),
                "bilan": read("bilan.json", {}), "calls": read("calls.jsonl", []), "log": read("sorties.jsonl", [])}

    def test_sorted_account(self):
        items = [item(n, video=f"v{n}") for n in range(8)]
        verdicts = {f"a|ttc|{n}": {"relevant": n >= 2, "type": "testimony" if n >= 2 else "emoji", "exit": "test", "violence": False} for n in range(7)}
        res = self.run_board(items, dict(BASE, **dict(SORTED, brouillons_max=4)), verdicts)
        self.assertEqual(res["code"], 0)
        sort, drafting = res["calls"]
        self.assertEqual((sort["sort"], len(sort["refs"]), len(drafting["refs"]), len(drafting["exits"])), (True, 8, 4, 1))
        handled = res["updates"][-1]
        self.assertEqual(sorted(k for k, s in handled.items() if s == "ignoré"), ["a|ttc|0", "a|ttc|1"])
        self.assertEqual(len(handled), 6)
        self.assertEqual(sorted({b["texte"] for b in res["drafts"]}), ["Thanks for sharing.", "Thanks for sharing. The test is in bio."])
        self.assertEqual([e["sortie"] for e in res["log"]].count("test"), 1)
        self.assertIn("Written by small (fake.py).", res["drafts"][0]["contexte"])
        self.assertEqual(res["drafts"][0]["limite"], 150)

    def test_sorting_down(self):
        message = item(9)
        message["ref"] = "a|ttm|conv"
        res = self.run_board([item(1), message], dict(BASE, **SORTED), mode="sort-down")
        self.assertEqual([b["ref"] for b in res["drafts"]], ["a|ttm|conv"])
        self.assertIn("relevance sorting failed", res["out"])
        self.assertTrue(all("a|ttc|1" not in u for u in res["updates"]))

    def test_exit_granted_but_not_written_is_not_counted(self):
        items = [item(n, video=f"v{n}") for n in range(4)]
        verdicts = {x["ref"]: {"relevant": True, "type": "testimony", "exit": "test", "violence": False} for x in items}
        res = self.run_board(items, dict(BASE, **SORTED), verdicts, text="Thank you for sharing it, truly.")
        self.assertEqual([e["sortie"] for e in res["log"]], [""] * len(res["drafts"]))
        self.assertTrue(res["drafts"])
        self.assertTrue(all("Exit offered" not in d["contexte"] for d in res["drafts"]))

    def test_reply_emptied_by_the_filters_is_set_aside(self):
        verdicts = {"a|ttc|1": {"relevant": True, "type": "testimony", "exit": "", "violence": False}}
        res = self.run_board([item(1)], dict(BASE, **SORTED), verdicts, text="The test is in bio \U0001F447")
        self.assertEqual((res["drafts"], res["updates"][-1].get("a|ttc|1")), ([], "ignoré"))
        self.assertIn("reduced to nothing without its exit", res["out"])

    def test_account_without_sorting_keeps_the_text(self):
        res = self.run_board([item(n, video=f"v{n}") for n in range(3)], BASE)
        self.assertEqual([c["sort"] for c in res["calls"]], [False])
        self.assertEqual([d["texte"] for d in res["drafts"]], ["Thanks for sharing. The test is in bio."] * 3)

    def test_usage_limit(self):
        res = self.run_board([item(1), item(2)], BASE, mode="limit", accounts=("a", "b"))
        self.assertEqual(res["code"], R.LIMIT_CODE)
        self.assertEqual(res["bilan"]["usage_limit"]["libelle"], "5-hour limit")
        self.assertEqual((res["drafts"], len(res["calls"])), ([], 1))
        self.assertIn("left for the next run", res["out"])
        self.assertIn("b: not processed (Model usage limit)", res["out"])

    def test_other_failure_is_a_failure(self):
        res = self.run_board([item(1)], BASE, mode="unknown")
        self.assertEqual((res["code"], res["bilan"]), (1, {}))
        self.assertIn("drafting failed", res["out"])

    def test_comments_switched_off(self):
        with mock.patch.object(R.C, "cut_comments", lambda *a: "comments switched off for this account"):
            res = self.run_board([item(1)], BASE)
        self.assertEqual((res["calls"], res["drafts"]), ([], []))
        self.assertIn("a: skipped (comments switched off", res["out"])

    def test_sorting_asks_again_after_an_unreadable_answer(self):
        answers = [M.Result(0, "no json here"), M.Result(0, '{"elements": []}')]
        with mock.patch.object(M, "run", side_effect=answers) as run:
            self.assertEqual(R.ask_json("s", "r", "sort", 10, attempts=2).stdout, '{"elements": []}')
        self.assertEqual(run.call_count, 2)

    def test_dry_run_writes_nothing(self):
        res = self.run_board([item(1)], BASE, dry=True)
        self.assertEqual((res["updates"], res["drafts"], res["log"]), ([], [], []))
        self.assertIn("outside Routines", res["out"])

    def test_too_long_is_shortened_then_flagged(self):
        res = self.run_board([item(1)], dict(BASE, limite=20), text="A reply that is clearly far too long for it")
        self.assertEqual(len(res["calls"]), 3)   # one draft, two attempts to shorten
        self.assertIn("too long", res["drafts"][0]["titre"])


if __name__ == "__main__":
    unittest.main()
