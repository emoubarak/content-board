#!/usr/bin/env python3
"""Read-only client of TikTok's official API (Login Kit + Display API v2): followers, likes and number of posts of an
account and, per public post, views, likes, comments and shares. Nothing is ever posted.

    python3 board/tiktok_api.py url <account>                  # authorization address, to open signed in to the account
    python3 board/tiktok_api.py code <account> <address|code>  # exchange the returned code for tokens
    python3 board/tiktok_api.py status                         # authorized accounts
    python3 board/tiktok_api.py read <account>                 # followers and public posts (records nothing)

Your app's client_key, client_secret and redirect_uri live in BOARD_SECRETS/tiktok/BOARD_TIKTOK_APP (default app.json);
one token file per account next to it (mode 600, never in git). The refresh token changes at each refresh and is
rewritten. `video.list` only returns public posts.
"""
import json, os, re, secrets, sys, time, urllib.parse, urllib.request, urllib.error

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import config  # noqa: E402
import former_names  # noqa: E402

SECRET_DIR = os.path.join(config.get("BOARD_SECRETS", os.path.join(config.ROOT, "contenu-secrets")), "tiktok")
APP = os.path.join(SECRET_DIR, config.get("BOARD_TIKTOK_APP", "app.json"))
SCOPES = "user.info.basic,user.info.stats,video.list"
AUTH = "https://www.tiktok.com/v2/auth/authorize/"
API = "https://open.tiktokapis.com"


class ApiDown(Exception):
    """No authorization, expired or revoked token, quota, sandbox."""


def file_path(account_id_value):
    return os.path.join(SECRET_DIR, f"{os.path.basename(account_id_value)}.json")


def available_flag(account_id_value):
    return os.path.exists(file_path(account_id_value)) and os.path.exists(APP)


def _read_json(path):
    with open(path, encoding="utf-8") as f:
        return json.load(f)


def app():
    try:
        return _read_json(APP)
    except (OSError, ValueError) as e:
        raise ApiDown(f"TikTok app not configured ({e})") from e


def _write_out(account_id_value, t):
    os.makedirs(SECRET_DIR, mode=0o700, exist_ok=True)
    tmp = file_path(account_id_value) + ".tmp"
    fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(fd, "w", encoding="utf-8") as f:
        json.dump(t, f)
    os.replace(tmp, file_path(account_id_value))


def _post(url, data_set, token_value=None, json_body=None):
    if json_body is not None:
        req = urllib.request.Request(url, data=json.dumps(json_body).encode(), method="POST")
        req.add_header("Content-Type", "application/json; charset=UTF-8")
    else:
        req = urllib.request.Request(url, data=urllib.parse.urlencode(data_set or {}).encode(), method="POST")
        req.add_header("Content-Type", "application/x-www-form-urlencoded")
    if token_value:
        req.add_header("Authorization", f"Bearer {token_value}")
    try:
        with urllib.request.urlopen(req, timeout=60) as r:
            return json.load(r)
    except urllib.error.HTTPError as e:
        body = e.read().decode("utf-8", "replace")
        if e.code in (400, 401, 403, 429):
            raise ApiDown(f"HTTP {e.code}: {body[:300]}") from e
        raise


def url_autorisation(account_id_value):
    a = app()
    state = f"{account_id_value}-{secrets.token_hex(4)}"
    return AUTH + "?" + urllib.parse.urlencode({"client_key": a["client_key"], "scope": SCOPES, "response_type": "code",
                                                "redirect_uri": a["redirect_uri"], "state": state}), state


def exchange_code(account_id_value, code):
    a = app()
    r = _post(f"{API}/v2/oauth/token/", {"client_key": a["client_key"], "client_secret": a["client_secret"], "code": code,
                                         "grant_type": "authorization_code", "redirect_uri": a["redirect_uri"]})
    if "access_token" not in r:
        raise ApiDown(f"exchange refused: {json.dumps(r)[:300]}")
    _record(account_id_value, r)
    return r


def _record(account_id_value, r):
    now = int(time.time())
    _write_out(account_id_value, {"open_id": r.get("open_id"), "access_token": r["access_token"],
                        "access_expire": now + int(r.get("expires_in", 7200)) - 60,
                        "refresh_token": r["refresh_token"],
                        "refresh_expire": now + int(r.get("refresh_expires_in", 15552000)),
                        "scope": r.get("scope"), "mis_a_jour": time.strftime("%Y-%m-%d %H:%M")})


