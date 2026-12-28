---
name: content-board
mode: operate
colors:
  bg-canvas: { light: "#f5f5f6", dark: "#141414" }
  bg-sidebar: { light: "#efeff1", dark: "#141414" }
  bg-surface: { light: "#ffffff", dark: "#1a1a1a" }
  bg-recessed: { light: "#f1f1f3", dark: "#181818" }
  bg-control: { light: "rgba(20,20,20,0.06)", dark: "rgba(255,255,255,0.07)" }
  border-hairline: { light: "rgba(20,20,20,0.075)", dark: "rgba(255,255,255,0.065)" }
  border-strong: { light: "rgba(20,20,20,0.13)", dark: "rgba(255,255,255,0.11)" }
  text-primary: { light: "#1c1c1e", dark: "#f2f2f2" }
  text-secondary: { light: "#5f5f64", dark: "#a3a3a7" }
  text-faint: { light: "#6c6c71", dark: "#8c8c91" }
  action-primary: { light: "#1a1a1a", dark: "#f0f0f0" }
  action-primary-ink: { light: "#ffffff", dark: "#141414" }
  accent: { light: "#0060c0", dark: "#3d9bff" }
  ok: { light: "#19762f", dark: "#4cc38a" }
  warn: { light: "#8a4b00", dark: "#e8a13d" }
  danger: { light: "#b3261e", dark: "#ff6b63" }
  scheduled: { light: "#4f46b8", dark: "#a99bf5" }
typography:
  body: "InterVar, -apple-system, BlinkMacSystemFont, 'SF Pro Text', 'Segoe UI', system-ui, sans-serif"
  mono: "ui-monospace, 'SF Mono', SFMono-Regular, Menlo, monospace"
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
A calm editorial workbench: flat neutral surfaces, dense scannable rows, and real media and category colors only where they carry meaning.

## Chrome vs Moments
- **Chrome (95 %)**: one neutral ramp per theme (light canvas `#f5f5f6`, surface `#ffffff`; dark canvas `#141414`, surface `#1a1a1a`),
  hairline borders, zero shadows on dark cards, one solid neutral primary action per view.
- **Moment signature**: real video thumbnails and frames, project color dots and chart bars, and state dots (published, scheduled,
  ready, in progress, alert). Platform glyphs and buttons stay neutral.

## Token Intent (when to use / never)
- `action-primary`: one solid neutral action per view (Save, Mix it, Open on a platform). Secondary and ghost actions stay quiet.
- `accent`: links, focus ring, active nav mark, selected filter border. Never as a fill behind cards, rows or chosen chips.
- `ok` / `warn` / `danger` / `scheduled`: real state only (published, scheduled, overdue, alert), as a dot, short text or quiet tinted chip.
- `mono`: script text, code, paths, IDs, emails; never on labels.
- Chart and project colors come from data; platform chart colors live in tokens.

## Controls & Components
- Buttons: 32 px (44 touch), radius 8, weight 500. Pickers: one theme-matched `.menu` popover replacing every status/state/theme
  choice; keyboard Enter, arrows, Home/End, Escape, aria-haspopup/expanded; date and time inputs may stay native.
- Rows: flat list items inside one surface separated by hairlines (no nested cards, no colored left stripes). Platform icons are
  neutral SVG chips; project/category color is a dot.
- Chips and filter toggles: neutral fill, text contrast and accent border when selected; counts use tabular numbers.

## References Measured (2026-12-28)
- `openbot-hub/openbot` `packages/brand/src/tokens.css`: canvas `#141414` / `#1a1a1a`, surface `#212121`, borders 3.5–4.5 %,
  action `#f0f0f0` ink `#141414`, text `#ffffff` / `#dcdcdc` / `#979797`.
- `shadcn-ui/ui` `apps/v4/app/globals.css`: token-only palette, radius scale, muted foreground for metadata, one primary pair.

## Non-negotiable Don'ts
- Zero raw color or font-family outside the token blocks (`:root`, `[data-theme]`, dark media block).
- Zero Unicode glyph or emoji as a UI icon; zero native `<select>` or visible file input.
- Zero uppercase + tracked eyebrows, zero weight 800/900, zero em-dash in UI copy, no `A · B · C` chains as design.
- Zero card-in-card, zero colored left stripe, zero shadow on dark cards, zero gradient or glow.
- Muted and faint text stay at least 4.5:1 on canvas, surface and recessed; nothing below 12 px.
