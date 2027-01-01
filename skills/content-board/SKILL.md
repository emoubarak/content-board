---
name: content-board
description: Everything that gets published, in one place (videos, carousels, LinkedIn, X and Farcaster posts, articles). Use to order or approve a piece, create or change a series, know what a nightly run may publish, log a reading or a post, check the calendar, read figures or comments.
license: MIT
---

# content-board

Run `content-board --help`, then `content-board <module> --help`: that is the reference.
Model: a **series** makes **pieces**; its **trust** (practice, asks, own) decides whether a piece goes out; decisions are in **Today**.

| Need | Command |
|---|---|
| What waits for a decision | `content-board today` |
| Turn a sentence into an order or a new series | `content-board plan "..."`, then `--do` once the person agrees |
| You are the run that makes a piece | `content-board series brief <series>` first (orders, rules), `series finish <series> <folder>` once the piece is complete. Never publish it yourself |
| Ask for pieces, keep a correction | `content-board series order <series> "..." --count 2`, `series rule <series> "..."` |
| See or change the trust | `content-board series list`, `series trust <series> asks --why "..."` (raising it is the person's decision) |
| Publish what was approved | `content-board deliver` (`--dry-run` first). It is the only way out for a series' pieces |
| Written posts (LinkedIn, X, Farcaster) | `content-board posts --help`: `generate`, `list`, `schedule --dry-run`, `stats`, `recap` |
| Check the installation | `content-board doctor --json` |
| Record figures, posts, accounts | `content-board ledger --help` |
| Read figures or comments (read only) | `content-board tiktok-read`, `youtube-read`, `facebook-read`, `tiktok-inbox`, `youtube-comments`, `meta-comments`, `instagram-read` |
| Draft replies to comments and messages (never sends) | `content-board replies` (`--dry-run` to only print) |
| Send the replies the person approved | `content-board send-replies` (`--dry-run` first) |
| Publish by hand, outside a series | `content-board publish-youtube`, `publish-meta`, `tiktok-prepare` (`--dry-run` first) |
| Mark or restore an account a platform took down | `content-board offline` |
| See the page | `content-board serve`, http://127.0.0.1:8430 |

Rules:
- Never approve in the person's place, never raise a trust level on your own, never edit `series.json` or a log to get past a refusal.
- A piece refused by a publisher ("asks you", "practice") is normal: leave it, it is in Today.
- `deliver`, `publish-youtube`, `publish-meta`, `phone-instagram`, `posts schedule` and `send-replies` publish: outside a series' own run, ask before.
- The final click on TikTok is the person's unless the series holds `click` and `words`; never work around the refusal.
