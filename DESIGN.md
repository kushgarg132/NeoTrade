# NeoTrade design system

A premium-fintech, dark-first money app: deep emerald brand, big bold numbers, one "glow" hero per page,
tactile press motion. Phone-first, one task per screen, plain words. Replaces the earlier indigo/Archivo kit
and, before it, the "contract note" look. The tokens are real, in `frontend/src/index.css`.
Spec: `docs/superpowers/specs/2026-10-27-visual-identity-design.md`.

## Tokens (dark is the hero theme)

Theme default is dark; a stored `light`/`dark` choice wins (the OS setting is ignored).

| token | dark | light | use |
|---|---|---|---|
| `--bg` | #0b0b0c | #f7f7f8 | page |
| `--surface` | #141416 | #ffffff | cards, header, tabs bar |
| `--surface-2` | #1c1c1f | #f0f0f2 | segmented track, pressed rows, skeleton |
| `--border` | #27272a | #e4e4e7 | hairlines |
| `--text` | #ededef | #18181b | primary text |
| `--text-muted` | #a1a1aa | #52525b | secondary text (>= 4.5:1 on bg, surface, surface-2) |
| `--accent` | #10b981 | #047857 | brand: links, active tab, primary button fill |
| `--accent-ink` | #04140d | #ffffff | text on an accent fill (>= 4.5:1) |
| `--gain` / `--loss` / `--warn` | #3ddc97 / #ff6b6b / #f2b24a | #0f7b4f / #c2281d / #9a5b00 | tone, never decoration |
| `--gain-soft` / `--loss-soft` | gain / loss 14% over `--surface` | 10% over `--surface` | chip fills |
| `--glow` | radial gray, #2a2a2e to #18181b to `--bg` | radial gray, #ececef to #f4f4f5 to `--surface` | the Hero background |
| `--chart-1`…`--chart-6` | #3987e5 #d95926 #199e70 #c98500 #d55181 #008300 | #2a78d6 #eb6834 #1baf7a #eda100 #e87ba4 #008300 | chart series, in this order, never cycled (dataviz-validated) |
| `--heat-neg-3`…`--heat-0`…`--heat-pos-3` | `--loss` / `--gain` mixed 22/36/50% into `--surface`; 0 = `--surface-2` | same, at 22/48/65% | heatmap cells by % change (`heatColor`) |

Section colours (owner, 2026-10-30): `--accent`, `--accent-ink`, `--accent-soft` and `--glow` follow the main
section, set as `data-section` on `<html>` by `Layout` from `layout/tabs.js::sectionOf` (no active tab = home):

| section | dark accent / ink | light accent / ink |
|---|---|---|
| home | #60a5fa / #04122b | #1d4ed8 / #ffffff |
| money | #fbbf24 / #1f1300 | #b45309 / #ffffff |
| ideas | #a78bfa / #160b33 | #6d28d9 / #ffffff |
| ai | #22d3ee / #032027 | #0e7490 / #ffffff |
| market | #f472b6 / #2b0717 | #be185d / #ffffff |

`--accent-soft` is the accent mixed into `--surface` (18% dark, 14% light); `--glow` a radial of the accent into
`--bg` (dark) / `--surface` (light). The green `--accent` above is the base, for pages outside `Layout` (Login).
`theme.test.js` checks ink on each accent and each accent on bg/surface at >= 4.5:1.

Rules: neutrals (bg, surfaces, border, text) are true grays with no green cast (owner, 2026-10-30; `theme.test.js` checks it);
green is for `--accent`, gain and badges. `--accent` never colours a number; numbers use `--gain`/`--loss`/`--text`, and every gain or loss carries
a sign or ▲/▼. No raw hex in components: tokens only. A contrast test (`src/theme.test.js`) covers both themes.
The old names (`--paper`, `--ink`, `--rule`, `--stamp`) are aliases until the last component using them is rebuilt.

## Type

Geist (Google Fonts, 400/500/600/700/800), fallback `ui-sans-serif, system-ui, sans-serif`. Scale tokens
`--fs-12/13/15/17/22/28/44`; body 15 px, nothing functional below 12 px. Hero number (`.hero-num`): 44 px,
800, letter-spacing -0.04em, line-height 1, tabular figures. Section labels: 13 px semibold `--text-muted`,
sentence case. Page titles (`PageHeader`): 22 px bold, -0.02em.

