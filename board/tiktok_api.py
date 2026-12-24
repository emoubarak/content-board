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

SECRETS = os.path.join(config.get("BOARD_SECRETS", os.path.join(config.ROOT, "contenu-secrets")), "tiktok")
APP = os.path.join(SECRETS, config.get("BOARD_TIKTOK_APP", "app.json"))
SCOPES = "user.info.basic,user.info.stats,video.list"
AUTH = "https://www.tiktok.com/v2/auth/authorize/"
API = "https://open.tiktokapis.com"


class ApiIndisponible(Exception):
    """No authorization, expired or revoked token, quota, sandbox."""


def chemin(compte_id):
    return os.path.join(SECRETS, f"{os.path.basename(compte_id)}.json")


def disponible(compte_id):
    return os.path.exists(chemin(compte_id)) and os.path.exists(APP)


def _lire_json(path):
    with open(path, encoding="utf-8") as f:
        return json.load(f)


def app():
    try:
        return _lire_json(APP)
    except (OSError, ValueError) as e:
        raise ApiIndisponible(f"TikTok app not configured ({e})") from e


def _ecrire(compte_id, t):
    os.makedirs(SECRETS, mode=0o700, exist_ok=True)
    tmp = chemin(compte_id) + ".tmp"
    fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(fd, "w", encoding="utf-8") as f:
        json.dump(t, f)
    os.replace(tmp, chemin(compte_id))


def _post(url, donnees, jeton=None, json_corps=None):
    if json_corps is not None:
        req = urllib.request.Request(url, data=json.dumps(json_corps).encode(), method="POST")
        req.add_header("Content-Type", "application/json; charset=UTF-8")
    else:
        req = urllib.request.Request(url, data=urllib.parse.urlencode(donnees or {}).encode(), method="POST")
        req.add_header("Content-Type", "application/x-www-form-urlencoded")
    if jeton:
        req.add_header("Authorization", f"Bearer {jeton}")
    try:
        with urllib.request.urlopen(req, timeout=60) as r:
            return json.load(r)
    except urllib.error.HTTPError as e:
        corps = e.read().decode("utf-8", "replace")
        if e.code in (400, 401, 403, 429):
            raise ApiIndisponible(f"HTTP {e.code}: {corps[:300]}") from e
        raise


def url_autorisation(compte_id):
    a = app()
    etat = f"{compte_id}-{secrets.token_hex(4)}"
    return AUTH + "?" + urllib.parse.urlencode({"client_key": a["client_key"], "scope": SCOPES, "response_type": "code",
                                                "redirect_uri": a["redirect_uri"], "state": etat}), etat


def echanger_code(compte_id, code):
    a = app()
    r = _post(f"{API}/v2/oauth/token/", {"client_key": a["client_key"], "client_secret": a["client_secret"], "code": code,
                                         "grant_type": "authorization_code", "redirect_uri": a["redirect_uri"]})
    if "access_token" not in r:
        raise ApiIndisponible(f"exchange refused: {json.dumps(r)[:300]}")
    _enregistrer(compte_id, r)
    return r


def _enregistrer(compte_id, r):
    now = int(time.time())
    _ecrire(compte_id, {"open_id": r.get("open_id"), "access_token": r["access_token"],
                        "access_expire": now + int(r.get("expires_in", 7200)) - 60,
                        "refresh_token": r["refresh_token"],
                        "refresh_expire": now + int(r.get("refresh_expires_in", 15552000)),
                        "scope": r.get("scope"), "mis_a_jour": time.strftime("%Y-%m-%d %H:%M")})