def access_token_value(account_id_value):
    try:
        t = _read_json(file_path(account_id_value))
    except (OSError, ValueError) as e:
        raise ApiDown(f"no TikTok authorization for {account_id_value} ({e})") from e
    if t["access_expire"] > time.time():
        return t["access_token"], t
    if t["refresh_expire"] <= time.time():
        raise ApiDown("TikTok refresh token expired: authorize again (tiktok_api.py url)")
    a = app()
    r = _post(f"{API}/v2/oauth/token/", {"client_key": a["client_key"], "client_secret": a["client_secret"],
                                         "grant_type": "refresh_token", "refresh_token": t["refresh_token"]})
    if "access_token" not in r:
        raise ApiDown(f"refresh refused: {json.dumps(r)[:300]}")
    _record(account_id_value, r)
    return r["access_token"], _read_json(file_path(account_id_value))


def read_it(account, max_pages=10):
    """Raw answers: {"user": /v2/user/info/, "videos": [video.list items, every public post]}."""
    token_value, _ = access_token_value(account["id"])
    u_fields = "open_id,display_name,follower_count,following_count,likes_count,video_count"
    req = urllib.request.Request(f"{API}/v2/user/info/?fields={u_fields}")
    req.add_header("Authorization", f"Bearer {token_value}")
    try:
        with urllib.request.urlopen(req, timeout=60) as r:
            user = json.load(r)
    except urllib.error.HTTPError as e:
        raise ApiDown(f"user/info HTTP {e.code}: {e.read().decode('utf-8', 'replace')[:300]}") from e
    if (user.get("error") or {}).get("code") not in (None, "ok"):
        raise ApiDown(f"user/info: {json.dumps(user.get('error'))[:300]}")
    v_fields = "id,title,create_time,view_count,like_count,comment_count,share_count,cover_image_url"
    videos, cursor_value = [], None
    for _ in range(max_pages):
        body = {"max_count": 20}
        if cursor_value:
            body["cursor"] = cursor_value
        r = _post(f"{API}/v2/video/list/?fields={v_fields}", None, token_value, json_body=body)
        if (r.get("error") or {}).get("code") not in (None, "ok"):
            raise ApiDown(f"video/list: {json.dumps(r.get('error'))[:300]}")
        d = r.get("data") or {}
        videos += d.get("videos") or []
        if not d.get("has_more"):
            break
        cursor_value = d.get("cursor")
    return {"user": user, "videos": videos}


def main():
    import accounts, collect  # noqa: E401
    reg = accounts.Register(collect.ROOT, collect.number)

    def one(name_value):
        c = reg.per_id.get(name_value) or next((x for x in reg.accounts_list if x.get("plateforme") == "tiktok"
                                         and accounts.key_name(x.get("identifiant", "")) == accounts.key_name(name_value)), None)
        if not c or c.get("plateforme") != "tiktok":
            sys.exit(f"Unknown TikTok account: {name_value}")
        return c
    a = sys.argv[1:]
    if a[:1] in (["-h"], ["--help"]):
        print(__doc__)
        return
    a = [{"etat": "status", "lire": "read"}.get(a[0], a[0]), *a[1:]] if a else a
    if not a or a[0] not in ("url", "code", "status", "read") or (a[0] != "status" and len(a) < (3 if a[0] == "code" else 2)):
        sys.exit(__doc__)
    if a[0] == "status":
        for c in reg.accounts_list:
            if c.get("plateforme") == "tiktok":
                print(f"{c['id']:28} {'authorized' if available_flag(c['id']) else '-'}")
    elif a[0] == "url":
        print(url_autorisation(one(a[1])["id"])[0])
    elif a[0] == "code":
        m = re.search(r"[?&]code=([^&#]+)", a[2])
        code = urllib.parse.unquote(m.group(1)) if m else a[2]
        r = exchange_code(one(a[1])["id"], code)
        print(f"Authorized: {a[1]} (open_id {r.get('open_id')}), scopes {r.get('scope')}")
    else:
        r = read_it(one(a[1]))
        u = (r["user"].get("data") or {}).get("user") or {}
        print(json.dumps({"user": u, "videos": [(v["id"], v.get("view_count"), v.get("like_count"), v.get("comment_count"),
                                                 v.get("share_count")) for v in r["videos"]]}, ensure_ascii=False, indent=1))


former_names.install(__name__)

if __name__ == "__main__":
    main()
