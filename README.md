# Content board

A self-hosted web page to follow what you publish: several projects, accounts and platforms, one folder of plain files.
For a solo creator or a small team who keeps video and post projects in a git repository and wants to see what is
scheduled, what is online and how it performs.

![Home page on the synthetic demo content](docs/home.png)

## What it does

- Home: views and followers gained over 7 or 28 days, accounts with nothing scheduled, best posts.
- Calendar (one account per row), library of content, scripts editor that never overwrites a newer version.
- Accounts: dated readings of followers and views, alerts (stale reading, same content on two accounts, posting pace).
- Project tabs: ideas, video formats and art directions compared by views, catch-up matrix, music and LoRA files.
- Guides: your own Markdown files with search.
- A command line (`board/ledger.py`) that writes the same files, for your scripts and agents.

The page reads and records. One optional command publishes: `board/publish_youtube.py` uploads or schedules a video
with the official YouTube Data API and records it. No statistics are fetched from the platforms: your own tools do that
and record the result through `ledger.py`.

## YouTube publisher

```sh
python3 board/youtube_api.py authorize <account> --client client_secret.json
python3 board/publish_youtube.py <project> <content> --compte <account> --legende caption.txt --essai
```

`--essai` shows what would be sent without any network call. Without it the video is uploaded to your channel, within
the quota of your Google Cloud project. See `--help` for scheduling and the upload queue.

## Run the demo

Python 3.11 or later, standard library only, on Linux or macOS. `ffmpeg` is used for thumbnails when present.

```sh
python3 demo/make_demo.py /tmp/board-demo
BOARD_ROOT=/tmp/board-demo python3 board/server.py     # http://127.0.0.1:8430
```

## Use it on your content

Point `BOARD_ROOT` at your content folder. Settings are in [docs/instance.md](docs/instance.md), file formats in
[docs/data.md](docs/data.md).

```sh
BOARD_ROOT=~/content python3 board/ledger.py nouveau-compte --plateforme youtube --identifiant @example --projet demo
```

## Tests

```sh
python3 -m unittest discover -s tests
```

They run offline on generated content.

## Design

- Plain TSV and JSON files are the database; readings are appended, never edited.
- The server only serves files the collector listed: the browser never sends a path.
- Writes need a custom header, a known host name and a matching origin. There is no login: keep it on a private network.
- Git commits of registries and follow-up issues are off unless switched on.

## Known limits

- File names, stored values and several command names, API fields and code identifiers are in French (the tool was
  first written for French use). The page itself is in English. See the glossary in [docs/data.md](docs/data.md).
- No statistics connector, and no publisher for platforms other than YouTube.
- The YouTube publisher is tested against a fake HTTP layer; this version has not uploaded to a real channel.
- The front end is one large JavaScript file.

## License

MIT. See `THIRD_PARTY_NOTICES` for bundled files.
