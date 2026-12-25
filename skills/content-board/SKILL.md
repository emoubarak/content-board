---
name: content-board
description: Follow and record what gets published (projects, accounts, TikTok, YouTube, Instagram, Facebook). Use to log a reading or a post, check the publishing calendar, read figures or comments, or prepare a post.
license: MIT
---

# content-board

Run `content-board --help`, then `content-board <module> --help`: that is the reference.

| Need | Command |
|---|---|
| Check the installation | `content-board doctor --json` |
| Record figures, posts, accounts | `content-board ledger --help` |
| Read TikTok, YouTube, Meta, Instagram figures or comments (read only) | `content-board tiktok-read`, `youtube-read`, `facebook-read`, `tiktok-inbox`, `youtube-comments`, `meta-comments`, `instagram-read` |
| Draft replies to comments and messages (never sends) | `content-board replies` (`--dry-run` to only print) |
| Prepare a TikTok post | `content-board tiktok-prepare` |
| Publish on YouTube or Meta | `content-board publish-youtube`, `publish-meta` (`--dry-run` first) |
| Send the replies the person approved | `content-board send-replies` (`--dry-run` first) |
| Mark or restore an account a platform took down | `content-board offline` |
| Store the tokens of the Meta app | `content-board meta-tokens` |
| See the board | `content-board serve`, http://127.0.0.1:8430 |

`ledger` writes to the content folder. `publish-youtube`, `publish-meta`, `phone-instagram` and `send-replies` publish: ask before.
The final Schedule, Publish or Post click on TikTok is the person's; never work around the refusal.
