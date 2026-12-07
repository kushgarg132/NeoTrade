# AI tab redesign Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Rebuild the AI tab as Today · Holdings · Record, and complete the trade and strategy pages and a new `/ai/activity` log, so the owner can watch the AI daily and judge it.

**Architecture:** One backend change: `GET /trading/trades/{id}` gains `exit_reason` (joined from `autopilot_log`), `mark` and `unrealized`. Everything else is frontend: pure helpers in `utils/*.js` with `node:test` tests, one shared `HoldingRow` + `PositionBar`, then page rewrites that only compose them.

**Tech Stack:** FastAPI + Motor (mongomock in tests), React 19 + Vite + Tailwind tokens, recharts, react-router, `node --test`.

**Spec:** `docs/superpowers/specs/2026-12-07-ai-tab-redesign-design.md`

## Global Constraints

- Design system per `DESIGN.md`: one `Hero` per page, cyan AI accent via `data-section`, cards radius 20, dense `ListRow`s, 44 px touch targets, tokens only (no raw hex).
- Every money figure carries the `private` class. Gain/loss uses `--gain`/`--loss` plus a sign or ▲/▼. `--accent` never colours a number.
- Build every detail path through `utils/routes.js` builders (`aiTradePath`, `strategyPath`, `stockPath`), never by concatenation.
- No new npm or pip dependencies.
- Each card loads on its own: a failure shows `ErrorLine` with Retry for that card only.
- Match window for log rows to trades: 2 minutes (`120_000` ms / `timedelta(minutes=2)`).
- "Proven" threshold is `MIN_N = 100` (`utils/forward.js`): reuse it, never a second constant.
- Backend tests run inside the built image (py3.11): `docker compose build backend` then `docker compose run --rm --no-deps backend python -m pytest <path> -q`.
- Frontend checks: `cd frontend && npm test && npm run lint && npm run build` (vitest alone is not a build check; this repo uses `node --test`).
- Commits: Direct deploy mode. Each task commits on its own; the final pushed HEAD ends its subject with `[skip ci]`. Subagents never push and never touch the backlog.
- Deviation from spec, recorded here: the plan has no "of {max}" for rank (`plan.holdings[].rank` is a 1-based position or `null`; there is no top-N in the plan). Copy is "Rank {n}"; a `null` rank omits the rank.

## Review Focus

1. **A symbol with two open AI trades** (two strategies hold the same stock): Holdings must not attach one trade's strategy and link to the other. Expected: the row shows no strategy and links to the stock, as today. Test in Task 2 (`openTrades`).
2. **An open trade with no quote** (`mark_prices` returns `{}`): the API omits `mark` and `unrealized`, and the trade page shows "Price not in yet" and never ₹0. Tests in Task 1 and Task 5.
3. **A SELL fill in the log for the same symbol by another strategy, or hours away from `exit_at`:** it must not become this trade's exit reason. Test in Task 1.
4. **Old bookmarks** `/ai?tab=scoreboard|positions|activity` and the old redirect `/ai/activity` → `/ai?tab=activity`: they land on Record, Holdings and Today, and `/ai/activity` now renders the full log page instead of redirecting. Tests in Task 2 (`aiTab`) and Task 4 (`routes.test.js`).
5. **A SHORT (SELL-side) open trade:** unrealised is `(entry − mark) × qty − costs`, not the BUY formula. Test in Task 1.

---

### Task 1: Backend: trade detail gains exit reason and live mark

**Files:**
- Modify: `backend/routers/trading.py:546-551` (`get_trade`)
- Test: `backend/tests/test_trading_router.py` (append after `test_open_trade_by_id_has_no_exit`)

**Interfaces:**
- Produces: `GET /api/v1/trading/trades/{id}` JSON gains optional `exit_reason: str`, `mark: float`, `unrealized: float`. A stored `exit_reason` is returned unchanged. Closed trades never carry `mark`/`unrealized`.

- [ ] **Step 1: Write the failing tests**

Use the existing `client`/`ledger` fixtures and `_seed_trades`. Seed log rows into `ledger.trades.database["autopilot_log"]`. For the quote tests, monkeypatch `trading.mark_prices` inside the test.

