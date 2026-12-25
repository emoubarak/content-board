#!/usr/bin/env python3
"""Small client of the official YouTube Data and Analytics APIs: authorization of a channel, tokens and reads.

    python3 board/youtube_api.py authorize <account> --client client_secret.json [--google <address>]
    python3 board/youtube_api.py status
    python3 board/youtube_api.py read <account>                            # what the API says of the recorded videos
    python3 board/youtube_api.py visibility <account> <video id> public|private   # now, any publishing date removed

The OAuth client is a "desktop app" client of your own Google Cloud project: --client file.json, or
BOARD_GOOGLE_CLIENT_ID and BOARD_GOOGLE_CLIENT_SECRET. One refresh token per channel is stored in
BOARD_SECRETS/youtube/<account>.json (mode 600). The channel chosen at sign-in must be the one of the account.
"""
import json, os, re, sys, threading, time, urllib.error, urllib.parse, urllib.request
from datetime import date
from http.server import BaseHTTPRequestHandler, HTTPServer

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import config  # noqa: E402
import former_names  # noqa: E402

SECRET_DIR = os.path.join(config.get("BOARD_SECRETS", os.path.join(config.ROOT, "contenu-secrets")), "youtube")
SCOPES = ["https://www.googleapis.com/auth/youtube.readonly", "https://www.googleapis.com/auth/youtube.force-ssl",
          *config.names("BOARD_YOUTUBE_EXTRA_SCOPES")]   # e.g. a scope your own reader needs
AUTH = "https://accounts.google.com/o/oauth2/v2/auth"
TOKEN = "https://oauth2.googleapis.com/token"
DATA = "https://www.googleapis.com/youtube/v3"
ANALYTICS = "https://youtubeanalytics.googleapis.com/v2/reports"
# privacy status in the words YouTube Studio shows in French, which is what the registries and their sources hold
STUDIO_WORDS = {"private": "Privée", "public": "Publique", "unlisted": "Non répertoriée"}


class ApiUnavailable(Exception):
    """No authorization, revoked access, exhausted quota or API not enabled."""


def token_path(account_id):
    return os.path.join(SECRET_DIR, f"{os.path.basename(account_id)}.json")


def available(account_id):
    return os.path.exists(token_path(account_id))


def request(url, data=None, token=None):
    req = urllib.request.Request(url, data=urllib.parse.urlencode(data).encode() if data else None)
    if token:
        req.add_header("Authorization", f"Bearer {token}")
    try:
        with urllib.request.urlopen(req, timeout=60) as r:
            return json.load(r)
    except urllib.error.HTTPError as e:
        body = e.read().decode("utf-8", "replace")
        if e.code in (400, 401, 403, 429):
            raise ApiUnavailable(f"HTTP {e.code}: {body[:300]}") from e
        raise


def access_token(account_id):
    try:
        with open(token_path(account_id), encoding="utf-8") as f:
            t = json.load(f)
    except (OSError, ValueError) as e:
        raise ApiUnavailable(f"no authorization for {account_id} ({e})") from e
    r = request(TOKEN, {"client_id": t["client_id"], "client_secret": t["client_secret"],
                        "refresh_token": t["refresh_token"], "grant_type": "refresh_token"})
    return r["access_token"]


def call(url, params, token):
    return request(url + "?" + urllib.parse.urlencode(params), token=token)


def read_channel(account, ids):
    """Raw answers for the videos `ids` of the registry and the upload list of the channel:
    {"videos": [videos.list items], "uploads": [playlistItems items], "analytics": {...} or {"erreur"},
    "channel": channels.list answer}. About ten quota units."""
    cid = channel_id(account)
    token = access_token(account["id"])
    with open(token_path(account["id"]), encoding="utf-8") as f:
        authorized = json.load(f).get("chaine")
    if authorized != cid:
        raise ApiUnavailable(f"token of another channel ({authorized}, expected {cid})")
    videos = []
    for k in range(0, len(ids), 50):
        r = call(f"{DATA}/videos", {"part": "snippet,status,statistics,contentDetails", "id": ",".join(ids[k:k + 50]),
                                    "maxResults": 50}, token)
        videos += r.get("items") or []
    channel = call(f"{DATA}/channels", {"part": "statistics", "id": cid}, token)   # followers (rounded by YouTube), videos
    uploads, page = [], None   # the owner's "uploads" playlist holds the private videos too
    while True:
        params = {"part": "snippet,status,contentDetails", "playlistId": "UU" + cid[2:], "maxResults": 50}
        if page:
            params["pageToken"] = page
        r = call(f"{DATA}/playlistItems", params, token)
        uploads += r.get("items") or []
        page = r.get("nextPageToken")
        if not page or len(uploads) >= 500:
            break
    analytics = {}
    if ids:   # shares (recorded); watch time kept in the archive only; a failure here stops nothing
        try:
            analytics = call(ANALYTICS, {
                "ids": "channel==MINE", "startDate": "2005-02-14", "endDate": date.today().isoformat(), "dimensions": "video",
                "metrics": "views,estimatedMinutesWatched,averageViewDuration,averageViewPercentage,shares",
                "filters": "video==" + ",".join(ids[:500]), "maxResults": 200}, token)
        except ApiUnavailable as e:
            analytics = {"erreur": str(e)}
    return {"videos": videos, "uploads": uploads, "analytics": analytics, "channel": channel}


