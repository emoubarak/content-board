# Optional modules

Everything here is off until configured. Accounts, handles, browser profiles and registries stay in your content folder.

## Browser modules (browser-agents)

They drive a logged-in worker browser of [browser-agents](https://github.com/emoubarak/browser-agents). The column
`profil_agents` of `comptes.tsv` names the profile of each account.

| Module | Does | Never does |
|---|---|---|
| `tiktok_read.py` | followers, likes, post figures (official API first, TikTok Studio otherwise; `--profile-only` loads one page) | post, click |
| `tiktok_inbox.py` | reads comments and private messages | reply, like, accept, delete |
| `tiktok_prepare.py` | fills a post or carousel in TikTok Studio and reads the screen back | click Schedule, Publish or Post |

| Setting | Default | Meaning |
|---|---|---|
| `BOARD_BROWSER_ADMIN` | | `bin/admin` of your browser-agents; empty: browser modules off |
| `BOARD_BROWSER_HOME` | two folders above `bin/admin` | instance holding `data/` |
| `BOARD_BROWSER_CDP` | `127.0.0.1:93` | start of the debugging address of the workers in `podman ps` (`tiktok_inbox.py`) |

TikTok must be in French on the profile. `tiktok_prepare.py` also needs Pillow and `tesseract` with `fra`;
`tiktok_inbox.py` needs `websockets`.

## Phone module (adb)

`phone_instagram.py` posts a queued Reel through the Instagram app of an Android phone. **It taps Share itself** for the
entries you queued. It needs `adb`, `tesseract`, Pillow and the app in English. The phone should be dedicated to this or
idle: the module waits when another app is in the foreground.

| Setting | Default | Meaning |
|---|---|---|
| `BOARD_PHONE_ADB` | | adb serial or `host:port`; empty: off |
| `BOARD_PHONE_MODEL` | | `model:` of `adb devices -l`, to re-open adb over Wi-Fi after a reboot |
| `BOARD_PHONE_DIR` | `/sdcard/Movies/ContentBoard` | where the video is pushed, then removed |
| `BOARD_PHONE_STATE` | `$BOARD_STATE/phone-instagram` | queue (`file.jsonl`) and screen captures |
| `BOARD_INSTAGRAM_READER` | | script printing the public posts missing from the registry, to find the new link (for example `board/instagram_read.py`) |

## Readers without a browser

`comments_youtube.py`, `comments_meta.py` and `instagram_read.py` only read.

| Setting | Meaning |
|---|---|
| `BOARD_REPLY_ROUTINES` | a Python script of yours that drafts replies (`<script> attente\|arretes contenu-reponses` prints JSON); asked for pending drafts and stopped threads before the registry is rewritten |
| `BOARD_OFFLINE_CHECK` | your command run before `--all` readings, to mark accounts a platform took down |

## Sending approved replies

`send_replies.py` sends what you approved in your drafting tool (`BOARD_REPLY_ROUTINES`): YouTube through the Data API,
Facebook and Instagram through the Graph API. `--dry-run` sends nothing. Per-account limits come from the reply
settings.

TikTok has no API to answer a comment or a message, and this project ships no code that clicks Send for you. To handle
`ttc` and `ttm` drafts, point `BOARD_TIKTOK_SENDER` at a Python file of yours:

```python
import send_replies as S   # S.log, S.Postponed, S.Outdated, S.comment_row, S.one_line

def comment(account, comment_id, text, ref): ...
def message(account, conversation, text, ref, handle, since, follow_up): ...
def like(account, comment_id, ref): ...
```

Contract: call `S.log(ref, text, "tente")` right before the irreversible action and `S.log(ref, text, "envoye")` once
you have confirmed it (a like uses the text `S.LIKE`). Raise `S.Postponed` when nothing was done and you want to be
asked later (after a `"tente"`, log `"reporte"` first), `S.Outdated` when the draft no longer holds, any other
exception for a failure (after a `"tente"` with no click, log `"echec"`). Pacing and caps stay in the engine. Check the
rules of the platform before automating anything on it.

| Setting | Meaning |
|---|---|
| `BOARD_REPLY_ROUTINES` | your drafting tool (`valides`, `attente`, `publie`, `rejeter`, `aime`) |
| `BOARD_TIKTOK_SENDER` | optional sender of TikTok replies, as above; without it those drafts wait |

## Small helpers

| Command | Does |
|---|---|
| `offline.py status\|check\|mark\|restore` | accounts a platform took down; `check` probes Instagram (`meta_probe.py`) |
| `posting.py <project> <content> <account>` | may this content go out on this account (stopped, down, bio link) |
| `meta_tokens.py secret\|tokens [brand]` | read your app secret and tokens from your signed-in browser into `BOARD_META_ENV` (needs `websockets`) |
