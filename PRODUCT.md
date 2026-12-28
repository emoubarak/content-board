# Product: content-board

## Surface & Mode
- Platform: web (desktop 1440, mobile 390 / touch 448, iframe in the hub)
- Mode: Operate (a daily board: check what moved, plan posts, read scripts, approve numbers)

## Users & Job
- Primary user: a solo creator running several projects and social accounts from one folder of plain files.
- Core job: see what needs attention and what moved, keep the publishing calendar current, find a content item or script, and change a status without leaving the page.
- Day-1 experience: a calm empty board that explains the first CLI command that writes an account or a content item; nothing looks broken at zero.

## Mental Model (<= 4 objects)
1. Home: what needs you, the 7 or 28-day pulse, the next 7 days, top posts and accounts.
2. Calendar and Library: scheduled and published posts across accounts, plus every video, carousel and post.
3. Accounts: followers, views gained, posting pace and login emails, with alerts per account.
4. Projects (sidebar): each project with its formats, art directions, scripts, guides, ideas, music and LoRA files.

## Real Volume & Constraints (measured 2026-12-28 on the live instance, read only)
- 8 projects, 17 accounts (11 visible), 154 content items, 358 posts, 223 scripts, 21 guides, 2 alerts.
- Views: Home, Calendar (agenda, day/week, 2 weeks), Library (thumbnails / table, content and posts), Accounts and login emails,
  account page, Projects and project pages (calendar, library, scripts, ideas, styles, catch-up, accounts, music, LoRA),
  Scripts list and editor, Styles (art directions, formats, mix, cast), Guides and guide reader, Settings, content sheet.
- Preserved capabilities: every route, action, keyboard path, plugin hook, alias and API endpoint of v1 stays reachable; no build step, stdlib server.
- Cut or folded from primary view: filters live in one popover; advanced script options and file details fold; rare project tabs fold in a More menu.

## Surfaces
- Standalone page and iframe embedded in the hub (`in-hub`: the hub owns the frame and theme; the brand and theme picker hide).
- Touch: 44 px targets, bottom bar with More sheet; keyboard: `/` focus search is not global, Tab and Escape on menus/dialogs, Ctrl+S in scripts.
- Voice: short English sentence case, no em dash, no decorative arrow, no middle-dot chains in visible copy.
