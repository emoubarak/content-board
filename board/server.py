#!/usr/bin/env python3
"""Web server of the content board (standard library only).

Routes: / (the page), GET /api/<view> (see api.py, guides.py), POST /api/ecrire (change one field, see writes.py), POST
/api/script-ecrire (save a script), /api/donnees (everything), /miniature, /planche and /media (?c=<project>:<id>).
Only the files listed by the collector are served: no path ever comes from the browser."""
import hashlib, json, os, subprocess, sys, threading, time
from http.server import ThreadingHTTPServer, BaseHTTPRequestHandler
from urllib.parse import urlparse, parse_qs

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import config
import plugins
import collect as collector  # noqa: E402
import api  # noqa: E402
import writes as writing  # noqa: E402
import scripts as text_list  # noqa: E402
import catchup as catch_up  # noqa: E402,F401  (registers the catch-up view)
import styles  # noqa: E402
import media as media_files  # noqa: E402
import ideas as ideas  # noqa: E402,F401  (registers the ideas view)
import plan  # noqa: E402
import scheduler  # noqa: E402
import studio  # noqa: E402
import today  # noqa: E402
import deposit  # noqa: E402
import former_names  # noqa: E402
plugins.load()

CACHE = os.path.join(config.CACHE, "thumbnails")
STATIC = {"/": ("index.html", "text/html; charset=utf-8"), "/classic": ("classic.html", "text/html; charset=utf-8"),
            "/studio.js": ("studio.js", "text/javascript; charset=utf-8"), "/studio.css": ("studio.css", "text/css; charset=utf-8"),
            "/apple-ui.css": ("apple-ui.css", "text/css; charset=utf-8"),
            "/app.js": ("app.js", "text/javascript; charset=utf-8"), "/ui-core.js": ("ui-core.js", "text/javascript; charset=utf-8"), "/style.css": ("style.css", "text/css; charset=utf-8"),
            "/fonts/Geist.woff2": ("fonts/Geist.woff2", "font/woff2"),
            "/fonts/GeistMono.woff2": ("fonts/GeistMono.woff2", "font/woff2"),
            "/fonts/Inter.woff2": ("fonts/Inter.woff2", "font/woff2"), "/favicon.svg": ("favicon.svg", "image/svg+xml"),
            "/manifest.webmanifest": ("manifest.webmanifest", "application/manifest+json"),
            "/sw.js": ("sw.js", "text/javascript; charset=utf-8"),
            "/vendor/marked.min.js": ("vendor/marked-12.0.2.min.js", "text/javascript; charset=utf-8"),
            "/icons/apple-touch-icon.png": ("icons/apple-touch-icon.png", "image/png")}
STATIC.update({f"/icons/{n}-{t}.png": (f"icons/{n}-{t}.png", "image/png") for n in ("icon", "maskable") for t in (192, 512)})
TTL = 30
_state = {"t": 0, "d": None}
_lock = threading.Lock()
_thumbnails = threading.Semaphore(2)  # at most two ffmpeg at a time


def allowed_hosts(port=None):
    """."""
    port = port or config.PORT
    h = {f"{config.HOST}:{port}", f"127.0.0.1:{port}", f"localhost:{port}"}
    return h | {x.lower() for x in config.names("BOARD_ALLOWED_HOSTS") + config.names("HOTES_PERMIS")}


def data_set(fresh=False):
    with _lock:
        if fresh or not _state["d"] or time.time() - _state["t"] > TTL:
            _state["d"], _state["t"] = collector.collect_all(), time.time()
        return _state["d"]


def render_of(key_name):
    project, _, ident = (key_name or "").partition(":")
    for c in data_set()["contenus"]:
        if c["projet"] == project and c["id"] == ident and c.get("rendu"):
            p = os.path.join(collector.ROOT, c["rendu"])
            return p if os.path.isfile(p) else None
    return None


