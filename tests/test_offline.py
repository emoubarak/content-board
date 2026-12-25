"""Accounts taken down (probe, marking by hand, bio-link guard) and the Meta token helper."""
import contextlib, io, json, os, sys, tempfile, unittest
from datetime import datetime
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import test_board  # noqa: E402,F401

import accounts, collect, meta_probe, meta_tokens, offline, posting, publish_meta  # noqa: E402,E401

ACCOUNT = {"id": "ig-x", "identifiant": "@brand", "statut": "actif"}


def missing(code=100, sub=33):
    e = RuntimeError("Meta 400: x")
    e.code, e.sous_code = code, sub
    return e


class FakeMeta:
    KEYS = {"ig-x": ("ig", "BRAND")}

    def __init__(self, page, ig):
        self.page, self.ig, self.written = page, ig, {}

    def read_env(self):
        return {"META_FB_BRAND_ID": "P", "META_FB_BRAND_TOKEN": "t", "META_IG_BRAND_ID": "1"}

    def write_env(self, values):
        self.written.update(values)

    def target(self, _c):
        return "ig", "1", "t"

    def get(self, path, _token, **_k):
        r = self.page if path == "P" else self.ig
        if isinstance(r, Exception):
            raise r
        return r


LINKED = {"name": "B", "instagram_business_account": {"id": "2"}}


class Probe(unittest.TestCase):
    def test_two_signals(self):
        for page, ig, expected in (({"name": "B"}, missing(), "hors"), (LINKED, {"username": "brand"}, "ok"),
                                   (LINKED, missing(), "inconnu"), ({"name": "B"}, missing(1, None), "inconnu"),
                                   (OSError(), missing(), "inconnu"), ({"name": "B"}, {"username": "brand"}, "bloque"),
                                   (LINKED, {"username": "other"}, "bloque")):
            self.assertEqual(meta_probe.probe(ACCOUNT, FakeMeta(page, ig))[0], expected)

    def test_down_then_back_with_one_ticket(self):
        with tempfile.TemporaryDirectory() as root:
            os.mkdir(os.path.join(root, "comptes"))
            path = os.path.join(root, "comptes", "hors-service.json")
            register = mock.Mock(accounts_list=[dict(ACCOUNT)])

            def go(meta):
                with mock.patch.object(offline, "file_path", lambda *a: path), mock.patch("accounts.Register", return_value=register), \
                        mock.patch.dict(sys.modules, {"meta_api": meta}), mock.patch.object(meta_probe, "ticket", return_value=7) as t, \
                        mock.patch.object(meta_probe, "comment_on") as c, mock.patch("ledger.ROOT", root), \
                        contextlib.redirect_stdout(io.StringIO()):
                    meta_probe._move_on()
                with open(path) as f:
                    return json.load(f), t.call_count, c.call_count
            self.assertEqual(go(FakeMeta({"name": "B"}, missing()))[1], 1)
            self.assertEqual(go(FakeMeta({"name": "B"}, missing()))[1], 0)
            self.assertEqual(go(FakeMeta({"name": "B"}, {"username": "brand"}))[2], 1)   # readable, not linked: said once
            self.assertEqual(go(FakeMeta({"name": "B"}, {"username": "brand"}))[2], 0)
            self.assertIn("ig-x", go(FakeMeta(OSError(), missing()))[0])   # an outage restores nothing
            meta = FakeMeta(LINKED, {"username": "brand"})
            state, _, comments = go(meta)
            self.assertEqual((list(state), meta.written, comments), (["_arrets"], {"META_IG_BRAND_ID": "2"}, 1))


class Manual(unittest.TestCase):
    def test_mark_status_restore(self):
        path = offline.file_path()
        self.addCleanup(lambda: os.path.exists(path) and os.remove(path))

        def cli(*args):
            with contextlib.redirect_stdout(io.StringIO()) as out:
                offline.main(list(args))
            return out.getvalue()
        cli("marquer", "tt-lantern", "--raison", "under review")
        self.assertIn("tt-lantern: down since", cli("status"))
        account = accounts.Register(collect.ROOT, collect.number).per_id["tt-lantern"]
        self.assertEqual(account["statut"], "suspendu")
        self.assertIn("is down", posting.refusal(account))
        with self.assertRaises(SystemExit):
            cli("mark", "tt-lantern", "--reason", "again")
        cli("restore", "tt-lantern")
        with self.assertRaises(SystemExit):
            cli("restore", "tt-lantern")
        with self.assertRaises(SystemExit):
            cli("mark", "nobody", "--reason", "x")

    def test_may_it_go_out(self):
        with self.assertRaises(SystemExit) as stop, contextlib.redirect_stdout(io.StringIO()) as out:
            posting.main(["orbit-facts", "ep04-the-loudest-sound-recorded", "tt-orbit"])
        self.assertEqual((stop.exception.code, out.getvalue().strip()), (0, "OK"))


