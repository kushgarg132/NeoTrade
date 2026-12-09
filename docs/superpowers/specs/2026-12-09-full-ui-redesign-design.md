# Full UI redesign: every tap does something, purposeful motion, one sheet system

Date: 2026-12-09. Backlog: `6b196549a4f18f62dbb41bb2`. Status: **proposal, awaiting owner approval.**
Evidence: `docs/audits/2026-12-09-ui-crawl.md` (prod crawl, admin and guest, 390 and 1440 px).
Folds in: `docs/superpowers/specs/2026-12-07-ai-tab-redesign-design.md`. That plan has already shipped
(`4cee4bd1`, `1ec09cfa`, `9d517ce3`, `6ba2c477`), so its pages are the baseline here. Nothing below redoes it.

## Goal

The owner opens NeoTrade on a phone, in short glances during the session. Three things must be true on every
screen:

1. **Anything that looks tappable opens something real.** A row that names a stock, trade, idea, index or story
   opens it. A save that fails says so.
2. **Nothing hangs silently.** Every section either shows data, an empty state with its action, or an error
   with Retry, within a bounded time.
3. **Motion explains change.** Where you came from, what opened, what updated. Never decoration.

Inside `DESIGN.md`: dark-first, section accents, radius 20 cards, one Hero per page, no box shadows,
tokens only, 44 px targets, `private` on money. One change to DESIGN.md is proposed (section 2.1, motion
tokens and the 150 ms floor). No change to the no-shadow rule: sheets separate from the page with a scrim
and a `--border` top edge, not a shadow.

## Hard rules (from the owner, restated so every task can check them)

- No fake or made-up numbers. Where data is missing, say "not in yet", never ₹0 or a placeholder figure.
- Keep every "Experimental, no track record yet" label.
- Order and real-money flows (`OrderTicket`, live confirm, autopilot live switch, Stop): **visual change only**.
  Same requests, same two-tap confirm, same token handling, same disabled conditions.
- Every new tap target goes to an existing page or action.
- No new dependency. Everything below is CSS, native `<dialog>`, the View Transitions API, and a few lines of
  JS. `motion` is not needed (section 2.1 says why).

---

## 1. Research: patterns borrowed (not looks)

