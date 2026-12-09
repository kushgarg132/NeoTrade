# Full UI redesign Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Every tappable element opens something real, every section has a bounded loading state, and motion explains change, across the whole frontend.

**Architecture:** Wave 1 builds shared primitives in new or isolated files: motion CSS, `Sheet`, `notify`, a `useLoad` with a timeout, and prefs. Wave 2 rewires the chrome (navigation transitions, desktop shell, tabs, chips). Wave 3 applies them page by page. Each page task owns its files outright, so the tasks in a wave never touch the same file. No backend change.

**Tech Stack:** React 19, React Router 7.18 (`viewTransition`), Tailwind 4 with tokens in `src/index.css`, native `<dialog>`, recharts, lightweight-charts, `node --test` (source-contract tests and pure helpers; there is no DOM runner).

**Spec:** `docs/superpowers/specs/2026-12-09-full-ui-redesign-design.md` (approved 2026-12-09). Evidence: `docs/audits/2026-12-09-ui-crawl.md`.

## Global Constraints

- No new npm dependency. Motion is CSS and native APIs only; the `motion` package is not added.
- Animate only `transform` and `opacity`. Durations: `--dur-1: 150ms`, `--dur-2: 200ms`, `--dur-3: 250ms`. Easing: `--ease-out: cubic-bezier(.2,.8,.2,1)`, `--ease-in: cubic-bezier(.4,0,1,1)`. No overshoot.
- `prefers-reduced-motion: reduce` turns every animation and view transition off. The existing global rule in `index.css` stays.
- No fake or made-up numbers. Missing data reads "not in yet" or shows an error line, never ₹0 or a computed stand-in.
- Keep every "Experimental, no track record yet" label (`grep -rn "Experimental, no track record yet" src` must return the same count before and after: record it in Task 1).
- `OrderTicket`, live confirm, the autopilot live switch, Stop AI: **class-name changes only**. No change to handlers, requests, props, disabled conditions or the two-tap token flow.
- Every new tap target goes to an existing route (built through `utils/routes.js` builders: `stockPath`, `aiTradePath`, `roundTripPath`, `indexPath`, `sectorPath`, `newsPath`, `strategyPath`) or an existing action.
- Tokens only, no raw hex. No box shadows. 44 px minimum targets (`min-h-11 min-w-11`). Money carries `private`.
- A number never truncates (`shrink-0` on the figure); its label truncates.
- A row is a whole-row link/button with a chevron, or static with no chevron, hover or pointer. Never half.
- Checks per task: `cd frontend && npm test && npm run lint && npm run build`, all green.
- Commits: one per task, conventional subject, body ends with `Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>`. **Implementers never push and never touch the backlog.** The controller adds `[skip ci]` to HEAD at the end.

## Review Focus

1. **A failed optimistic save** (network error on watch, a notification chip, a guardrail segment, a lab switch): the control reverts **and** a toast says it did not save. Tests: Task 3 (`notify`), plus a source test in each adopting task (Tasks 9, 11, 14).
2. **A load that never resolves** (Redis down, the 2026-12-09 crawl): after 10 s the card shows "Still loading." with Retry, not an endless skeleton. Test: Task 4 (`withTimeout`). Adoption tests: Tasks 8 and 12.
3. **Back navigation after a push transition** (browser back, header back, a swipe on iOS): the page slides back the opposite way, and no stale `data-nav` leaves the next tab switch sliding. Test: Task 5 (`navDirection`).
4. **Reduced motion:** with the media query set, no `::view-transition` animation, sheet slide or stagger runs. Test: Task 1 (CSS contract).
5. **An AI plan row whose symbol has two open AI trades** (two strategies): the row links to the stock page, never to one of the trades, matching `aiDetail.openTrades`. Test: Task 12.

## Waves

| Wave | Tasks (parallel, one worktree each) |
|---|---|
| 1 | 1 motion CSS + DESIGN.md · 2 Sheet · 3 notify · 4 useLoad timeout + prefs + productLabel + navDirection |
| 2 | 5 navigation transitions · 6 desktop shell · 7 Tabs/Segmented/DeltaChip/flash |
| 3 | 8 Today · 9 Portfolio Overview + Holdings · 10 Journal + Tax · 11 Stock + charts · 12 AI · 13 Ideas · 14 Market · 15 Settings, Lab, Weekly, Login, 404 |
| end | 16 controller: docs, click-through, screenshots, push |

---

### Task 1: Motion tokens and CSS utilities

**Files:**
- Modify: `frontend/src/index.css` (Motion block, around lines 488-509)
- Modify: `DESIGN.md` (replace the "Motion (CSS, no library)" section; add rules from spec 4)
- Test: `frontend/src/motion.test.js` (new)