```python
EXIT = datetime(2026, 11, 23, 3, 50, 15, tzinfo=timezone.utc)

def _log(ledger, **row):
    base = {"user_id": "u1", "status": "FILLED", "symbol": "SBIN", "side": "SELL", "strategy": "rotation",
            "at": EXIT, "reason": "Dropped out of the top ranks."}
    asyncio.run(ledger.trades.database["autopilot_log"].insert_one({**base, **row}))

def test_closed_trade_gets_its_exit_reason_from_the_autopilot_log(client, ledger):
    _seed_trades(ledger, {"user_id": "u1", "id": "c1", "strategy": "rotation", "side": "BUY", "exit_at": EXIT})
    _log(ledger, at=EXIT + timedelta(seconds=30))
    assert client.get("/api/v1/trading/trades/c1").json()["exit_reason"] == "Dropped out of the top ranks."

def test_a_stored_exit_reason_wins(client, ledger):
    _seed_trades(ledger, {"user_id": "u1", "id": "c2", "strategy": "rotation", "side": "BUY", "exit_at": EXIT, "exit_reason": "stop"})
    _log(ledger)
    assert client.get("/api/v1/trading/trades/c2").json()["exit_reason"] == "stop"

def test_log_rows_of_another_strategy_or_far_in_time_are_ignored(client, ledger):
    _seed_trades(ledger, {"user_id": "u1", "id": "c3", "strategy": "rotation", "side": "BUY", "exit_at": EXIT})
    _log(ledger, strategy="chat")
    _log(ledger, at=EXIT + timedelta(minutes=5))
    _log(ledger, side="BUY")
    assert "exit_reason" not in client.get("/api/v1/trading/trades/c3").json()

def test_open_buy_trade_is_marked_to_market(client, ledger, monkeypatch):
    async def quotes(db, symbols): return {"SBIN": 110.0}
    monkeypatch.setattr(trading, "mark_prices", quotes)
    _seed_trades(ledger, {"user_id": "u1", "id": "o1", "status": "OPEN", "side": "BUY", "quantity": 10, "entry_price": 100.0, "costs": 5.0})
    body = client.get("/api/v1/trading/trades/o1").json()
    assert body["mark"] == 110.0 and body["unrealized"] == 95.0

def test_open_sell_trade_gains_when_price_falls(client, ledger, monkeypatch):
    async def quotes(db, symbols): return {"SBIN": 90.0}
    monkeypatch.setattr(trading, "mark_prices", quotes)
    _seed_trades(ledger, {"user_id": "u1", "id": "o2", "status": "OPEN", "side": "SELL", "quantity": 10, "entry_price": 100.0, "costs": 5.0})
    assert client.get("/api/v1/trading/trades/o2").json()["unrealized"] == 95.0

def test_open_trade_without_a_quote_has_no_mark(client, ledger):
    _seed_trades(ledger, {"user_id": "u1", "id": "o3", "status": "OPEN", "side": "BUY", "strategy": "rotation"})
    body = client.get("/api/v1/trading/trades/o3").json()
    assert "mark" not in body and "unrealized" not in body

def test_closed_trade_is_never_marked(client, ledger, monkeypatch):
    async def quotes(db, symbols): return {"SBIN": 110.0}
    monkeypatch.setattr(trading, "mark_prices", quotes)
    _seed_trades(ledger, {"user_id": "u1", "id": "c4", "side": "BUY", "exit_at": EXIT})
    assert "mark" not in client.get("/api/v1/trading/trades/c4").json()
```

Add `timedelta` to the file's `datetime` import.

- [ ] **Step 2: Run them to verify they fail**

Run: `docker compose build backend && docker compose run --rm --no-deps backend python -m pytest backend/tests/test_trading_router.py -q -k "exit_reason or marked or mark or stored or ignored"`
Expected: FAIL (`KeyError: 'exit_reason'` / `'mark'`).

- [ ] **Step 3: Implement in `get_trade`**

- Open trade: `quotes = await mark_prices(db.db, [trade["symbol"]])` (the module-level name, so the fixture patch applies). If a quote exists: `mark = quotes[symbol]`; `unrealized = round((mark - entry) * qty * (1 if side == "BUY" else -1) - (costs or 0), 2)`.
- Closed trade with no truthy `exit_reason` and an `exit_at`: query `ledger.trades.database["autopilot_log"]` with `{"user_id": trade["user_id"].split(":")[0], "status": "FILLED", "symbol": ..., "strategy": trade.get("strategy"), "side": "SELL" if side == "BUY" else "BUY", "at": {"$gte": exit_at - 2 min, "$lte": exit_at + 2 min}}`. Set `exit_reason` from the first match's `reason` if non-empty. Normalise `exit_at` to tz-aware UTC before the arithmetic (mongomock and Motor may return naive datetimes).
- Use the ledger's database, not `db.db`, for the log query, so the test's mongomock is read.

