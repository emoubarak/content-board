# Series, trust and Today

A series is something you make again and again: a nightly video, a weekly batch of posts, a monthly article. It says
what makes the pieces, where they go, what you corrected, and how much it may do without you.

Series live in `<project>/series.json`, one file per project. The page and `content-board series` change them; you can
also edit the file by hand.

## Trust

| Level | On the page | What happens to a new piece |
|---|---|---|
| `practice` | Practice | it is made and kept as a sample, nothing is ever published |
| `asks` | Asks you | it waits in Today; your approval publishes it |
| `own` | On its own | it is published without a question |

- After two failed runs in a row, a series "on its own" goes back to "asks you".
- After `goal` approvals in a row without a correction, a series "asks you" has earned the next level. With `auto_up` it
  takes it alone, otherwise Today offers it.
- The publishers check the level themselves: a piece that is not allowed out is refused whoever runs the command.
- An approval covers the exact video and caption you saw. Change one of them and the piece waits for you again.
- An account receives one piece a day at most.

## The file

```json
{"series": [{
  "id": "orbit-nightly", "name": "Orbit nightly", "kind": "video", "about": "One fact a night.",
  "trust": "asks", "goal": 5, "auto_up": false, "since": "2030-01-01",
  "task": "orbit-night", "contents": ["ep*"], "draw": "formats.json",
  "publish": [{"account": "tt-orbit", "time": "19:00", "args": ["--ai"], "click": "Schedule", "words": "yes, schedule it every night"},
              {"account": "yt-orbit", "time": "19:05"}],
  "steps": {"make": {"tool": "Blender kit", "note": "free"}, "plugs": ["blender-kit"]},
  "rules": [{"text": "No orange background", "since": "2030-01-04", "from": "ep12"}],
  "orders": []
}]}
```

| Key | Meaning |
|---|---|
| `kind` | `video`, `carousel`, `post` or `article` |
| `task` | the task of your scheduler that makes the pieces |
| `contents` | names of the content folders it owns (`*` allowed). `except` leaves some out |
| `counts` | which of them count toward the next level, all by default: `["ep*"]` leaves the translations out. A week of written posts counts once |
| `goal`, `auto_up` | approvals in a row without a correction that earn "On its own" (5), and whether it goes up alone or asks you |
| `posts` | for written posts: the account of [the posts engine](posts.md) |
| `since` | older content is left alone |
| `draw` | the file the maker draws its format from: the page reads and changes each format's share and state there |
| `publish` | where a piece goes and at what time. `args` are passed to the publisher. `"with": "phone"` uses the phone module |
| `publish[].click`, `words` | TikTok only: the button to press and your own words allowing it. Without both, the last click stays yours |
| `rules` | your corrections, given to every later run |
| `orders` | pieces you asked for, made before the usual draw |

Each account gets one piece a day: a second one takes the next free day, also when a day was asked for. What was waiting for you
when the level goes up keeps waiting. A piece you rejected comes back to you whatever the level, and a piece that changed after
your yes, or after `finish`, does not go out.

A yes is for the accounts the series has that day: an account added later takes the next pieces, never the ones already agreed on.
An account where a publication stopped halfway is left out until you press "Try again" for it, or tick it by hand.
That also covers what breaks after the hand over (a phone that gives up, a queue that runs too late): it comes back to Today.
What is already out never goes out twice: the registry (`publications.tsv`) and the log of the series are both checked.
An account of your yes where the piece is taken down afterwards counts as delivered there, even when it was published another
way and removed before the board looked. A removal made before your yes does not stop an account that this yes names. Saying
yes again does not name an account where the piece already counts as delivered: tick it by hand, or send the piece back first,
since after a no the next version may go where the former one was taken down.

A publisher may also stop after the step that posts, without seeing the post (the phone tapped "Share" but the profile shows
nothing new, or Instagram did not confirm a queued publication). Today then shows "May be out on <account>", with a link to
the profile, and nothing sends it again before you answer:

- "It is there": it is noted as delivered;
- "It is not there, send it again": its registry line becomes deleted, then it goes the same way as "Try again".

The card goes away by itself when a reading writes the link of the post in the registry.

What happened is appended to `<project>/series-log.jsonl`.

## What the maker does

Whatever makes the pieces (an agent, a script, a person) needs two commands:

```sh
content-board series brief orbit-nightly               # before: orders, rules to follow
content-board series finish orbit-nightly ep12-rings   # after: the piece is complete
```

`finish` applies the trust level: the piece waits in Today, goes out at the next delivery, or stays a sample. With
`--ask "first piece of a new format"` a person decides whatever the level. `series done <series>` says that the first order was
answered.

In between, it leaves the piece as a folder: `<project>/<content>/` with the video in `rendu/`, `legende.txt` or `caption.txt`, and `video.json`
(`{"titre": "..."}`), listed in `projet.json` with the place of its video: `{"motif": "ep*/video.json", "type": "video", "rendus":
["{dossier}/rendu/*.mp4"]}` ([data.md](data.md)). It never publishes: `content-board deliver` does, from a timer, and right after an approval when
`BOARD_DELIVER_TASK` names that timer's task. While a run is working, its piece stays out of Today until `finish`.

A finished video can also be dropped on the page: it follows the same path.

## Today

Only decisions appear there.

| Card | When |
|---|---|
| Approve | a piece or a batch of posts waits for your yes |
| Make more | a format reached three times the usual views, twice |
| Trust | a series earned the next level, or a practice series has samples |
| Drop | a format stays under half the usual views after six tries |
| Reply | an answer was drafted in your name |
| Needs you | a login, a click or a choice only you can do, a publication that may already be out |

"Later" hides a card for a week, or until what it says changes. The same queue works from a terminal:
`content-board today`.

## Scheduler

Series are started by your own scheduler. `BOARD_SCHEDULER_URL` points to [Routines](https://github.com/mahdidaemon/routines)
or any program with the same web API (`GET /api/state`, `POST /api/launch`, `/api/pause`, `/api/create`, `/api/draft`).
Without it, everything works except starting, pausing and creating series from the page.

## Plug in a maker or a scout

Add one file in `plugs/` of the content folder. It appears in Connections and in the plans the page proposes.

```json
{"job": "make", "name": "Blender kit", "what": "3D facts, 30 s", "cost": "0 $, 20 min", "use": "kits/blender/README.md"}
```

`job` is `make` or `find`. `use` is what the agent must read or run to use it.
