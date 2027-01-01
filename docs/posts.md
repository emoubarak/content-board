# Written posts: LinkedIn, X and Farcaster

`content-board posts` drafts a week of posts per account from your own documents, checks the writing, waits for your
approval in Today (or at the terminal) and sends the approved ones: LinkedIn through Buffer, X and Farcaster through a
logged-in browser, or X through its official API.

It was a separate tool, social-drafts. Its instance folder works as is: see "Coming from social-drafts" below.

```sh
content-board posts generate lanternfish --week 2030-01-07
content-board posts list
content-board posts review lanternfish/2030-01-07/text     # or approve it in Today
content-board posts schedule lanternfish --dry-run
content-board posts stats lanternfish                      # 48 hour and 7 day snapshots
content-board posts recap lanternfish
```

Try it offline with an example batch:

```sh
content-board posts generate lanternfish --week 2030-01-07 --from-file board/posts/examples/lanternfish.json
```

## Where things live

Everything is in `posts/` of the content folder (`BOARD_POSTS` to move it): `accounts/<account>/account.json`,
`data/<account>/<monday>.json`, `public/` or the folder named by `SOCIAL_PUBLIC`, `config.toml`, `secrets.env`.
`projects.json` links an account to a project of the board.

Set `"approval": "today"` in `account.json` to approve in Today. `"hub"` keeps an outside approval page (below). Nothing
set means the terminal.

A series with `"posts": "<account>"` gives the trust level: practice sends nothing, asks sends what you approved, own
sends what passes the checks.

## Accounts

Copy a folder in `accounts/` and edit `account.json`. Every check is optional: an account that declares none has none.

| Key | Meaning |
|---|---|
| `name`, `kind`, `language`, `timezone` | who the posts are for |
| `slots` | `[["wed", "10:00"], ...]`, in the order of `formats` |
| `formats` | `carousel`, `video`, `text`, `image`, `meme`: one post per format each week, unless `plan` is set |
| `plan` | weekly draw: `roles`, `kinds` by role (repeat a kind to weight it), optional `pillars` by role, `angles`, `kind_pillars` / `kind_angles` per kind, `max_per_week`, `cooldown_weeks`; seeded by the Monday date |
| `images` | for `image` posts: `{"key": {"file": "x.png", "shows": "what the screenshot shows"}}`; the model picks a key |
| `kind_rules` | per-kind overrides of the account's check rules, e.g. `{"meme": {"max_chars": 220, "links_allowed": false}}` |
| `clips`, `video_font` | for videos: `{"name": {"file", "shows"}}` |
| `brand`, `pull_sources`, `fonts`, `swipe_label` | repeated brand sentence check, `git pull` of source repositories, font weights, cover label |
| `external_check` | also run `SOCIAL_CHECK_CMD` on each text |
| `buffer_channel` | Buffer channel id, or the `BUFFER_CHANNEL_<ACCOUNT>` variable |
| `sources`, `instructions` | files the model receives, relative to the account folder or absolute |
| `links` | link appended to each format |
| `site`, `colors`, `font`, `logo` | look of the rendered media |
| `forbidden`, `forbidden_patterns` | words, and `[regex, message]` pairs |
| `max_chars`, `max_words_per_sentence`, `max_word_repeats`, `stopwords` | length and repetition |
| `adverb_suffix`, `adverb_exceptions` | for example `ly` |
| `max_hashtags`, `allowed_hashtags`, `links_allowed` | hashtags and links |
| `required` | `{"if": regex, "all": [...], "any": [...]}` |
| `numbers_from_sources`, `ai_tics` | booleans |

## X and Farcaster

An account with `"platform": "x"` (see `accounts/lanternfish-x`) gets one post per slot. Set `[agents] command` to
the `bin/admin` of browsie, and `"browser_profile"` to a profile logged in to the account. Run
`content-board posts schedule <account>` every hour: it types at most one approved post, reads it back, and leaves the
task waiting. **You click Post** (and Cast), unless the account sets `auto_click` (below). It never types a second post
while one waits.

Extra keys: `handle`, `rules`, `plan` (`[{"pillar", "visual"}]`), `visuals` (`{"key": {"file", "shows",
"require_all", "require_any"}}`), `visuals_dir`, `allowed_links`, `allowed_numbers`, `git_sources`
(`[{"repo", "days"}]`: recent commit messages become source material), `farcaster` (`{"handle", "bytes", "link"}`).

### Posting on approval