| # | Pattern | Seen in | Source | How NeoTrade uses it |
|---|---|---|---|---|
| 1 | **Tap an instrument row → its full page; actions live there** | Zerodha Kite: tap a watchlist instrument for depth, order, chart | [kite.trade docs](https://kite.trade/docs/kite/kite-mobile/marketdepth/) | One rule for every row naming a stock, trade, idea, index or story (section 2.4). Holdings rows lose their second "Sell or Buy more" target. |
| 2 | **Scrub the chart, the headline number follows** | Robinhood long-press scrub; Coinbase CDS Scrubber | [Robinhood charts](https://robinhood.com/us/en/support/articles/using-advanced-charts), [CDS Scrubber](https://cds.coinbase.com/components/charts/Scrubber/) | Portfolio value curve and Stock chart: dragging shows that day's value and change in the Hero; release returns to now. |
| 3 | **Tap a change figure to cycle ₹ / %** | Apple Stocks watchlist pill | [Apple Community](https://discussions.apple.com/thread/256003754), [Engadget 2013](https://www.engadget.com/2013/05/15/iphone-101-getting-more-out-of-apples-stocks-app-on-ios/) | `DeltaChip` in dense lists toggles ₹ and %, app-wide, remembered. |
| 4 | **One time-range choice for every chart** | Apple Stocks (Mac): range applies to all symbols | [Apple Support](https://support.apple.com/guide/stocks/stc4cfc704df/mac) | 1M / 6M / 1Y / All remembered across Portfolio, Stock, Index, AI strategy charts. |
| 5 | **Command menu, keyboard first** | Linear | [Linear changelog](https://linear.app/changelog/2019-12-18-new-command-menu) | Desktop: `⌘K` or `/` opens the existing search, which also lists pages ("Guardrails", "Tax"). |
| 6 | **Update locally, show errors only when they happen** | Linear | [Linear write-up](https://blakecrosley.com/guides/design/linear) | Dismiss, snooze, watch, backlog moves, notification chips. **Never for orders.** A failure reverts and says so (section 2.3). |
| 7 | **Empty state = why it's empty + the one action that fills it; filtered-empty differs from empty** | Stripe | [Stripe empty states](https://docs.stripe.com/stripe-apps/patterns/empty-state) | `Empty` gains a `filtered` mode ("No funds match. Clear filter"). Titles and actions match. |
| 8 | **Empty is not error** | Stripe | same | Error = `ErrorLine` + Retry; empty = `Empty`; never one for the other. |
| 9 | **Tabular figures, right-aligned, colour only for state** | Stripe Dashboard | [925studios breakdown](https://www.925studios.co/blog/stripe-dashboard-design-breakdown) | Already the rule; added: **a number never truncates**. The left text truncates first. |
| 10 | **Price flash on a live change** | Robinhood live ticker | [Bloomberg feature](https://www.bloomberg.com/features/2021-robinhood-stock-trading-design) | A 300 ms tint behind a figure the socket changed. Gain or loss tint, opacity only. |
| 11 | **Skeleton only when the layout is known; local, not global** | SAP Fiori; Design Systems Collective | [Fiori skeleton](https://www.sap.com/design-system/fiori-design-ios/v26-4/components/progress-indicators/skeleton-loading/usage), [one loader](https://www.designsystemscollective.com/stop-using-one-loader-everywhere-7db73fd72fd2) | Skeletons match the card's shape. After 10 s a skeleton turns into "Still loading… Retry". |
| 12 | **All money on one home, switch accounts in one tap** | Revolut 10 home | [Revolut 10](https://www.revolut.com/blog/post/revolut-10/) | Today's Hero: "Your account" and "AI account" as two segments of one Hero, not two stacked cards. |
| 13 | **Annualised return beside the total** | Wealthsimple dashboard update | [Wealthsimple](https://www.wealthsimple.com/en-us/magazine/portfolio-dashboard-update) | Portfolio Hero footer: total gain and XIRR side by side (XIRR already exists). |
| 14 | **Rounding is a product decision** | Wealthfront content design | [Wealthfront](https://www.wealthfront.com/design/dynamic-duo-content-to-product-design-ratio/) | Dense rows use lakh/crore compact (₹1.24L); Hero and detail show the full figure. One formatter, `format.js::inrCompact`. |
| 15 | **Bottom sheet for quick actions, page for depth** | Mobbin iOS bottom-sheet collection | [Mobbin](https://mobbin.com/explore/mobile/ui-elements/bottom-sheet) | One `Sheet` primitive: order ticket, import, plan, guardrail and autopilot editors, chat on phone. |

Galleries: Mobbin was the useful one. Godly (now Recent) is better for visual direction than for app flows, per
[Saasfactor](https://www.saasfactor.co/blogs/godly-website-finance-dashboard-examples). Searches for Refero's fintech
screens returned nothing I could verify, so nothing here cites it. Rejected: pull-to-refresh. It suits feeds
([ui-patterns](https://ui-patterns.com/patterns/pull-to-refresh)), but data here streams over the socket and polls.

---

## 2. Shared system (built first; every page uses it)

### 2.1 Motion

**Why no `motion` package:** each effect below can be done with CSS transitions or keyframes on `transform` and
`opacity`. Route changes use the View Transitions API through React Router 7's `viewTransition` prop, which is
already installed. Sheet entry and exit use `<dialog>` with `@starting-style` and `transition-behavior: allow-discrete`.
Drag-to-dismiss is about 30 lines of pointer events. Nothing needs springs that can be interrupted mid-flight.
A trading app gets no overshoot (Motion's own best-practice guidance says so for serious finance UIs), so every curve
is critically damped.

Tokens (added to `index.css`, documented in DESIGN.md):

```css
--dur-1: 150ms;  /* press, fade, small state */
--dur-2: 200ms;  /* tab panel, toast, list item */
--dur-3: 250ms;  /* sheet, route */
--ease-out: cubic-bezier(.2, .8, .2, 1);   /* enter: fast start, soft land, no overshoot */
--ease-in:  cubic-bezier(.4, 0, 1, 1);     /* exit */
```

Only `transform` and `opacity` animate. Reduced motion: the existing global rule stays, and View Transitions
are skipped (`document.startViewTransition` is not called when the media query matches; React Router falls
back to an instant swap).

| Motion | What moves | Duration / easing | Where |
|---|---|---|---|
| Press | element `scale(.98)` | `--dur-1` ease-out | `.tap` (was 120 ms; raised to the 150 ms floor) |
| Push to detail | old page `opacity 1→0, x 0→-24px`; new `opacity 0→1, x 24px→0` | `--dur-3` ease-out | list row → detail (stock, trade, idea, news, index, sector, strategy, round trip, settings sub-page) |
| Back | the reverse direction | `--dur-3` ease-out | header back button, browser back |
| Tab switch (main tabs) | crossfade only, no slide | `--dur-2` | bottom bar / rail |
| Tab panel | panel `opacity 0→1, y 4px→0` | `--dur-2` ease-out | every `Tabs` / `useTabParam` panel |
| Segmented indicator | `--surface` pill `translateX` to the chosen segment | `--dur-2` ease-out | `Tabs`, `Segmented` |
| Sheet open (phone) | sheet `y 100%→0`; scrim `opacity 0→1` | `--dur-3` ease-out | `Sheet` |
| Sheet close (phone) | sheet `y 0→100%`; scrim `→0` | `--dur-2` ease-in | `Sheet` |
| Sheet open (desktop) | dialog `opacity 0→1, scale .97→1` | `--dur-2` ease-out | `Sheet` ≥ 640 px |
| Sheet drag | sheet follows the finger (`translateY`); release past 30% or fast flick closes | follows pointer, then `--dur-2` | `Sheet` grab handle |
| Row expand | detail `opacity 0→1, y -4px→0` (height snaps; no height animation) | `--dur-1` | `HoldingActions`, refusal folds, Lane folds |
| Chevron | `rotate 0→180deg` | `--dur-2` | every fold |
| List first load | rows `opacity 0→1, y 6px→0`, 24 ms stagger, max 8 rows | `--dur-2` ease-out | lists on first data only, never on refetch |
| Live flash | pseudo-element tint (`--gain-soft` / `--loss-soft`) `opacity 0→1→0` | 300 ms | figures changed by `useTopic` |
| Toast | `y 8px→0, opacity 0→1`; exit `opacity→0` | `--dur-2` in, `--dur-1` out | `notify()` |
| Hero count-up | unchanged (first mount only) | 600 ms | `Hero` (text, not a property animation; existing) |
| Skeleton | unchanged `animate-pulse` (opacity loop) | Tailwind | `Skeleton` |

### 2.2 `Sheet` primitive (`components/ui/Sheet.jsx`, new)

Native `<dialog>` + `showModal()`, so focus trap, Escape, inert page and top layer come for free.

```
phone (< 640 px)                     desktop (>= 640 px)
┌──────────────────────────┐         ┌──────────────────────────────────┐
│ ░░░░░░ scrim 50% ░░░░░░░ │         │ ░░░░░░░░░░ scrim ░░░░░░░░░░░░░░░ │
│ ░░░░░░░░░░░░░░░░░░░░░░░░ │         │ ░░░░ ┌──────────────────┐ ░░░░░ │
│ ┌──────────────────────┐ │         │ ░░░░ │ Title          ✕ │ ░░░░░ │
│ │        ───           │ │ handle  │ ░░░░ │ body…            │ ░░░░░ │
│ │ Title              ✕ │ │         │ ░░░░ │ [ action ]       │ ░░░░░ │
│ │ body (scrolls)       │ │         │ ░░░░ └──────────────────┘ ░░░░░ │
│ │ [ sticky action ]    │ │         └──────────────────────────────────┘
│ └──────────────────────┘ │         radius 20, max-w 560, --border
└──────────────────────────┘
radius 20 top, --surface, --border top edge, safe-area padding
```

API: `<Sheet open onClose title footer>{children}</Sheet>`. Focus returns to the opener. Scroll locks the page.
Adopted by: `OrderTicket` (wrapper only, its body and handlers untouched), `HoldingsTab` import and plan,
`GuardrailsSheet`, `AutopilotSheet`, `ChatWidget` on phones, `Rebalance`, `Accounts` broker form.

### 2.3 Feedback: `notify()` and save states

- One polite `aria-live` region in `Layout`. `notify(text, { tone, action })` shows a toast above the bottom bar
  for 4 s (tap to dismiss). No library.
- Every optimistic write reverts on failure **and** calls `notify('Couldn't save … Try again.', { tone: 'loss' })`.
  This fixes the silent failures found: Stock Watch, Handbook AI switches, Notifications chips, Guardrails and
  Portfolio-review segments, Backlog moves.
- Order flows keep their own inline errors (no change in behaviour).

### 2.4 Click map rule: one entity, one destination

| Entity on screen | Opens | Builder (`utils/routes.js`) |
|---|---|---|
| A stock symbol or logo (any row, chip, plan line, lot, mover) | `/stock/:symbol` | `stockPath` |
| An AI paper or live trade | `/ai/trade/:id` (falls back to the stock when no single trade matches, as Holdings does today) | `aiTradePath` |
| The user's round trip | `/money/trade/:id` | existing |
| An idea / pick | `/ideas/:id` | existing |
| A strategy name | `/ai/strategy/:name` | `strategyPath` |
| An index or "NIFTY" comparison | `/market/index/:t` | `indexPath` |
| A sector | `/market/sector/:n` | existing |
| A news item | `/news/:id` | `newsPath` |
| A setting named in a sentence ("set in Guardrails") | its settings sub-page | existing |

A row is either a link (whole row, chevron) or static (no chevron, no hover, no pointer). Never half.
A secondary action in a row (the Sell/Buy stamp) stays a separate button only where the decision *is* the row's
point (Today's Needs you, Ideas holdings lane). In Holdings the stamp moves into the stock page and the row's
expand detail.

### 2.5 Loading with a ceiling

`useLoad` (exists in `components/ideas/useLoad.js`; moved to `utils/useLoad.js` and reused) gains `timeout`
(default 10 s): past it the card shows "Still loading. Retry" with the same Retry. `Today` and
`Portfolio → Overview` (the two that hung in the crawl) get per-card error lines instead of a page-wide skeleton.

### 2.6 Numbers

- `format.js::inrCompact`: ₹ with lakh / crore (₹98,450 · ₹1.24L · ₹3.10Cr). Dense rows only; Hero and detail
  keep full figures. `title` carries the full figure.
- Right-column figures never truncate (`shrink-0`); the left text truncates. Fixes AI Holdings "₹2,0…".
- `DeltaChip` in dense rows is a button that toggles ₹ / % for the whole app (`localStorage nt_delta`); the
  hero chip stays as is. Only where both values exist; otherwise it is not a button.
- Contrast: remove `opacity-50` dimming (9 uses); use `--text-muted`.

### 2.7 Desktop shell

```
before (1440)                               after (1440)
┌rail┐        ┌──── content 992 ────┐       ┌rail┐┌──────── content max 1120, left-aligned, 32 gutter ────────┐
│    │ empty  │ cards               │       │    ││ Hero (span 2)                                              │
│    │ band   │                     │  ⇒    │    ││ col A: primary cards        │ col B: secondary cards       │
│    │        │                     │       │    ││ (Needs you, holdings)       │ (news, AI, index strip)      │
└────┘ rail bg stops at 900px       │       │full││                                                            │
       floating "Ask" pill overlaps ┘       │ ht ││ "Ask NeoTrade" lives in the header (icon + label)          │
                                            └────┘└────────────────────────────────────────────────────────────┘
```

- Rail is `sticky top-0 h-dvh`; its background runs the full height.
- Two columns at ≥ 1280 px for Today, Portfolio Overview, Market Today, Stock, AI Today. Phone order is the
  reading order; the grid only places cards.
- The floating chat pill is removed on desktop; the header gets "Ask NeoTrade". Phone keeps the header icon.
- `⌘K` / `/` focuses the header search; results gain a "Pages" group (static list from `tabs.js` and the settings
  index). No new endpoint.

### 2.8 Accessibility floor (applies to every page)

- 44 px for every target, including info "?" buttons (16 px today: hit area grows, icon stays).
- No interactive element inside another (chart news markers move out of the focusable chart container).
- Horizontally scrolling chip rows get `tabindex=0`, a label and a trailing fade mask showing there is more.
- Sparklines inside links lose `aria-hidden`-with-focus: they become `role="img"` with a short label, or the link
  label covers them and they are not focusable.

---

## 3. Pages

Each page: **Findings** (from the audit) · **Redesign** · **Motion** · **Click map**. Pages not listed keep their
layout and only get the shared system (Sheet, notify, timeout, click-map rule, a11y floor).

### 3.1 Today `/`

**Findings.** One `GET /today`; when it hangs the page is a 4-bar skeleton forever. The AI account is a separate
card under Needs you. Guest Today leads with market text under a member title; brief stock names are inert.

**Redesign.**

```
before                                   after
Today                                    Today                     ● Closed · 15:30
[skeleton ×4 … forever]                  ┌ Hero ───────────────────────────────┐
                                         │ [ Your account | AI account ]        │ segmented, Revolut-style
(loaded)                                 │ ₹12,34,567                           │
Hero: your value                         │ ▲ ₹4,210 (+0.34%) today   XIRR 14.2% │
Setup checklist                          └──────────────────────────────────────┘
Needs you (3)                            Needs you · 3                    See all ›
AI account card [Stop]                   ▸ Stamp SELL 10  ADANIPORTS  stop hit
Today card / Since card                  ▸ …
Index strip                              AI did today · 2 fills          [Stop AI]
Weekly link                              Since yesterday · Index strip · Weekly ›
```

- The Hero takes both accounts as segments. Tapping "AI account" swaps the figure in place: AI book value, its
  day change, and the Paper / Live badge. No navigation; the rest of the page stays on your account. `/today`
  does not carry the AI book's value, so the segment loads, on first tap, the same call the `/ai` Hero already
  makes. It shows a skeleton figure until that returns, and an error line if it fails. Nothing is computed
  from `/today`'s `deployed` (that is cost, not value).
- Each card loads and fails on its own, through the `useLoad` ceiling. `/today` still feeds them all; a failure
  shows a per-card `ErrorLine` and Retry, not a page skeleton.
- Guest: the title becomes "Market today", and the sign-in card moves to the top as one line plus a button.

**Motion.** Segment swap: the figure crossfades over `--dur-2` (the number itself does not count). Needs-you
rows animate in on first load only. A dismissed item slides out (`x 0 → 24px`, `opacity → 0`, `--dur-2`), then the
list closes up, which is a layout snap.

**Click map.** Hero, "Your account" → `/money` · Hero, "AI account" → `/ai` (a link under the figure: "Open AI") ·
Needs-you row → the stock page; the row's Stamp → `OrderTicket` sheet (unchanged) · Dismiss and Snooze → optimistic,
with `notify` on failure · "See all" → `/money` · AI fill → `/ai/trade/:id` · Stop → unchanged · Index chip →
`/market/index/:t` · Weekly → `/reports/weekly` · Setup steps → their settings sub-pages.

### 3.2 Portfolio `/money`

**Overview.** *Findings:* Hero skeleton with no ceiling. Mix rows already expand to list that sector's stocks
(`OverviewTab.jsx`); the crawler could not re-click them after the first expand, so they are not dead.
*Redesign:* Hero footer = total gain · XIRR · NIFTY XIRR (all exist). The value curve gets scrub (pattern 2) and
the shared range. Mix rows keep their expand, with the chevron and row-expand motion from 2.1.
*Motion:* scrub crosshair follows the pointer, no easing. Range switch: the line crossfades over `--dur-2`.
*Click map:* curve range → in place · mix row → expands its stocks → each → `/stock/:symbol` · Needs you → as
Today · driver rows → `/stock/:symbol`.

**Holdings.** *Findings:* 24 rows each with a second "Sell or Buy more" button. Filter chips. Sort.
*Redesign:*

```
before                                         after
ADANIPORTS  4.1%  ₹98,450  +1.2%  [Sell|Buy]   ADANIPORTS                    ₹98,450 ›
                                               4.1% · 12 @ ₹1,402      ▲ 1.2%  HOLD
```

  The row opens the stock page. A trailing "⋯" (44 px) opens the row's actions sheet: Sell, Buy more, Thesis.
  Those reach the same `OrderTicket` with the same props. The verdict stamp stays admin-only. Filtered-empty
  says "No holdings match. Clear filter".
  *Motion:* sort and filter reorder: the list fades out and in over `--dur-1`; no item tracking.
  *Click map:* row → `/stock/:symbol` · ⋯ → actions sheet → `OrderTicket` (unchanged) · Plan new money →
  `Rebalance` sheet · Import → import sheet.

**Tax.** Lots become rows that open the stock. "Before 31 March" harvest rows open the stock. No layout change.

**Journal (Trades · Habits · Guardrails).** *Findings:* the body vanishes when `/journal` fails, and there is no
error line. "Orders placed from NeoTrade" rows are inert. "CNC ₹0" leaks a broker code.
*Redesign:* `ErrorLine` + Retry for the journal body. Order rows → round trip when the order is part of one,
else the stock. "CNC" → "Delivery", "MIS" → "Intraday". A ₹0 order value is hidden, never shown as ₹0.
Calendar days → that day's trades filtered in place (exists; verify it works on phone).
*Motion:* month change slides the grid (`x ±16px` + fade, `--dur-2`). The day panel expands per 2.1.
*Click map:* day → in place · round trip → `/money/trade/:id` · order row → round trip or stock · Sync /
Import → as today, with notify on failure.

### 3.3 Stock `/stock/:symbol`

*Findings:* Watch fails silently. A 404 `/mine/stock` for stocks you don't hold is logged every visit. The
TradingView credit link is 35x19.
*Redesign:* Watch → optimistic plus notify. Chart scrub drives the Hero. Shared range. The fixed bottom bar keeps
Buy / Sell, restyled only. News markers sit under the chart, out of the focusable container.
*Motion:* push from any row (2.1). Tab panels per 2.1. Watch star `scale .9→1` over `--dur-1`.
*Click map:* index chips → `/market/index/:t` · "+3" → expands chips in place · tabs → in place · news →
`/news/:id` · Buy / Sell → `OrderTicket` (unchanged) · AI read Generate → as today.

### 3.4 AI `/ai`, `/ai/activity`, `/ai/strategy/:name`, `/ai/trade/:id` (shipped 2026-12-07, extended)

*Findings:* AI → Today plan rows are inert. Hero skeleton with no ceiling. Holdings sub-lines truncate prices.
"Next rebalance" appears twice. Record's NIFTY rows are inert.
*Redesign (only additions to the shipped spec):* plan rows link per 2.4. Holdings sub-line = "12 @ ₹2,041"
with the strategy as a 12 px chip on line one, and the figure never truncates. The duplicate "Next rebalance"
footer goes. NIFTY rows → `/market/index/%5ENSEI`. Hero gets its own error and timeout.
*Motion:* as 2.1. The Open / Closed segment indicator slides.
*Click map:* plan row → trade or stock · mover → trade · fill → trade · Full log → `/ai/activity` · strategy
→ `/ai/strategy/:name` · Record NIFTY → index.

### 3.5 Ideas `/ideas`, `/ideas/:id`, `/ideas/history` (admin)

*Findings:* the lane note "Experimental, no track record yet" wraps to 3 lines at 390 px. Symbol chips are
23 px tall. History rows are inert.
*Redesign:* keep **both** "Experimental, no track record yet" labels. The lane's label moves under the lane
heading, full width, one line. Chips grow to 44 px hit areas. History rows → `/ideas/:id`. On the idea page,
a missing research note (404) renders nothing and logs nothing.
*Motion:* lane fold per 2.1. Pick rows enter on first load.
*Click map:* pick row → `/ideas/:id` · holdings-lane Stamp → `OrderTicket` (unchanged) · History → `/ideas/history`
· history row → `/ideas/:id` · grade "?" → explainer sheet.

### 3.6 Market `/market` (Today · Sectors · News · Watchlist), index, sector, news

*Findings:* chip rows clip with no hint. "Market closed · last close" twice. The Indices card hangs on desktop.
Sparklines are aria-hidden but focusable. Brief stock names are inert.
*Redesign:* chip rows get an edge fade and a "scroll" affordance. One market-status line under the page title,
not per card. Index cards are compact on phones (2 per row, sparkline 24 px). Brief names stay plain text,
because the brief carries names, not symbols; linking them would mean guessing (backlog idea: brief returns
`mentions[]`).
*Motion:* Gainers / Losers segment slides, and the list crossfades. Index and sector pages push.
*Click map:* index card / chip → index page · sector chip → sector page · breadth → sectors tab · mover →
stock · event row → static (no chevron) · news → story · watchlist row → stock, swipe-free remove button stays.

### 3.7 Weekly report `/reports/weekly`

*Findings:* "Share my week" gives no feedback when sharing is unavailable. Symbol chips are 28 px.
*Redesign:* when `navigator.share` is missing, download the image and `notify('Saved the image')`. On failure,
show the existing alert. Chips grow to 44 px. Best/worst rows → round trip.
*Click map:* week picker → in place · rows → `/money/trade/:id` or stock · news → story.

### 3.8 Settings `/settings/*`, Profile

*Findings:* silent save failures (Notifications chips, Guardrails segments, Portfolio review). Gemini usage
500 renders "Unknown primary 23% left" as if it were data. Guardrails toggle rows are 39 px tall on desktop.
*Redesign:* every control saves optimistically and calls notify on failure (2.3). The usage card shows an
`ErrorLine` when its call fails. Rows are 44 px minimum. The settings home stays sentence-style (DESIGN.md).
Autopilot live switch: **visual only**.
*Motion:* push into a sub-page and back. `Toggle` knob `translateX` over `--dur-1`.
*Click map:* every settings row → its sub-page · sentence chips → the field they name, focused.

### 3.9 Lab (admin): Backlog, Forward, Runs, News accuracy, Handbook, Beta

*Findings:* News accuracy has 929 contrast failures (`opacity-50`). Backlog "Add" with no text does nothing.
Handbook feature switches fail silently. An icon button with no name.
*Redesign:* `--text-muted` instead of opacity. "Add" is disabled until there is text. Switches use notify. The
icon button gets a label. Forward rows already open their records (verify).
*Click map:* unchanged apart from the fixes.

### 3.10 Chrome: Header, BottomTabs, SideRail, StatusStrip, Login, 404, Chat

- Header: the desktop profile control grows to 44 px. "Ask NeoTrade" moves into the header on desktop. `⌘K`.
- BottomTabs: active icon `scale 1→1.08` and a label weight change, over `--dur-1`. Badge count changes `scale`
  pulse once (`--dur-2`).
- StatusStrip (kill switch, live armed): **no motion** except it enters `y -100%→0` once. It never blinks.
- Login: the info button reaches 44 px.
- 404: offers Today, Market and search.
- Chat: the phone version becomes a `Sheet`. Desktop docks as a right panel (exists), with no floating pill.

---

## 4. What changes in DESIGN.md

- Motion section is replaced by section 2.1's tokens and table. `.tap` moves to 150 ms.
- New primitives: `Sheet`, `notify` / toast, `useLoad` with a timeout, `inrCompact`, the ₹ / % `DeltaChip` toggle.
- Rule added: "A number never truncates; the label does."
- Rule added: "A row is a link or static, never half (2.4)."
- No change to shadows, colours, type or radii.

## 5. Testing and verification

- `node --test` (the repo's runner): `inrCompact`, the ₹ / % toggle store, `useLoad` timeout, the click-map
  builders for every entity, and the `CNC` / `MIS` label mapping.
- `npm run lint` and `npm run build` in `frontend/`.
- Playwright click-through of the audit's click map (reusing `crawl.mjs` with writes aborted): every element
  marked tappable must navigate, open a dialog or change state. Zero "inert rows" of the kinds listed in the audit.
  Run at **one** worker so it cannot exhaust Redis again.
- Screenshots of every screen at 390 and 1440 (admin and guest), plus reduced-motion spot checks.

## 6. Out of scope

- Backend changes. None are needed; the brief's `mentions[]` is a backlog idea.
- Light-theme retuning beyond token use.
- New data, new numbers or new pages.
- Any change to what an order, autopilot or live-money control does.
