#!/usr/bin/env python3
"""Put the tokens of your own Meta app into BOARD_META_ENV, read from a browser you are signed in with (debugging
port, read only: nothing is clicked). No value is printed.

    python3 board/meta_tokens.py secret [brand]   # app page Settings > Basic open, "App secret" shown
    python3 board/meta_tokens.py tokens [brand]   # Graph API Explorer open with a generated user token:
                                                  # long-lived token, Page tokens, linked Instagram ids

`brand` names a brand of BOARD_META_OWN_APPS; without it, the app shared by the other brands. The app id and the Page
ids are those already in the env file; give them the first time with `--app-id ID` and `--page BRAND=ID`.

The Explorer token lasts about an hour; the app secret turns it into a 60-day token, and Page tokens taken from a
long-lived token do not expire. When Meta refuses the tokens later, "Generate Access Token" in the Explorer is enough,
then `tokens` again. META_CDP_PORT forces the debugging port, else every port of BOARD_BROWSER_CDP (default
127.0.0.1:93xx) is looked at.
"""
import argparse, asyncio, json, os, sys, urllib.request

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import config  # noqa: E402
import cli  # noqa: E402
import meta_api as M  # noqa: E402

SECRET_JS = r"""(()=>{const ls=[...document.querySelectorAll('input')].filter(i=>i.offsetParent&&/^[0-9a-f]{32}$/.test(i.value));
    return ls.length?ls[0].value:(([...document.body.innerText.matchAll(/\b[0-9a-f]{32}\b/g)].map(m=>m[0])[0])||null)})()"""
TOKEN_JS = """(()=>{const i=[...document.querySelectorAll('input')].find(x=>['Token d’accès','Access Token'].includes(x.placeholder));
    return i&&i.value||null})()"""


def debugging_ports():
    forced = os.environ.get("META_CDP_PORT")
    if forced:
        return [("127.0.0.1", forced)]
    host, _, start = config.get("BOARD_BROWSER_CDP", "127.0.0.1:93").partition(":")
    return [(host, f"{start}{n:02d}") for n in range(100)]


def tabs(url_part):
    for host, port in debugging_ports():
        try:
            with urllib.request.urlopen(f"http://{host}:{port}/json", timeout=1) as r:
                every = json.load(r)
        except Exception:  # noqa: BLE001 (nothing listens there)
            continue
        found = [t for t in every if t.get("type") == "page" and url_part in t.get("url", "")]
        if found:
            return found
    return []


def read_page(url_part, js):
    import websockets
    found = tabs(url_part)
    if not found:
        sys.exit(f"No tab \"{url_part}\" in a browser with a debugging port (see META_CDP_PORT).")

    async def go():
        async with websockets.connect(found[0]["webSocketDebuggerUrl"], max_size=None) as ws:
            await ws.send(json.dumps({"id": 1, "method": "Runtime.evaluate", "params": {"expression": js, "returnByValue": True}}))
            while True:
                r = json.loads(await ws.recv())
                if r.get("id") == 1:
                    return r["result"]["result"].get("value")
    return asyncio.run(go())


def suffix_of(brand):
    if not brand:
        return ""
    if brand.upper() not in M.APPS:
        sys.exit(f"{brand} is not in BOARD_META_OWN_APPS")
    return M.APPS[brand.upper()]


def app_id_of(suffix, given):
    app_id = given or M.read_env().get(f"META_APP_ID{suffix}")
    if not app_id:
        sys.exit(f"META_APP_ID{suffix} is unknown: give --app-id")
    return app_id


def secret(brand="", app_id=None):
    suffix = suffix_of(brand)
    app_id = app_id_of(suffix, app_id)
    value = read_page(f"apps/{app_id}/settings/basic", SECRET_JS)
    if not value:
        sys.exit("App secret unreadable: it is not shown (confirm your password, then \"Show\").")
    M.write_env({f"META_APP_ID{suffix}": app_id, f"META_APP_SECRET{suffix}": value})
    print(f"app secret stored in {os.path.basename(M.ENV)}")


def tokens(brand="", app_id=None, pages=()):
    suffix = suffix_of(brand)
    app_id = app_id_of(suffix, app_id)
    env = M.read_env()
    app_secret = env.get(f"META_APP_SECRET{suffix}")
    if not app_secret:
        sys.exit("Run \"secret\" first.")
    short = read_page("tools/explorer", TOKEN_JS)
    if not short:
        sys.exit("No token in the Explorer: \"Generate Access Token\" was not authorized.")
    r = M.call_item("GET", "oauth/access_token", short, params={"grant_type": "fb_exchange_token", "client_id": app_id,
                                                                "client_secret": app_secret, "fb_exchange_token": short})
    long_lived = r.get("access_token")
    if not long_lived:
        sys.exit("Exchange for a long-lived token refused.")
    out = {f"META_USER_TOKEN_LONG{suffix}": long_lived}
    found = M.get("me/accounts", long_lived, fields="id,name,access_token", limit="100").get("data", [])
    by_id = {p["id"]: p for p in found}
    wanted = {key: env.get(f"META_FB_{key}_ID") for _, key in M.KEYS.values() if M.APPS.get(key, "") == suffix}
    wanted.update({k.upper(): v for k, _, v in (p.partition("=") for p in pages)})
    for key, page_id in wanted.items():
        page = by_id.get(page_id)
        if not page:
            seen = ", ".join(f"{p['name']} {p['id']}" for p in found) or "none"
            print(f"{key}: Page {page_id or '(unknown, give --page)'} not in me/accounts (is the Page ticked in the "
                  f"authorization?). Pages seen: {seen}")
            continue
        out[f"META_FB_{key}_ID"] = page_id
        out[f"META_FB_{key}_TOKEN"] = page["access_token"]
        ig = M.get(page_id, page["access_token"], fields="instagram_business_account").get("instagram_business_account", {}).get("id")
        if ig:
            out[f"META_IG_{key}_ID"] = ig
        print(f"{key}: Page \"{page['name']}\" ok, Instagram account linked: {'yes' if ig else 'no'}")
    M.write_env(out)
    print(f"tokens stored in {os.path.basename(M.ENV)}")


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("step", choices=("secret", "tokens"))
    ap.add_argument("brand", nargs="?", default="")
    ap.add_argument("--app-id")
    ap.add_argument("--page", action="append", default=[], metavar="BRAND=ID")
    a = ap.parse_args(cli.translate(argv, commands={"jetons": "tokens"}))
    if a.step == "secret":
        secret(a.brand, a.app_id)
    else:
        tokens(a.brand, a.app_id, a.page)


if __name__ == "__main__":
    main()