`"auto_click": true` (off by default, JSON `true` only) makes your approval the click. The engine types the approved
text, clicks the final button and checks that the composer is empty. If the text is still there after four tries, the
task waits for your click as usual. browsie records the words of that approval in the task: set them with
`auto_click_words`. At the top of `account.json` it covers posts ("Post") and casts ("Cast"); inside `"replies"` it
covers replies ("Reply"). The two are independent. A script that presses the button raises the risk of suspension.

### Replies under named accounts

`"replies": {"accounts": [{"handle", "who"}], "read_profile", "rules", "forbidden", "max_chars", "max_per_day",
"max_age_hours", "drop_after_hours", "auto_click", "auto_click_words"}`

```sh
content-board posts replies myaccount        # reads one search page, drafts replies or none
content-board posts review myaccount/reply/<handle>/<post id>
content-board posts reply-send myaccount     # types one approved reply, you click Reply (see auto_click)
```

X's [developer guidelines](https://docs.x.com/developer-guidelines) (read 2026-12-24) prohibit browser automation
altogether, and allow automated replies only to people who engaged first. This module types in a browser, under posts
of accounts you name, one reply per run, each text approved by you. That limits the volume; it does not make it
allowed. `auto_click` goes further. Replies are not sent through the X API: since 2026-02-23 the self-serve API only
accepts a reply when the author mentioned or quoted you ([changelog](https://docs.x.com/updates/changelog)).

## Settings

`posts/config.toml`:

```toml
hub_command = ["routines"]            # optional approval hub, see "Works with"

[engine]                              # required for generate and replies: no default
type = "command"
command = ["claude", "-p"]            # the prompt goes to stdin, unless an argument is "{prompt}"
# type = "openai"                     # or any OpenAI-compatible endpoint
# base_url = "http://127.0.0.1:8080/v1"
# model = "my-model"
# api_key_env = "MY_API_KEY"

[buffer]
organization_id = ""
media_base_url = ""                   # where Buffer fetches the files of approved posts
media_publish_command = ""            # uploads public/ there, {dir} is replaced
# scheduled_limit = 10

[agents]
command = "~/browsie/bin/admin"

[checks]                              # optional external text check, {file} is replaced
command = ""
clean = ""                            # output that means "nothing found"

[paths]
# accounts, data, public, cache
```

Each engine command runs in an empty temporary folder, so no project instructions leak into the drafts. A coding agent
used as an engine may still read your files: restrict it with its own flags (for Claude Code,
`["claude", "-p", "--tools", "", "--setting-sources", ""]`).

Secrets go in `posts/secrets.env` (mode 600), never in the config: `BUFFER_API_KEY`, `X_CLIENT_ID`, `X_CLIENT_SECRET`.
`SOCIAL_ENV_FILES` names extra files. Precedence: environment, `config.toml`, `instance.env`, secrets files.

## Posting on X: two ways, chosen per account

| | Browser (default) | Official API |
|---|---|---|
| Cost | none | [$0.015 per post, $0.200 per post with a URL](https://docs.x.com/x-api/getting-started/pricing) (read 2026-12-24) |
| X's rules | **prohibited**: ["Non-API automation (scraping, browser automation) results in permanent suspension"](https://docs.x.com/developer-guidelines) | the sanctioned way; automated accounts must carry the "Automated" label |
| Human click | yes, unless `auto_click` | none: your approval publishes |
| Media | image or video | text only here ([X has an upload endpoint](https://docs.x.com/x-api/media/upload-media), not implemented) |

To use the API: create an app in the X developer console, buy credits, enable OAuth 2.0 and add the callback
`http://127.0.0.1:8501/callback` (`X_REDIRECT_URI` to change it). Put `X_CLIENT_ID` (and `X_CLIENT_SECRET` for a
confidential app) in `secrets.env`, run `content-board posts x-login <account>` once per account, then set
`"x_publisher": "api"` in its `account.json`. Tokens are kept in `x-tokens/` in the instance folder, mode 600
([OAuth 2.0 with PKCE](https://docs.x.com/fundamentals/authentication/oauth-2-0/authorization-code)).

The same gate applies: only the approved text, bound to its fingerprint, and only if it was approved while the account
was set to the API. The post is marked `sending` before the request, with an `Idempotency-Key`. A clear refusal (4xx)
is retried at the next runs, three times at most. Anything else is never retried: check X, then
`reopen <post> --posted` or `--deleted`; until then no other post of that account goes out. A post given up after
refusals is `failed`: fix the cause, `reopen` it and approve it again.

## Farcaster

Checked 2026-12-24: the [Farcaster client API](https://docs.farcaster.xyz/reference/farcaster/api) documents no
endpoint to publish a cast. The protocol accepts casts signed with an account key at
[`submitMessage` of a Snapchain node](https://snapchain.farcaster.xyz/reference/httpapi/message), and third parties
such as [Neynar](https://docs.neynar.com/reference/publish-cast) offer a hosted API. Neither is implemented here
(signing needs Ed25519 and BLAKE3, outside the standard library), so casts go through the browser.

## An outside approval page

**An approval hub**: any program with a review page, for example
[Routines](https://github.com/mahdidaemon/routines). Set `hub_command` and `"approval": "hub"` in an account
(`"routines"` is accepted too). `"tasks": {"drafts", "schedule", "replies", "reply-send"}` names your task ids
(default `social-<account>-<kind>`). Without a hub, everything works and you review at the terminal; posts approved in
a hub that is no longer configured are held, not sent. In this mode the engine trusts the hub's list of approved
drafts.

The contract ("drafts hub"), for any other program that wants to be one:

| Verb, appended to `hub_command` | Output |
|---|---|
| `drafts list [--task TASK] [--state approved\|open\|all] --json` | drafts, newest first. `approved`: approved, not published. `open`: waiting for review or approved. `all` is the default |
| `drafts publish TASK RUN ID [--url URL]` | marks an approved draft as published |
| `drafts reject TASK RUN ID` | rejects a draft |
| `tasks paused --json` | list of the task ids the owner paused |

Exit 0 on success, 1 when refused (reason on stderr), 2 on wrong usage. A draft has `task`, `run`, `id`, `ref`,
`status` (`pending`, `approved`, `rejected`, `published`), `text` (what the person approved), `proposed_text` (what was
deposited), `context` and `link`. Only `approved` counts as approved. A verb that fails or prints something else stops
the run before anything is sent. Nothing is cached between runs, so a withdrawn approval is seen by the next one; the
page keeps its last reading and refreshes it in the background.

Deposit: when the hub runs `generate` or `replies`, it sets `DRAFTS_DIR` to the folder of that run. The tool writes
there `drafts.json` (a list of `title`, `context`, `text`, `platform`, `link`, `ref`, `kind`, `media`), the files in
`media/`, and `result.md`. The hub must ignore any status or id found in that file. Without `DRAFTS_DIR`, nothing is
deposited.

## Design choices

- **Approval is bound to content.** It stores a hash of the text, the media bytes and the channel. An edit, a new
  render or a changed file sends the post back to pending.
- **Approval needs a person.** `review` refuses to run without a terminal and accepts only the word `approve`. There is
  no flag to skip it. In Today, the page sends back the fingerprint of what it showed.
- **Upload after approval.** Drafts stay local. Only approved media reach the public folder.
- **No double send.** A post is marked `sending` before the API call (Buffer and X). If the outcome is unknown it is never retried: a
  person checks Buffer. A reopened post replaces its old Buffer entry only once that entry is a draft.
- **Checks report, they do not block.** The model gets one retry with the findings. The reviewer sees what is left.
- **JSON files, no database.** One file per account and week, one lock per account.

## Limits of this part

- The approval gate protects the workflow, not the machine: someone who can write in `data/` or run a pseudo-terminal
  can forge an approval.
- Only the first 50 posts returned by Buffer are read, for taken slots, failures and replaced drafts.
- `numbers_from_sources` checks post bodies only, not slides or image text.
- LinkedIn goes through Buffer only. No analytics.
- X and Farcaster depend on their web pages: a redesign breaks typing, and the task then fails without publishing.
- The generic tic checks and the example rules are for English. Rules for another language go in `forbidden_patterns`.
- Carousel slides cannot be edited by hand through the CLI: rewrite the post.
- Long text on a slide is not fitted and can be cut off: look at the PDF before approving.
- The source documents go to whatever `[engine]` points at.
- The X API publisher sends text only: no image, video, thread, poll or reply. A post with a visual is held with an
  alert, never sent without it. `x-login` and the publisher are tested against a fake server, not against X.
- A publisher change does not carry approvals over to the API: review those posts again.

## Coming from social-drafts

Copy the instance folder to `posts/` of the content folder, set `"approval": "today"` where it was `"hub"` or
`"routines"`, and replace `social-drafts` or `social.py` by `content-board posts` in your timers. `SOCIAL_HOME`,
`SOCIAL_DRAFTS_HOME`, `instance.env` and the other `SOCIAL_*` variables still work.