- [ ] **Step 4: Run the whole router file**

Run: `docker compose run --rm --no-deps backend python -m pytest backend/tests/test_trading_router.py -q`
Expected: all pass.

- [ ] **Step 5: Commit**

```bash
git add backend/routers/trading.py backend/tests/test_trading_router.py
git commit -m "feat(api): trade detail joins its exit reason and marks an open trade"
```

---

### Task 2: Frontend helpers (pure functions, tested)

**Files:**
- Modify: `frontend/src/utils/aiDetail.js`, `frontend/src/utils/aiDetail.test.js`
- Modify: `frontend/src/utils/activity.js`, `frontend/src/utils/activity.test.js`
- Modify: `frontend/src/utils/library.js`, `frontend/src/utils/library.test.js`

**Interfaces (Produces, all named exports):**
- `aiDetail.js`
  - `openTrades(trades) -> { [symbol]: { id, strategy } }`: a symbol with two or more open trades is absent. Keep `openTradeIds` as `(t) => Object.fromEntries(Object.entries(openTrades(t)).map(([s, v]) => [s, v.id]))` so existing callers work.
  - `reasonText(code, context = {}) -> string`: a sentence for each known code, the raw code for unknown ones. Known: `rotation_top_rank` → `"Ranked near the top on momentum for week {n}"` (n = the digits after `W` in `context.week`, or `"Ranked near the top on momentum"` without a week). Grep `reason_codes` in `backend/` for the other codes the engine emits and add a sentence for each code used by `factor_momentum_lowvol`, `analyst_verdict` and `picks:*`.
  - `weightText(weight) -> string | null`: `0.125` → `"12.5% of the book"`, null when absent.
  - `verdictLine({ status, n }) -> string`: `Parked` → `"Parked"`. `Paused` → `"Paused: losing over 30+ trades"`. `Proven` → `` `Proven on ${n} trades` ``. Otherwise `` `Unproven · ${n} of 100 trades scored · needs ${100 - n} more` `` (100 = `MIN_N` imported from `forward.js`; export it there). `n` defaults to 0.
  - `equityPoints(trades) -> [{ date: 'YYYY-MM-DD', net: number }]`: closed trades only, sorted by `exit_at`, running sum of `realized_pnl - costs`, rounded to 2 dp, date in IST.
  - `movers(positions, n = 3) -> position[]`: open positions (quantity ≠ 0), sorted by `|unrealized_pnl / (quantity * avg_price)|` descending, first `n`.
  - `aiTab(raw) -> string`: `scoreboard` → `record`, `positions` → `holdings`, `activity` → `today`, anything else unchanged.
- `activity.js`
  - `todayRows(rows, now = new Date()) -> rows`: rows whose `at` falls on `now`'s IST date.
  - `tradeFor(row, trades) -> id | null`: the `id` of the trade with the same `symbol` and `strategy` whose `entry_at` (a BUY fill on a BUY trade) or `exit_at` (the opposite side) is within 120 000 ms of `row.at`. Only for `status === 'FILLED'`, else null.
- `library.js`
  - `STRATEGY_ABOUT` (object) and `strategyAbout(name, card) -> string | null`. Order: `card?.built?.description`, then `STRATEGY_ABOUT[name]`, then a `picks:` prefix entry, else null. Copy:
    - `rotation`: "Each week, holds the strongest stocks by momentum and sells any that drop out of the top ranks."
    - `factor_momentum_lowvol`: "Buys stocks with strong momentum and low volatility, and rebalances them on a schedule."
    - `analyst_verdict`: "Trades the AI analyst's buy verdicts on a stock, sized by the rules."
    - `picks:`: "Trades a Picks setup: entries when the setup's conditions line up."
    - `chat`: "Trades you placed by asking the AI in chat."
    - Every key in `STRATEGY_NAMES`: one plain sentence each, describing the rule its name says.

- [ ] **Step 1: Write the failing tests**

Add one `test(...)` per export, covering at least these assertions:

