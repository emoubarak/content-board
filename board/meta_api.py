#!/usr/bin/env python3
"""Minimal client of Meta's Graph API (Facebook Pages and Instagram professional accounts): Reels and photo carousels.

    python3 board/meta_api.py status    # which accounts have their tokens (never shown)
    python3 board/meta_api.py verify    # read each Page and Instagram account (writes nothing)

BOARD_META_ACCOUNTS maps registry accounts to a brand key: "fb-mybrand:MYBRAND,ig-mybrand:MYBRAND". The tokens live
in BOARD_META_ENV (default BOARD_SECRETS/meta.env, mode 600, never in git):

    META_APP_ID, META_APP_SECRET, META_USER_TOKEN_LONG   # long-lived user token (Instagram uploads)
    META_FB_<KEY>_ID, META_FB_<KEY>_TOKEN                # Facebook Page and its Page token
    META_IG_<KEY>_ID                                     # Instagram account linked to the Page

A brand listed in BOARD_META_OWN_APPS uses its own Meta app: META_APP_ID, META_APP_SECRET and META_USER_TOKEN_LONG
then take its suffix (META_APP_ID_<KEY>...).
"""
import json, os, sys, time, urllib.error, urllib.parse, urllib.request, uuid

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import config  # noqa: E402
import former_names  # noqa: E402

ENV = config.get("BOARD_META_ENV", os.path.join(config.get("BOARD_SECRETS", os.path.join(config.ROOT, "contenu-secrets")), "meta.env"))
VERSION = config.get("META_API_VERSION", "v25.0")
GRAPH = f"https://graph.facebook.com/{VERSION}"


def accounts_setting():
    """{account id: ("fb" | "ig", brand key)}, in the order of BOARD_META_ACCOUNTS."""
    out = {}
    for pair in config.names("BOARD_META_ACCOUNTS"):
        account, _, key = pair.partition(":")
        if key and account[:3] in ("fb-", "ig-"):
            out[account] = (account[:2], key.upper())
    return out


KEYS = accounts_setting()
APPS = {k.upper(): "_" + k.upper() for k in config.names("BOARD_META_OWN_APPS")}


class MetaDown(Exception):
    """Tokens missing or refused."""


def read_env(file_path=None):
    v = {}
    try:
        with open(file_path or ENV, encoding="utf-8") as f:
            for line in f:
                line = line.strip()
                if line and not line.startswith("#") and "=" in line:
                    k, x = line.split("=", 1)
                    v[k.strip()] = x.strip().strip('"')
    except OSError:
        pass
    return v


