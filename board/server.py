#!/usr/bin/env python3
"""Web server of the content board (standard library only).

Routes: / (the page), GET /api/<view> (see api.py, guides.py), POST /api/ecrire (change one field, see writes.py), POST
/api/script-ecrire (save a script), /api/donnees (everything), /miniature, /planche and /media (?c=<project>:<id>).
Only the files listed by the collector are served: no path ever comes from the browser."""
import hashlib, json, os, subprocess, sys, threading, time
from http.server import ThreadingHTTPServer, BaseHTTPRequestHandler
from urllib.parse import urlparse, parse_qs

ICI = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, ICI)
import config
import plugins
import collect as collecte  # noqa: E402
import api  # noqa: E402
import writes as ecriture  # noqa: E402
import scripts as textes  # noqa: E402
import catchup as rattrapage  # noqa: E402,F401  (registers the catch-up view)
import styles  # noqa: E402
import media as medias  # noqa: E402
import ideas as idees  # noqa: E402,F401  (registers the ideas view)
plugins.load()

CACHE = os.path.join(config.CACHE, "thumbnails")
STATIQUE = {"/": ("index.html", "text/html; charset=utf-8"), "/apple-ui.css": ("apple-ui.css", "text/css; charset=utf-8"),
            "/app.js": ("app.js", "text/javascript; charset=utf-8"), "/style.css": ("style.css", "text/css; charset=utf-8"),
            "/fonts/Inter.woff2": ("fonts/Inter.woff2", "font/woff2"), "/favicon.svg": ("favicon.svg", "image/svg+xml"),
            "/manifest.webmanifest": ("manifest.webmanifest", "application/manifest+json"),
            "/sw.js": ("sw.js", "text/javascript; charset=utf-8"),
            "/vendor/marked.min.js": ("vendor/marked-12.0.2.min.js", "text/javascript; charset=utf-8"),
            "/icons/apple-touch-icon.png": ("icons/apple-touch-icon.png", "image/png")}
STATIQUE.update({f"/icons/{n}-{t}.png": (f"icons/{n}-{t}.png", "image/png") for n in ("icon", "maskable") for t in (192, 512)})
TTL = 30
_etat = {"t": 0, "d": None}
_verrou = threading.Lock()
_miniatures = threading.Semaphore(2)  # at most two ffmpeg at a time


def hotes_permis(port=None):
    """."""
    port = port or config.PORT
    h = {f"{config.HOST}:{port}", f"127.0.0.1:{port}", f"localhost:{port}"}
    return h | {x.lower() for x in config.names("BOARD_ALLOWED_HOSTS") + config.names("HOTES_PERMIS")}


def donnees(frais=False):
    with _verrou:
        if frais or not _etat["d"] or time.time() - _etat["t"] > TTL:
            _etat["d"], _etat["t"] = collecte.collecter(), time.time()
        return _etat["d"]


def rendu_de(cle):
    projet, _, ident = (cle or "").partition(":")
    for c in donnees()["contenus"]:
        if c["projet"] == projet and c["id"] == ident and c.get("rendu"):
            p = os.path.join(collecte.RACINE, c["rendu"])
            return p if os.path.isfile(p) else None
    return None


def vignette_de(cle):
    """Picture standing for a content item in lists: its render, or the first slide when the render is a contact sheet."""
    src = rendu_de(cle)
    if not src or not os.path.basename(src).startswith("contact-sheet"):
        return src
    dossier = os.path.dirname(src)
    for sous in ("tiktok", "instagram", "."):
        d = os.path.join(dossier, sous)
        try:
            noms = sorted(n for n in os.listdir(d) if n.lower().endswith((".jpg", ".jpeg", ".png", ".webp"))
                          and not n.startswith((".", "contact-sheet")))
        except OSError:
            continue
        if noms:
            return os.path.join(d, noms[0])
    return src


def miniature(src):
    st = os.stat(src)
    h = hashlib.sha1(f"{src}:{st.st_mtime_ns}:{st.st_size}".encode()).hexdigest()[:20]
    dst = os.path.join(CACHE, h + ".jpg")
    if os.path.exists(dst):
        return dst
    os.makedirs(CACHE, exist_ok=True)
    tmp = f"{dst}.{threading.get_ident()}.tmp.jpg"  # one temporary file per request
    if src.endswith(".mp4"):
        cmd = ["ffmpeg", "-v", "error", "-y", "-ss", "1.5", "-i", src, "-frames:v", "1", "-vf", "scale=360:-2", "-q:v", "4", tmp]
    else:
        cmd = ["ffmpeg", "-v", "error", "-y", "-i", src, "-vf", "scale=360:-2", "-q:v", "4", tmp]
    with _miniatures:
        r = subprocess.run(cmd, capture_output=True, timeout=60)
        if r.returncode or not os.path.exists(tmp):  # video shorter than 1.5 s: first frame
            subprocess.run([c for c in cmd if c not in ("-ss", "1.5")], capture_output=True, timeout=60)
    if not os.path.exists(tmp):
        return None
    os.replace(tmp, dst)
    return dst