def thumbnail_of(key_name):
    """Picture standing for a content item in lists: its render, or the first slide when the render is a contact sheet."""
    src = render_of(key_name)
    if not src or not os.path.basename(src).startswith("contact-sheet"):
        return src
    folder = os.path.dirname(src)
    for under in ("tiktok", "instagram", "."):
        d = os.path.join(folder, under)
        try:
            names_list = sorted(n for n in os.listdir(d) if n.lower().endswith((".jpg", ".jpeg", ".png", ".webp"))
                          and not n.startswith((".", "contact-sheet")))
        except OSError:
            continue
        if names_list:
            return os.path.join(d, names_list[0])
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
    with _thumbnails:
        r = subprocess.run(cmd, capture_output=True, timeout=60)
        if r.returncode or not os.path.exists(tmp):  # video shorter than 1.5 s: first frame
            subprocess.run([c for c in cmd if c not in ("-ss", "1.5")], capture_output=True, timeout=60)
    if not os.path.exists(tmp):
        return None
    os.replace(tmp, dst)
    return dst


def duration_of(src):
    r = subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", src], capture_output=True, text=True, timeout=30)
    try:
        return float(r.stdout.strip())
    except ValueError:
        return 0.0


def board_sheet(src, n):
    """n frames of the content side by side (video), first slides (carousel) or the picture itself; cached."""
    st = os.stat(src)
    h = hashlib.sha1(f"planche:{n}:{src}:{st.st_mtime_ns}:{st.st_size}".encode()).hexdigest()[:20]
    dst = os.path.join(CACHE, h + ".jpg")
    if os.path.exists(dst):
        return dst
    os.makedirs(CACHE, exist_ok=True)
    tmp = f"{dst}.{threading.get_ident()}.tmp.jpg"
    if src.lower().endswith(".mp4"):
        with _thumbnails:
            total = duration_of(src)
        entries = [["-ss", f"{total * (i + .5) / n:.2f}", "-i", src] for i in range(n)] if total else [["-i", src]]
    else:
        imgs = styles.images_of(src) if os.path.basename(src).startswith("contact-sheet") else []
        entries = [["-i", x] for x in (imgs or [src])[:n]]
    k = len(entries)
    filter_by = "".join(f"[{i}:v]trim=end_frame=1,scale=-2:420,setsar=1[a{i}];" for i in range(k))
    filter_by += "".join(f"[a{i}]" for i in range(k)) + (f"hstack=inputs={k}[o]" if k > 1 else "null[o]")
    cmd = ["ffmpeg", "-v", "error", "-y"] + [x for e in entries for x in e] + ["-filter_complex", filter_by, "-map", "[o]", "-frames:v", "1", "-q:v", "4", tmp]
    with _thumbnails:
        if os.path.exists(dst):   # made while waiting for the lock
            return dst
        subprocess.run(cmd, capture_output=True, timeout=90)
    if not os.path.exists(tmp):
        return None
    os.replace(tmp, dst)
    return dst