```js
assert.deepEqual(openTrades([{ id: 'a', symbol: 'X', status: 'OPEN', strategy: 'rotation' }, { id: 'b', symbol: 'Y', status: 'OPEN', strategy: 'chat' }, { id: 'c', symbol: 'Y', status: 'OPEN', strategy: 'rotation' }]), { X: { id: 'a', strategy: 'rotation' } });
assert.equal(reasonText('rotation_top_rank', { week: '2026-W46' }), 'Ranked near the top on momentum for week 46');
assert.equal(reasonText('made_up_code'), 'made_up_code');
assert.equal(weightText(0.125), '12.5% of the book');
assert.equal(weightText(undefined), null);
assert.equal(verdictLine({ status: 'Unproven', n: 9 }), 'Unproven · 9 of 100 trades scored · needs 91 more');
assert.equal(verdictLine({ status: 'Proven', n: 120 }), 'Proven on 120 trades');
assert.deepEqual(equityPoints([
  { status: 'CLOSED', exit_at: '2026-11-23T03:50:00Z', realized_pnl: -172.2, costs: 86.51 },
  { status: 'OPEN', exit_at: null, realized_pnl: 0, costs: 20 },
  { status: 'CLOSED', exit_at: '2026-11-10T05:00:00Z', realized_pnl: 300, costs: 10 },
]), [{ date: '2026-11-10', net: 290 }, { date: '2026-11-23', net: 31.29 }]);
assert.deepEqual(movers({ A: { symbol: 'A', quantity: 1, avg_price: 100, unrealized_pnl: 2 }, B: { symbol: 'B', quantity: 1, avg_price: 100, unrealized_pnl: -9 }, C: { symbol: 'C', quantity: 0, avg_price: 1, unrealized_pnl: 50 } }).map((p) => p.symbol), ['B', 'A']);
assert.equal(aiTab('scoreboard'), 'record'); assert.equal(aiTab('positions'), 'holdings'); assert.equal(aiTab('activity'), 'today'); assert.equal(aiTab('holdings'), 'holdings');
assert.equal(tradeFor({ status: 'FILLED', symbol: 'Z', strategy: 'rotation', side: 'SELL', at: '2026-11-23T03:50:15Z' }, [{ id: 't', symbol: 'Z', strategy: 'rotation', side: 'BUY', entry_at: '2026-11-09T03:50:42Z', exit_at: '2026-11-23T03:50:15.8Z' }]), 't');
assert.equal(tradeFor({ status: 'REFUSED', symbol: 'Z', strategy: 'rotation', side: 'SELL', at: '2026-11-23T03:50:15Z' }, [/* same trade */]), null);
assert.equal(strategyAbout('built:x', { built: { description: 'Mine' } }), 'Mine');
assert.match(strategyAbout('picks:pullback'), /Picks setup/);
assert.equal(strategyAbout('nope'), null);
```

`todayRows`: a row at 2026-12-07T18:45Z (00:15 IST on the 8th) is excluded for `now = 2026-12-07T10:00Z`, and a row at 2026-12-07T04:00Z is included.

- [ ] **Step 2: Run them to verify they fail**

Run: `cd frontend && npm test`
Expected: FAIL (missing exports).

- [ ] **Step 3: Implement the exports listed under Interfaces**

- [ ] **Step 4: Run tests and lint**

Run: `cd frontend && npm test && npm run lint`
Expected: PASS.

- [ ] **Step 5: Commit**

```bash
git add frontend/src/utils
git commit -m "feat(ui): helpers for the AI tab redesign"
```

---

### Task 3: `PositionBar` and `HoldingRow`; Holdings tab