**Interfaces:**
- Produces CSS custom properties `--dur-1/2/3`, `--ease-out`, `--ease-in` on `:root`, and classes:
  - `.tap`: `transform` transition `var(--dur-1)`; `:active` `scale(.98)`.
  - `.panel-in`: keyframes `nt-panel` (opacity 0 to 1, `translateY(4px)` to none), `var(--dur-2) var(--ease-out) both`.
  - `.rise`: keyframes `nt-rise-6` (opacity 0, `translateY(6px)`), `var(--dur-2) var(--ease-out) both`, `animation-delay: calc(min(var(--i, 0), 7) * 24ms)`.
  - `.expand-in`: opacity 0 + `translateY(-4px)` to none, `var(--dur-1)`.
  - `.chev`: `transition: transform var(--dur-2) var(--ease-out)`; `[aria-expanded=true] .chev, .chev.open { transform: rotate(180deg) }`.
  - `.flash-gain`, `.flash-loss`: `position:relative`; `::after` inset 0, radius inherit, background `--gain-soft` / `--loss-soft`, keyframes opacity 0 to 1 to 0 over 300 ms.
  - `.sheet-pop`: `animation: nt-sheet-up var(--dur-3) var(--ease-out) both` (`@keyframes nt-sheet-up { from { transform: translateY(100%) } }`); at `min-width: 640px` it uses `nt-panel` over `var(--dur-2)` instead. Used by `OrderTicket` (a div overlay, not a `<dialog>`).
  - `.slide-next`, `.slide-prev`: `translateX(16px)` / `translateX(-16px)` + opacity to none, `var(--dur-2) var(--ease-out)` (month grids).
  - `.toast-in`: `translateY(8px)` + opacity to none, `var(--dur-2)`.
  - `.edge-fade`: `mask-image: linear-gradient(to right, #000 calc(100% - 24px), transparent)`.
  - `.sheet` (on `<dialog>`): phone `translateY(100%)` to 0 over `var(--dur-3) var(--ease-out)`, desktop (`min-width: 640px`) opacity + `scale(.97)` over `var(--dur-2)`. Entry through `@starting-style`; exit through `transition-behavior: allow-discrete` on `display` and `overlay` with `var(--ease-in)`; `::backdrop` `rgb(0 0 0 / .5)` with opacity transition.
  - View transitions: `::view-transition-old(root)` and `::view-transition-new(root)` keyframes keyed on `html[data-nav="push"]` (old slides to `-24px` and fades out, new comes in from `24px`), `html[data-nav="back"]` (mirrored), and `html[data-nav="tab"]` (crossfade only). All `var(--dur-3) var(--ease-out)`.
  - Inside the existing `@media (prefers-reduced-motion: reduce)`: `::view-transition-group(*), ::view-transition-old(*), ::view-transition-new(*) { animation: none !important; }`.

- [ ] **Step 1:** Record `grep -rn "Experimental, no track record yet" frontend/src | wc -l` in the commit body.
- [ ] **Step 2: Write the failing test** `motion.test.js` (reads `index.css` as text, like `ListRow.test.js`):
  - tokens: `/--dur-1:\s*150ms/`, `/--dur-2:\s*200ms/`, `/--dur-3:\s*250ms/`, `/--ease-out:\s*cubic-bezier\(\.2,\s*\.8,\s*\.2,\s*1\)/`.
  - `.tap` uses `var(--dur-1)`, and no `120ms` remains in the Motion block.
  - every `@keyframes nt-` body animates only `opacity` and `transform` (parse each keyframes block, collect property names, assert subset).
  - the reduced-motion block contains `::view-transition-old`.
  - `.sheet` uses `@starting-style` and `allow-discrete`.
- [ ] **Step 3:** Run `cd frontend && node --test src/motion.test.js`. Expected: FAIL.
- [ ] **Step 4:** Implement the CSS above. Update `DESIGN.md` Motion with the spec 2.1 table (tokens, the table rows, "No `motion` package: CSS, `<dialog>` and View Transitions cover it"). Add to Rules: "A number never truncates; its label does." and "A row is a link or static, never half."
- [ ] **Step 5:** Run the full checks. Expected: all pass.
- [ ] **Step 6: Commit** `feat(ui): motion tokens, keyframes and view-transition CSS`

### Task 2: `Sheet` primitive, drag to dismiss, OrderTicket entry motion

**Files:**
- Create: `frontend/src/components/ui/Sheet.jsx`
- Create: `frontend/src/utils/sheetDrag.js`, `frontend/src/utils/sheetDrag.test.js`
- Create: `frontend/src/components/ui/Sheet.test.js`
- Modify: `frontend/src/components/trading/OrderTicket.jsx` (one class change, line ~230: `fade-in` becomes `sheet-pop`, defined by Task 1)

**Interfaces:**
- Consumes: Task 1 `.sheet` and `.sheet-pop` classes.
- Produces: `export default function Sheet({ open, onClose, title, footer, children, wide = false })`.
  - Renders `<dialog className="sheet ...">`. `useEffect` calls `showModal()` when `open` turns true and `close()` when false. `onClose` fires on the dialog's `close` and `cancel` events and on a backdrop click (`e.target === dialog`).
  - Layout per spec 2.2: grab handle (phone only, `aria-hidden`), a title row with a 44 px close button `aria-label="Close"`, a scrolling body, and a sticky footer when `footer` is set. Radius 20 (top-only on phones), `--surface`, `--border`, `max-h-[92dvh]`, safe-area bottom padding; `max-w-[560px]`, or `max-w-3xl` when `wide`.
  - Drag: pointer events on the handle and title row set `style.transform = translateY(dy)` while dragging. On release, `shouldClose` decides.