class Management(BaseHTTPRequestHandler):
    server_version = "content-board"

    def log_message(self, *a):
        pass

    def send(self, code, body, type_, headers_list=None):
        self.send_response(code)
        self.send_header("Content-Type", type_)
        self.send_header("Content-Length", str(len(body)))
        for k, v in (headers_list or {}).items():
            self.send_header(k, v)
        self.end_headers()
        if self.command != "HEAD":
            self.wfile.write(body)

    def do_HEAD(self):
        self.do_GET()

    def do_GET(self):
        u = urlparse(self.path)
        q = parse_qs(u.query)
        try:
            if u.path == "/instance.js":   # labels (BOARD_UI_SCRIPT) and plugin scripts (BOARD_PLUGINS)
                return self.send(200, plugins.ui_script(), "text/javascript; charset=utf-8", {"Cache-Control": "no-cache"})
            if u.path in plugins.ROUTES:
                return self.send(200, json.dumps(plugins.ROUTES[u.path](q), ensure_ascii=False).encode(), "application/json; charset=utf-8",
                                    {"Cache-Control": "no-store"})
            if u.path in STATIC:
                name_value, t = STATIC[u.path]
                with open(os.path.join(HERE, name_value), "rb") as f:
                    return self.send(200, f.read(), t, {"Cache-Control": "no-cache"})
            if u.path == "/api/studio":
                return self.send(200, json.dumps(studio.view("fresh" in q, "after" in q), ensure_ascii=False).encode(), "application/json; charset=utf-8",
                                    {"Cache-Control": "no-store"})
            if u.path == "/api/waiting":   # for a hub or a morning message: how many decisions wait, and which
                return self.send(200, json.dumps(studio.waiting(), ensure_ascii=False).encode(), "application/json; charset=utf-8", {"Cache-Control": "no-store"})
            if u.path.startswith(("/post-media/", "/avatar/", "/thumb/")):   # files of the written posts
                src = studio.post_file(u.path)
                return self.flux(src) if src else self.send(404, b"", "text/plain")
            if u.path == "/draft-media":
                try:
                    content, type_ = scheduler.media(*(q.get(k, [""])[0] for k in ("task", "run", "f")))
                except scheduler.Refused:
                    return self.send(404, b"", "text/plain")
                if not type_.startswith(("image/", "video/", "audio/")) or "svg" in type_:
                    return self.send(404, b"", "text/plain")
                return self.send(200, content, type_, {"Cache-Control": "max-age=3600"})
            if u.path == "/api/donnees":
                d = data_set("frais" in q)
                return self.send(200, json.dumps(d, ensure_ascii=False).encode(), "application/json; charset=utf-8",
                                    {"Cache-Control": "no-store"})
            if u.path.startswith("/api/") and u.path[5:] in api.VIEWS:
                raw_value = data_set("frais" in q)
                r = api.VIEWS[u.path[5:]](raw_value if u.path[5:] in ("reglages", "styles") else api.visible(raw_value), q)  # hidden projects are left out of every page
                if r is None:
                    return self.send(404, json.dumps({"erreur": "not found"}).encode(), "application/json; charset=utf-8")
                return self.send(200, json.dumps(r, ensure_ascii=False).encode(), "application/json; charset=utf-8",
                                    {"Cache-Control": "no-store"})
            if u.path == "/miniature":
                src = thumbnail_of(q.get("c", [""])[0])
                m = miniature(src) if src else None
                if not m:
                    return self.send(404, b"", "text/plain")
                with open(m, "rb") as f:
                    return self.send(200, f.read(), "image/jpeg", {"Cache-Control": "max-age=86400"})
            if u.path == "/planche":   # strip of a content item, or a pilot picture listed in da.tsv
                try:
                    n = max(1, min(8, int(q.get("n", ["6"])[0])))
                except ValueError:
                    n = 6
                if q.get("v"):
                    pid, _, rest_of = q["v"][0].partition(":")
                    ident, _, i = rest_of.rpartition(":")
                    src = styles.visual(pid, ident, int(i)) if i.isascii() and i.isdigit() and len(i) < 4 else None
                else:
                    src = render_of(q.get("c", [""])[0])
                m = board_sheet(src, n) if src else None
                if not m:
                    return self.send(404, b"", "text/plain")
                with open(m, "rb") as f:
                    return self.send(200, f.read(), "image/jpeg", {"Cache-Control": "max-age=86400"})
            if u.path == "/flip":   # 8 frames of a video for the animated preview of the Styles cards
                src = render_of(q.get("c", [""])[0])
                m = board_sheet(src, 8) if src and src.lower().endswith(".mp4") else None
                if not m:
                    return self.send(404, b"", "text/plain")
                with open(m, "rb") as f:
                    return self.send(200, f.read(), "image/jpeg", {"Cache-Control": "max-age=86400"})
            if u.path == "/perso":   # character sheet (cast.tsv), resized and cached
                i = q.get("i", [""])[0]
                src = styles.character_sheet(q.get("p", [""])[0], int(i)) if i.isascii() and i.isdigit() and len(i) < 4 else None
                m = (src if q.get("grand") else board_sheet(src, 1)) if src else None
                if not m:
                    return self.send(404, b"", "text/plain")
                if m == src:   # full size: the original file
                    with open(m, "rb") as f:
                        return self.send(200, f.read(), "image/png" if m.lower().endswith(".png") else "image/jpeg", {"Cache-Control": "max-age=86400"})
                with open(m, "rb") as f:
                    return self.send(200, f.read(), "image/jpeg", {"Cache-Control": "max-age=86400"})
            if u.path == "/audio":   # one music track of a project, streamed
                src = media_files.audio_path(q.get("p", [""])[0], q.get("id", [""])[0])
                return self.flux(src) if src else self.send(404, b"", "text/plain")
            if u.path == "/lora-image":   # LoRA example image
                src = media_files.image_lora(q.get("p", [""])[0], q.get("n", [""])[0])
                return self.flux(src) if src else self.send(404, b"", "text/plain")
            if u.path == "/media":
                src = render_of(q.get("c", [""])[0])
                if not src:
                    return self.send(404, b"", "text/plain")
                return self.flux(src)
            self.send(404, "Page not found".encode(), "text/plain; charset=utf-8")
        except (BrokenPipeError, ConnectionResetError):
            pass
        except Exception as e:  # noqa: BLE001 : une erreur se voit dans le navigateur et le journal du service
            print(f"error {self.path} : {type(e).__name__} {e}", file=sys.stderr, flush=True)
            try:
                self.send(500, f"Server error: {type(e).__name__}".encode(), "text/plain; charset=utf-8")
            except OSError:
                pass

    def do_POST(self):
        u = urlparse(self.path)
        rep = lambda code, o: self.send(code, json.dumps(o, ensure_ascii=False).encode(), "application/json; charset=utf-8",  # noqa: E731
                                           {"Cache-Control": "no-store"})
        try:
            if u.path not in ("/api/ecrire", "/api/script-ecrire", "/api/studio", "/api/upload"):
                return rep(404, {"erreur": "not found"})
            # against cross-site writes: custom header plus JSON (needs a preflight that is never granted),
            # and the same origin when one is sent
            wanted = "video/mp4" if u.path == "/api/upload" else "application/json"
            if self.headers.get("X-Tableau") != "1" or wanted not in (self.headers.get("Content-Type") or ""):
                return rep(403, {"erreur": "request refused"})
            # known host name (against DNS rebinding) and identical origin
            host_name = (self.headers.get("Host") or "").lower()
            origin_value = urlparse(self.headers.get("Origin") or "").netloc.lower()
            if host_name not in allowed_hosts(self.server.server_port) or origin_value != host_name:
                return rep(403, {"erreur": "origin refused"})
            try:
                n = int(self.headers.get("Content-Length") or 0)
            except ValueError:
                n = -1
            if n < 0:
                return rep(400, {"erreur": "invalid length"})
            if u.path == "/api/upload":                        # a finished video, see deposit.py
                q = {k: v[0] for k, v in parse_qs(u.query).items()}
                try:
                    r = deposit.receive(q.get("project"), q.get("title"), q.get("caption"), self.rfile, n)
                except today.Refused as error:
                    self.close_connection = True               # the rest of the file is not read
                    return rep(400, {"error": str(error)[:1].upper() + str(error)[1:]})
                studio.forget()
                _state["t"] = 0
                print(f"upload 200 : {r['project']}/{r['content']}", file=sys.stderr, flush=True)
                return rep(200, r)
            if n > (text_list.MAX_SIZE + 20000 if u.path == "/api/script-ecrire" else 50000):
                return rep(413, {"erreur": "too long"})
            try:
                body = json.loads(self.rfile.read(n) or b"{}")
            except ValueError:
                return rep(400, {"erreur": "unreadable JSON"})
            if u.path == "/api/studio":                        # the buttons of the page, see today.py and plan.py
                code, r = today.act(body)
                _state["t"] = 0                                # the other pages read the files again too
                print(f"studio {code}{' ' + r['error'] if code != 200 else ''} : {json.dumps({k: v for k, v in body.items() if k in ('do', 'series', 'project', 'content', 'format', 'level')} if isinstance(body, dict) else {})}", file=sys.stderr, flush=True)
                return rep(code, r)
            if u.path == "/api/script-ecrire":                 # a video script, see scripts.py (checksum, commit)
                code, r = text_list.record(data_set(), body)
                print(f"script write {code} : {body.get('id') if isinstance(body, dict) else '?'} ({body.get('mode') if isinstance(body, dict) else '?'})", file=sys.stderr, flush=True)
                return rep(code, r)
            code, r = writing.write(data_set(True), body)   # checked against the files as they are now
            if code == 200:
                data_set(True)                                  # the page reads the new value at once
            print(f"write {code} : {json.dumps(body)[:300]}", file=sys.stderr, flush=True)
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
        size_of = os.path.getsize(src)
        type_ = {".mp4": "video/mp4", ".png": "image/png", ".webp": "image/webp", ".pdf": "application/pdf", **media_files.EXT_AUDIO}.get(os.path.splitext(src)[1].lower(), "image/jpeg")
        start_at, end_value, code = 0, size_of - 1, 200
        rng = self.headers.get("Range", "")
        if rng.startswith("bytes="):
            a, _, b = rng[6:].split(",")[0].partition("-")
            try:
                if a:
                    start_at, end_value = int(a), min(int(b), size_of - 1) if b else size_of - 1
                elif b:
                    start_at = max(0, size_of - int(b))
                code = 206
            except ValueError:
                pass
            if start_at > end_value or start_at >= size_of:
                self.send_response(416)
                self.send_header("Content-Range", f"bytes */{size_of}")
                self.end_headers()
                return
        self.send_response(code)
        self.send_header("Content-Type", type_)
        self.send_header("Accept-Ranges", "bytes")
        self.send_header("Content-Length", str(end_value - start_at + 1))
        if code == 206:
            self.send_header("Content-Range", f"bytes {start_at}-{end_value}/{size_of}")
        self.end_headers()
        if self.command == "HEAD":
            return
        with open(src, "rb") as f:
            f.seek(start_at)
            rest_of = end_value - start_at + 1
            while rest_of > 0:
                block = f.read(min(1 << 20, rest_of))
                if not block:
                    break
                self.wfile.write(block)
                rest_of -= len(block)