## Shape

Radius: 12 controls, 20 cards, 28 hero, 999 pills. 1 px `--border`; no box shadows in dark. 4 px spacing grid,
44 px touch targets.

## Primitives and signature components (`frontend/src/components/ui/`)

`Tile`, `Card`, `Stat`, `Tabs` (+ `useTabParam`, URL `?tab=`; segmented pill, active `--surface` on `--surface-2`),
`ListRow` (`dense` = 36 px trader-list row), `Badge` (pill: proven / unproven / paper / live / alert / neutral),
`Button` (primary = `--accent` fill + `--accent-ink`, secondary, danger; 44 px, radius 12), `PageHeader`, `Empty`,
`Skeleton` (shimmer in `--surface-2`), `ErrorLine`; `format.js` for money and percent text; `chartTheme.js`
(`AXIS`, `GRID`, `SERIES`, `TOOLTIP_STYLE`, `heatColor`) for every recharts chart.

- `Hero({ label, value, format, change, children, to })`: radius 28, `var(--glow)`, `--border`; `value` in the hero
  number (money carries `private`); `change` slot takes a `DeltaChip`; `children` is the footer row; `to` makes it
  a link. At most one per page (Home: portfolio value; Ideas: the Picks forward record).
- `DeltaChip({ value, pct, suffix })`: pill on `--gain-soft` / `--loss-soft`, ▲ / ▼ prefix, `value` in rupees,
  `pct` in percent units; 0 renders neutral (`--surface-2`, no arrow); carries `private`.
- `PositionBar({ stop, target, entry, mark })`: 6 px `--surface-2` track, left end tinted `--loss`, right end `--gain`; ticks at entry (`--text-muted`) and mark (`--text`), clamped to 0-100%; "Stop {px}" / "Target {px}" labels under it (12 px, `--text-muted`, `private`); `role="img"` with an aria-label; renders nothing without both levels.
- Settings controls (`components/settings/Fields.jsx`): `Toggle` is a 52x32 switch (on = `--accent` track, `--accent-ink` knob; `danger` on = `--loss`), `Segmented` the segmented track (`--surface-2`, chosen `--surface`; `dangerValue` chosen = `--loss`), `NumberField` a `--surface-2` box with its unit inside (₹ before, %/min/days after). Settings home writes each setting as a sentence with its values as chips (`--surface-2` pills, 600, tabular).
- `GradeTile({ grade })`: 40 px, radius 12; A = `--accent` + `--accent-ink`, B = `--surface-2` + `--text`,
  C = transparent + `--border` + `--text-muted`; `aria-label="Grade A"`.
- Lane (`pages/Ideas.jsx`): a radius-20 `ui-card` section (`--surface`, `--border`, 16 px sides) with a 17 px bold
  heading, its count beside it in 15 px `--text-muted` tabular, and an optional note on the right. Rows inside are
  hairline-divided (`--border`, none after the last); folded extras (FYI, C picks) sit behind a full-width
  `--text-muted` toggle row with a chevron that turns 180 deg.
- `Stamp({ side, quantity })` (`components/ideas/`): a holding's one trade, 56x48, radius 12, side (12 px 800
  uppercase) over quantity (17 px 800 tabular); Sell = `--loss-soft` + `--loss`, Buy = `--gain-soft` + `--gain`.
  Opens the order ticket. Used by Today's `NeedsYou` and the Ideas holdings lane; the same decision looks the same.
- Expand-on-tap rows (`HoldingActions`): every row carries a `ChevronDown`, one row open at a time, the detail
  `.fade-in` under it; signals lead with an 8 px tone dot (loss = exit/worse/bad news, gain = add/target,
  warn = trim/review).
- Holding row (`money/HoldingsTab`): today's and total P&L always both on show, rupees over percent, never behind a
  toggle or a three-dot menu. Stacked below `xl`, a table from `xl`. The name opens the stock; the rest of the row
  expands to the cost, why, and Buy more / Sell (`--loss` text) / Open stock.
- Pick row (`PickList`): two lines, like Market's and AI's lists. Line one: logo, symbol, `GradeTile small`, expected
  move right in gain/loss with a sign. Line two: a 6 px dot and the status word in `--gain` / `--warn` / `--loss` /
  `--text-muted` (no pill), the setup, then chance up and days left right. Chevron right; the row opens the idea.
