---
name: content-board
mode: operate
design_system: "Harness Design System v2.1 — Monochrome Precision"
colors:
  bg-rail: { light: "#f5f5f5", dark: "#050505" }
  bg-canvas: { light: "#fcfcfc", dark: "#09090b" }
  bg-surface: { light: "#f1f1f2", dark: "#121215" }
  bg-recessed: { light: "#f2f2f4", dark: "#0e0e11" }
  bg-control: { light: "rgba(9,9,11,0.06)", dark: "#1b1b1f" }
  border-hairline: { light: "rgba(9,9,11,0.08)", dark: "rgba(255,255,255,0.08)" }
  border-strong: { light: "rgba(9,9,11,0.15)", dark: "rgba(255,255,255,0.15)" }
  text-primary: { light: "#09090b", dark: "#fafafa" }
  text-secondary: { light: "#52525b", dark: "#a1a1aa" }
  text-faint: { light: "#63636e", dark: "#82828c" }
  action-primary: { light: "#09090b", dark: "#fafafa" }
  action-primary-ink: { light: "#fafafa", dark: "#09090b" }
  focus: { light: "rgba(9,9,11,0.35)", dark: "rgba(250,250,250,0.35)" }
  ok: { light: "#15803d", dark: "#22c55e" }
  warn: { light: "#b45309", dark: "#f59e0b" }
  danger: { light: "#dc2626", dark: "#ef4444" }
  scheduled: { light: "#4f46b8", dark: "#a99bf5" }
typography:
  body: '"Geist", -apple-system, BlinkMacSystemFont, "Segoe UI", system-ui, sans-serif'
  mono: '"Geist Mono", ui-monospace, "SF Mono", SFMono-Regular, Menlo, Consolas, monospace'
  weights: [400, 500, 600]
  scale: "title 26/600, section 15/600, body 14/400, row title 14/500, meta 12/400-500"
spacing: [4, 8, 10, 12, 14, 16, 20, 24, 32]
radii:
  control: "8px"
  card: "12px"
  modal: "16px"
  chip: "6px"
icons: "inline Lucide-style SVG · 1.6px stroke · 14/16px · currentColor"
---

# Design System: content-board

## North Star
A calm monochrome editorial workbench (Harness Design System v2.1 — Monochrome Precision): deep rail and open
canvas, hairline-separated tables and flat lists, and real media and semantic states only where they carry meaning.

## Chrome vs Moments
- **Chrome (95 %)**: light rail `#f5f5f5`, canvas `#fcfcfc`, surface `#f1f1f2`; dark rail `#050505`,
  canvas `#09090b`, surface `#121215`, control `#1b1b1f`; hairline borders at 8% / 15% opacity; monochrome
  primary actions (`#fafafa` / `#09090b` inverted per theme); zero decorative blue.
- **Open Canvas**: flat lists (`.list`, `.rangs`, `.accueil .taches`, `.card.gls`, `.rgs`, `.fmts`, `.idls`,
  `.scr-rangs`, `.muss`), tables (`.tab`), calendar strips (`.sem`, `.cal-w`), and folded accordions
  (`details.pli>summary`) sit directly on the canvas separated by hairlines. `--bg-surface` is reserved for
  modals (`dialog`), popovers (`.menu`, `.fpop`), forms, KPI/project cards, and media cards.
- **Moment signature**: real video thumbnails and frames, project color dots and chart bars, semantic state dots
  (published, scheduled, ready, alert), and `Geist Mono` tabular counts, dates, IDs and metrics.

## Token Intent (when to use / never)
- `action-primary` / `acc`: monochrome primary action (Save, Mix it, Open on a platform), links, focus ring,
  active nav mark, selected filter border. Zero decorative blue.
- `ok` / `warn` / `danger` / `scheduled`: real state only (published, scheduled, overdue, alert), as a dot,
  short text or quiet tinted chip.
- `Geist Mono` (`tabular-nums`): counts, IDs, dates, metrics, script lines, code, paths, emails; never on prose labels.
- Chart and project colors come from data; platform chart colors live in tokens.

## Controls & Components
- Buttons: 32 px (44 touch), radius 8, weight 500. Pickers: one theme-matched `.menu` popover replacing every
  status/state/theme choice; keyboard Enter, arrows, Home/End, Escape, aria-haspopup/expanded; date and time
  inputs may stay native.
- Rows: flat list items directly on the canvas separated by hairlines (no nested cards, no colored left stripes).
  Platform icons are neutral SVG chips; project/category color is a dot.
- Chips and filter toggles: neutral fill, text contrast and monochrome border when selected; counts use `Geist Mono`
  tabular numbers.

## Non-negotiable Don'ts
- Zero raw color or font-family outside the token blocks (`:root`, `[data-theme]`, dark media block).
- Zero decorative blue (`#0a84ff`, `#0071e3`, `#2f8fff`, `#54a2ff`, `#0060c0`, `#3d9bff`).
- Zero Unicode glyph or emoji as a UI icon; zero native `<select>` or visible file input.
- Zero uppercase + tracked eyebrows, zero weight 800/900, zero em-dash in UI copy, no `A · B · C` chains as design.
- Zero card-in-card, zero colored left stripe, zero shadow on dark cards, zero gradient or glow.
- Muted and faint text stay at least 4.5:1 on canvas, surface and recessed; nothing below 12 px.

## The page (`index.html`, `studio.js`, `studio.css`)
- Same tokens as above, in `:root` blocks of `studio.css`; `ok` is `#137838` in light for 4.5:1 on tinted rows.
- One primary button per view: Approve in Today, New elsewhere.
- Trust is shown by a word and three steps, never by color alone.
- A format's score is a multiple of the account's usual views (`3.2x`), in `Geist Mono`, with the number of tries beside it.
- Phone: one column, decision card first, actions fixed at the bottom, lists scroll under them.
- Clicks are shown at once and undone with a message if the server refuses.
- Hours are 24 h text fields: native time fields follow the browser's language and mislead.
- `classic.html`, `app.js`, `style.css`: the earlier page, opened in a frame with `?inside`, without its own menu.
