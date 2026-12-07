# AI tab redesign: Today, Holdings, Record and complete nested pages

Date: 2026-12-07. Backlog: `6b16af92cb00a48163090dba`. Status: approved in session, awaiting spec review.

## Goal

The owner uses the AI tab for two jobs, in this order:

1. **Daily watching**: what the AI holds, what it did today and why, and what it will do next.
2. **Judging**: is it beating NIFTY, which strategies earn their keep, and is it ready to go live.

The pages must stay premium, inside the current design system (`DESIGN.md`): one Hero per page, the
cyan AI section accent, radius-20 cards, dense rows, `private` on every money figure, and gain/loss tone
with a sign or ▲/▼.

## Gaps this fixes (found in prod data, 2026-12-07)

- An open trade's page (`/ai/trade/:id`) shows no current price and no unrealised P&L. The Hero renders
  only once the trade has closed. 26 paper trades are open.
- Closed rotation trades show no exit reason. The reason is in `autopilot_log` (for example "Dropped out
  of the top ranks.") but is never joined to the trade.
- "Why it traded" shows raw codes (`rotation_top_rank`) and drops `context.week` and `context.weight`.
- The strategy page never says what the strategy does and has no P&L curve over time.
- The AI's live strategies (`rotation`, `factor_momentum_lowvol`, `analyst_verdict`, `picks:*`) have no
  backtest in `strategy_backtests`, so their page always shows "No backtest recorded".
- Positions rows show no strategy and no distance to an exit.
- Activity rows don't link to their trade.
- The plan (what the AI will do next) is folded at the bottom of the third tab.

Data facts the design rests on:

- No open paper trade has `context.stop` or `context.target`. Rotation and factor trades exit by rank.
- `trade_plans` / `GET /plan/today` hold buys and sells with reasons, each holding's rank and news flag,
  and `next_rebalance`.
- "Proven" needs 100 scored records (`frontend/src/utils/forward.js::MIN_N`).
- Only built strategies carry a description (`backend/learning/library.py`, `card.built.description`).

## 1. `/ai` page

**Top (unchanged):** Hero with the AI book value, today's change, autopilot status, and the exposure-cap bar.

**Tabs:** `Today · Holdings · Record`. Today is the default. `useTabParam` keeps `?tab=`. Old ids map to new
ones: `scoreboard` to `record`, `positions` to `holdings`, `activity` to `today`.

### Today tab, top to bottom

1. **Next move.** The plan card, no longer folded. It shows:
   - The headline (`utils/plan.js::headline`).
   - One row per sell or buy with its reason, including blocked buys and news skips.
   - With no trades planned: "Holding steady · next rebalance {date}".
   - The market line (Nifty vs its 200-day average, breadth).
   Without a plan the card is hidden.
2. **What it did today.** Today's `autopilot_log` rows only (IST day), using the existing `Day` and `Item`
   rendering with refusals folded. A fill opens its trade when one matches (see section 3). The day summary
   (`AiSummary`, `endpoints.summaries.activity`) sits under it. Empty state: "Nothing yet today", with the
   time of the next rebalance or session open.
3. **Movers.** The 3 open positions with the largest absolute move today, showing % change and live P&L.
   "All holdings ›" switches to the Holdings tab. Hidden when nothing is open.
4. **"Full log ›"** link to `/ai/activity`.

### Holdings tab

- Keeps the Open / Closed `Segmented` switch.
- Each row: symbol (with `StockIcon`) · strategy name · quantity @ average price. Live P&L and % on the right.
- Under each open row, one secondary line:
  - With stop and target: the position bar (see section 2).
  - Without: "rank {n} · rebalance {date}", taken from `plan.holdings`.
  - Neither: nothing.
- Strategy per row comes from the open trades already fetched (`openTradeIds` grows to return the strategy too).

### Record tab

Today's Scoreboard: `RotationScorecard`, `Scoreboard` (AI vs you vs NIFTY, track record, strategies). Unchanged.

## 2. Trade page (`/ai/trade/:id`)

### Backend: `GET /trades/{trade_id}` (`backend/routers/trading.py::get_trade`)

Adds three fields. Stored fields are never overwritten.

- `exit_reason`: when the stored one is empty and the trade is closed, use the `reason` of the
  `autopilot_log` row with `status: FILLED`, the opposite side, the same `symbol` and `strategy`, and
  `at` within 2 minutes of `exit_at`. Otherwise leave it absent.
- `mark`: for an open trade, the last price from the same quote source the positions endpoint uses.
- `unrealized`: `(mark - entry_price) * quantity` for BUY, the reverse for SELL, minus `costs`. Absent if
  there is no mark.

### Page, top to bottom

- **Header:** stock icon and `SYMBOL · SIDE`, linking to the stock page. Paper or Live badge. Back goes to the
  strategy (unchanged). The separate "Open {symbol}" link is removed.
- **Hero, always shown:**
  - **Open:** label "Unrealised · open {held}", value `unrealized`, `DeltaChip` with % move since entry.
    No mark yet: value = entry value, chip replaced by "Price not in yet".
    Footer, with stop and target: the **position bar**. It is a horizontal track from stop (left, `--loss`
    end) to target (right, `--gain` end), with ticks for entry and the current price, and labels under each
    end. Without levels: "Rank {n} of {max} · next rebalance {date} · sells if it drops out of the top
    ranks" from the plan. Without a plan: nothing.
  - **Closed:** label "Net after charges", value net, chip % return. Footer: "Closed {date} · {exit_reason}",
    or the date alone.
- **Why it traded:**
  - One plain sentence per reason code, from a frontend map (`utils/aiDetail.js::reasonText`). Unknown codes
    show raw. Example: `rotation_top_rank` becomes "Ranked in the top {max} on momentum for week {n}".
  - Facts: "{weight}% of the book" (`context.weight`), and the score line (rules · AI · final) when present.
  - Stop, target, max hold and trail as `Stat`s when present.
  - No context at all: "Placed by {strategy name}", linking to the strategy. No empty state.
- **Result:** entry and exit (price and time), quantity, held, gross (closed), costs. Unchanged.
- **Chart:** unchanged (`TradingChart` with entry and exit markers, stop and target lines).

## 3. Strategy page and full log

### Strategy page (`/ai/strategy/:name`), top to bottom

1. **Header:** name and status badge (Proven / Unproven / Paused / Parked). Unchanged. Back goes to `/ai?tab=record`.
2. **What it does:** one or two plain sentences.
   - Source: `utils/library.js::STRATEGY_ABOUT`, a frontend map covering `rotation`, `factor_momentum_lowvol`,
     `analyst_verdict`, `picks:*` (by prefix), `chat`, and the named library strategies.
   - Built strategies use `card.built.description` from `/strategies/library`.
   - Hidden when there is neither.
3. **Hero:** "Net · paper", with the Open / vs NIFTY / Win rate stats as now. Footer verdict line:
   - "Proven on {n} trades", or
   - "Unproven · {n} of 100 trades scored · needs {100−n} more", or
   - "Paused: losing over 30+ trades" / "Parked".
4. **P&L curve:** cumulative net of closed trades by exit date (`utils/aiDetail.js::equityPoints`), as a recharts
   line using `chartTheme`. Under 2 closed trades: "The curve starts after its second closed trade".
5. **Open now:** this strategy's open trades as Holdings rows with live P&L and the secondary line. Each row
   opens its trade. Hidden when none are open.
6. **Closed trades:** the existing list, closed only, newest first, headed "{wins} of {n} made money".
7. **Backtest:** rendered only when one exists.
8. **Setup study** (admin, `picks:*`): unchanged.

### Full log (`/ai/activity`, new route, gated like `/ai`)

- `PageHeader` "Activity", back to `/ai`.
- Body: the current `Activity` component minus `PlanCard` and `AiSummary` (both moved to Today).
- Each FILLED row links to its trade, matched by symbol and strategy within 2 minutes of `at`
  (`utils/activity.js::tradeFor`). An unmatched row has no link.
- Open-trade ids come from the trades the page already fetches (open and closed paper trades).

## 4. Errors, loading, live updates

- Each card loads on its own (the existing `useLoad` / `useStored` pattern). A failure shows `ErrorLine`
  with Retry for that card only. Skeletons match each card's shape.
- `/ai`: the existing `useTopic('pnl')`, `useRefetchOn(['positions','trades','autopilot'])` and 60-second
  `useLivePoll` also reload the plan and Movers.
- Trade and strategy pages: an open trade's `mark` refreshes on a 60-second `useLivePoll` and on `trades`
  events. Closed trades don't poll.
- No new dependencies.

## 5. Testing

- **Backend (pytest, inside the built image, per `feedback_neotrade_test_in_prod_image`):**
  - `get_trade` fills `exit_reason` from a matching `autopilot_log` row.
  - It keeps a stored `exit_reason`.
  - It ignores log rows outside 2 minutes or with another strategy.
  - It adds `mark` and `unrealized` for an open trade and omits them for a closed one.
- **Frontend (vitest plus `npm run build`):**
  - `reasonText`, the verdict line, `equityPoints`, the Movers top 3, `tradeFor`, and the old tab-id mapping.
- **Prod check (read-only, after deploy):**
  - `/ai` on each tab, one open and one closed rotation trade, `/ai/strategy/rotation`, `/ai/activity`.
  - Every gap listed above is gone.

## 6. Related edits in the same change

- Handbook pages citing the changed files (`frontend/src/handbook/`, `file::symbol` anchors).
- `ChatWidget` suggestion routes: add `/ai/activity`.
- `DESIGN.md`: the position bar under signature components.

## Out of scope

- New backtests for the AI strategies.
- Live-readiness work: rotation stays paper-only (`project_neotrade_rotation_experimental`).
- Converting the tabs to separate routes (approach C).