- Produces: `export const shouldClose = ({ dy, height, ms }) => boolean` in `sheetDrag.js`: true when `dy > 0.3 * height`, or when `dy > 40 && dy / ms > 0.5` (a fast flick).

- [ ] **Step 1: Write failing tests.** `sheetDrag.test.js`: `shouldClose({dy:200,height:600,ms:400})===true`; `({dy:100,height:600,ms:400})===false`; `({dy:60,height:600,ms:80})===true` (flick); `({dy:-50,height:600,ms:50})===false`. `Sheet.test.js` (source contract): matches `showModal\(\)`, `aria-label="Close"`, `className=.*sheet`, `'cancel'`, and does not match `fixed inset-0`.
- [ ] **Step 2:** `node --test src/utils/sheetDrag.test.js src/components/ui/Sheet.test.js`. Expected: FAIL.
- [ ] **Step 3:** Implement `shouldClose` and `Sheet`.
- [ ] **Step 4:** OrderTicket: replace only the `fade-in` class on the dialog element (line ~230) with the two animate classes above. `git diff` must show one changed line in `OrderTicket.jsx`.
- [ ] **Step 5:** Full checks. **Step 6: Commit** `feat(ui): Sheet on native dialog with drag to dismiss; order ticket slides up`

### Task 3: `notify` toasts

**Files:**
- Create: `frontend/src/utils/notify.js`, `frontend/src/utils/notify.test.js`
- Create: `frontend/src/components/ui/Toaster.jsx`
- Modify: `frontend/src/components/Layout.jsx` (mount `<Toaster />` once, as the last child)

**Interfaces:**
- Produces: `notify(text, { tone = 'neutral', ms = 4000 } = {}) -> id`, `dismiss(id)`, `subscribe(fn) -> unsubscribe`, `list() -> [{ id, text, tone }]` in `utils/notify.js`. A module-level array with listeners; at most 3 kept (oldest dropped); auto-dismiss by `setTimeout(ms)`.
- Produces: `export const saveFailed = (what) => notify(\`Couldn't save ${what}. Try again.\`, { tone: 'loss' })`. Every adopting task uses this exact helper.
- `Toaster`: `role="status" aria-live="polite"`, fixed above the bottom bar (`bottom-[calc(72px+env(safe-area-inset-bottom))] lg:bottom-6`), each toast `.toast-in`, `--surface`, `--border`, radius 12, loss tone shows the text in `--loss`. Tap dismisses.

- [ ] **Step 1: Failing tests:** `notify('a')` adds one item that `subscribe` sees; a fourth notify drops the first; `dismiss(id)` removes it; `saveFailed('your watchlist')` gives text `"Couldn't save your watchlist. Try again."` and tone `'loss'`. Use `mock.timers` from `node:test` for auto-dismiss at 4000 ms.
- [ ] **Step 2:** Run. FAIL. **Step 3:** Implement. **Step 4:** Mount in `Layout.jsx`. **Step 5:** Full checks.
- [ ] **Step 6: Commit** `feat(ui): notify toasts and saveFailed helper`

### Task 4: Loading ceiling, prefs, product labels, nav direction

**Files:**
- Create: `frontend/src/utils/useLoad.js`, `frontend/src/utils/useLoad.test.js`
- Modify: `frontend/src/components/ideas/useLoad.js` (becomes `export { useLoad } from '../../utils/useLoad.js';`)
- Create: `frontend/src/utils/prefs.js`, `frontend/src/utils/prefs.test.js`
- Modify: `frontend/src/components/ui/format.js` (+ `productLabel`), `frontend/src/components/ui/format.test.js`
- Create: `frontend/src/components/ui/StillLoading.jsx`
- Create: `frontend/src/utils/navDirection.js`, `frontend/src/utils/navDirection.test.js`
- Modify: `frontend/src/main.jsx` (import `./utils/navDirection.js` once for its popstate listener)

**Interfaces:**
- Produces: `withTimeout(promise, ms) -> Promise` (rejects with `Error('timeout')` after `ms`); `useLoad(fn, { timeout = 10000 } = {}) -> { data, error, loading, slow, reload }`. `slow` turns true when loading passes `timeout`, and loading carries on; `error` is set only on rejection. The hook otherwise behaves as the current `components/ideas/useLoad.js`.
- Produces: `StillLoading({ onRetry })`: "Still loading." plus a 44 px Retry button, styled like `ErrorLine` but in `--text-muted`.
- Produces: `getPref(key, fallback)`, `setPref(key, value)`, `usePref(key, fallback) -> [value, set]` over `localStorage`, with keys `'nt_delta'` (`'inr'|'pct'`) and `'nt_range'` (`'1M'|'6M'|'1Y'|'All'`). `usePref` re-renders every user of the same key in the tab (a small listener set).
- Produces: `markNav(dir: 'push'|'back'|'tab')` sets `document.documentElement.dataset.nav`; a module-level `popstate` listener (guarded by `typeof window`) calls `markNav('back')`. `navFor(fromPath, toPath) -> 'push'|'back'|'tab'` (pure, path only, query ignored): both are tab roots (`/`, `/money`, `/ideas`, `/ai`, `/market`) → `'tab'`; the target has fewer path segments than the source → `'back'`; otherwise → `'push'`.
- Produces: `productLabel(code) -> string`: `CNC`→`Delivery`, `MIS`→`Intraday`, `NRML`→`Carry forward`, `MTF`→`Margin (MTF)`, unknown → the code unchanged, null → `''`.

