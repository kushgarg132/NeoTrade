# Trading & Money

Two accounts, one decision path, and the rails that sit between a signal and a real order
(Phase 19, `docs/superpowers/specs/2026-10-14-two-accounts-reset-design.md`).

## Two accounts

| Account | What it is | Ledger (`paper_*` collections, `user_id` field) | Who can place orders |
|---|---|---|---|
| **Mine** (role `mine`) | Your own broker account | `<user>:mine` for orders the app placed (`engine/persistence.py::mine_book`); your real holdings are `portfolio/service.py::mine_holdings` | Only you, for real money: a one-tap approval, a chat card or the order ticket, each confirmed twice. There is no paper venue here |
| **AI** (role `ai`) | A separate broker account the app runs | paper: `<user>` (the factor portfolio, the autopilot); live: `<user>:autopilot` | The autopilot, without a tap, inside the fence |

The AI account on paper is what used to be called Practice. Every trade keeps `strategy` = the strategy whose idea
it was and `via` = the path that placed it (e.g. `autopilot:rotation`, `autopilot.service.TAG` + source), so the scorecard credits
the right strategy. The AI book as a whole is
`autopilot/service.py::ai_book_query`. Nothing routes an AI order to `mine`, and nothing
falls back from one account to another.

## Where orders come from

The strategy engine (intraday runs, the 4 PM long-term scan, the suggestions inbox, Learning and
the Strategy builder) was deleted on 2026-12-07: no strategy showed an edge after charges
(`docs/audits/2026-12-07-reliability-audit.md`). What places or books orders now:

| Source | Account | Where |
|---|---|---|
| Weekly rotation | AI (paper or live), no tap, inside the fence | `backend/autopilot/rotation.py`, `autopilot/service.py::submit` |
| Factor portfolio | AI paper only | `backend/factor/paper.py::rebalance` -> `suggestions/service.py::fill_on_paper` |
| Picks | AI paper only (`source="picks"`) | `backend/autopilot/picks.py` |
| Chat card or order ticket | Mine, real money, two taps | `chat/actions.py` -> `suggestions/service.py::execute_live_order` |

The LLM never places an order. Old engine trades still open in a book keep their exits
(`autopilot/service.py::check_exits`, `suggestions/exits.py`).

## The invariants

These make conviction legible. Enforced in code and tests, not by discipline.

- **AI is capped at 30% of conviction.** `AI_CAP = 0.30` (`composite.py:15`);
  `CompositeScore.__post_init__` clamps `ai_weight` on a frozen dataclass, so 0.99 still
  becomes 0.30. Tested in `backend/tests/test_composite_score.py`.
- **AI cannot rescue a trade the rules did not support.** `RULE_FLOOR = 0.45`
  (`composite.py:16`); `score_intent` returns `None` below it.
- **Exactly one conviction formula.** `composite.py` (used by the portfolio rules and research).
- **Every intent carries reasons.** `Intent.__post_init__` rejects empty `reason_codes`.
- **Every per-account record carries `user_id`.**

## Gates to real money

Each is code, not policy.