def watch_code(period=3):
    """Restart in place (same PID) when a .py file of this folder changes and compiles."""
    def state():
        paths = [os.path.join(d, f) for d in (HERE, os.path.join(HERE, "posts")) for f in os.listdir(d) if f.endswith(".py")] + plugins.files(".py")
        return {p: os.stat(p).st_mtime_ns for p in paths}
    def loop_item():
        vu = state()
        while True:
            time.sleep(period)
            try:
                current = state()
                if current == vu:
                    continue
                for f in current:
                    if current[f] != vu.get(f):
                        compile(open(f, "rb").read(), f, "exec")
                time.sleep(1)   # let a running git pull finish writing
                if state() != current:
                    continue
                print("Python code changed: restarting", flush=True)
                os.execv(sys.executable, sys.orig_argv)
            except (OSError, SyntaxError, ValueError):
                continue   # half written or broken file: wait for the next change
    threading.Thread(target=loop_item, daemon=True).start()


former_names.install(__name__)

if __name__ == "__main__":
    host_name, port = config.HOST, config.PORT
    print(f"Content board: http://{host_name}:{port}/", flush=True)
    ThreadingHTTPServer.request_queue_size = 128   # a burst of requests overflowed the default backlog of 5
    server_item = ThreadingHTTPServer((host_name, port), Management)
    watch_code()
    server_item.serve_forever()