class Outage(unittest.TestCase):
    def test_post_planned_during_an_outage_did_not_go_out(self):
        with tempfile.TemporaryDirectory() as root:
            os.mkdir(os.path.join(root, "comptes"))

            def account(state):
                with open(os.path.join(root, "comptes", "hors-service.json"), "w") as f:
                    json.dump(state, f)
                c = dict(ACCOUNT)
                offline.apply_change([c], root)
                json.dumps(c)   # sent as is by the page (500 error of 04/12/2026)
                return c

            def state(c, hour):
                post = {"etat": "programmée", "date_pub": "2026-12-04", "heure_pub": hour}
                return collect.current_state(post, datetime(2026, 12, 5), c)["etat"]
            past = account({"_arrets": {"ig-x": [["04/12/2026 10:00", "04/12/2026 14:00"]]}})
            self.assertEqual([state(past, h) for h in ("09:00", "12:30", "15:00")], ["publiée", "programmée", "publiée"])
            still = account({"ig-x": {"raison": "x", "depuis": "03/12/2026 18:32"}})
            self.assertEqual((still["statut"], state(still, "12:30")), ("suspendu", "programmée"))

    def test_error_before_detection_does_not_lose_the_post(self):
        rows = [{"compte": "ig-x", "contenu": "c", "projet": "p", "quand": "2026-12-04 15:30", "fait": False, "fichier": "f",
                 "legende": "l"}]
        register = mock.Mock(per_id={"ig-x": dict(ACCOUNT)})
        with mock.patch.object(publish_meta.C, "Register", return_value=register), \
                mock.patch.object(publish_meta, "read_queue", return_value=rows), mock.patch.object(publish_meta, "write_queue"), \
                mock.patch.object(publish_meta, "online", return_value=False), \
                mock.patch.object(publish_meta.T, "refusal", return_value=None), \
                mock.patch.object(publish_meta, "send", side_effect=missing()), \
                mock.patch.object(meta_probe, "go_past"), \
                mock.patch.object(publish_meta.out_of_service, "read_it", return_value={"ig-x": {}}), \
                contextlib.redirect_stdout(io.StringIO()):
            self.assertTrue(publish_meta._due_queue(False, datetime(2026, 12, 4, 15, 35, tzinfo=publish_meta.ZONE)))
        self.assertEqual((rows[0]["fait"], rows[0].get("essais")), (False, None))

    def test_queue_keeps_the_entry(self):
        rows = [{"compte": "ig-x", "contenu": "c", "projet": "p", "quand": "2026-12-04 15:30", "fait": False}]
        register = mock.Mock(per_id={"ig-x": dict(ACCOUNT, statut="suspendu", hors_service="x")})
        with mock.patch.object(publish_meta.C, "Register", return_value=register), \
                mock.patch.object(publish_meta, "read_queue", return_value=rows), \
                mock.patch.object(publish_meta, "write_queue"), contextlib.redirect_stdout(io.StringIO()):
            self.assertTrue(publish_meta._due_queue(False, datetime(2026, 12, 4, 15, 35, tzinfo=publish_meta.ZONE)))
        self.assertFalse(rows[0]["fait"])


class Tokens(unittest.TestCase):
    def test_secret_then_tokens_without_printing_them(self):
        with tempfile.TemporaryDirectory() as tmp:
            env = os.path.join(tmp, "meta.env")
            pages = {"me/accounts": {"data": [{"id": "P1", "name": "Brand", "access_token": "PAGETOKEN"}]},
                     "P1": {"instagram_business_account": {"id": "IG1"}}}
            with mock.patch.object(meta_tokens.M, "ENV", env), mock.patch.object(meta_tokens.M, "KEYS", {"fb-x": ("fb", "BRAND")}), \
                    mock.patch.object(meta_tokens.M, "APPS", {}), \
                    mock.patch.object(meta_tokens.M, "get", lambda p, t, **k: pages[p]), \
                    mock.patch.object(meta_tokens.M, "call_item", lambda *a, **k: {"access_token": "LONGTOKEN"}), \
                    mock.patch.object(meta_tokens, "read_page", lambda url, js: "SECRETVALUE"), \
                    contextlib.redirect_stdout(io.StringIO()) as out:
                meta_tokens.main(["secret", "--app-id", "42"])
                meta_tokens.main(["jetons", "--page", "brand=P1"])
                meta_tokens.main(["tokens"])   # the second time, everything comes from the env file
                values = meta_tokens.M.read_env(env)
        self.assertEqual((values["META_APP_ID"], values["META_FB_BRAND_TOKEN"], values["META_IG_BRAND_ID"]), ("42", "PAGETOKEN", "IG1"))
        for secret in ("SECRETVALUE", "LONGTOKEN", "PAGETOKEN"):
            self.assertNotIn(secret, out.getvalue())


if __name__ == "__main__":
    unittest.main()