- [ ] **Step 1: Failing tests:** `navFor('/', '/money') === 'tab'`; `navFor('/money', '/stock/X') === 'push'`; `navFor('/stock/X', '/money') === 'back'`; `navFor('/ai/strategy/r', '/ai/trade/1') === 'push'`; `navFor('/money?tab=tax', '/money') === 'tab'`. `withTimeout(new Promise(()=>{}), 10)` rejects with message `timeout`; `withTimeout(Promise.resolve(1), 10)` resolves 1. Prefs with a stub `globalThis.localStorage`: `setPref('nt_range','6M'); getPref('nt_range','1Y') === '6M'`; an unset key returns the fallback; a corrupt value returns the fallback. `productLabel` table as above.
- [ ] **Step 2:** Run. FAIL. **Step 3:** Implement. Keep `components/ideas/useLoad.js` as a re-export so its 13 importers keep working.
- [ ] **Step 4:** Full checks. **Step 5: Commit** `feat(ui): load timeout, shared prefs, broker product labels, nav direction`

---

### Task 5: Navigation transitions

**Files:**
- Modify: `frontend/src/components/ui/ListRow.jsx` (+ `ListRow.test.js`)
- Modify: `frontend/src/components/ui/PageHeader.jsx`
- Modify: `frontend/src/components/layout/BottomTabs.jsx`