def duree_de(src):
    r = subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", src], capture_output=True, text=True, timeout=30)
    try:
        return float(r.stdout.strip())
    except ValueError:
        return 0.0


def planche(src, n):
    """n frames of the content side by side (video), first slides (carousel) or the picture itself; cached."""
    st = os.stat(src)
    h = hashlib.sha1(f"planche:{n}:{src}:{st.st_mtime_ns}:{st.st_size}".encode()).hexdigest()[:20]
    dst = os.path.join(CACHE, h + ".jpg")
    if os.path.exists(dst):
        return dst
    os.makedirs(CACHE, exist_ok=True)
    tmp = f"{dst}.{threading.get_ident()}.tmp.jpg"
    if src.lower().endswith(".mp4"):
        with _miniatures:
            total = duree_de(src)
        entrees = [["-ss", f"{total * (i + .5) / n:.2f}", "-i", src] for i in range(n)] if total else [["-i", src]]
    else:
        imgs = styles.images_de(src) if os.path.basename(src).startswith("contact-sheet") else []
        entrees = [["-i", x] for x in (imgs or [src])[:n]]
    k = len(entrees)
    filtre = "".join(f"[{i}:v]trim=end_frame=1,scale=-2:420,setsar=1[a{i}];" for i in range(k))
    filtre += "".join(f"[a{i}]" for i in range(k)) + (f"hstack=inputs={k}[o]" if k > 1 else "null[o]")
    cmd = ["ffmpeg", "-v", "error", "-y"] + [x for e in entrees for x in e] + ["-filter_complex", filtre, "-map", "[o]", "-frames:v", "1", "-q:v", "4", tmp]
    with _miniatures:
        if os.path.exists(dst):   # made while waiting for the lock
            return dst
        subprocess.run(cmd, capture_output=True, timeout=90)
    if not os.path.exists(tmp):
        return None
    os.replace(tmp, dst)
    return dst


