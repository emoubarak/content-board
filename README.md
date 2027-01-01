<div align="center">

# content-board

**One self-hosted place for everything you publish: series make the videos and posts, you approve in Today, it publishes and learns. Plain files, no database.**

[![License: MIT](https://img.shields.io/badge/license-MIT-3a9bff)](LICENSE)
![Python 3.11+](https://img.shields.io/badge/python-3.11%2B-3a9bff)
![Zero Database](https://img.shields.io/badge/storage-plain%20TSV%20%2B%20JSON-30d158)

<p>
  <a href="#install">Quick Start</a> ·
  <a href="#run-the-demo">Demo</a> ·
  <a href="#what-it-does">Features</a>
</p>

<img src="docs/home.png" alt="Today, the first page of content-board, on synthetic demo content" width="95%">

</div>

---

- **Series with a trust level:** each one practices, asks you, or runs on its own, and is demoted by itself when it fails.
- **Today shows decisions only:** approve a video, a week of posts or a reply, from a desk or a phone.
- **Videos and posts together:** TikTok, YouTube, Instagram, Facebook, LinkedIn, X and Farcaster, by project.
- **Plain TSV & JSON in git:** no database, readable by your scripts and agents, which use the same commands as the page.

## Install

```sh
git clone https://github.com/mahdidaemon/content-board && cd content-board
mkdir -p ~/.local/bin
ln -s "$PWD/content-board" ~/.local/bin/content-board
content-board install            # config if absent, systemd user unit, not enabled
content-board doctor
```

In an empty home folder, `doctor` prints:

```
[ok] python: 3.14
[ok] config: ~/.config/content-board/config.toml
[warning] content folder: ~/.config/content-board/content
[ok] browser modules: off (BOARD_BROWSER_ADMIN is not set)
[ok] ffmpeg: thumbnails
[ok] git: commits of the registries
```

### Run the demo

Python 3.11 or later on Linux or macOS. The page and the YouTube publisher use the standard library only; photo
carousels need Pillow. `ffmpeg` is used for thumbnails when present.

```sh
python3 demo/make_demo.py /tmp/board-demo   # demo content written to /tmp/board-demo
BOARD_ROOT=/tmp/board-demo python3 board/server.py     # http://127.0.0.1:8430
```

## What it does

- Today: what waits for your decision, what is being made, what goes out next. A publication that may already be out is
  never sent again until you have looked at the profile and answered.
- Series: who makes what, the formats that work, your corrections kept as rules, orders, trust ([docs/series.md](docs/series.md)).
- Pieces: calendar and library of every video and post; drop a finished video to send it down the same path.
- Results: views and followers gained over 7 or 28 days, by account and by format.
- Connections: accounts, makers, scouts, agents. Scripts editor that never overwrites a newer version.
- "What do you want?": one sentence becomes an order or a new series, shown to you before anything is created.
- Written posts: a week of LinkedIn, X or Farcaster posts from your own documents ([docs/posts.md](docs/posts.md)).
- Accounts: dated readings of followers and views, alerts (stale reading, same content on two accounts, posting pace).
- Project tabs: ideas, video formats and art directions compared by views, catch-up matrix, music and LoRA files.
- Guides: your own Markdown files with search.
- Reply drafts for comments and messages, written by the model you configure, for you to approve.
- A command line (`board/ledger.py`) that writes the same files, for your scripts and agents.

The page records your decisions; `content-board deliver` publishes what you approved, and nothing else. A piece taken down
from an account after your yes is not sent there again by itself. Publishing and
collection are separate command line tools: official APIs first, plus [optional modules](docs/modules.md) that drive a browser or a phone and are off until you
configure them.

## What is automated, what is left to you

| Platform | Automated | Left to you |
|---|---|---|
| TikTok | figures (Display API, or TikTok Studio through browsie); comments and messages read; a post or carousel filled in TikTok Studio and read back | **the final Schedule, Publish or Post click**, unless you write the button and your own words allowing it in the series; the sound, sending replies, logins and captchas |
| YouTube | upload and release (`publish_youtube.py`, Data API); comments read | authorizing the channel, writing and approving replies |
| Facebook | Reels published or scheduled (`publish_meta.py`, Graph API); comments read | app and tokens, writing and approving replies |
| Instagram | Reels and carousels (`publish_meta.py`); figures and comments read | app and tokens, writing and approving replies, deciding what to queue |
| Instagram without a Facebook Page | a queued Reel posted by an Android phone, **including the Share tap** at its time | queuing it, anything unexpected on screen |

| LinkedIn | a week of posts drafted, then scheduled through Buffer | the Buffer account, approving |
| X, Farcaster | posts drafted, then typed in a logged-in browser, or sent by X's API | approving, and the final click unless the account allows it |

Replies can be drafted by the model you choose (`content-board replies`). `send_replies.py` sends the ones you approved on
YouTube, Facebook and Instagram; TikTok replies need a sender of your own ([modules](docs/modules.md)). An attempted
Facebook or Instagram reply left unconfirmed is checked through the Graph API first: a reply with the same text marks it
sent, and one still absent after an hour is logged as failed and sent again on the next run. Statistics are
collected when you run these commands, from your own timers.

## Publishers

```sh
python3 board/youtube_api.py authorize <account> --client client_secret.json
python3 board/publish_youtube.py <project> <content> --account <account> --caption caption.txt --dry-run
python3 board/publish_meta.py <project> <content> --account <fb-account>,<ig-account> --dry-run
python3 board/publish_meta.py --queue-due     # from a timer: publishes the Instagram entries that are due
```

`--dry-run` runs the checks without any network call. Meta needs your own app, its tokens and
`BOARD_META_ACCOUNTS`; see `python3 board/meta_api.py --help`.

## Scope

- Owns the record of what was published where, the dated figures, the comment and message registries, and the publishing commands above.
- Does not publish a piece you have not approved, unless you set its series to run on its own. Does not send a reply you have not approved.
- Does not schedule its own runs: [Routines](https://github.com/mahdidaemon/routines), cron or timers start them.
- Works with [browsie](https://github.com/mahdidaemon/browsie) if present (TikTok Studio, comments and messages). Without it those modules are off; the TikTok Display API still reads figures. `tiktok_prepare.py` reads the browsie database, read only, to check that the profile is free.
- Works with `gh` if `BOARD_TICKETS` is on. Without it, no issue is opened, commented or closed.
- Commits and pushes your registries with `git` only if `BOARD_AUTOCOMMIT` is on.

## Data sources

Links checked 2026-12-24.

- Your projects, accounts and readings: local TSV and JSON files.
- YouTube upload and comments: official [Data API](https://developers.google.com/youtube/v3/determine_quota_cost) ([comment threads](https://developers.google.com/youtube/v3/docs/commentThreads/list)).
- Instagram publishing, figures and comments: official Graph API ([publishing](https://developers.facebook.com/docs/instagram-platform/content-publishing/), [comments](https://developers.facebook.com/docs/instagram-platform/comment-moderation)), professional accounts. This tool uses the Facebook Login path only.
- Instagram figures without an API token: public pages over plain HTTP, no login. Instagram may block it, and the reader stops when it does. Its terms were not verified (page did not load).
- Instagram posting through the phone module: the Instagram app over `adb`, for setups without a Facebook Page. The official API has an Instagram Login path for professional accounts, which this tool does not implement. Automating the app can get an account restricted or banned.
- Facebook Reels: official [Reels publishing API](https://developers.facebook.com/docs/video-api/guides/reels-publishing/), Pages only.
- TikTok figures: official [Display API](https://developers.tiktok.com/doc/display-api-overview), with TikTok Studio through browsie as fallback.
- TikTok comments and messages: browser. The Display API does not list them.
- TikTok post preparation: browser. The official [Content Posting API](https://developers.tiktok.com/doc/content-posting-api-get-started) keeps posts private until the app passes an audit.
- TikTok risk: its [terms](https://www.tiktok.com/legal/page/row/terms-of-service/en) forbid scraping with automated tools and allow suspending or terminating the account.

## Use

`content-board --help` lists the verbs and modules; `content-board serve` runs the page.

## Configuration

Point `BOARD_ROOT` at your content folder. Settings are in [docs/instance.md](docs/instance.md), file formats in
[docs/data.md](docs/data.md).

```sh
BOARD_ROOT=~/content python3 board/ledger.py new-account --platform youtube --handle @example --project demo
```

## Tests

```sh
python3 -m unittest discover -s tests
```

They run offline on generated content. The carousel checks need Pillow, the written posts' pictures need Chrome.

## Works with

- Works with [browsie](https://github.com/mahdidaemon/browsie) if present: TikTok Studio, comments, messages and post preparation. Without it those modules are off.
- Works with `gh` if `BOARD_TICKETS` is on; without it no issue is touched.
- Works with an Android phone over `adb` for the Instagram phone module; without it that module is off.

## Design

- Plain TSV and JSON files are the database; readings are appended, never edited.
- The server only serves files the collector listed: the browser never sends a path.
- Writes need a custom header, a known host name and a matching origin. There is no login: keep it on a private network.
- Git commits of registries and follow-up issues are off unless switched on.
- Calm open-canvas chrome: headers and bottom bars use spacing or a soft canvas fade instead of divider rules, status banners are inline dot and text, and the desktop script composer floats compactly (screenshots in `docs/screenshots/`).

## Known limits

- File names, stored values, API fields, `ledger.py` command names in French and code identifiers remain French in
  places (the tool was first written for French use). Stored key names are read in both languages.
- No scheduler is included: run `deliver` and the collection commands from cron, systemd timers or Routines.
- The TikTok readers accept a French or English interface; the English wording has not been checked on a live page,
  and on an English page a post's visibility is not updated. `tiktok-prepare` needs a French TikTok Studio.
- The publishers are tested against a fake HTTP layer; this version has not posted to a real account.
- The Instagram queue only advances while something runs `--queue-due`.
- The earlier page stays at `/classic` for scripts, styles, guides and account details; the new page opens it where needed.

## License

MIT. See `THIRD_PARTY_NOTICES` for bundled files.