**Interfaces:**
- Consumes: Task 1 view-transition CSS keyed on `html[data-nav]`; Task 4 `markNav`.
- ListRow: when `to` is set, the `Link` gets `viewTransition` and `onClick={() => markNav('push')}`.
- PageHeader back: `markNav('back')`, then `navigate(step, { viewTransition: true })`.
- BottomTabs and its `NavLink`s: `viewTransition` and `markNav('tab')`. The active icon gets `scale(1.08)` with `transition: transform var(--dur-1)`; a badge whose count changes re-keys on the count with `.toast-in` (one pulse). (SideRail is Task 6's; it gets the same two props there.)

- [ ] **Step 1: Failing test:** ListRow source test matches `viewTransition` and `markNav('push')`; PageHeader matches `markNav('back')`; BottomTabs matches `markNav('tab')`.
- [ ] **Step 2:** Run. FAIL. **Step 3:** Implement. **Step 4:** Full checks.
- [ ] **Step 5: Commit** `feat(ui): push, back and tab transitions with the View Transitions API`

### Task 6: Desktop shell and header

**Files:**
- Modify: `frontend/src/components/Layout.jsx` (width and grid only; do not touch the `<Toaster />` line Task 3 added, and rebase on it)
- Modify: `frontend/src/components/layout/SideRail.jsx`, `frontend/src/components/layout/Header.jsx`, `frontend/src/components/layout/Header.test.js`, `frontend/src/components/layout/StatusStrip.jsx` (enters once with `.toast-in`-style `translateY(-100%)`→0; never blinks or loops)
- Modify: `frontend/src/components/ChatWidget.jsx` (desktop floating pill removed; phone overlay gets `.panel-in`; chat open is driven by the header button)
- Modify: `frontend/src/components/dashboard/SmartSearch.jsx` (a "Pages" group; `⌘K` and `/` focus it)
- Create: `frontend/src/utils/pages.js`, `frontend/src/utils/pages.test.js`

**Interfaces:**
- Produces: `PAGES: [{ label, path, keywords }]` in `utils/pages.js`, built from `MAIN_TABS` plus the settings sub-pages in `App.jsx` (Brokers, Guardrails, Portfolio review, Notifications, Goal, AI model, Autopilot, Lab, plus Tax `/money?tab=tax`, Journal `/money?tab=journal`, Holdings `/money?tab=holdings`, AI activity `/ai/activity`, Weekly report `/reports/weekly`, Profile `/profile`). `matchPages(q, isAdmin) -> PAGES[]`: case-insensitive on label and keywords, admin-only entries (`/ideas`, `/settings/autopilot`, `/settings/lab`) hidden for non-admins, max 5.
- Layout: the content column is `max-w-[1120px]` and left-aligned next to the rail with `lg:px-8` (was centred). It exports nothing new. Two-column grids are each page task's job and use `lg:grid lg:grid-cols-2 xl:gap-6` inside the page.
- SideRail: `sticky top-0 h-dvh`, background full height; links get `viewTransition` and `markNav('tab')` (Task 4's `markNav` from `utils/navDirection.js`).
- SmartSearch input gets `data-search-input`; `⌘K` / `Ctrl+K` / `/` (when focus is not in a field) focus it.
- Header: on desktop the profile control is `min-h-11`; an "Ask NeoTrade" button (icon + label, `lg:inline-flex`) opens the chat through the same open function the phone chat icon uses today.

- [ ] **Step 1: Failing tests:** `matchPages('guard', false)` returns `[{label:'Guardrails', path:'/settings/guardrails', ...}]`; `matchPages('lab', false)` returns `[]`; `matchPages('lab', true)` includes `/settings/lab`; `matchPages('', true)` returns `[]`. Header source test: matches `min-h-11` on the profile control and the text `Ask NeoTrade`.
- [ ] **Step 2:** Run. FAIL. **Step 3:** Implement. **Step 4:** Full checks, plus a 1440 px screenshot of `/market` (local `npm run preview`, any API failure is fine for layout). Check the rail is full height and no pill overlaps content.
- [ ] **Step 5: Commit** `feat(ui): desktop shell, sticky rail, header chat, page search with ⌘K`

### Task 7: Tabs, Segmented, Toggle, DeltaChip toggle, live flash

**Files:**
- Modify: `frontend/src/components/ui/Tabs.jsx` (+ export `TabPanel`)
- Modify: `frontend/src/components/settings/Fields.jsx` (`Segmented` indicator, `Toggle` knob)
- Modify: `frontend/src/components/ui/DeltaChip.jsx`
- Create: `frontend/src/utils/useFlash.js`, `frontend/src/utils/useFlash.test.js`
- Test: `frontend/src/components/ui/signature.test.js` (extend)

**Interfaces:**
- Consumes: Task 1 classes, Task 4 `usePref`.
- Produces: `TabPanel({ id, children })` renders `<div key={id} role="tabpanel" className="panel-in">`. Every page task wraps its tab body in it.
- Tabs and Segmented: one absolutely positioned `--surface` pill per track, moved with `transform: translateX(...)` and sized by measuring the selected button (`offsetLeft`, `offsetWidth` in a `useLayoutEffect`, plus a `ResizeObserver` on the track). `transition: transform var(--dur-2) var(--ease-out), width var(--dur-2)`. **Width must not animate** (layout property): set width instantly, animate only `transform`. Buttons keep their ARIA and keyboard handling.
- Toggle: the knob moves with `translateX`, `transition: transform var(--dur-1)`.
- DeltaChip: new prop `toggle = false`. When `toggle` is set and both `value` and `pct` are numbers, it renders a `<button>` with `aria-label="Show change in rupees"` or `"Show change in percent"`, and displays per `usePref('nt_delta','inr')`. Otherwise it renders as today.
- Produces: `useFlash(value) -> '' | 'flash-gain' | 'flash-loss'`. On a later change, numeric `value` going up gives `flash-gain` and down gives `flash-loss`; it returns to `''` after 300 ms. The first render and `null` give `''`. Pure core `flashFor(prev, next) -> ''|'flash-gain'|'flash-loss'`, exported and tested.

- [ ] **Step 1: Failing tests:** `flashFor(null, 5) === ''`; `flashFor(5, 6) === 'flash-gain'`; `flashFor(6, 5) === 'flash-loss'`; `flashFor(5, 5) === ''`. Signature test: `Tabs.jsx` exports `TabPanel` and contains `translateX`; `DeltaChip.jsx` contains `nt_delta`; `Fields.jsx` Segmented contains `translateX`.
- [ ] **Step 2:** Run. FAIL. **Step 3:** Implement. **Step 4:** Full checks. **Step 5: Commit** `feat(ui): sliding tab indicator, tab panels, ₹/% chip toggle, live flash`

---

Wave 3 page tasks share one recipe, so each lists only its own decisions:
- wrap tab bodies in `TabPanel` (Task 7);
- `useLoad` with `slow` renders `StillLoading` (Task 4);
- lists rendered on first data put `rise` on each row with `style={{ '--i': index }}`, once per mount and never on refetch;
- folds use `.chev` and `.expand-in`;
- optimistic writes call `saveFailed(...)` (Task 3) in their catch;
- inert rows become `ListRow to=` (Task 5 gives them the push transition);
- the two-column desktop grid is `lg:grid lg:grid-cols-2 lg:gap-6 lg:items-start` with the phone order kept.

### Task 8: Today (`/`)

**Files:** Modify `frontend/src/pages/Home.jsx`, `frontend/src/components/home/HeroRow.jsx`, `frontend/src/components/home/NeedsYou.jsx`. Test: `frontend/src/pages/Home.test.js` (extend).

**Decisions:**
- `MemberHome`: the `/today` load goes through `useLoad`. `slow` shows `StillLoading`; a failure shows `ErrorLine` + Retry **in place of the cards**, with the page title and the index strip (separate fetch) still shown. No more page-wide skeleton that never ends.
- `HeroRow` gains a segmented control `[Your account | AI account]` (the `Segmented` from Task 7, labels exactly those). "Your account" keeps today's figure. "AI account" loads, on first selection only, the same call `pages/Ai.jsx` uses for its Hero (find it in `Ai.jsx`; reuse the endpoint and field names, do not add one), shows `Skeleton` until then, then the AI book value, its day change `DeltaChip` and the Paper / Live badge, plus a link "Open AI" to `/ai`. On failure, `ErrorLine` + Retry inside the Hero. Never fill it from `today.autopilot.deployed`.
- NeedsYou dismiss and snooze: the row gets `transition: transform var(--dur-2), opacity var(--dur-2)` to `translateX(24px)` and `opacity 0`, then is removed on `transitionend`. A failed dismiss reverts and calls `saveFailed('that change')`.
- Guest: `PageHeader` title becomes "Market today"; `SignInCard` moves above the index strip as one line plus a button.
- Desktop ≥ 1024: Hero full width, then two columns (left: setup, Needs you, AI card; right: Today card, Since card, index strip, weekly link).
- Tests (source): `Home.jsx` contains `StillLoading` and `Market today`; `HeroRow.jsx` contains `'Your account'`, `'AI account'`, and does **not** contain `deployed`.
- Commit: `feat(ui): Today with account switch, per-section errors, guest leads with sign-in`

### Task 9: Portfolio Overview and Holdings

**Files:** Modify `frontend/src/pages/Money.jsx`, `frontend/src/components/money/OverviewTab.jsx`, `frontend/src/components/money/ValueChart.jsx`, `frontend/src/components/money/HoldingsTab.jsx`, `frontend/src/components/ideas/HoldingActions.jsx`. Test: `frontend/src/components/money/moneyIdentity.test.js` (extend).

**Decisions:**
- `Money.jsx`: the Hero load gets `slow`, `StillLoading` and `ErrorLine`; the tab body sits in `TabPanel`. Hero footer: total gain · XIRR · NIFTY XIRR, from fields it already has.
- `ValueChart`: the range comes from `usePref('nt_range','1Y')`; the range options are unchanged. Scrub: recharts `onMouseMove` / `onTouchMove` set `active = { date, value }` and an `onScrub(active|null)` prop. `OverviewTab` passes `onScrub` up to `Money.jsx`, whose Hero shows the scrubbed value and that date's label ("on 14 Nov") while scrubbing, and today's figure on release. Values come only from the chart's own points.
- Mix rows: keep the expand. Add `.chev` and `.expand-in`; each stock in it is a `ListRow to={stockPath(sym)}`.
- Holdings row: the whole row is a `ListRow to={stockPath(symbol)}` (title symbol; sub `weight · qty @ avg`; right value plus `DeltaChip toggle`; verdict stamp admin-only as now). A trailing 44 px "⋯" button (`aria-label={\`${symbol}: actions\`}`) opens a `Sheet` titled the symbol with three rows: Sell, Buy more, and Your thesis (links to `stockPath(symbol)`, which has the thesis). Sell and Buy more call the same `setTicket(...)` with the same props `HoldingActions` passes today: copy that call unchanged.
- The import and plan overlays (`HoldingsTab.jsx` ~263-292) become `<Sheet title="Import trades or funds">` and `<Sheet wide title="Plan new money">`, with their bodies unchanged. `OrderTicket` usage is unchanged.
- Filtered empty: `Empty title="No holdings match" action={<Button onClick={clearFilter}>Clear filter</Button>}`.
- Sort or filter change: the list wrapper re-keys on the sort and filter values and gets `.panel-in` (a fade, no tracking).
- Tests (source): `HoldingsTab.jsx` no longer contains `fixed inset-0`, and contains `<Sheet`, `: actions` and `Clear filter`; `ValueChart.jsx` contains `nt_range` and `onScrub`.
- Commit: `feat(ui): holdings rows open the stock, actions sheet, scrub the value curve`

### Task 10: Journal and Tax

**Files:** Modify `frontend/src/components/money/JournalTab.jsx`, `frontend/src/components/journal/MonthGrid.jsx`, `frontend/src/components/money/TaxTab.jsx`. Test: `frontend/src/components/money/moneyIdentity.test.js` is Task 9's, so add `frontend/src/components/money/journalTax.test.js`.

**Decisions:**
- The journal body load: on failure, `ErrorLine message="Couldn't load your journal." onRetry`; when slow, `StillLoading`. The sub-tabs stay.
- "Orders placed from NeoTrade" rows: `ListRow to={roundTripPath(id)}` when the order has a round-trip id in the data already fetched; else `to={stockPath(symbol)}`. Product shows `productLabel(product)`. When the order value is 0 or missing, show no figure (never "₹0").
- MonthGrid month change: the grid re-keys on the month and gets `.slide-next` (next month) or `.slide-prev` (previous) from Task 1.
- Sync and Import failures call `saveFailed('the import')`; their success paths are unchanged.
- Tax: each unrealised lot row and each harvest row is `ListRow to={stockPath(symbol)}`.
- Tests (source): JournalTab contains `productLabel`, `roundTripPath` and `Couldn't load your journal.`; TaxTab contains `stockPath`.
- Commit: `feat(ui): journal errors, orders open their trade, tax lots open the stock`

### Task 11: Stock page and charts

**Files:** Modify `frontend/src/pages/Stock.jsx`, `frontend/src/components/stock/TradingChart.jsx`, `frontend/src/components/stock/PriceCanvas.jsx`, `frontend/src/components/stock/MarketFacts.jsx`, `frontend/src/components/stock/StockIndices.jsx`. Test: `frontend/src/pages/Stock.test.js` (extend).

**Decisions:**
- `toggleWatch` catch: revert **and** `saveFailed('your watchlist')`. The star gets `transition: transform var(--dur-1)` with `scale(.9)` while toggling.
- The `/mine/stock/:symbol` 404 for a stock you do not hold: the catch treats a 404 as "no position" (no `console.error`, no error UI). Other errors behave as today.
- The research note 404 is quiet the same way (find the call in `useStockAnalysis.js` or `AiRead.jsx`; it is a component of this page, so this task owns it).
- Chart: the range follows `usePref('nt_range', <current default>)`. News markers render as a row of buttons **under** the chart container, outside the focusable element (fixes axe nested-interactive). The marker's behaviour (open the day's news) is unchanged.
- The "Charting by TradingView" credit link gets a 44 px hit area (`min-h-11 inline-flex items-center`).
- Index chips → `indexPath`; "+3" expands in place (exists, keep).
- Tab bodies in `TabPanel`. The bottom Buy / Sell bar: classes only.
- Tests (source): Stock.jsx contains `saveFailed('your watchlist')`; TradingChart.jsx contains `nt_range`.
- Commit: `feat(ui): stock watch says when it fails, shared chart range, markers out of the chart`

### Task 12: AI pages

**Files:** Modify `frontend/src/pages/Ai.jsx`, `frontend/src/components/plan/PlanCard.jsx`, `frontend/src/components/ai/HoldingRow.jsx`, `frontend/src/components/ai/Today.jsx`, `frontend/src/components/ai/Scoreboard.jsx`, `frontend/src/components/ai/Positions.jsx`. Test: `frontend/src/pages/Ai.test.js` (extend), `frontend/src/utils/aiDetail.test.js` (extend).

**Decisions:**
- `PlanCard` takes `tradeFor(symbol) -> id|null`. The caller passes `(s) => openTrades(trades)[s]?.id ?? null` using `utils/aiDetail.js::openTrades`, which already omits symbols held by two trades. Each holding, sell and buy row is a `ListRow`: `to={id ? aiTradePath(id) : stockPath(symbol)}`. Without trades loaded, it links to the stock.
- `PlanCard`: drop the footer line "Next rebalance {date}." when the headline already names the next rebalance (`headline` contains `rebalance`).
- `HoldingRow` line one: symbol plus a 12 px strategy chip (`--surface-2` pill). Line two: `qty @ avg` via `inr`, never truncated; the left text truncates first. The right P&L uses `useFlash` and `DeltaChip toggle`.
- `Ai.jsx` Hero: its load gets `slow`, `StillLoading` and `ErrorLine`; the tab body sits in `TabPanel`.
- `Scoreboard` NIFTY rows: `ListRow to={indexPath('^NSEI')}`.
- Tests: `aiDetail.test.js`: with `trades=[{id:'a',symbol:'X',status:'OPEN',strategy:'r'},{id:'b',symbol:'X',status:'OPEN',strategy:'f'}]`, `openTrades(trades).X === undefined` (pins the Review Focus #5 rule the plan rows rely on). Source: PlanCard.jsx contains `aiTradePath` and `stockPath`; HoldingRow.jsx contains `useFlash`.
- Commit: `feat(ui): AI plan rows open their trade, holdings never truncate prices`

### Task 13: Ideas

**Files:** Modify `frontend/src/pages/Ideas.jsx`, `frontend/src/pages/IdeasHistory.jsx`, `frontend/src/pages/IdeaDetail.jsx`, `frontend/src/components/ideas/PickList.jsx`. Test: `frontend/src/pages/Ideas.test.js`, `frontend/src/pages/IdeasHistory.test.js` (extend).

**Decisions:**
- The lane's "Experimental, no track record yet" label moves under the lane heading, full width, one line. **The text and count are unchanged.**
- Symbol chips in "Decide on your holdings" and the grade "?" get 44 px hit areas; the visual size can stay.
- IdeasHistory scored rows: `ListRow to={\`/ideas/${encodeURIComponent(id)}\`}` (use the existing idea link pattern in `PickList.jsx`; add `ideaPath` to `utils/routes.js` only if it is missing, and if so add it in this task with a test in `routes.test.js`).
- IdeaDetail: a research note 404 renders nothing and logs nothing.
- Pick rows: `rise` with `--i`.
- Tests (source): IdeasHistory.jsx links each scored row; the Experimental label count is unchanged (`grep -c` in the test over `Ideas.jsx`).
- Commit: `feat(ui): idea history rows open the idea, lane label fits one line`

### Task 14: Market, index, sector, news

**Files:** Modify `frontend/src/pages/Market.jsx`, `frontend/src/components/market/Today.jsx`, `frontend/src/components/market/Sectors.jsx`, `frontend/src/components/market/Watchlist.jsx`, `frontend/src/pages/IndexPage.jsx`, `frontend/src/pages/SectorPage.jsx`, `frontend/src/pages/NewsItem.jsx`. Test: `frontend/src/components/market/Today.test.js` (extend).

**Decisions:**
- Horizontal chip rows: `.edge-fade`, `tabIndex={0}`, `role="region"`, `aria-label` ("Broad market indices", "Sector indices").
- One market-status line under the page title (from the data `Today.jsx` already has). Remove the per-card "Market closed · last close" lines.
- Index cards on phones: two per row, sparkline height 24 px. The sparkline is `aria-hidden` and **not** inside a focusable wrapper of its own (the link's label names the index and its move).
- Gainers / Losers segment: the list re-keys on the side with `.panel-in`.
- Event rows: static (no chevron).
- Watchlist add and remove failures call `saveFailed('your watchlist')`.
- IndexPage: the AI explanation card shows `ErrorLine` + Retry on failure (it vanishes today). News markers sit outside the focusable chart container, the same as Task 11 (this page has its own chart usage; touch only `IndexPage.jsx`).
- NewsItem: the symbol chip gets a 44 px hit area.
- Tests (source): Today.jsx contains `edge-fade` and `tabIndex={0}`; contains no `Market closed · last close` string literal more than once.
- Commit: `feat(ui): market chips scroll visibly, one status line, index explanation errors`

### Task 15: Settings, Lab, Weekly report, Login, 404

**Files:** Modify `frontend/src/components/settings/Notifications.jsx`, `frontend/src/components/journal/GuardrailsSheet.jsx`, `frontend/src/components/settings/PortfolioReview.jsx`, `frontend/src/components/settings/Models.jsx`, `frontend/src/components/system/LivePanels.jsx`, `frontend/src/pages/Backlog.jsx`, `frontend/src/pages/NewsAccuracy.jsx`, `frontend/src/pages/WeeklyReport.jsx`, `frontend/src/pages/Login.jsx`, `frontend/src/App.jsx` (`NotFound` only), `frontend/src/pages/SettingsHome.jsx`. Test: `frontend/src/pages/SettingsHome.test.js` (extend), `frontend/src/pages/WeeklyReport.test.js` (extend).

**Decisions:**
- Every optimistic control in Notifications, Guardrails, PortfolioReview and LivePanels: revert **and** `saveFailed(<what>)`, with `<what>` = "your alerts", "that guardrail", "the review setting", "the AI switch".
- `Models.jsx` usage card: when `/settings/gemini-usage` fails, `ErrorLine message="Couldn't load AI usage." onRetry` instead of rows. Usage rows are static (not buttons).
- Backlog "Add": `disabled` while the title is empty.
- NewsAccuracy thin rows: `opacity-50` becomes `text-[var(--text-muted)]` (contrast 4.5:1).
- WeeklyReport share: when `navigator.share` or `navigator.canShare({ files })` is missing, download the generated image (`a[download]` with an object URL) and `notify('Saved the image.')`. The existing failure alert stays. Best/worst rows → `roundTripPath(id)` when the data has the id, else `stockPath`. Chips get 44 px hit areas.
- Login: the info button gets a 44 px hit area.
- NotFound: links to Today and Market, and a "Search" button that calls `document.querySelector('[data-search-input]')?.focus()` (Task 6 adds the attribute).
- LivePanels: the icon-only button with no name gets an `aria-label` that matches its action.
- Tests (source): Notifications.jsx, LivePanels.jsx and PortfolioReview.jsx each contain `saveFailed(`; NewsAccuracy.jsx has no `opacity-50`; WeeklyReport.jsx contains `Saved the image.`.
- Commit: `fix(ui): settings and lab saves say when they fail; weekly share saves the image`

---

### Task 16 (controller, after merging all waves): Docs, verification, ship

- [ ] Merge the wave branches in task order. Then `cd frontend && npm test && npm run lint && npm run build`. Expected: all green.
- [ ] `grep -rn "Experimental, no track record yet" src | wc -l` equals Task 1's recorded count.
- [ ] `git diff origin/main -- frontend/src/components/trading/OrderTicket.jsx` shows only Task 2's class change.
- [ ] Click-through: adapt `/home/ubuntu/backups/neotrade-ui-crawl-2026-12-09/crawl.mjs` to run against `npm run preview` with the prod API rewrite, or against the Vercel preview, at **one worker** (Redis cap), writes aborted. Zero inert rows of the audit's kinds; every audit "tappable" opens something.
- [ ] Screenshots at 390 and 1440, admin and guest, plus one reduced-motion pass.
- [ ] Whole-branch review (one reviewer, end of branch).
- [ ] Docs: `docs/wiki/frontend.md` (new files `Sheet.jsx`, `Toaster.jsx`, `StillLoading.jsx`, `utils/{notify,prefs,useLoad,navDirection,sheetDrag,useFlash,pages}.js`, and the changed rows) with `verified_at`; handbook anchors that `npm test` reports broken; `PRODUCT.md` Surfaces only where a surface changed (Today's account switch).
- [ ] Push `main` with `[skip ci]` on HEAD. Vercel builds. Backlog `6b196549…` → done with the commit.
