# Instance settings

Code stays in the clone; everything of yours stays in your own folders. Settings are environment variables, or
`KEY=value` lines in `instance.env` or `config.toml` keys in the instance folder (`$VAR` and `~` are expanded, the
real environment wins). The folder is `CONTENT_BOARD_HOME` or `BOARD_HOME`; `CONTENT_BOARD_CONFIG` names the TOML file;
secrets may be kept apart in `secrets.env`. In `config.toml`, `root = "~/content"` is `BOARD_ROOT`.

| Setting | Default | Meaning |
|---|---|---|
| `BOARD_HOME` | `~/.config/content-board` | folder of `instance.env` (environment only) |
| `BOARD_ROOT` | `$BOARD_HOME/content` | content folder |
| `BOARD_STATE` | `$BOARD_HOME/state` | caches (thumbnails, palettes, locks) |
| `HOST`, `PORT` | `127.0.0.1`, `8430` | where the server listens |
| `BOARD_ALLOWED_HOSTS` | | extra `host:port` names the page may write from (a reverse proxy) |
| `BOARD_AUTOCOMMIT` | off | commit and push the registries of the content repository (`ledger.py commit`, script edits); without a remote, commit only |
| `BOARD_COMMIT_AUTHOR` | `Content board readings` | author name of those commits |
| `BOARD_COMMIT_EMAIL`, `BOARD_PAGE_COMMIT_EMAIL` | `…@content-board.invalid` | author address of the automatic commits and of the page's script saves |
| `BOARD_STORAGE_KEYS` | `english` | key names of files the tool creates; `french` for your own scripts that read the old names |
| `BOARD_TIKTOK_LANG` | `fr` | language asked for on the TikTok messages page |
| `BOARD_ATTENDED` | | `1` when a person is watching a `tiktok-prepare` run (no phone alert) |
| `BOARD_TICKETS` | off | publishing closes matching follow-up issues with `gh`; a down Instagram account opens one in `BOARD_GH_REPO` |
| `BOARD_GH_REPO` | | repository of those issues (auto-commit failures, follow-ups); needed when the content folder has no remote |
| `BOARD_LOGIN_DOMAIN` | | expected domain of login addresses; others are flagged |
| `BOARD_LOGIN_DOMAINS_BY_PROJECT` | | `project:domain,...` also accepted |
| `BOARD_LOGIN_PLATFORMS` | `tiktok` | platforms whose login address is checked |
| `BOARD_SHORT_PATTERN` | | regex on script paths that are short videos (length limit applies) |
| `BOARD_SHORT_WPM`, `BOARD_SHORT_MAX_S` | `200`, `75` | speaking rate and limit of shorts |
| `BOARD_VOICE_COST_PROJECT` | | project whose `depenses.jsonl` give the voice cost |
| `BOARD_SCRIPT_EXCLUDE` | | folder names the Scripts page skips |
| `BOARD_DOCS_URL` | | web address of your `docs/` folder, for links between guides |
| `BOARD_UI_SCRIPT` | | a JavaScript file of yours, loaded before the page |
| `BOARD_PLUGINS` | | folder of your own add-ons, see plugins.md |
| `BOARD_SECRETS` | `$BOARD_ROOT/contenu-secrets` | YouTube tokens (`youtube/<account>.json`); keep out of git |
| `BOARD_GOOGLE_CLIENT_ID`, `BOARD_GOOGLE_CLIENT_SECRET` | | OAuth client, only to authorize a channel |
| `BOARD_YOUTUBE_EXTRA_SCOPES` | | more OAuth scopes asked when a channel is authorized, comma separated |
| `BOARD_YOUTUBE_STATE` | `$BOARD_STATE/youtube` | upload queue (`file.jsonl`) and pending releases (`sorties.jsonl`) |
| `BOARD_TIMEZONE` | `UTC` | time zone of `--when`; set it before using a publisher |
| `BOARD_DEFAULT_LANGUAGE` | `en` | video language when the account has none |
| `BOARD_META_ACCOUNTS` | | `account:BRAND,...` for your `fb-`/`ig-` registry accounts |
| `BOARD_META_OWN_APPS` | | brands that use their own Meta app |
| `BOARD_META_ENV` | `$BOARD_SECRETS/meta.env` | Meta ids and tokens; `META_API_VERSION` sets the Graph version |
| `BOARD_META_STATE` | `$BOARD_STATE/meta` | Instagram queue (`file.jsonl`) |
| `BOARD_META_TIMER` | | systemd user timer running `--queue-due`; when set, queuing is refused if it is not active |
| `BOARD_META_TOKEN_HINT` | | message shown when Meta refuses the token |
| `BOARD_TIKTOK_APP` | `app.json` | TikTok app file under `$BOARD_SECRETS/tiktok/` |
| `BOARD_BROWSER_ADMIN`, `BOARD_PHONE_*`, … | off | optional browser and phone modules, see [modules.md](modules.md) |
| `BOARD_ENGINE` | | model used to draft replies: a command line agent; `{system}`, `{prompt}`, `{max_tokens}` are replaced, else the text goes to stdin. Or `[engine]` in `config.toml` (`type = "command"` or `"openai"`). No default |
| `BOARD_ENGINE_URL`, `BOARD_ENGINE_MODEL`, `BOARD_ENGINE_KEY_ENV` | | an OpenAI-compatible endpoint instead (the last one names the variable holding the key) |
| `BOARD_ENGINE_LOCAL`, `BOARD_ENGINE_PROBE`, `BOARD_ENGINE_LOCAL_SORT`, `BOARD_ENGINE_LOCAL_DRAFT` | | a second command (a local model), used for a task when the probe's output is in that task's list |
| `BOARD_REPLY_TEXTS` | | TOML file of your own prompts, field names and guard patterns, over `board/reply_texts.toml` |
| `BOARD_EMBEDDINGS_URL`, `BOARD_EMBEDDINGS_MODEL`, `BOARD_EMBEDDINGS_CACHE` | off | `/v1/embeddings` endpoint to catch near-duplicate comments |
| `BOARD_SCHEDULER_URL` | off | address of the scheduler that runs your series ([series.md](series.md)) |
| `BOARD_SCHEDULER_LINK` | `BOARD_SCHEDULER_URL` | its address in links shown to you, when the server reaches it by another name |
| `BOARD_REVIEW_TASKS` | | tasks of the scheduler whose drafts are decided in Today, patterns separated by commas |
| `BOARD_DELIVER_TASK` | | task of the scheduler that runs `content-board deliver`, started right after an approval |
| `BOARD_SERIES_ENGINE` | | engine name given to the scheduler for a series created from the page |
| `BOARD_STUDIO_HOURS` | `02:00-08:00` | when your makers run, drawn in Today |
| `BOARD_BROWSER_URL` | | address of your browser tool, linked from Connections |
| `BOARD_POSTS` | `$BOARD_ROOT/posts` | folder of the written posts ([posts.md](posts.md)) |
| `BOARD_PUBLISH_CHECK` | | command run before a YouTube upload (account, project, content, caption file); non-zero refuses |

`GET /api/waiting` says what Today holds, for a hub or a morning message:
`{"count": 2, "items": [{"kind": "approve", "project": "Orbit Facts", "title": "Rain made of glass"}]}`.

## UI script

It may set `window.BOARD`:

```js
window.BOARD = {
  typeLabels: {}, formatLabels: {},          // stored value -> label
  sourceLabels: [[/regex/g, "text"]],        // rewrite the source of a reading
  titleRules: [[/^Series (\d+): (.*)$/, "Ep. $1 · $2"]],
  roles: ["hero"],                           // script roles that get a colour (add CSS)
  faq: [["guide-id", "Question?"]], alertGuides: {dormant: "guide-id"},
  docsUrl: "", frameOrigin: "",              // frameOrigin: a page allowed to embed the board and set its theme
};
```

## Your own publishers and readers

Run them outside this repository and record what they did with the command line:

```sh
python3 board/ledger.py reading <account> --followers 336 --likes 1464 --source "my reader"
python3 board/ledger.py publication <project> <content> --account <account> --state published --url <url> --source "my publisher"
```

Python tools can also import `collect`, `accounts`, `ledger` and `offline` (mark an account as down) from `board/`.
