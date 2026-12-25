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

## Reply drafts

`content-board replies` drafts answers to the comments and private messages waiting in your registries, with the model
you configured (see `BOARD_ENGINE` in [instance.md](instance.md)). **It sends nothing**: a scheduler that sets
`ROUTINES_PASSAGE` gets `brouillons.json` (one draft per reply) for you to approve; without it the drafts are only printed.

Voice, rules, length limits and sorting are per account in `comptes/reponses.toml` (or `replies.toml`):

```toml
[default]
voice = "Answer in the language of the comment, short and natural."
rules = ["No reply to spam, insults or bare emojis."]
limit = 150
[accounts."tt-example"]
messages = true
allowed_links = ["example.org"]     # a draft with any other link or phone number is set aside
context = ["project/replies-sheet.md"]
```

Sorting and offers are optional. A shared profile is `[sorting_profiles.<name>]`, used by an account with
`sorting = "<name>"`; any of its keys can be replaced in the account:

| Key | Meaning |
|---|---|
| `sorting` | the model first judges each comment (relevant, type, violence, offer); only the relevant ones are drafted |
| `criteria` | lines telling the model what is relevant |
| `selection = "criteria"` | no quota: a draft for a help request, a question, a testimony with substance, a running conversation or a much liked comment |
| `max_drafts`, `priorities` | without `selection`: cap per run, and the order (`help`, `testimony`, `question`) |
| `per_video_share` | with `selection`: largest share of the comments of a video that get a reply |
| `exits`, `exit_share`, `exit_rules` | offers a reply may point to (`test`, `book`, `story`), their largest share over 7 days, and how to word them |
| `exit_where`, `character` | where your link is, and the name the offer speaks of |
| `track` | the model names a track per reply; a closing question is kept only on the `question` track |
| `no_help_numbers` | sentences giving a helpline or emergency number are removed |

The guards run in code, whatever the model writes: allowed links and numbers, no URL in comments that would not be
clickable, no question under a testimony, offers and prices only where the code grants them.

The engine protocol a command may follow: exit 3 for invalid JSON, exit 4 and a `[tool] usage-limit {"reprise": epoch}`
line on stderr for an exhausted limit (nothing is marked, the run exits 4 and writes `bilan.json`).

## Readers without a browser

`youtube_read.py`, `facebook_read.py`, `comments_youtube.py`, `comments_meta.py` and `instagram_read.py` only read.

`youtube_read.py` uses the official API once a channel is authorized (`youtube_api.py authorize`; shares need the
`yt-analytics.readonly` scope in `BOARD_YOUTUBE_EXTRA_SCOPES`). Without it, or when the API is unavailable, it uses
`yt-dlp` (on the PATH) for public videos and, if browser modules are on, YouTube Studio in French for private ones.
`--api-only` never falls back. A private video queued by `publish_youtube.py` for a later release is read as scheduled.
`youtube_api.py visibility <account> <video id> public|private` changes a video now and removes its publishing date.

`facebook_read.py` uses the tokens of `meta_api.py`; it also attaches to the registry the link of a Reel scheduled in
Meta Business Suite once it is out.

| Setting | Meaning |
|---|---|
| `BOARD_REPLY_ROUTINES` | a Python script of yours that drafts replies (`<script> attente\|arretes contenu-reponses` prints JSON); asked for pending drafts and stopped threads before the registry is rewritten |
| `BOARD_OFFLINE_CHECK` | your command run before `--all` readings, to mark accounts a platform took down |