def jeton_acces(compte_id):
    try:
        t = _lire_json(chemin(compte_id))
    except (OSError, ValueError) as e:
        raise ApiIndisponible(f"no TikTok authorization for {compte_id} ({e})") from e
    if t["access_expire"] > time.time():
        return t["access_token"], t
    if t["refresh_expire"] <= time.time():
        raise ApiIndisponible("TikTok refresh token expired: authorize again (tiktok_api.py url)")
    a = app()
    r = _post(f"{API}/v2/oauth/token/", {"client_key": a["client_key"], "client_secret": a["client_secret"],
                                         "grant_type": "refresh_token", "refresh_token": t["refresh_token"]})
    if "access_token" not in r:
        raise ApiIndisponible(f"refresh refused: {json.dumps(r)[:300]}")
    _enregistrer(compte_id, r)
    return r["access_token"], _lire_json(chemin(compte_id))


def lire(compte, max_pages=10):
    """Raw answers: {"user": /v2/user/info/, "videos": [video.list items, every public post]}."""
    jeton, _ = jeton_acces(compte["id"])
    champs_u = "open_id,display_name,follower_count,following_count,likes_count,video_count"
    req = urllib.request.Request(f"{API}/v2/user/info/?fields={champs_u}")
    req.add_header("Authorization", f"Bearer {jeton}")
    try:
        with urllib.request.urlopen(req, timeout=60) as r:
            user = json.load(r)
    except urllib.error.HTTPError as e:
        raise ApiIndisponible(f"user/info HTTP {e.code}: {e.read().decode('utf-8', 'replace')[:300]}") from e
    if (user.get("error") or {}).get("code") not in (None, "ok"):
        raise ApiIndisponible(f"user/info: {json.dumps(user.get('error'))[:300]}")
    champs_v = "id,title,create_time,view_count,like_count,comment_count,share_count,cover_image_url"
    videos, curseur = [], None
    for _ in range(max_pages):
        corps = {"max_count": 20}
        if curseur:
            corps["cursor"] = curseur
        r = _post(f"{API}/v2/video/list/?fields={champs_v}", None, jeton, json_corps=corps)
        if (r.get("error") or {}).get("code") not in (None, "ok"):
            raise ApiIndisponible(f"video/list: {json.dumps(r.get('error'))[:300]}")
        d = r.get("data") or {}
        videos += d.get("videos") or []
        if not d.get("has_more"):
            break
        curseur = d.get("cursor")
    return {"user": user, "videos": videos}


def main():
    import accounts, collect  # noqa: E401
    reg = accounts.Registre(collect.RACINE, collect.nombre)

    def un(nom):
        c = reg.par_id.get(nom) or next((x for x in reg.comptes if x.get("plateforme") == "tiktok"
                                         and accounts.cle(x.get("identifiant", "")) == accounts.cle(nom)), None)
        if not c or c.get("plateforme") != "tiktok":
            sys.exit(f"Unknown TikTok account: {nom}")
        return c
    a = sys.argv[1:]
    if a[:1] in (["-h"], ["--help"]):
        print(__doc__)
        return
    a = [{"etat": "status", "lire": "read"}.get(a[0], a[0]), *a[1:]] if a else a
    if not a or a[0] not in ("url", "code", "status", "read") or (a[0] != "status" and len(a) < (3 if a[0] == "code" else 2)):
        sys.exit(__doc__)
    if a[0] == "status":
        for c in reg.comptes:
            if c.get("plateforme") == "tiktok":
                print(f"{c['id']:28} {'authorized' if disponible(c['id']) else '-'}")
    elif a[0] == "url":
        print(url_autorisation(un(a[1])["id"])[0])
    elif a[0] == "code":
        m = re.search(r"[?&]code=([^&#]+)", a[2])
        code = urllib.parse.unquote(m.group(1)) if m else a[2]
        r = echanger_code(un(a[1])["id"], code)
        print(f"Authorized: {a[1]} (open_id {r.get('open_id')}), scopes {r.get('scope')}")
    else:
        r = lire(un(a[1]))
        u = (r["user"].get("data") or {}).get("user") or {}
        print(json.dumps({"user": u, "videos": [(v["id"], v.get("view_count"), v.get("like_count"), v.get("comment_count"),
                                                 v.get("share_count")) for v in r["videos"]]}, ensure_ascii=False, indent=1))


if __name__ == "__main__":
    main()