class Gestion(BaseHTTPRequestHandler):
    server_version = "content-board"

    def log_message(self, *a):
        pass

    def envoyer(self, code, corps, type_, entetes=None):
        self.send_response(code)
        self.send_header("Content-Type", type_)
        self.send_header("Content-Length", str(len(corps)))
        for k, v in (entetes or {}).items():
            self.send_header(k, v)
        self.end_headers()
        if self.command != "HEAD":
            self.wfile.write(corps)

    def do_HEAD(self):
        self.do_GET()

    def do_GET(self):
        u = urlparse(self.path)
        q = parse_qs(u.query)
        try:
            if u.path == "/instance.js":   # labels (BOARD_UI_SCRIPT) and plugin scripts (BOARD_PLUGINS)
                return self.envoyer(200, plugins.ui_script(), "text/javascript; charset=utf-8", {"Cache-Control": "no-cache"})
            if u.path in plugins.ROUTES:
                return self.envoyer(200, json.dumps(plugins.ROUTES[u.path](q), ensure_ascii=False).encode(), "application/json; charset=utf-8",
                                    {"Cache-Control": "no-store"})
            if u.path in STATIQUE:
                nom, t = STATIQUE[u.path]
                with open(os.path.join(ICI, nom), "rb") as f:
                    return self.envoyer(200, f.read(), t, {"Cache-Control": "no-cache"})
            if u.path == "/api/donnees":
                d = donnees("frais" in q)
                return self.envoyer(200, json.dumps(d, ensure_ascii=False).encode(), "application/json; charset=utf-8",
                                    {"Cache-Control": "no-store"})
            if u.path.startswith("/api/") and u.path[5:] in api.VUES:
                brut = donnees("frais" in q)
                r = api.VUES[u.path[5:]](brut if u.path[5:] in ("reglages", "styles") else api.visible(brut), q)  # hidden projects are left out of every page
                if r is None:
                    return self.envoyer(404, json.dumps({"erreur": "not found"}).encode(), "application/json; charset=utf-8")
                return self.envoyer(200, json.dumps(r, ensure_ascii=False).encode(), "application/json; charset=utf-8",
                                    {"Cache-Control": "no-store"})
            if u.path == "/miniature":
                src = vignette_de(q.get("c", [""])[0])
                m = miniature(src) if src else None
                if not m:
                    return self.envoyer(404, b"", "text/plain")
                with open(m, "rb") as f:
                    return self.envoyer(200, f.read(), "image/jpeg", {"Cache-Control": "max-age=86400"})
            if u.path == "/planche":   # strip of a content item, or a pilot picture listed in da.tsv
                try:
                    n = max(1, min(8, int(q.get("n", ["6"])[0])))
                except ValueError:
                    n = 6
                if q.get("v"):
                    pid, _, reste = q["v"][0].partition(":")
                    ident, _, i = reste.rpartition(":")
                    src = styles.visuel(pid, ident, int(i)) if i.isascii() and i.isdigit() and len(i) < 4 else None
                else:
                    src = rendu_de(q.get("c", [""])[0])
                m = planche(src, n) if src else None
                if not m:
                    return self.envoyer(404, b"", "text/plain")
                with open(m, "rb") as f:
                    return self.envoyer(200, f.read(), "image/jpeg", {"Cache-Control": "max-age=86400"})
            if u.path == "/flip":   # 8 frames of a video for the animated preview of the Styles cards
                src = rendu_de(q.get("c", [""])[0])
                m = planche(src, 8) if src and src.lower().endswith(".mp4") else None
                if not m:
                    return self.envoyer(404, b"", "text/plain")
                with open(m, "rb") as f:
                    return self.envoyer(200, f.read(), "image/jpeg", {"Cache-Control": "max-age=86400"})
            if u.path == "/perso":   # character sheet (cast.tsv), resized and cached
                i = q.get("i", [""])[0]
                src = styles.planche_perso(q.get("p", [""])[0], int(i)) if i.isascii() and i.isdigit() and len(i) < 4 else None
                m = (src if q.get("grand") else planche(src, 1)) if src else None
                if not m:
                    return self.envoyer(404, b"", "text/plain")
                if m == src:   # full size: the original file
                    with open(m, "rb") as f:
                        return self.envoyer(200, f.read(), "image/png" if m.lower().endswith(".png") else "image/jpeg", {"Cache-Control": "max-age=86400"})
                with open(m, "rb") as f:
                    return self.envoyer(200, f.read(), "image/jpeg", {"Cache-Control": "max-age=86400"})
            if u.path == "/audio":   # one music track of a project, streamed
                src = medias.chemin_audio(q.get("p", [""])[0], q.get("id", [""])[0])
                return self.flux(src) if src else self.envoyer(404, b"", "text/plain")
            if u.path == "/lora-image":   # LoRA example image
                src = medias.image_lora(q.get("p", [""])[0], q.get("n", [""])[0])
                return self.flux(src) if src else self.envoyer(404, b"", "text/plain")
            if u.path == "/media":
                src = rendu_de(q.get("c", [""])[0])
                if not src:
                    return self.envoyer(404, b"", "text/plain")
                return self.flux(src)
            self.envoyer(404, "Page not found".encode(), "text/plain; charset=utf-8")
        except (BrokenPipeError, ConnectionResetError):
            pass
        except Exception as e:  # noqa: BLE001 : une erreur se voit dans le navigateur et le journal du service
            print(f"error {self.path} : {type(e).__name__} {e}", file=sys.stderr, flush=True)
            try:
                self.envoyer(500, f"Server error: {type(e).__name__}".encode(), "text/plain; charset=utf-8")
            except OSError:
                pass

    def do_POST(self):
        u = urlparse(self.path)
        rep = lambda code, o: self.envoyer(code, json.dumps(o, ensure_ascii=False).encode(), "application/json; charset=utf-8",  # noqa: E731
                                           {"Cache-Control": "no-store"})
        try:
            if u.path not in ("/api/ecrire", "/api/script-ecrire"):
                return rep(404, {"erreur": "not found"})
            # against cross-site writes: custom header plus JSON (needs a preflight that is never granted),
            # and the same origin when one is sent
            if self.headers.get("X-Tableau") != "1" or "application/json" not in (self.headers.get("Content-Type") or ""):
                return rep(403, {"erreur": "request refused"})
            # known host name (against DNS rebinding) and identical origin
            hote = (self.headers.get("Host") or "").lower()
            origine = urlparse(self.headers.get("Origin") or "").netloc.lower()
            if hote not in hotes_permis(self.server.server_port) or origine != hote:
                return rep(403, {"erreur": "origin refused"})
            try:
                n = int(self.headers.get("Content-Length") or 0)
            except ValueError:
                n = -1
            if n < 0:
                return rep(400, {"erreur": "invalid length"})
            if n > (textes.TAILLE_MAX + 20000 if u.path == "/api/script-ecrire" else 50000):
                return rep(413, {"erreur": "too long"})
            try:
                corps = json.loads(self.rfile.read(n) or b"{}")
            except ValueError:
                return rep(400, {"erreur": "unreadable JSON"})
            if u.path == "/api/script-ecrire":                 # a video script, see scripts.py (checksum, commit)
                code, r = textes.enregistrer(donnees(), corps)
                print(f"script write {code} : {corps.get('id') if isinstance(corps, dict) else '?'} ({corps.get('mode') if isinstance(corps, dict) else '?'})", file=sys.stderr, flush=True)
                return rep(code, r)
            code, r = ecriture.ecrire(donnees(True), corps)   # checked against the files as they are now
            if code == 200:
                donnees(True)                                  # the page reads the new value at once
            print(f"write {code} : {json.dumps(corps)[:300]}", file=sys.stderr, flush=True)
            return rep(code, r)
        except (BrokenPipeError, ConnectionResetError):
            pass
        except Exception as e:  # noqa: BLE001
            print(f"error POST {self.path} : {type(e).__name__} {e}", file=sys.stderr, flush=True)
            try:
                rep(500, {"erreur": f"Server error: {type(e).__name__}"})
            except OSError:
                pass

    def flux(self, src):
        taille = os.path.getsize(src)
        type_ = {".mp4": "video/mp4", ".png": "image/png", ".webp": "image/webp", **medias.EXT_AUDIO}.get(os.path.splitext(src)[1].lower(), "image/jpeg")
        debut, fin, code = 0, taille - 1, 200
        rng = self.headers.get("Range", "")
        if rng.startswith("bytes="):
            a, _, b = rng[6:].split(",")[0].partition("-")
            try:
                if a:
                    debut, fin = int(a), min(int(b), taille - 1) if b else taille - 1
                elif b:
                    debut = max(0, taille - int(b))
                code = 206
            except ValueError:
                pass
            if debut > fin or debut >= taille:
                self.send_response(416)
                self.send_header("Content-Range", f"bytes */{taille}")
                self.end_headers()
                return
        self.send_response(code)
        self.send_header("Content-Type", type_)
        self.send_header("Accept-Ranges", "bytes")
        self.send_header("Content-Length", str(fin - debut + 1))
        if code == 206:
            self.send_header("Content-Range", f"bytes {debut}-{fin}/{taille}")
        self.end_headers()
        if self.command == "HEAD":
            return
        with open(src, "rb") as f:
            f.seek(debut)
            reste = fin - debut + 1
            while reste > 0:
                bloc = f.read(min(1 << 20, reste))
                if not bloc:
                    break
                self.wfile.write(bloc)
                reste -= len(bloc)