def write_env(values_list, file_path=None):
    """Add or replace keys, keep the rest, mode 600."""
    file_path = file_path or ENV
    v = read_env(file_path)
    v.update({k: x for k, x in values_list.items() if x})
    os.makedirs(os.path.dirname(file_path), exist_ok=True)
    fd = os.open(file_path, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(fd, "w") as f:
        f.write("".join(f"{k}={x}\n" for k, x in sorted(v.items())))


def target(account_id_value, env=None):
    """(kind, Graph id, token) of a registry account; MetaIndisponible if something is missing. Instagram uses the
    token of the linked Page."""
    env = env or read_env()
    if account_id_value not in KEYS:
        raise MetaDown(f"{account_id_value} is not a known Meta account (BOARD_META_ACCOUNTS)")
    sort_kind, key_name = KEYS[account_id_value]
    ident = env.get(f"META_{sort_kind.upper()}_{key_name}_ID")
    token_value = env.get(f"META_FB_{key_name}_TOKEN")
    if sort_kind == "ig":
        # Instagram's resumable upload (rupload.facebook.com) refuses the Page token (500 ProcessingFailedError)
        # and accepts the long-lived user token
        token_value = env.get("META_USER_TOKEN_LONG" + APPS.get(key_name, ""))
    if not ident or not token_value:
        raise MetaDown(f"Meta tokens of {account_id_value} are missing from {os.path.basename(ENV)}")
    return sort_kind, ident, token_value


def branch(account_id_value, env=None):
    """False for a brand whose own app is not connected yet (no id in the env file): readers skip it."""
    suffix = APPS.get(KEYS.get(account_id_value, ("", ""))[1], "")
    return not suffix or bool((env or read_env()).get("META_APP_ID" + suffix))


def call_item(method_name, file_path, token_value, params=None, body=None, headers_list=None, url=None, timeout=120):
    """Graph call; returns the JSON. The token goes in the Authorization header, never in a displayed address."""
    adr = url or f"{GRAPH}/{file_path.lstrip('/')}"
    if params and not body:
        adr += ("&" if "?" in adr else "?") + urllib.parse.urlencode(params)
        body = None
    elif params and body is None:
        body = urllib.parse.urlencode(params).encode()
    h = {"Authorization": f"OAuth {token_value}"}
    h.update(headers_list or {})
    req = urllib.request.Request(adr, data=body if method_name != "GET" else None, headers=h, method=method_name)
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            txt = r.read().decode() or "{}"
    except urllib.error.HTTPError as e:
        txt = e.read().decode(errors="replace")
        try:
            err = json.loads(txt).get("error", {})
        except ValueError:
            err = {}
        msg = f"Meta {e.code}: {err.get('message') or txt[:200]}"
        if e.code in (400, 401, 403) and err.get("code") in (190, 102, 10, 200, 283):
            raise MetaDown(msg)
        exc = RuntimeError(msg)
        exc.code, exc.sous_code = err.get("code"), err.get("error_subcode")   # 100/33: object not found
        raise exc
    try:
        return json.loads(txt)
    except ValueError:
        return {"brut": txt[:200]}


def post(file_path, token_value, **params):
    return call_item("POST", file_path, token_value, params={k: v for k, v in params.items() if v is not None})


def get(file_path, token_value, **params):
    return call_item("GET", file_path, token_value, params=params or None)


SINGLE_BLOCK = 40 * 1024 * 1024


def send_file(url, token_value, file_location, block=24 * 1024 * 1024):
    """Resumable upload (Instagram and Facebook Reels) in blocks: rupload cuts a request that lasts too long. Each block
    starts at the offset the server announces; a middle block answers PartialRequestError (retriable), which is normal.
    Up to BLOC_UNIQUE the file goes in one block (a short last block has been refused)."""
    size_of = os.path.getsize(file_location)
    if size_of <= SINGLE_BLOCK:
        block = size_of
    r, trials, error_text = {}, 0, ""
    with open(file_location, "rb") as f:
        offset = 0
        while offset < size_of:
            f.seek(offset)
            data_set = f.read(block)
            try:
                r = call_item("POST", "", token_value, body=data_set, url=url, timeout=600,
                          headers_list={"offset": str(offset), "file_size": str(size_of), "Content-Type": "application/octet-stream"})
            except RuntimeError as e:
                trials += 1
                error_text = str(e)
                if trials > 3:
                    raise RuntimeError(f"upload refused at byte {offset}: {e}")
                if " 429 " in f" {e} ".replace(":", " "):   # UploadRateLimitedError: announced back-off of 60 s
                    time.sleep(65)
                r = {}
            if r.get("success") is False:
                raise RuntimeError(f"upload refused at byte {offset}: {str(r)[:200]}")
            if r.get("success") or r.get("id"):
                return r
            time.sleep(3)   # rupload limits requests per second
            try:
                following = int(call_item("GET", "", token_value, url=url).get("offset", offset))
            except RuntimeError as e:
                if "429" not in str(e):
                    raise
                time.sleep(65)
                following = offset
            if following <= offset:
                trials += 1
                if trials > 3:
                    raise RuntimeError(f"the upload no longer progresses at byte {offset}: {(error_text or str(r))[:300]}")
            offset = following
    return r


# ---- Instagram: a Reel in two calls ------------------------------------------------------------------------------

def ig_holder(ig_id, token_value, caption, ai_flag=True, share_thread=True):
    """Create the container of a Reel sent by resumable upload. Returns (container id, upload address)."""
    r = post(f"{ig_id}/media", token_value, media_type="REELS", upload_type="resumable", caption=caption,
             is_ai_generated="true" if ai_flag else None, share_to_feed="true" if share_thread else None)
    return r["id"], r.get("uri") or f"https://rupload.facebook.com/ig-api-upload/{VERSION}/{r['id']}"


def ig_wait(holder, token_value, delai=600, step_size=10):
    end_value = time.time() + delai
    while time.time() < end_value:
        s = get(holder, token_value, fields="status_code,status")
        if s.get("status_code") == "FINISHED":
            return s
        if s.get("status_code") in ("ERROR", "EXPIRED"):
            raise RuntimeError(f"Instagram refused the media: {s.get('status')}")
        time.sleep(step_size)
    raise RuntimeError("Instagram did not finish processing the media in time")


def ig_publish(ig_id, holder, token_value):
    return post(f"{ig_id}/media_publish", token_value, creation_id=holder)["id"]


def ig_limit(ig_id, token_value):
    r = get(f"{ig_id}/content_publishing_limit", token_value, fields="quota_usage,config")
    d = (r.get("data") or [{}])[0]
    return d.get("quota_usage"), (d.get("config") or {}).get("quota_total")


# ---- Facebook: Page Reel ------------------------------------------------------------------------------------------

def fb_reel_debut(page_id, token_value):
    r = post(f"{page_id}/video_reels", token_value, upload_phase="start")
    return r["video_id"], r["upload_url"]


def fb_reel_fin(page_id, token_value, video_id, caption, state="PUBLISHED", when_at=None):
    """etat: PUBLISHED, SCHEDULED (with quand, a Unix timestamp) or DRAFT."""
    return post(f"{page_id}/video_reels", token_value, upload_phase="finish", video_id=video_id, video_state=state,
                description=caption, scheduled_publish_time=when_at if state == "SCHEDULED" else None)


def fb_delete(obj_id, token_value):
    return call_item("DELETE", obj_id, token_value)


# ---- Photo carousels ----------------------------------------------------------------------------------------------
# Instagram: one container per image (image_url, is_carousel_item), a CAROUSEL container (children, caption,
# is_ai_generated, refused on children), then media_publish; JPEG only, image fetched by Meta from a public address;
# no scheduling in the API. Facebook: photos sent published=false (temporary=true for a scheduled post), then /feed
# with attached_media.

def post_fichier(file_path, token_value, file_name, field_name="source", type_mime="image/jpeg", **params):
    """multipart/form-data POST of a local file, params as form fields."""
    limit_value = uuid.uuid4().hex
    body = b"".join(f'--{limit_value}\r\nContent-Disposition: form-data; name="{k}"\r\n\r\n{v}\r\n'.encode()
                     for k, v in params.items() if v is not None)
    with open(file_name, "rb") as f:
        body += (f'--{limit_value}\r\nContent-Disposition: form-data; name="{field_name}"; filename="{os.path.basename(file_name)}"\r\n'
                  f"Content-Type: {type_mime}\r\n\r\n").encode() + f.read() + f"\r\n--{limit_value}--\r\n".encode()
    return call_item("POST", file_path, token_value, body=body, headers_list={"Content-Type": f"multipart/form-data; boundary={limit_value}"})


def linked_page(account_id_value):
    """The Facebook Page account linked to an Instagram account: same brand key."""
    key_name = KEYS[account_id_value][1]
    return next(c for c, (s, k) in KEYS.items() if s == "fb" and k == key_name)


def fb_hidden_photo(page_id, token_value, file_name, temporaire=True):
    """Photo sent to the Page without being published. temporary=true is required for a scheduled post, and Meta
    deletes it if nothing publishes it. Returns its id."""
    return post_fichier(f"{page_id}/photos", token_value, file_name, published="false",
                        temporary="true" if temporaire else None)["id"]


def ig_wait_all(holders, token_value, delai=480, step_size=30, first_one=8):
    """Wait for every container to be FINISHED, reading their state rarely: Meta advises one read a minute and cuts off
    repeated reads ("(#4) Application request limit reached")."""
    end_value = time.time() + delai
    remaining = list(holders)
    time.sleep(first_one)
    while True:
        for c in list(remaining):
            s = get(c, token_value, fields="status_code,status")
            if s.get("status_code") in ("ERROR", "EXPIRED"):
                raise RuntimeError(f"Instagram refused the media {c}: {s.get('status')}")
            if s.get("status_code") == "FINISHED":
                remaining.remove(c)
        if not remaining:
            return
        if time.time() + step_size > end_value:
            raise RuntimeError("Instagram did not finish processing the media in time")
        time.sleep(step_size)


def fb_photo_urls(photo_ids, token_value):
    """Public addresses (Facebook CDN) of the photos, in order."""
    return [fb_photo_url(ph, token_value) for ph in photo_ids]


def fb_photo_url(photo_id, token_value):
    """Public signed address of the largest size of a photo: the one Instagram fetches."""
    imgs = get(photo_id, token_value, fields="images").get("images") or []
    if not imgs:
        raise RuntimeError(f"photo {photo_id} has no readable address (empty images field)")
    return max(imgs, key=lambda x: x.get("width") or 0)["source"]


def fb_post_photos(page_id, token_value, photos, caption, when_at=None):
    """Page post with several photos (attached_media); quand (Unix timestamp): scheduled by Meta. Returns the post id."""
    params = {f"attached_media[{i}]": json.dumps({"media_fbid": p}) for i, p in enumerate(photos)}
    params["message"] = caption
    if when_at:
        params.update(published="false", scheduled_publish_time=str(when_at), unpublished_content_type="SCHEDULED")
    return post(f"{page_id}/feed", token_value, **params)["id"]


def fb_read_post(post_id, token_value):
    return get(post_id, token_value, fields="is_published,scheduled_publish_time,message,"
                                      "attachments{media_type,subattachments.limit(30){media_type,target}}")


def ig_child(ig_id, token_value, image_url):
    """Container of one carousel image (no caption nor AI label: refused on a child)."""
    return post(f"{ig_id}/media", token_value, image_url=image_url, is_carousel_item="true")["id"]


def ig_carousel(ig_id, token_value, children, caption, ai_flag=True):
    return post(f"{ig_id}/media", token_value, media_type="CAROUSEL", children=",".join(children), caption=caption,
                is_ai_generated="true" if ai_flag else None)["id"]


def check():
    env = read_env()
    ok = True
    for cid in KEYS:
        try:
            sort_kind, ident, token_value = target(cid, env)
        except MetaDown as e:
            print(f"{cid}: {e}")
            ok = False
            continue
        try:
            if sort_kind == "fb":
                r = get(ident, token_value, fields="name,fan_count,instagram_business_account")
                print(f"{cid}: Page \"{r.get('name')}\", {r.get('fan_count', 0)} follower(s), "
                      f"linked Instagram account: {'yes' if r.get('instagram_business_account') else 'no'}")
            else:
                r = get(ident, token_value, fields="username,followers_count,media_count")
                usage, total = ig_limit(ident, token_value)
                print(f"{cid}: @{r.get('username')}, {r.get('followers_count', 0)} follower(s), {r.get('media_count', 0)} media, "
                      f"API posts over 24 h: {usage}/{total}")
        except (MetaDown, RuntimeError) as e:
            print(f"{cid}: {e}")
            ok = False
    return ok


def main():
    cmd = sys.argv[1] if len(sys.argv) > 1 else "status"
    if cmd in ("-h", "--help"):
        print(__doc__)
        return
    cmd = {"etat": "status", "verifier": "verify"}.get(cmd, cmd)
    if cmd == "status":
        env = read_env()
        for s in ["", *APPS.values()]:
            print(f"app{s}:", "yes" if env.get("META_APP_ID" + s) and env.get("META_APP_SECRET" + s) else "no")
        for cid in KEYS:
            try:
                target(cid, env)
                print(f"{cid}: tokens present")
            except MetaDown as e:
                print(f"{cid}: {e}")
    elif cmd == "verify":
        sys.exit(0 if check() else 1)
    else:
        sys.exit(__doc__)


former_names.install(__name__)

if __name__ == "__main__":
    main()