- `LevelsLine({ stop, zone, entry, target, now })`: the trade plan on one 8 px track (`--surface-2`): `--loss-soft`
  stop to zone, `--accent` over the zone, `--gain-soft` zone to target; `--loss` / `--gain` ticks at stop and target;
  a `--text` Now marker with its price above. Labels sit in a 3-column row under the track, never on it.
- Idea page (`pages/IdeaDetail.jsx`): leads with the expected move at 28 px 800, -0.03em, in gain/loss (muted when
  the stop is broken). Skip / Buy sit in the same fixed bottom bar as `pages/Stock.jsx` (`--surface`, top
  `--border`, above the bottom tabs on phones, beside the rail on desktop).

Chrome: `layout/Header` (`layout/Logo`: the Interlock mark, two halves of an N, left in `--text` for your account and right always #10b981 for the AI account, never the section accent, beside "NeoTrade" 18 px 700; same geometry as `public/icon.svg`; `MarketDot`), `BottomTabs` and `SideRail` (active = `--accent`,
inactive = `--text-muted`, `--surface` bar with `--border` line).

## Motion (CSS, no library)

Tokens in `index.css`: `--dur-1` 150ms (press, fade, small state), `--dur-2` 200ms (tab panel, toast, list item),
`--dur-3` 250ms (sheet, route); `--ease-out` `cubic-bezier(.2, .8, .2, 1)` (enter, no overshoot), `--ease-in`
`cubic-bezier(.4, 0, 1, 1)` (exit). Only `transform` and `opacity` animate. Under `prefers-reduced-motion: reduce`
everything is off, including view transitions.

| Motion | What moves | Duration / easing | Class |
|---|---|---|---|
| Press | `scale(.98)` | `--dur-1` | `.tap` |
| Push to detail / back | old page fades and slides 24px out, new in from 24px (mirrored on back) | `--dur-3` ease-out | `html[data-nav="push"\|"back"]` |
| Tab switch | crossfade only | `--dur-3` | `html[data-nav="tab"]` |
| Tab panel | `opacity 0 to 1, y 4px to 0` | `--dur-2` | `.panel-in` |
| Sheet | phone `y 100% to 0` (`--dur-3` in, `--dur-2` ease-in out); desktop `opacity`, `scale .97 to 1` | see left | `.bottom-sheet` (`<dialog>`), `.sheet-pop` (div overlay) |
| Row expand | `opacity 0 to 1, y -4px to 0` | `--dur-1` | `.expand-in` |
| Chevron | `rotate 0 to 180deg` | `--dur-2` | `.chev` |
| List first load | `opacity`, `y 6px to 0`, 24 ms stagger via `--i`, max 8 rows | `--dur-2` | `.rise` |
| Live flash | pseudo-element `--gain-soft` / `--loss-soft` tint, `opacity 0 to 1 to 0` | 300 ms | `.flash-gain`, `.flash-loss` |
| Toast | `y 8px to 0`, `opacity` | `--dur-2` | `.toast-in` |
| Month grid | `x +-16px to 0`, `opacity` | `--dur-2` | `.slide-next`, `.slide-prev` |

Hero count-up (600 ms, first mount only), `.fade-in`, `.ai-rise` and the Skeleton pulse are unchanged.
No `motion` package: CSS, `<dialog>` and View Transitions cover it.

## Rules

- Every data section: Skeleton while loading, a one-line error with Retry, an Empty that offers the action
  that fills it. One failing section never blanks a page.
- Money the user owns carries the `private` class so the header's hide-amounts toggle masks it with a fixed `****`.
- Navigation: five tabs (Today, Portfolio, Ideas, AI, Market; Portfolio at `/money`) as a bottom bar on phones and a left rail on desktop;
  the header holds search, market dot, privacy, theme and profile/settings; on phones the theme button is hidden and
  theme is set in Settings.
- Colour is never the only carrier of meaning: gains and losses carry a sign; heat cells print their signed %;
  charts with 2+ series show a legend (light-mode chart slots 3-5 sit below 3:1 on white).
- A number never truncates; its label does.
- A row is a link or static, never half.