def surveiller_code(periode=3):
    """Restart in place (same PID) when a .py file of this folder changes and compiles."""
    def etat():
        paths = [os.path.join(ICI, f) for f in os.listdir(ICI) if f.endswith(".py")] + plugins.files(".py")
        return {p: os.stat(p).st_mtime_ns for p in paths}
    def boucle():
        vu = etat()
        while True:
            time.sleep(periode)
            try:
                actuel = etat()
                if actuel == vu:
                    continue
                for f in actuel:
                    if actuel[f] != vu.get(f):
                        compile(open(f, "rb").read(), f, "exec")
                time.sleep(1)   # let a running git pull finish writing
                if etat() != actuel:
                    continue
                print("Python code changed: restarting", flush=True)
                os.execv(sys.executable, sys.orig_argv)
            except (OSError, SyntaxError, ValueError):
                continue   # half written or broken file: wait for the next change
    threading.Thread(target=boucle, daemon=True).start()


if __name__ == "__main__":
    hote, port = config.HOST, config.PORT
    print(f"Content board: http://{hote}:{port}/", flush=True)
    ThreadingHTTPServer.request_queue_size = 128   # a burst of requests overflowed the default backlog of 5
    serveur = ThreadingHTTPServer((hote, port), Gestion)
    surveiller_code()
    serveur.serve_forever()