**Files:**
- Create: `frontend/src/components/ai/PositionBar.jsx`
- Create: `frontend/src/components/ai/HoldingRow.jsx`
- Modify: `frontend/src/components/ai/Positions.jsx` (rename the default export's role to the Holdings tab; keep the file)
- Modify: `DESIGN.md` (signature components: add `PositionBar`)

**Interfaces:**
- Consumes: `openTrades` (Task 2).
- Produces:
  - `PositionBar({ stop, target, entry, mark })`: renders null unless `stop` and `target` are both numbers. A 6 px `--surface-2` track with the left end tinted `--loss` and the right end `--gain`. Ticks at entry (`--text-muted`) and mark (`--text`), positions clamped to [0, 100]%. Under it, labels "Stop {px}" left and "Target {px}" right (12 px, `--text-muted`, `private`). `role="img"` with `aria-label` "Price {mark} between stop {stop} and target {target}".
  - `HoldingRow({ position, trade, planHolding, nextRebalance })`: a `ListRow dense` with `symbol` icon and title = symbol. `sub` = `{strategyName(trade.strategy)} · {qty} @ {px(avg)}`, strategy omitted when `trade` is missing. `right` = live P&L and % (the current `OpenPositions` format), `rightTone` by sign. `to` = `aiTradePath(trade.id)` else `stockPath(symbol)`. Under it, one secondary line: `PositionBar` when `trade.context` has stop and target; else "Rank {n} · rebalance {d MMM}" when `planHolding?.rank`; else "Rebalance {d MMM}" when `nextRebalance`; else nothing.

`ListRow` takes no children slot. If it has no prop for a second line, wrap `ListRow` and the secondary line in a fragment and indent the line to the title's start.

- [ ] **Step 1:** Build `PositionBar` and `HoldingRow`. Switch `OpenPositions` to them. Fetch open trades once with the existing `api.get(endpoints.trades({ status: 'OPEN', venue: 'paper' }))`, map with `openTrades`, and pass `trade` per symbol. New props on the default export: `plan` (the `/plan/today` payload) for `planHolding` and `nextRebalance`.
- [ ] **Step 2:** Run `cd frontend && npm test && npm run lint && npm run build`. Expected: PASS.
- [ ] **Step 3:** Add the `PositionBar` entry to `DESIGN.md` beside `DeltaChip`, in one paragraph matching the spec above.
- [ ] **Step 4: Commit**

```bash
git add frontend/src/components/ai DESIGN.md
git commit -m "feat(ui): Holdings rows show strategy, live P&L and stop/target or rank"
```

---

### Task 4: `/ai` tabs Today · Holdings · Record, and the `/ai/activity` page

**Files:**
- Create: `frontend/src/components/ai/Today.jsx`
- Create: `frontend/src/pages/AiActivity.jsx`
- Modify: `frontend/src/pages/Ai.jsx`, `frontend/src/components/ai/Activity.jsx`, `frontend/src/components/plan/PlanCard.jsx`
- Modify: `frontend/src/App.jsx` (route), `frontend/src/utils/routes.js` (+ `routes.test.js`), `frontend/src/components/ChatWidget.jsx`

**Interfaces:**
- Consumes: `aiTab`, `movers`, `todayRows`, `tradeFor` (Task 2); `HoldingRow` and the Holdings default export (Task 3).
- Produces: route `/ai/activity` → `AiActivity`, gated like `/ai` (`gated(<AiActivity />, AI)`). `PlanCard` gains prop `open` (bool): when true, no `<details>` fold.

- [ ] **Step 1: Routes test first.** In `routes.test.js`, assert:
  - `ROUTES` includes `'/ai/activity'`.
  - No `MOVED` entry has `from === '/ai/activity'`.
  - Every `MOVED` `to` that starts with `/ai?tab=` maps through `aiTab` to one of `['today', 'holdings', 'record']`.

  Run `cd frontend && npm test` and expect FAIL.
- [ ] **Step 2: Routes.**
  - Add `/ai/activity` to `ROUTES`.
  - Delete `['/ai/activity', '/ai?tab=activity']` from `MOVED`.
  - Add `<Route path="/ai/activity" element={gated(<AiActivity />, AI)} />` in `App.jsx` beside the other `/ai/*` routes.
  - In `ChatWidget.jsx` add `['/ai/activity', () => ['Why was this refused?', 'What did the AI sell this week?']]` above the `'/ai'` entry.
- [ ] **Step 3: `Ai.jsx`.**
  - `IDS = ['today', 'holdings', 'record']`, labels "Today", "Holdings", "Record".
  - `useTabParam(IDS, 'today', 'tab', aiTab)`.
  - Record renders the current scoreboard pair unchanged.
  - Holdings renders the Positions default export with `plan={plan.data?.plan}`.
  - Today renders `<Today log={log} plan={plan.data} positions={positions} onAllHoldings={() => setTab('holdings')} />`.
  - Add `plan.reload` to the existing `useRefetchOn(['autopilot'])` and to the 60-second `useLivePoll`.
- [ ] **Step 4: `Today.jsx`, in this order:**
  1. `<PlanCard data={plan} open />`. When the plan has no sells or buys, the headline reads "Holding steady · next rebalance {d MMM}".
  2. Card "What it did today": `todayRows(log.data?.rows)` rendered with `Activity`'s `Day` (export `Day` and `Item` from `Activity.jsx`). Empty: `Empty` "Nothing yet today". Then `AiSummary` over `endpoints.summaries.activity`, as `Activity` loads it now.
  3. Card "Movers": `movers(positions.data)` as `HoldingRow`s, action "All holdings ›" calling `onAllHoldings`. Hidden when empty.
  4. A full-width row link "Full log ›" to `/ai/activity`.

  Each card handles its own loading and error with `Skeleton` and `ErrorLine`.
- [ ] **Step 5: `Activity.jsx` and `AiActivity.jsx`.**
  - Remove `PlanCard` and the `AiSummary` `top` from `Activity`. Its props become `{ state, trades }`.
  - `Item` links to `aiTradePath(id)` when `tradeFor(r, trades)` returns an id: wrap the row content in a `Link` with the `tap` class and keep the 44 px min height.
  - `AiActivity` page: `Layout`, `PageHeader title="Activity" back="/ai" backLabel="AI"`.
  - It loads `endpoints.settings.autopilotLog` plus open and closed paper trades (`endpoints.trades({ venue: 'paper', limit: 500 })`), each with its own `useLoad`, and renders `Activity`.
- [ ] **Step 6:** Run `cd frontend && npm test && npm run lint && npm run build`. Expected: PASS.
- [ ] **Step 7: Commit**

```bash
git add frontend/src
git commit -m "feat(ui): AI tab leads with Today; full activity log at /ai/activity"
```

---

### Task 5: Trade page

**Files:**
- Modify: `frontend/src/pages/AiTrade.jsx`
- Modify: `frontend/src/utils/aiDetail.js` (`tradeSummary`) + test

**Interfaces:**
- Consumes: Task 1 fields (`mark`, `unrealized`, `exit_reason`); `reasonText`, `weightText` (Task 2); `PositionBar` (Task 3).
- Produces: `tradeSummary(t)` additionally returns `ret` (closed: `net / (entry_price * quantity)`; open: `mark / entry_price - 1` signed by side, or null without a mark) and `unrealized` (`t.unrealized ?? null`).

- [ ] **Step 1: Test first.** In `aiDetail.test.js`:
  - `tradeSummary({ status: 'OPEN', side: 'BUY', entry_price: 100, quantity: 10, mark: 110, unrealized: 95 })` gives `ret === 0.1` and `unrealized === 95`.
  - Without `mark`, `ret === null` and `unrealized === null`.
  - Closed, with `realized_pnl: 300, costs: 10, entry_price: 100, quantity: 10`, gives `ret === 0.29`.

  Run `npm test` and expect FAIL. Then implement and expect PASS.
- [ ] **Step 2: Page.**
  - Header title links to `stockPath(t.symbol)`. Delete the "Open {symbol}" link.
  - Hero always rendered:
    - **Open:** label `` `Unrealised · open ${s.held}` ``. Value `s.unrealized`. `DeltaChip` with `pct={s.ret * 100}`. With no mark: value = `entry_price * quantity` and, in place of the chip, the muted text "Price not in yet".
    - **Closed:** label "Net after charges", value `s.net`, `DeltaChip` from `s.ret`. Footer `` `Closed ${d MMM} · ${t.exit_reason}` ``, or the date alone.
  - Open-Hero footer:
    - `<PositionBar stop={c.stop} target={c.target} entry={t.entry_price} mark={t.mark} />` when levels exist.
    - Else, for `strategy === 'rotation'`, load `endpoints.planToday` with `useStored`. With `planHolding = plan.holdings.find(h => h.symbol === t.symbol)`, show "Rank {n} · next rebalance {d MMM} · sells if it drops out of the top ranks", dropping the rank part when it is null.
  - "Why it traded":
    - One `<p>` per code via `reasonText(code, c)`.
    - `weightText(c.weight)` as a `Stat` "Weight".
    - The score line as now, and stop/target/max hold/trail `Stat`s as now.
    - Nothing at all: a line "Placed by {strategyName}" linking to `strategyPath(t.strategy)`, or "Placed by hand" without a strategy.
  - Live: open trades re-read every 60 s with `useStored(endpoints.trade(id), { liveMs: t?.status === 'OPEN' ? 60_000 : undefined })`. `useStored` already re-reads in session with `liveMs`, and a failed re-read keeps what is shown. No `useRefetchOn` is needed.
- [ ] **Step 3:** Run `cd frontend && npm test && npm run lint && npm run build`. Expected: PASS.
- [ ] **Step 4: Commit**

```bash
git add frontend/src
git commit -m "feat(ui): trade page shows live P&L, exit reason and plain-words why"
```

---

### Task 6: Strategy page

**Files:**
- Modify: `frontend/src/pages/AiStrategy.jsx`

**Interfaces:**
- Consumes: `strategyAbout`, `verdictLine`, `equityPoints`, `openTrades` (Task 2); `HoldingRow` (Task 3); `chartTheme` (`AXIS`, `GRID`, `SERIES`, `TOOLTIP_STYLE`); `badgeFor` row `n` from `useForward()` (the forward scorecard row for `('engine', name)`; `n` defaults to 0).

- [ ] **Step 1:** Build the page top to bottom per spec section 3.
  - Back is `/ai?tab=record`.
  - "What it does": a 15 px `--text` paragraph under the header, from `strategyAbout(name, libraryCard)`. Load `libraryCard` only for `built:` names, via `endpoints` for `/strategies/library` (find by name). Hidden when null.
  - Hero footer: `verdictLine({ status: status.label, n })`.
  - "P&L" card: recharts `LineChart` (or `AreaChart`) of `equityPoints(trades.data)`, height 160, `SERIES[0]` stroke, `AXIS`/`GRID`/`TOOLTIP_STYLE`, values `inr`. Under 2 points: "The curve starts after its second closed trade".
  - "Open now": open trades of `trades.data`, each joined to its position from `endpoints.trading.positions('paper')`, rendered as `HoldingRow`. Hidden when none are open.
  - "Closed trades": closed only, with the header line "{wins} of {n} made money" (`closedTrades` from `aiDetail.js`).
  - Backtest card only when `backtest.status === 'ok'`. A loading or empty backtest renders nothing.
- [ ] **Step 2:** Run `cd frontend && npm test && npm run lint && npm run build`. Expected: PASS.
- [ ] **Step 3: Commit**

```bash
git add frontend/src/pages/AiStrategy.jsx
git commit -m "feat(ui): strategy page says what it does, its verdict, P&L curve and open trades"
```

---

### Task 7: Docs, deploy, prod check

**Files:**
- Modify: `docs/wiki/frontend.md` (lines for `components/ai/*`, `pages/Ai.jsx`, `pages/AiStrategy.jsx`, `pages/AiTrade.jsx`, the route table; add `pages/AiActivity.jsx`), its page's `verified_at`
- Modify: the wiki page covering `routers/trading.py` (find with `grep -ln "trades/{" docs/wiki/*.md`)
- Modify: `frontend/src/handbook/ai-and-news.md` and any handbook anchor that `npm test` (`handbook.test.js`) reports broken

- [ ] **Step 1:** Update the wiki and handbook sections to describe the new behaviour. Run `python3 docs/wiki/stale.py` and `cd frontend && npm test`. Expected: no stale page for the touched files, and the handbook test passes.
- [ ] **Step 2:** Commit `docs: AI tab redesign in wiki and handbook [skip ci]`, so the pushed HEAD carries `[skip ci]`. Push `main`.
- [ ] **Step 3: Deploy the backend by hand.**

  ```bash
  cd /home/ubuntu/deploys/NeoTrade && git pull --ff-only
  GIT_SHA=$(git rev-parse HEAD) docker compose build backend && docker compose up -d backend
  ```

  Vercel builds the frontend from the push.
- [ ] **Step 4: Prod check, read-only.**
  - `curl` `GET /api/v1/trading/trades/fc9acbb8-7e62-4b44-8ba3-4a36a3e63287` with the owner's token. Expect `exit_reason == "Dropped out of the top ranks."`.
  - Do the same for one open rotation trade. Expect `mark` and `unrealized`.
  - Open `https://neotrade-trading.vercel.app/ai` (each tab), that closed trade, one open rotation trade, `/ai/strategy/rotation` and `/ai/activity`.
  - Every gap in the spec's list should be gone.
- [ ] **Step 5:** Backlog `6b16af92cb00a48163090dba` → `done` with the commits (owner session only).
