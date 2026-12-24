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


CLES = accounts_setting()
APPLIS = {k.upper(): "_" + k.upper() for k in config.names("BOARD_META_OWN_APPS")}


class MetaIndisponible(Exception):
    """Tokens missing or refused."""


def lire_env(chemin=None):
    v = {}
    try:
        with open(chemin or ENV, encoding="utf-8") as f:
            for line in f:
                line = line.strip()
                if line and not line.startswith("#") and "=" in line:
                    k, x = line.split("=", 1)
                    v[k.strip()] = x.strip().strip('"')
    except OSError:
        pass
    return v


def ecrire_env(valeurs, chemin=None):
    """Add or replace keys, keep the rest, mode 600."""
    chemin = chemin or ENV
    v = lire_env(chemin)
    v.update({k: x for k, x in valeurs.items() if x})
    os.makedirs(os.path.dirname(chemin), exist_ok=True)
    fd = os.open(chemin, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(fd, "w") as f:
        f.write("".join(f"{k}={x}\n" for k, x in sorted(v.items())))


def cible(compte_id, env=None):
    """(kind, Graph id, token) of a registry account; MetaIndisponible if something is missing. Instagram uses the
    token of the linked Page."""
    env = env or lire_env()
    if compte_id not in CLES:
        raise MetaIndisponible(f"{compte_id} is not a known Meta account (BOARD_META_ACCOUNTS)")
    sorte, cle = CLES[compte_id]
    ident = env.get(f"META_{sorte.upper()}_{cle}_ID")
    jeton = env.get(f"META_FB_{cle}_TOKEN")
    if sorte == "ig":
        # Instagram's resumable upload (rupload.facebook.com) refuses the Page token (500 ProcessingFailedError)
        # and accepts the long-lived user token
        jeton = env.get("META_USER_TOKEN_LONG" + APPLIS.get(cle, ""))
    if not ident or not jeton:
        raise MetaIndisponible(f"Meta tokens of {compte_id} are missing from {os.path.basename(ENV)}")
    return sorte, ident, jeton


def branche(compte_id, env=None):
    """False for a brand whose own app is not connected yet (no id in the env file): readers skip it."""
    suffixe = APPLIS.get(CLES.get(compte_id, ("", ""))[1], "")
    return not suffixe or bool((env or lire_env()).get("META_APP_ID" + suffixe))


def appel(methode, chemin, jeton, params=None, corps=None, entetes=None, url=None, timeout=120):
    """Graph call; returns the JSON. The token goes in the Authorization header, never in a displayed address."""
    adr = url or f"{GRAPH}/{chemin.lstrip('/')}"
    if params and not corps:
        adr += ("&" if "?" in adr else "?") + urllib.parse.urlencode(params)
        corps = None
    elif params and corps is None:
        corps = urllib.parse.urlencode(params).encode()
    h = {"Authorization": f"OAuth {jeton}"}
    h.update(entetes or {})
    req = urllib.request.Request(adr, data=corps if methode != "GET" else None, headers=h, method=methode)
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
            raise MetaIndisponible(msg)
        exc = RuntimeError(msg)
        exc.code, exc.sous_code = err.get("code"), err.get("error_subcode")   # 100/33: object not found
        raise exc
    try:
        return json.loads(txt)
    except ValueError:
        return {"brut": txt[:200]}


def post(chemin, jeton, **params):
    return appel("POST", chemin, jeton, params={k: v for k, v in params.items() if v is not None})


def get(chemin, jeton, **params):
    return appel("GET", chemin, jeton, params=params or None)


BLOC_UNIQUE = 40 * 1024 * 1024


def envoyer_fichier(url, jeton, chemin_fichier, bloc=24 * 1024 * 1024):
    """Resumable upload (Instagram and Facebook Reels) in blocks: rupload cuts a request that lasts too long. Each block
    starts at the offset the server announces; a middle block answers PartialRequestError (retriable), which is normal.
    Up to BLOC_UNIQUE the file goes in one block (a short last block has been refused)."""
    taille = os.path.getsize(chemin_fichier)
    if taille <= BLOC_UNIQUE:
        bloc = taille
    r, essais, erreur = {}, 0, ""
    with open(chemin_fichier, "rb") as f:
        offset = 0
        while offset < taille:
            f.seek(offset)
            donnees = f.read(bloc)
            try:
                r = appel("POST", "", jeton, corps=donnees, url=url, timeout=600,
                          entetes={"offset": str(offset), "file_size": str(taille), "Content-Type": "application/octet-stream"})
            except RuntimeError as e:
                essais += 1
                erreur = str(e)
                if essais > 3:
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
                suivant = int(appel("GET", "", jeton, url=url).get("offset", offset))
            except RuntimeError as e:
                if "429" not in str(e):
                    raise
                time.sleep(65)
                suivant = offset
            if suivant <= offset:
                essais += 1
                if essais > 3:
                    raise RuntimeError(f"the upload no longer progresses at byte {offset}: {(erreur or str(r))[:300]}")
            offset = suivant
    return r


# ---- Instagram: a Reel in two calls ------------------------------------------------------------------------------

def ig_conteneur(ig_id, jeton, legende, ia=True, partage_fil=True):
    """Create the container of a Reel sent by resumable upload. Returns (container id, upload address)."""
    r = post(f"{ig_id}/media", jeton, media_type="REELS", upload_type="resumable", caption=legende,
             is_ai_generated="true" if ia else None, share_to_feed="true" if partage_fil else None)
    return r["id"], r.get("uri") or f"https://rupload.facebook.com/ig-api-upload/{VERSION}/{r['id']}"


def ig_attendre(conteneur, jeton, delai=600, pas=10):
    fin = time.time() + delai
    while time.time() < fin:
        s = get(conteneur, jeton, fields="status_code,status")
        if s.get("status_code") == "FINISHED":
            return s
        if s.get("status_code") in ("ERROR", "EXPIRED"):
            raise RuntimeError(f"Instagram refused the media: {s.get('status')}")
        time.sleep(pas)
    raise RuntimeError("Instagram did not finish processing the media in time")


def ig_publier(ig_id, conteneur, jeton):
    return post(f"{ig_id}/media_publish", jeton, creation_id=conteneur)["id"]


def ig_limite(ig_id, jeton):
    r = get(f"{ig_id}/content_publishing_limit", jeton, fields="quota_usage,config")
    d = (r.get("data") or [{}])[0]
    return d.get("quota_usage"), (d.get("config") or {}).get("quota_total")


# ---- Facebook: Page Reel ------------------------------------------------------------------------------------------

def fb_reel_debut(page_id, jeton):
    r = post(f"{page_id}/video_reels", jeton, upload_phase="start")
    return r["video_id"], r["upload_url"]


def fb_reel_fin(page_id, jeton, video_id, legende, etat="PUBLISHED", quand=None):
    """etat: PUBLISHED, SCHEDULED (with quand, a Unix timestamp) or DRAFT."""
    return post(f"{page_id}/video_reels", jeton, upload_phase="finish", video_id=video_id, video_state=etat,
                description=legende, scheduled_publish_time=quand if etat == "SCHEDULED" else None)


def fb_supprimer(objet_id, jeton):
    return appel("DELETE", objet_id, jeton)


# ---- Photo carousels ----------------------------------------------------------------------------------------------
# Instagram: one container per image (image_url, is_carousel_item), a CAROUSEL container (children, caption,
# is_ai_generated, refused on children), then media_publish; JPEG only, image fetched by Meta from a public address;
# no scheduling in the API. Facebook: photos sent published=false (temporary=true for a scheduled post), then /feed
# with attached_media.

def post_fichier(chemin, jeton, fichier, champ="source", type_mime="image/jpeg", **params):
    """multipart/form-data POST of a local file, params as form fields."""
    limite = uuid.uuid4().hex
    corps = b"".join(f'--{limite}\r\nContent-Disposition: form-data; name="{k}"\r\n\r\n{v}\r\n'.encode()
                     for k, v in params.items() if v is not None)
    with open(fichier, "rb") as f:
        corps += (f'--{limite}\r\nContent-Disposition: form-data; name="{champ}"; filename="{os.path.basename(fichier)}"\r\n'
                  f"Content-Type: {type_mime}\r\n\r\n").encode() + f.read() + f"\r\n--{limite}--\r\n".encode()
    return appel("POST", chemin, jeton, corps=corps, entetes={"Content-Type": f"multipart/form-data; boundary={limite}"})


def page_reliee(compte_id):
    """The Facebook Page account linked to an Instagram account: same brand key."""
    cle = CLES[compte_id][1]
    return next(c for c, (s, k) in CLES.items() if s == "fb" and k == cle)


def fb_photo_cachee(page_id, jeton, fichier, temporaire=True):
    """Photo sent to the Page without being published. temporary=true is required for a scheduled post, and Meta
    deletes it if nothing publishes it. Returns its id."""
    return post_fichier(f"{page_id}/photos", jeton, fichier, published="false",
                        temporary="true" if temporaire else None)["id"]


def ig_attendre_tous(conteneurs, jeton, delai=480, pas=30, premiere=8):
    """Wait for every container to be FINISHED, reading their state rarely: Meta advises one read a minute and cuts off
    repeated reads ("(#4) Application request limit reached")."""
    fin = time.time() + delai
    restants = list(conteneurs)
    time.sleep(premiere)
    while True:
        for c in list(restants):
            s = get(c, jeton, fields="status_code,status")
            if s.get("status_code") in ("ERROR", "EXPIRED"):
                raise RuntimeError(f"Instagram refused the media {c}: {s.get('status')}")
            if s.get("status_code") == "FINISHED":
                restants.remove(c)
        if not restants:
            return
        if time.time() + pas > fin:
            raise RuntimeError("Instagram did not finish processing the media in time")
        time.sleep(pas)


def fb_photo_urls(photo_ids, jeton):
    """Public addresses (Facebook CDN) of the photos, in order."""
    return [fb_photo_url(ph, jeton) for ph in photo_ids]


def fb_photo_url(photo_id, jeton):
    """Public signed address of the largest size of a photo: the one Instagram fetches."""
    imgs = get(photo_id, jeton, fields="images").get("images") or []
    if not imgs:
        raise RuntimeError(f"photo {photo_id} has no readable address (empty images field)")
    return max(imgs, key=lambda x: x.get("width") or 0)["source"]


def fb_post_photos(page_id, jeton, photos, legende, quand=None):
    """Page post with several photos (attached_media); quand (Unix timestamp): scheduled by Meta. Returns the post id."""
    params = {f"attached_media[{i}]": json.dumps({"media_fbid": p}) for i, p in enumerate(photos)}
    params["message"] = legende
    if quand:
        params.update(published="false", scheduled_publish_time=str(quand), unpublished_content_type="SCHEDULED")
    return post(f"{page_id}/feed", jeton, **params)["id"]


def fb_lire_post(post_id, jeton):
    return get(post_id, jeton, fields="is_published,scheduled_publish_time,message,"
                                      "attachments{media_type,subattachments.limit(30){media_type,target}}")


def ig_enfant(ig_id, jeton, image_url):
    """Container of one carousel image (no caption nor AI label: refused on a child)."""
    return post(f"{ig_id}/media", jeton, image_url=image_url, is_carousel_item="true")["id"]


def ig_carrousel(ig_id, jeton, enfants, legende, ia=True):
    return post(f"{ig_id}/media", jeton, media_type="CAROUSEL", children=",".join(enfants), caption=legende,
                is_ai_generated="true" if ia else None)["id"]


def verifier():
    env = lire_env()
    ok = True
    for cid in CLES:
        try:
            sorte, ident, jeton = cible(cid, env)
        except MetaIndisponible as e:
            print(f"{cid}: {e}")
            ok = False
            continue
        try:
            if sorte == "fb":
                r = get(ident, jeton, fields="name,fan_count,instagram_business_account")
                print(f"{cid}: Page \"{r.get('name')}\", {r.get('fan_count', 0)} follower(s), "
                      f"linked Instagram account: {'yes' if r.get('instagram_business_account') else 'no'}")
            else:
                r = get(ident, jeton, fields="username,followers_count,media_count")
                usage, total = ig_limite(ident, jeton)
                print(f"{cid}: @{r.get('username')}, {r.get('followers_count', 0)} follower(s), {r.get('media_count', 0)} media, "
                      f"API posts over 24 h: {usage}/{total}")
        except (MetaIndisponible, RuntimeError) as e:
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
        env = lire_env()
        for s in ["", *APPLIS.values()]:
            print(f"app{s}:", "yes" if env.get("META_APP_ID" + s) and env.get("META_APP_SECRET" + s) else "no")
        for cid in CLES:
            try:
                cible(cid, env)
                print(f"{cid}: tokens present")
            except MetaIndisponible as e:
                print(f"{cid}: {e}")
    elif cmd == "verify":
        sys.exit(0 if verifier() else 1)
    else:
        sys.exit(__doc__)


if __name__ == "__main__":
    main()
