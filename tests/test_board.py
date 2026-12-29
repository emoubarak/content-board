"""Offline tests on synthetic content: python3 -m unittest discover -s tests"""
import atexit, json, os, shutil, subprocess, sys, tempfile, threading, unittest, urllib.error, urllib.request

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
TMP = tempfile.mkdtemp(prefix="content-board-test-")
os.environ.update(HOME=TMP, BOARD_HOME=os.path.join(TMP, "instance"), BOARD_ROOT=os.path.join(TMP, "content"), BOARD_STATE=os.path.join(TMP, "state"))
for key in ("BOARD_AUTOCOMMIT", "BOARD_TICKETS", "BOARD_LOGIN_DOMAIN", "BOARD_UI_SCRIPT", "BOARD_ALLOWED_HOSTS", "BOARD_SECRETS", "BOARD_YOUTUBE_STATE", "BOARD_PUBLISH_CHECK"):
    os.environ.pop(key, None)
sys.path[:0] = [os.path.join(REPO, "board"), os.path.join(REPO, "demo")]

import make_demo  # noqa: E402

make_demo.main(os.environ["BOARD_ROOT"])

import accounts, api, collect, server  # noqa: E402,E401


atexit.register(shutil.rmtree, TMP, ignore_errors=True)


def ledger(*args):
    return subprocess.run([sys.executable, "-I", os.path.join(REPO, "board", "ledger.py"), *args], capture_output=True, text=True)


class Data(unittest.TestCase):
    def test_collect(self):
        data = collect.collect_all()
        self.assertEqual([p["id"] for p in data["projets"]], ["lantern-stories", "orbit-facts"])
        self.assertEqual(len(data["comptes"]), 5)
        self.assertFalse([p for p in data["publications"] if not p["compte_id"]])

    def test_every_view(self):
        data = collect.collect_all()
        query = {"id": ["tt-lantern"], "projet": ["lantern-stories"]}
        for name, view in api.VIEWS.items():
            with self.subTest(name):
                json.dumps(view(data, query))

    def test_login_domain_is_optional(self):
        self.assertFalse(accounts.mail_to_change("tiktok", "a@example.org"))
        old, accounts.MAIL_DOMAIN = accounts.MAIL_DOMAIN, "example.com"
        try:
            self.assertTrue(accounts.mail_to_change("tiktok", "a@example.org"))
        finally:
            accounts.MAIL_DOMAIN = old

    def test_numbers(self):
        self.assertEqual([collect.number(v) for v in ("14 K", "1,2 k", "1,234", "n/a")], [14000, 1200, 1234, None])


class Ledger(unittest.TestCase):
    def test_reading_is_appended(self):
        r = ledger("compte", "tt-lantern", "--abonnes", "999", "--source", "test")
        self.assertEqual(r.returncode, 0, r.stderr)
        account = next(c for c in collect.collect_all()["comptes"] if c["id"] == "tt-lantern")
        self.assertEqual(account["abonnes"], 999)

    def test_dry_run_import_writes_nothing(self):
        path = os.path.join(TMP, "new.tsv")
        with open(path, "w") as f:
            f.write("plateforme\tidentifiant\tprojet\ntiktok\t@new.demo\torbit-facts\n")
        before = len(collect.collect_all()["comptes"])
        r = ledger("importer-comptes", path, "--essai")
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertEqual(len(collect.collect_all()["comptes"]), before)

    def test_publishing_opens_no_ticket_and_no_commit(self):
        r = ledger("publication", "orbit-facts", "ep04-the-loudest-sound-recorded", "--compte", "tt-orbit", "--etat", "publiée", "--date-pub", "2030-01-01", "--source", "test")
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertNotIn("ALERT", r.stdout)


class Web(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.httpd = server.ThreadingHTTPServer(("127.0.0.1", 0), server.Management)
        cls.base = f"http://127.0.0.1:{cls.httpd.server_address[1]}"
        threading.Thread(target=cls.httpd.serve_forever, daemon=True).start()

    @classmethod
    def tearDownClass(cls):
        cls.httpd.shutdown()
        cls.httpd.server_close()

    def post(self, body, origin=None, path="/api/ecrire"):
        request = urllib.request.Request(self.base + path, json.dumps(body).encode(), {"X-Tableau": "1", "Content-Type": "application/json", "Origin": origin or self.base})
        try:
            with urllib.request.urlopen(request) as r:
                return r.status, json.load(r)
        except urllib.error.HTTPError as e:
            return e.code, json.load(e)

    def get(self, path):
        with urllib.request.urlopen(self.base + path) as r:
            return r.read()

    def test_pages_and_assets(self):
        for path in ("/", "/app.js", "/ui-core.js", "/instance.js", "/style.css", "/apple-ui.css", "/fonts/Geist.woff2", "/fonts/GeistMono.woff2", "/sw.js", "/vendor/marked.min.js", "/api/resume", "/api/calendrier"):
            with self.subTest(path):
                self.get(path)

    def test_write_and_undo(self):
        for note in ("hello", ""):
            code, answer = self.post({"quoi": "compte", "id": "yt-orbit", "champs": {"note": note}})
            self.assertEqual(code, 200, answer)

    def test_foreign_origin_refused(self):
        self.assertEqual(self.post({"quoi": "compte", "id": "yt-orbit", "champs": {"note": "x"}}, origin="http://evil.example")[0], 403)

    def test_script_save_refuses_stale_version(self):
        script = next(s for s in json.loads(self.get("/api/scripts"))["items"])
        sheet = json.loads(self.get("/api/script?id=" + script["id"]))
        body = {"id": script["id"], "base": sheet["sha"], "mode": "texte", "texte": "# x\nH01 narrator | Changed.\n"}
        self.assertEqual(self.post(body, path="/api/script-ecrire")[0], 200)
        self.assertEqual(self.post(body, path="/api/script-ecrire")[0], 409)


if __name__ == "__main__":
    unittest.main()