def client(path=None):
    if path:
        with open(path, encoding="utf-8") as f:
            d = json.load(f)
        d = d.get("installed") or d.get("web") or d
        return d["client_id"], d["client_secret"]
    i, s = config.get("BOARD_GOOGLE_CLIENT_ID"), config.get("BOARD_GOOGLE_CLIENT_SECRET")
    if not (i and s):
        sys.exit("No OAuth client: set BOARD_GOOGLE_CLIENT_ID and BOARD_GOOGLE_CLIENT_SECRET, or use --client file.json")
    return i, s


def channel_id(account):
    m = re.search(r"channel/(UC[\w-]{22})", account.get("url") or "") or re.fullmatch(r"yt-(UC[\w-]{22})", account.get("id") or "")
    return m.group(1) if m else None


def authorize(account, client_file=None, wait=600, google_account=None):
    """Desktop-app flow: the browser comes back to http://localhost:<port> with the code."""
    expected = channel_id(account)
    if not expected:
        sys.exit("The account needs a url of the form https://www.youtube.com/channel/UC...")
    cid, secret = client(client_file)
    received = {}

    class Callback(BaseHTTPRequestHandler):
        def do_GET(self):
            q = urllib.parse.parse_qs(urllib.parse.urlparse(self.path).query)
            done = "code" in q or "error" in q
            if done:
                received.update({k: v[0] for k, v in q.items()})
            self.send_response(200 if done else 404)
            self.send_header("Content-Type", "text/plain; charset=utf-8")
            self.end_headers()
            if done:
                self.wfile.write(b"Received, you can close this tab.")

        def log_message(self, *a):
            pass

    srv = HTTPServer(("127.0.0.1", 0), Callback)
    redirect = f"http://localhost:{srv.server_port}"
    url = AUTH + "?" + urllib.parse.urlencode({
        "client_id": cid, "redirect_uri": redirect, "response_type": "code", "scope": " ".join(SCOPES),
        "access_type": "offline", "prompt": "consent select_account", **({"login_hint": google_account} if google_account else {})})
    print(f"Open this address in the browser signed in to the channel's Google account:\n{url}", flush=True)
    start = time.time()
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    while not received and time.time() - start < wait:
        time.sleep(0.5)
    srv.shutdown()
    if "code" not in received:
        sys.exit(f"Authorization not received: {received.get('error') or 'timed out'}")
    r = request(TOKEN, {"code": received["code"], "client_id": cid, "client_secret": secret, "redirect_uri": redirect,
                        "grant_type": "authorization_code"})
    if "refresh_token" not in r:
        sys.exit("Google returned no refresh token: revoke the previous access and try again")
    ids = [c["id"] for c in call(f"{DATA}/channels", {"part": "id", "mine": "true"}, r["access_token"]).get("items") or []]
    if expected not in ids:
        sys.exit(f"Wrong channel: signed in to {ids or 'no channel'}, expected {expected}")
    os.makedirs(SECRET_DIR, mode=0o700, exist_ok=True)
    fd = os.open(token_path(account["id"]), os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(fd, "w", encoding="utf-8") as f:
        json.dump({"client_id": cid, "client_secret": secret, "refresh_token": r["refresh_token"], "chaine": expected,
                   "scopes": SCOPES, "autorise_le": date.today().isoformat()}, f)
    print(f"Authorized: {account['id']}")


def main():
    import accounts, collect  # noqa: E401
    registry = accounts.Register(collect.ROOT, collect.number)
    args = sys.argv[1:]
    args = [{"autoriser": "authorize", "etat": "status"}.get(args[0], args[0]), *args[1:]] if args else args
    if args[:1] in (["-h"], ["--help"]):
        print(__doc__)
        return
    channels = [c for c in registry.accounts_list if c.get("plateforme") == "youtube"]
    if args[:1] == ["status"]:
        for c in channels:
            print(f"{c['id']:40} {'authorized' if available(c['id']) else '-'}")
        return
    if args[:1] == ["visibility"]:
        args[-1] = {"privee": "private"}.get(args[-1], args[-1])
        if len(args) != 4 or args[3] not in ("public", "private"):
            sys.exit(__doc__)
        import publish_youtube
        try:
            before, after = publish_youtube.set_visibility(args[1], args[2], args[3] == "public")
        except LookupError as e:
            sys.exit(str(e))
        print(f"{args[2]}: {before} -> {after}")
        return
    if len(args) < 2 or args[0] not in ("authorize", "read"):
        sys.exit(__doc__)
    account = next((c for c in channels if c["id"] == args[1]), None)
    if not account:
        sys.exit(f"Unknown YouTube account: {args[1]}")
    if args[0] == "read":
        import tiktok_read, youtube_read  # noqa: E401
        ids = [i for p in tiktok_read.account_posts(account["id"]) if (i := youtube_read.video_id(p.get("url")))]
        r = read_channel(account, ids)
        print(json.dumps({"videos": [(v["id"], v["status"]["privacyStatus"], v["statistics"]) for v in r["videos"]],
                          "uploads": len(r["uploads"]), "analytics": r["analytics"].get("erreur") or r["analytics"].get("rows")},
                         ensure_ascii=False, indent=1))
        return
    option = lambda name: args[args.index(name) + 1] if name in args[:-1] else None  # noqa: E731
    authorize(account, option("--client"), google_account=option("--google"))


former_names.install(__name__)

if __name__ == "__main__":
    main()