1. **Second tap on your own account** — every real order on `mine` (chat card, order ticket,
   Telegram card) needs a one-time `confirm_token` (`backend/risk/live_confirm.py`, 60 s, bound to
   the user and the order's terms).
2. **The autopilot fence** on the AI account — `backend/autopilot/fence.py::check` (see below).
   Its live mode needs a typed confirmation, and real orders need an ACTIVE `ai` broker session.
3. **Option orders** only through a broker with `supports_options` (Kite, Upstox).

## Rails that hold every day

- **Daily loss kill-switch** — `backend/risk/kill_switch.py`: once realised + unrealised loss
  crosses the user's limit, live trading stops for the session and does not re-arm itself.
- **Capital caps** — per-trade and per-day, read from stored prefs, never the request body.
- **Guardrails** (Journal → Guardrails) — `backend/guardrails/`: limits you set on your own broker account
  (trades per day, cooldown after losses, daily loss, options trades and lots, unhedged
  option selling), checked every minute 9:15 AM–3:35 PM IST. Alerts only — nothing here can
  stop an order you place in the broker's app.
- **Auto square-off** — pref `auto_square_off` off / preview / live
  (`backend/guardrails/square_off.py`): on a daily-loss breach, MARKET exits for NSE MIS
  positions, at most once a day. The one path that sends real orders without a per-trade
  tap; never yet run against a live account.

## Exit alerts on app-placed trades (Portfolio → Needs you)

The suggestions inbox is gone; its exit rules stay for trades still open. On the user's
own account `suggestions/exits.py::check_exits` only **alerts** (every 15 min in session, once
per trade and reason) for app-placed longs in `<user>:mine`, and closes a trade as `sold` once
its stock has left the user's holdings. A swing trade also exits after `max_hold_days` trading
days and at a trailing stop (highest close since entry − k × 14-day ATR, never lowered, kept as
`trail_stop`), by `exits.py::exit_reasons`, which the autopilot's exits share.

## The autopilot (AI account)

`backend/autopilot/` places orders on the `ai` account without a tap — the one documented
exception to the backtest gate and to "model output never places an order". Every entry
passes `autopilot/fence.py::check` against the shared trading limits (one set for paper and
live, edited on AI → Autopilot: `max_exposure`, `per_trade_cap`, `max_trades_per_day`,
`daily_loss_limit` — the same fields the AI account and Watch my broker read; 0 trades or loss is off),
its own daily-loss trip, the shared kill switch, Nifty 200 names, NSE equity, market hours; exits
are never blocked, not even with the autopilot off. Risk-off halves the per-trade cap and refuses news entries; a high-impact
event within 30 min refuses all entries; news entries stop at 3 a day. One switch, Off ·
Paper · Live (Live needs a typed confirmation). On paper it fills in the AI paper book
(`autopilot/service.py::book`), every trade marked `via="autopilot:<source>"` with its
`strategy`; the fence counts only `via` trades and refuses a symbol another strategy holds
there (one owner per position), and the long-term exits skip them.
Live fills go to their own `<user>:autopilot` book. `autopilot/service.py::check_exits` runs
for anyone holding autopilot trades, on or off, and squares off intraday positions from 15:15.
Since 2026-11-02 its only entry source is the weekly rotation (`autopilot/rotation.py`); the
fence still refuses an `engine` or `news` entry whose strategy has no passing `strategy_backtests`
row (`fence.py::BACKTESTED_SOURCES`), though nothing sends one now. While the autopilot is on, the
long-term pass runs even with `auto_paper_longterm` off (`engine/autorun.py::tick`). Every order and refusal goes to
`autopilot_log` and Telegram with a Stop button. It also trades Picks (`source="picks"`, quietly;
see Picks below).

## The AI paper book

Under AI, one job per tab: **Overview** (the autopilot and its capital, today net of charges,
what it traded), **Activity** (every autopilot order and refusal), **Book** (the paper money over
Today / Month / All time, net of charges, from closed trades), **Strategies** (each strategy's
track record), **Settings** (the autopilot, the factor paper book switch, the limits).
`compute_pnl` reports `costs` and `net` per period and `all_time`.

- **Two books** — every fill carries `venue` (`paper` / `live`); "paper" reads as "not live",
  so old rows never leak into the live book.
- **Scorecard** — `backend/analytics.py::compute_scorecard`: net of charges, per day and per
  strategy, profit factor, win rate, max drawdown, NIFTY 50 over the same days.

## Portfolio (Portfolio → Holdings)

Holdings from every connected broker merged by ISIN (`backend/portfolio/scorecard.py`),
health per stock (`portfolio/health.py`), rule verdicts SELL / HOLD / ADD (funds REVIEW /
KEEP) scored through `composite.py`, an AI write-up that explains but never decides, and an
admin-only AI action plan. Verdicts are admin-only until `portfolio_verdicts` is `all`
(needs SEBI RA registration). The review, its verdicts and its AI text cover the user's own
(`mine`) account only; the AI account's holdings show without verdicts. Re-reviewed every
trading day after the close (`portfolio/service.py::daily_reviews`), with a Telegram alert
when a verdict gets worse. A broker that is logged out keeps its last holdings
(`fetch_holdings` carries them over), priced from market quotes and marked "holdings as of".
`portfolio/service.py::mine_holdings` is what the rest of the app means by "held": news
alerts and the long-term scan's SELL ideas read it, never paper positions.

## Mine redesign (Portfolio → Overview · Holdings · Tax, and Journal)

Since 2026-10-19 the old Mine section is Portfolio (Overview · Holdings · Tax · News · Watchlist · Import) plus a
separate Journal tab (Trades · Habits · Guardrails) and one stock page at `/stock/:symbol`; Today is the glance,
Portfolio is the depth. Old paths redirect in one hop (`frontend/src/utils/routes.js::MOVED`: `/mine` → `/portfolio`,
`/mine/journal` and `/mine/trades` → `/journal`, `/mine/habits` → `/journal?tab=habits`). The Plan and Review sub-tabs, the
"Analyse now" button and the Ideas page are gone; the daily 16:00 review still writes verdicts and the
per-holding AI note, and `POST /portfolio/refresh` stays for the daily pass and the chat. Nothing here
adds scoring: verdicts stay admin-gated and the one conviction formula is untouched.

Backend, `backend/mine/` behind `backend/routers/mine.py` (`/mine/*`, every record carries `user_id`):

- **Lots** (`backend/mine/lots.py::open_lots`, `::realised`, `::reconcile`): FIFO tax lots from the
  journal's trades (`::mine_trades`); the shortfall against the broker quantity shows as "unknown", and
  sells with no journal buy come back from `::unmatched`. `::split_ratio` treats a whole-number excess as a
  split or bonus only when the broker's average price is the journal's divided by that ratio (within 2%).
- **History** (`backend/mine/history.py::backfill`, `::write_all`, `::series`): `mine_daily` holds the
  account's value, net invested and the NIFTY-equivalent value per day. Backfill replays journal trades
  over stored closes (sells clipped to what the journal holds, split-scaled to match the adjusted bars);
  the 16:00 pass (`backend/scheduler.py`, via `::write_all`) recomputes every user's whole curve and
  upserts what changed, so a later import fixes the past. The NIFTY line (`nifty_value`) is the same
  rupees in NIFTY: a buy adds units worth what was put in, a sale removes the same fraction of the
  units that it removed from the portfolio (proceeds over its value just before the sale), so the line
  never goes below zero; `::returns`' NIFTY XIRR follows from it.
  `::xirr` is stdlib Newton with a bisection fallback; `::returns` gives the account's and NIFTY's XIRR
  on the same cash flows.
- **Needs you** (`backend/mine/actions.py::build`): one ranked list of verdict changes, target/stop
  levels, proven ideas, rebalance buys and results dates. `::dismiss` and `::snooze` (7 days) keep state
  per user; `::level_alerts` feeds Telegram from its own step in the auto-run tick
  (`backend/engine/autorun.py::_level_pass`), not the long-term pass.
- **Thesis** (`backend/mine/thesis.py::ThesisStore`, `::ThesisIn`): why, target, stop and review-by per
  holding, in `holding_theses`.
- **Events** (`backend/mine/events.py::refresh`, `::loop`): results and ex-dividend dates of held symbols
  into `corporate_events` from yfinance, a 6 hour loop in the ingest worker
  (`backend/datalayer/worker.py`); `::dividends_received` estimates dividends from quantity held on the ex-date.
- **Tax** (`backend/mine/tax.py::report`): Indian FY realised gains split short/long term, the
  Rs 1.25 lakh exemption (`::est_tax`), unrealised by lot, lots turning long-term soon and the 31 March
  harvest lists (a loss harvest's saving is the drop in this FY's estimated tax; zero is not listed).
  FY 2025-26 onward only (`/mine/tax` refuses earlier years, which had other rates). An estimate, not
  tax advice; rates live only here.
- **Stock** (`backend/mine/stock.py::detail`): position, lots, thesis, verdict history, events, news and
  closes for one symbol; a sold holding still opens.

Frontend: `frontend/src/pages/MineOverview.jsx::MineOverview` (headline with XIRR vs NIFTY, value curve, Needs you,
drivers, mix), `frontend/src/pages/MineHoldings.jsx::MineHoldings` (one line per holding, sort and filter
chips, "Plan new money" opens `frontend/src/components/portfolio/Rebalance.jsx`),
`frontend/src/pages/Stock.jsx::Stock` (header, candle/area price chart with volume, a crosshair readout, 1D/1W/1M/6M/1Y/5Y ranges, your trades as B/S arrows and news days as dots via `frontend/src/components/stock/TradingChart.jsx::TradingChart` (lightweight-charts in `stock/PriceCanvas.jsx`, OHLCV normalised by `frontend/src/utils/stock.js::toBars`); the thesis
editor card was removed 2026-10-28, so a stored thesis only shows as chart and position stop lines), `frontend/src/pages/MineTax.jsx::MineTax` and
`frontend/src/pages/Journal.jsx` (Trades and Habits as inner tabs). Where an action opens is decided in
`frontend/src/utils/mine.js::actionTarget`.

## Picks (Picks, admin-only)

Which stocks fired a setup at the last close, and what that setup has done before — every
number a measured base rate, never a model's opinion. Admin-only everywhere until the owner's
SEBI Research Analyst registration exists: the router takes `require_admin`
(`backend/routers/picks.py::router`), the page is admin-only in the app, and nothing
reaches Telegram, digests or chat.

- **Setups** (`backend/forecast/setups.py::SETUPS`): momentum leader and low-volatility leader
  (top decile of `factor/model.py::scores`, re-ranked on the first trading day of each month),
  momentum over volatility (`setups.py::momentum_vol`: 12-1 month return over 60-day volatility,
  top decile on each month's first trading day, held 60 days), 52-week-high close on ≥1.5x
  20-day average volume, and close above the 200-day SMA with RSI(14) < 35. Experimental: relative-strength
  leaders (`setups.py::rs_leaders_regime`, held 60 and 20 days) and post-results drift
  (`setups.py::results_drift`: the session reacting to a results announcement closes ≥ 4% up on ≥ 2x
  20-day volume, held 40 days; announcement times from `datalayer/results.py`). Each has a fixed
  horizon. A signal on day t reads rows up to t only. The study reads every stored bar (from 2009,
  `picks.py::HISTORY_START`).
- **Events** (`backend/forecast/study.py::events`): entry t+1 open, exit close of t+1+H; net of
  10 bps slippage per side (`lab/assumptions.py::round_trip_return`) and CNC charges from `engine/execution/costs.py::calculate_indian_costs` on a ₹1L position; NIFTY
  over the same window. `study.py::kept` drops signals inside an open event's window.
- **Walk-forward** (`study.py::walk_forward`): each year's P(up) is predicted only from events
  that matured before it began, then scored (realised hit rate, Brier). Out-of-sample excess
  over NIFTY ≤ 0 marks the setup "no edge"; its picks still show, badged.
- **Daily job** (`backend/forecast/picks.py::run`, in the 16:00 pass): stores today's picks in
  `picks` before the outcome exists (top 10 by median excess × P(beat NIFTY), setups with
  n ≥ 100 only), scores matured ones, and writes the study to `picks_study`. The forward record
  (`picks.py::forward`) stays "unproven" until 100 picks are scored.
- **The AI account no longer buys them** (2026-11-02: the autopilot's only entries are the weekly
  rotation, `backend/autopilot/rotation.py`). Picks it still holds keep their exits:
  `picks.py::exit_due` sells from 15:15 on its `due_date` (the close of its horizon, the exit the study
  grades). Its stop or target (`forecast/picks.py::levels`, moved to the fill by
  `suggestions/exits.py::anchored`, checked every 15 minutes) is traded only while the study's
  `levels_exit` says it beat the horizon close for that setup out of sample (each test year's stop/target
  quantiles from events that matured before it; `picks.py::_levels_tested`; on
  2026-10-27 it lost in every setup); exits never blocked. Each trade carries `strategy="picks:<setup>"`, `via="autopilot:picks"` and
  the pick's id in `context`. Nothing goes to Telegram. Paper only until the forward record passes
  `forecast/picks.py::live_refusal` (≥100 scored, calibration within 5 points, positive mean excess
  over NIFTY) and the owner turns on both `picks_live` and the autopilot's Live mode; AI → Autopilot
  shows that row disabled. Today's **You vs Picks** (`portfolio/digest.py::scoreboard`, admin-only)
  sets your account against these trades, net of charges.
- **Caveat**: the universe is today's stock list (survivorship); the payload says so.

## The forward record

Lab › Forward (`/lab/forward`, admin) shows `backend/forward/scorecard.py::scorecard` through
`backend/routers/forward.py::get_scorecard`: per source and name, scored decisions, mean excess over
NIFTY net of charges, t, hit rate and calibration gap. A name is proven only at 100 scored, t of 2 or
more and a calibration gap within 5 points; otherwise it reads "Unproven n/100". The same label shows
on Picks setups and ideas (`frontend/src/components/ForwardBadge.jsx`). It never
gates money; the "Disagrees" marker flags where the existing money gate says otherwise.
Excess is net return minus NIFTY over the same window (plus NIFTY for a SELL, the short side). Sources
still writing: Picks and portfolio review calls; they store NIFTY at decision time (`nifty_ref`). Old
engine, suggestion and news rows stay and are still scored.
The scorecard is cached for 60 seconds.

Each pick also gets a `<setup>:long` row: the same entry held twice as long, scored on paper only (nothing trades it, no gate). It tests the retired RL sandbox's side finding that longer holds did better; a rule change waits until a `:long` row is proven and beats its base setup.

## Retired research

A LightGBM stock ranker and a learned exit policy were built as sandboxes and removed on 2026-11-03. The ranker
failed at 20 and 60 days: its top decile did worse than the plain momentum score after costs. The learned exits, 0 of
5 setups, did worse than a fixed holding period. Momentum and fixed-horizon exits stay. Findings are in
`docs/ROADMAP.md`; the stored `lab_runs` rows remain.

## Reproducing a run

Every simulator leaves a `lab_runs` record (`backend/lab/runs.py::LabRunStore`). To check one still
reproduces, run `python -m backend.lab rerun <id>` (`backend/lab/__main__.py::rerun`) inside the
backend container. For a `factor` or `study` run it rebuilds the inputs from the stored window and
config (bars after the window are ignored), re-runs the same code (`backend/factor/report.py::run`,
`backend/forecast/study.py::run`) and compares the data fingerprint and every metric to 1e-6.
Exit 0 means identical, 1 means something differs (the printed `deltas` say what; a changed
fingerprint means the underlying prices moved), 2 means the kind (`engine`, `ml`, `rl`, `bandit`) is not
re-runnable here.
