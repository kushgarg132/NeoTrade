---
page: trading-engine
covers: [backend/engine/**, backend/strategies/indicators.py, backend/risk/**, backend/autopilot/**, backend/brokers/**, backend/data/**, backend/instruments/**, backend/routers/trading.py, backend/routers/broker.py]
verified_at: bf92b06e
---
# Trading engine

What is left of the engine after the strategy engine was deleted on 2026-12-07 (no strategy showed an edge after charges, `docs/audits/2026-12-07-reliability-audit.md`): the paper and live ledger (`engine/persistence.py`), live order follow-up (`engine/execution/live_order_store.py`, `engine/reconcile.py`, `engine/sweeps.py`), the daily broker reconciliation (`engine/broker_recon.py`), the minute pass (`engine/autorun.py`: session exits, the weekly rotation, factor rebalance, digests and login reminders), the kill switch and the real-money second tap (`risk/`), the AI account's fenced autopilot (`autopilot/`), broker adapters (`brokers/`), market data (`data/`) and the instrument master (`instruments/`). Orders reach a broker only through `autopilot/service.py::submit` (AI account) or `suggestions/service.py::execute_live_order` (the user's own account, after a confirmed card). There is no bar-by-bar runner, backtester, strategy registry, backtest gate or paper gate any more.

## Files

| path | role | key symbols |
|---|---|---|
| `backend/engine/protocols.py` | Contracts | `protocols.py::Strategy`, `::StrategySpec`, `::StrategyContext`, `::DataFeed`, `::ExecutionClient` |
| `backend/engine/portfolio.py` | In-memory position book (book of record per run) | `portfolio.py::Portfolio.apply`, `::equity` |
| `backend/engine/persistence.py` | Mongo mirror of orders/fills/positions/trades | `persistence.py::LedgerStore`, `::mine_book`, `::venue_filter` |
| `backend/engine/session.py` | IST + 15:15 square-off cutoff | `session.py::IST`, `::is_past_square_off_time`, `::clock` |
| `backend/engine/autorun.py` | Minute tick: session exits, rotation, factor rebalance, digests, reminders | `autorun.py::tick`, `::_may_start`, `::_longterm_pass`, `::_rotation`, `::live_feed_ready`, `::in_session`, `::start` |
| `backend/engine/sweeps.py` | 60 s loop: late live fills | `sweeps.py::_loop`, `::start` |
| `backend/engine/reconcile.py` | Book live orders that filled after first checks | `reconcile.py::reconcile` |
| `backend/engine/broker_recon.py` | Daily broker-to-ledger reconciliation, read-only (16:00 pass); for role `mine` also broker holdings + positions vs the journal's open quantity per symbol (`::journal_quantities`, `where: journal_holdings`, kinds `missing_in_journal` / `missing_at_broker` / `quantity_differs`); position symbols lose `-EQ`/`-BE` | `broker_recon.py::classify`, `::journal_quantities`, `::check_role`, `::reconcile_user`, `::run_all`, `::latest`, `::summary`, `::book_for` |
| `backend/engine/execution/live_order_store.py` | `live_orders` store, compare-and-set | `live_order_store.py::LiveOrderStore.claim`, `::pending_for_user`, `::_PENDING_STATES` |
| `backend/engine/execution/costs.py` / `options_costs.py` | Indian equity / option charges | `costs.py::calculate_indian_costs`, `::DP_CHARGE`; `options_costs.py::calculate_options_costs` |
| `backend/strategies/indicators.py` | Pandas indicators, support/resistance levels, SMA-alignment trend (strategies and `research/quick.py` share it) | `indicators.py::Indicators`, `::SupportResistance`, `::TrendDetector` |
| `backend/risk/kill_switch.py` | Daily loss trip, persisted | `kill_switch.py::should_trip`, `::KillSwitchStore` |
| `backend/risk/live_confirm.py` | Server-checked second tap for real money on `mine`: one-time 60 s token bound to user, subject, terms hash | `live_confirm.py::issue`, `::redeem`, `::TokenRefused` (`.code` confirm_missing/expired/spent/mismatch/other_user, `.response()`; Telegram logs the code) |
| `backend/autopilot/fence.py` | Pure order fence (every autopilot order) | `fence.py::check`, `::AUTO_SOURCES` (`engine`, `news`, `picks`, `rotation`; `service.AutopilotOrder.source` allows the same plus `chat`, `factor`), `::FenceState`, `::trade_cap`, `::round_trip_cost` |
| `backend/autopilot/service.py` | Fence -> fill (paper/live) -> log -> `alerts.alert` (`_notify`: fills `money` + stop button, refusals `autopilot_refused` digest) | `service.py::submit`, `::_submit`, `::_state`, `::check_exits`, `::ledger_user`, `::book`, `::ai_book_query` |
| `backend/autopilot/rotation.py` | The autopilot's only entry source: weekly relative-strength rotation on the AI account. First morning pass of an ISO week decides the target from the last session's closes (`factor/model.py::ROTATION`: top 8 Nifty 200 by 3/6-month return per unit vol + nearness to the 52-week high, equal weight, kept while rank < 25, all cash under the Nifty 200-DMA, stored as empty `weights`, so no buys and every holding sells; no per-name stop) into `rotation_targets`; every 15-min pass from 09:20 trades toward it via `service.submit` (sells first; buys weight x book value under `per_trade_cap` and under the room the fence leaves, `max_exposure` minus `service._state(...).deployed` (every autopilot position at mark), each buy shrinking the room; a lot of under 1 share, or one whose `fence.round_trip_cost` is over `fence.MAX_COST_SHARE`, is skipped without a log row instead of sent to a refusal every pass; book = `max_exposure` + closed net + marks, capped at `max_exposure`); news only vetoes buys (`sentiment:{symbol}` <= `NEWS_VETO` -0.5 or results within `RESULTS_DAYS` 3); `plan` writes the daily plan to `rotation_plans` | `rotation.py::target`, `::rebalance`, `::plan`, `::plan_text`, `::news_flags`, `::book_value`, `::veto_outcome`, `::scorecard` |
| `backend/autopilot/picks.py` | Exits only (entries retired 2026-11-02): open Picks trades sell at a tested fill-anchored stop/target (`suggestions/exits.py::anchored`, `::breach`, only setups whose study `levels_exit.better`) or at the horizon close | `picks.py::exit_due`, `::_levels_tested` |
| `backend/brokers/protocol.py` | The `BrokerAdapter` interface; `get_positions` keys one entry per broker row (symbol, then `SYMBOL:PRODUCT` for a second product), callers read `Position.symbol` | `protocol.py::BrokerAdapter`, `::BrokerSessionState`, `::keyed_positions` |
| `backend/brokers/registry.py` | Only place that lists brokers | `registry.py::BROKERS`, `::get_broker_adapter`, `::UnknownBroker` |
| `backend/brokers/roles.py` | `ai` / `mine` role routing, no fallback | `roles.py::adapter_for`, `::validate_roles`, `::RoleUnavailable` |
| `backend/brokers/kite.py` + `kite_orders.py` | Kite adapter / order+position+holding+trade calls | `kite.py::KiteAdapter`, `kite_orders.py::KiteOrderClient` |
| `backend/brokers/upstox.py` | Upstox v2/v3 REST adapter over the official SDK (`upstox_client` 2.30.0, sync, run in threads); quote and scrip dumps on httpx; option chain | `upstox.py::UpstoxAdapter`, `::_call`, `::_sdk_client`, `::UpstoxHTTPError`, `::option_chain`, `::_option_key`, `::get_trade_history` |
| `backend/brokers/angel_one.py` | Angel One SmartAPI adapter, no streaming, no options | `angel_one.py::AngelOneAdapter` |
| `backend/brokers/expiry.py` / `trades.py` / `holdings.py` | Token TTL math; IST trade-time parsing; ETF tag | `expiry.py::ttl_seconds_until`, `trades.py::parse_ist`, `holdings.py::kind_of` |
| `backend/data/protocols.py` | `MarketDataProvider` | `data/protocols.py::MarketDataProvider` |
| `backend/data/providers/` | yfinance, Kite REST, daily-bar store | `yfinance_provider.py::YFinanceProvider` (`::newer_session`: the newest session as one OHLCV row from 5-minute bars when Yahoo's daily bars miss it; appended to the daily history and to index detail), `kite_provider.py::KiteProvider`, `store.py::StoreHistoryProvider` |
| `backend/data/feeds/` | Polling and tick->bar feeds (the broker adapters' `ticker_feed`) | `polling_live.py::PollingLiveFeed`, `tick_bars.py::TickBarAggregator`, `live_kite.py::KiteTickerFeed`, `live_upstox.py::UpstoxMarketFeed` |
| `backend/instruments/indian_stocks.py` | Mid + small cap symbol lists | `indian_stocks.py::ALL_SCAN_STOCKS` |
| `backend/data/fundamentals/` | Fundamentals provider protocol and yfinance source | `protocols.py::FundamentalsProvider` |
| `backend/instruments/` | Mongo instrument master + sources | `master.py::InstrumentMaster` (`::known(exchange, symbol)` = is a real listed name), `loader.py::refresh_instruments*`, `free_source.py::NseEquityListSource`, `kite_source.py::KiteInstrumentSource`, `resolve.py::resolve_symbol`, `models.py::Instrument` |
| `backend/routers/trading.py` | `/trading/*` reads: positions, kill switch, fills, trades | `trading.py::get_ledger_store`, `::get_positions`, `::get_kill_switch`, `::get_fills`, `::get_trades`, `::get_trade` |
| `backend/routers/broker.py` | `/broker/*` connect/status | `broker.py::broker_connect`, `::_refresh_instruments` |

## Data

Mongo (all per-account rows carry `user_id`; every `LedgerStore` read filters on it, `persistence.py::LedgerStore`):

| collection | fields that matter | written by / read by |
|---|---|---|
| `paper_orders` | `id`, `user_id`, `run_id`, `symbol`, `side`, `product`, `strategy_name`, `via`, `suggestion_id`, `context`, `status`. Unique `(user_id,id)` | `LedgerStore.record_order/mark_filled`; read by `_open_trade`, `reconcile.py` |
| `paper_fills` | `order_id`, `symbol`, `price`, `quantity`, `costs`, `venue`, `timestamp`. Index `(user_id,timestamp)` | `LedgerStore.record_fill` |
| `paper_positions` | one row per `(user_id,symbol)` (unique), `quantity`, `avg_price`, `realized_pnl` | `LedgerStore.snapshot_positions` (every bar), `get_open_positions` |
| `paper_trades` | round trips: `id`, `mode` (MIS->INTRADAY else LONGTERM), `side`, `status` OPEN/CLOSED, `entry_*`, `exit_*`, `realized_pnl`, `realized_base`, `costs` (a flipping fill's split by quantity between the closed and the new trade), `strategy`, `via`, `suggestion_id`, `context`, `venue`. **No index** | `LedgerStore._advance_trade/_open_trade`; read by autopilot `_state`, autorun, analytics |
| `live_orders` | `_id`=app Order.id, `broker_order_id`, `status` (SUBMITTED/ACKNOWLEDGED/PARTIALLY_FILLED/...), `filled_quantity`, `average_price`, `role` (`mine`/`ai`/None), `ledger_user`. Index `(user_id,status)` | `LiveOrderStore.record_submitted/claim`; engine rows (`role` None) polled by the run, role rows by `reconcile`; read by `broker_recon.check_role` (today's rows of a role) |
| `broker_reconciliation` | `_id` "<uid>:<day>:<role>", `user_id`, `day` (IST ISO), `role`, `broker`, `status` ok/mismatch/not_checked, `reason`, `mismatches[{kind,where,symbol,...}]`, `counts`, `checked_at`. Index `(user_id,day)` (created by `run_all`) | `broker_recon.py::_store` (replace_one: re-runs idempotent); read by `today.py::_needs_you`, `digest.py::send_postclose`, `GET /today/reconciliation`, `GET /system/reconciliation` |
| `kill_switch_trips` | `_id`=`user:YYYY-MM-DD` (IST), `reason`, `equity`, `tripped_at` (`$setOnInsert`, never re-armed) | `KillSwitchStore.trip/is_tripped` |
| `autopilot_log` | `user_id`, `at`, `status` FILLED/SENT/REFUSED/FAILED, `order_id` (live FILLED/SENT; the `live_orders` `_id`), `side`, `source` chat/engine/factor/news/picks, `reason`, `price`, `mode` | `service.py::_record`; fence counts today's FILLED/SENT BUYs |
| `autopilot_state` | `_id`=user, `tripped_day` (autopilot's own loss trip) | `service.py::_state` |
| `autopilot_shadow` | news exits on an AI long, logged not sent | `datalayer/reactor.py::shadow_exits` |
| `rotation_targets` | `_id`=`<user>:<ISO week>`, `weights {symbol: w}`, `exposure` (0 = risk-off), `breadth`, `nifty_vs_200dma`, `ranks[15]`, `news_vetoed {symbol: why}`, `decided_on`, `veto_outcome {vetoed {symbol: return}, book_avg, until}` (set on the previous week's doc when the next week is decided) | `rotation.py::target` (once a week); read by `::rebalance`, `::plan`, `::scorecard` |
| `rotation_plans` | `_id`=`<user>:<date>`, regime, `holdings[{symbol, pnl_pct, rank, news}]`, `sells`, `buys[{symbol, weight, blocked}]`, `watch`, `next_rebalance`, `live`, `enabled`, `book_value`, `nifty`, `mom30` (morning snapshot; `::_benchmarks` from Yahoo, None on failure) | `rotation.py::plan` (morning pass); read by `GET /plan/today` and `GET /plan/scorecard` (`::scorecard`: returns since the first plan, max drawdown, `unlock_on` = first + `LIVE_AFTER_DAYS` 91, `live_ready`, veto record) |
| `instruments` | `Instrument` fields; unique `(exchange,tradingsymbol)` and `instrument_token` | `InstrumentMaster` |
| `instrument_meta` | `_id=free_source_refresh`, `last_refreshed_at` (20 h throttle) | `loader.py::refresh_from_free_public_sources` |
| `suggestions`, `user_prefs`, `holding_theses` | read/updated here (`ai_order`, `status` SENDING->SENT/EXECUTED/NEEDS_REVIEW; prefs below) | autorun, reconcile (no new rows since 2026-12-07; old engine-sourced autopilot trades still exit through `service.py::check_exits`) |

Redis:

| key | TTL | meaning |
|---|---|---|
| `autopilot:lock:{user}` | 30 s | one autopilot order at a time across workers (`service.py::submit`, `LOCK_MS`) |
| `longterm:{user}:{day}:{bucket}` / `:morning` | 30 min / 24 h | once-per-15-min exit check; once-a-day morning pass |
| `levels:{user}:{day}:{bucket}` | 30 min | owner stop/target alerts |
| `login:remind:{user}:{date}:{early\|late}` | 24 h | login reminder dedupe |
| `broker:{user}:{kite\|upstox\|angel_one}:access_token` | until 06:00 / 03:30 / 00:00 IST (`brokers/expiry.py`) | the broker session; its presence = ACTIVE |
| `job:last:{name}` | n/a | heartbeat via `system/jobs.py::mark` (`autorun`, `order_sweeps`) |
| `market:regime`, `scheduler:last_pass` | n/a | read: regime label + `event_soon` (`service.py::regime_now`), 16:00-pass date (`_longterm_pass`) |

`user_prefs` keys used here (defaults `prefs.py::DEFAULTS`): `account_size` 1M, `max_exposure` 1M, `per_trade_cap` 100k, `daily_loss_limit` 50k (0 = off), `max_trades_per_day` (0 = off), `live_strategies`, `broker_roles`, `autopilot_enabled`, `autopilot_live`, `autopilot_news`, `picks_live`, `auto_paper_longterm`.

## Strategies

None. The intraday and long-term strategies, the rule-block builder, the backtester and both gates were deleted on 2026-12-07 (audit D1-D5, D9). `strategies/indicators.py` stays: Picks (`forecast/setups.py`), research and `suggestions/exits.py` use it. The AI account's entries come only from the weekly rotation (`autopilot/rotation.py`); the factor paper book rebalances monthly (`factor/paper.py`). Old `paper_trades` and `suggestions` rows keep their strategy names (`frontend/src/utils/library.js::strategyName`).

## Flows

1. **Minute pass** (`autorun.py::tick`, every 60 s on every worker): `_login_reminders`; pre-market digest; weekly report (`reports/weekly.py::send`, Sundays from 18:00); holding notes (`summaries/holding.py::run_all`). In session (09:15-15:30, trading days): `_longterm_pass` for users with `auto_paper_longterm` or `autopilot_enabled` or open app-placed positions, then `_level_pass` for users with a stop/target on a holding thesis.
2. **Long-term pass** (`autorun.py::_longterm_pass`): every 15-min bucket: `suggestions/exits.py::check_exits`, `autopilot/service.py::check_exits`, `autopilot/picks.py::exit_due`, and from 09:20 `_rotation` (trades toward the week's target; buys only with `autopilot_enabled`; runs while rotation positions are open even with it off). Once a day from 09:20: catch-up 16:00 pass in the background if `scheduler:last_pass` is older than the previous trading day, factor rebalance when `factor/paper.py::due` (alert kind `learning`), then the rotation plan (alert kind `money`).

3. **Autopilot order** (`service.py::submit`): per-process `asyncio.Lock` + Redis lock (50 x 0.2 s) -> `_submit`: prefs; `live = autopilot_live` unless `order.live` set (exits use the book that holds the position); price from `marks.mark_prices(max_age=20 s)` (no price -> REFUSED); `fence.check(order, price, _state(...), prefs)`; live -> `adapter_for(user,"ai")` (`RoleUnavailable` -> REFUSED); order carries `via="autopilot:<source>"`, `strategy_name = strategy or "autopilot:<source>"`; live: `suggestions/service.py::execute_live_order(role="ai")`, status FILLED/SENT, or FAILED ("Broker rejected/cancelled the order", with `broker_status`) when the broker REJECTED/CANCELLED it with nothing filled, so it is never held, deployed or reported bought; paper: `fill_on_paper` into `book(user, live)`; `_record` -> `autopilot_log`, hub, Telegram (unless `quiet`).
4. **Live order follow-up**: `LiveOrderStore.record_submitted` on place; role rows (`mine`, `ai`) are polled by `reconcile.py::reconcile` every 60 s on both workers; it uses `LiveOrderStore.claim` (find_one_and_update on status + filled_quantity) so a fill is booked once; the new quantity books at its own price backed out of the broker's cumulative average and the row's previous one (`live_order_store.py::increment_price`); reconcile books via `suggestions/service.py::_book` to `ledger_user` and flips SENT suggestion to EXECUTED.
5. **Broker connect** (`POST /broker/{broker}/connect` -> `broker.py::broker_connect`): `adapter.connect(**fields)` (Kite/Upstox `request_token`; Angel One `client_code`+`password`+`totp`); RuntimeError -> 400, KeyError -> 422, other -> 502; then background `_refresh_instruments` (NSE+BSE, then NFO) via `instruments/loader.py::refresh_instruments_from_adapter`. Token stored in Redis with broker-specific expiry.
6. **Instrument master**: startup seeds `seed_nse_equity.json` (`only_new`), then free NSE/BSE/ETF lists (20 h throttle, synthetic tokens `2_000_000_000 + crc32`), then broker dumps overwrite tokens on connect. `upsert_many` reads stored rows once and writes only differing ones in batches of 50 (`master.py::UPSERT_BATCH`).
7. **Daily broker reconciliation** (`broker_recon.py::run_all`, 16:00 pass after `_sync_journals`, skipped on a catch-up pass because brokers serve only today's book): users with `broker_roles`; per role (`mine`, `ai`) the first ACTIVE broker of the role (`reconcile_user`, same pick as `roles.py::adapter_for`), none ACTIVE -> `not_checked` "not checked: logged out"; a raising broker call -> `not_checked` with the error type. `check_role` reads only `get_trades`/`get_holdings`/`get_positions` (never orders). `classify` (pure): broker trades grouped by `order_id` vs today's live fills of `book_for(uid, role)` (`<uid>:mine` / `<uid>:autopilot`) through today's `live_orders` rows of that role (`broker_order_id` -> `_id` -> fill `order_id`): no row -> `unknown_order` (AI account only; hand trades on `mine` are normal), no fill -> `missing_in_ledger`, qty/VWAP (0.5%) -> `quantity_differs`/`price_differs`, a booked fill whose order the broker lacks -> `missing_at_broker` (`where`="ledger"); each broker trade vs `journal_trades` by `trade_id` (`where`="journal"); holdings (non-MF) + positions vs the book's live open quantities (`where`="holdings"): `ai` must match exactly, `mine` only flags broker < book. Same-day CNC sells can read as a holdings difference on a broker that keeps sold shares in holdings until settlement (ponytail note).

## Jobs and schedules

All IST; trading days only (`core/market_calendar.py`: weekends + static NSE holiday set, 2026 official, 2027 provisional).

| when | what | where / lock |
|---|---|---|
| every 60 s, both workers | minute pass | `autorun.py::autorun_loop` (started by `jobs.py::start_loops`) |
| every 60 s | live order reconcile | `sweeps.py::_loop`; per-row compare-and-set |
| 16:00 pass, after journal sync | broker-to-ledger reconciliation (today's pass only, not a catch-up) | `scheduler.py::_reconcile_brokers` -> `broker_recon.py::run_all` |
| 08:30, 09:05 | broker login reminders (Telegram) | `autorun.py::_login_reminders`; `login:remind:*` |
| 15:15 | MIS square-off on the AI account | `autopilot/service.py::check_exits`, `session.py::SQUARE_OFF_*` |
| every 15 min in session | long-term/autopilot/picks exits; owner level alerts | `EXIT_CHECK_MINUTES`; `longterm:*`, `levels:*` |
| from 09:20, once/day/user | morning pass: catch-up 16:00 pass, factor rebalance, rotation plan | `_longterm_pass`; `longterm:{user}:{day}:morning` |
| 16:00 | daily pass (journal sync, reviews, Picks, forward scoring) | `scheduler.py` (outside; `scheduler:last_pass`) |
| startup | ledger + live order indexes, instrument seed + free-list refresh | `server.py::startup_db_client` |

## Invariants

- No `datetime.now` in `engine/` or `core/` (`tests/test_no_datetime_now.py`). `_now()` in `live_order_store.py` dodges the grep via `fromtimestamp(time.time())`.
- Only `autopilot/` places orders on the `ai` account, only after `fence.check` (CLAUDE.md exception); nothing routes an AI order to `mine` (`roles.py::adapter_for` never falls back across roles).
- Fence (`fence.py::check`): market open for every order incl. exits; NSE CNC/MIS only; SELL only what the autopilot holds in that product (never short); exits never blocked by caps or the switch; entries need `autopilot_enabled`, no kill trip (`autopilot_state.tripped_day` OR `kill_switch_trips`), no `event_soon`, Nifty 200 (`factor/data.universe`), not a parked strategy (`fence.PARKED` + `built:*`; no edge, audit 2026-10-24), not paused (`FenceState.paused` = `learning_state.paused`; frozen since nightly learning was retired, nothing writes it now), `source` engine/news: the strategy's latest `strategy_backtests` row passed (`FenceState.backtested`, built in `service.py::_state`; an allowlist, 2026-10-28), `source` engine/news/picks/rotation: `round_trip_cost` <= `MAX_COST_SHARE`=1% of notional (about a ₹3,000 floor; the DP charge is per sell), not already held, not held by another strategy in the same book, notional <= `trade_cap` (halved `risk_off`), deployed + notional <= `max_exposure`, `max_trades_per_day` (0 off), and when the order's `context.expected_return` is set (Picks: `expected.median`, `autopilot/picks.py::enter`; engine/news proposals: target / mark - 1, `autorun.py::_autopilot_proposals`) expected gain >= `COST_MULTIPLE`=1.5 x `round_trip_cost` (both sides' `fill_costs` + 2 x 10 bps slippage); `source=news` also needs `autopilot_news`, not risk-off, <= `NEWS_ENTRIES_PER_DAY`=3. Regime only tightens.
- Kill switch trips once per user per IST day and never re-arms (`$setOnInsert`); `daily_loss_limit` 0 = off. The autopilot's fence reads it (`kill_switch_trips`) next to its own `autopilot_state.tripped_day`.
- `venue_filter`: "paper" means "not live", so untagged old rows never leak into the live book (`persistence.py::venue_filter`).
- Ledger namespaces: `user` = AI paper book; `user:autopilot` = AI live book (`service.py::ledger_user`); `user:mine` = orders placed on the user's own account (`persistence.py::mine_book`).
- Multiple workers: all cross-worker decisions use Redis (`SET NX`) or Mongo compare-and-set, never run status (`autorun.py` docstring).
- Real money on the user's own account needs a confirmed chat card or ticket and the server-checked second tap (`risk/live_confirm.py`), then `suggestions/service.py::execute_live_order`.

## Endpoints

All behind `get_current_user` at include time (`server.py`: trading, broker routers).

| method path | handler | auth | notes / response keys |
|---|---|---|---|
| `GET /trading/positions?venue=` | `::get_positions` | user | position dicts marked at read time via `marks.mark_prices` (stored `unrealized_pnl` is 0) |
| `GET /trading/kill-switch` | `::get_kill_switch` | user | `{tripped, reason, equity, tripped_at}` |
| `GET /trading/fills`, `/trades` | `::get_fills/get_trades` | user | `venue=live` reads the `user:mine` book; `/trades` params `status`, `limit<=1000`, `venue`, `mode`, `strategy`; every `/trades` row carries `round_trip_id` (`journal/links.py::attach_round_trip_ids`: live trade's opening fill in `paper_fills` by user+symbol+`entry_at` -> `live_orders.broker_order_id` -> `journal_trades.order_id` -> the round trip holding that fill; None for paper, unlinked or hand-closed trades); `GET /trading/trades/{trade_id}` -> the user's trade (`LedgerStore.get_trade`, unindexed) or 404 `Trade not found`; an OPEN trade gets `mark` and `unrealized` (`(mark - entry) * qty * side sign - costs`, `mark_prices`), a CLOSED one with no `exit_reason` gets the `reason` of the FILLED `autopilot_log` row for the same user, symbol, strategy and opposite side within 2 minutes of `exit_at` (`::get_trade`); `/equity` -> `{equity}` realized only (no marks) |
| `GET /trading/instruments?q=&limit=` | `routers/market_data.py::search_instruments` (moved off this router so guests can search) | none | `InstrumentMaster.search` |
| `GET /broker/{b}/status` | `::broker_status` | user | `{state, connected, action}` |
| `GET /broker/{b}/login-url` | `::broker_login_url` | user | `{url}` (null = credential form, Angel One) |
| `POST /broker/{b}/connect` | `::broker_connect` | user | `{state, connected}` |
| `POST /broker/{b}/disconnect` | `::broker_disconnect` | user | `{state, connected:false}` |

## Gotchas and known issues

Past fixes (from `git log`): `76c312c` reopening keeps a symbol's realized P&L; `45ef82c` next-open fills booked before the bar is decided on; `4107135` backtest stops fill at the gap and on the entry bar; `a6aedf0` replay yields every 200 bars (a year of bars held the loop ~40 s and lapsed the ingest leader lock, 2026-10-15); `216c7ba` exits close what is held, no MIS entry after 15:15; `e5c8d6d` long-term SELL with nothing held is not a short; `3e72111` profit factor over round trips; `73b9b83` option charges at the current NSE schedule; `0ff159b` Upstox refresh keeps only `{exchange}_EQ` rows (a lot-size-less index row KeyError dropped the whole refresh); `86938d2` a 0 loss limit is off and restarts keep the day's realized loss; `1b2c566` late live fills booked, one owner per position; `f490f00` level alerts in their own step; `4ca649a` autopilot exits run with it off, intraday squares off at 15:15; BHEL 2026-10-13: the open trade is matched by side so a SELL does not grow a stale BUY (`persistence.py::_advance_trade`); cap on starts excludes orphaned (deploy-swept) runs so deploys do not strand positions (`autorun.py::_may_start`).

Behaviour that surprises:
- Live fill charges are modelled, not the broker's contract note: live P&L is net of the paper schedule, so it can differ from the broker's by a few rupees.
- `TickBarAggregator` bars are clock-driven: a quiet symbol still emits a flat zero-volume bar; first window's volume is 0 (no baseline).
- Kite `ticker_feed` probes `ltp` first; a Kite Connect app without market-data permission returns None (`kite.py::ticker_feed`).
- `upstox.py::UpstoxAdapter.get_trades` strips the day book's `-EQ`/`-BE` suffix (`::_plain`): the book names `ITC-EQ` where holdings and the history import say `ITC`, which left round trips unmatched in the journal (2026-11/12, audit `docs/audits/2026-12-07-reliability-audit.md` 1.2).
- Upstox SDK calls go through `upstox.py::UpstoxAdapter._call` (`asyncio.to_thread`, one `ApiClient` per token, `lru_cache` of 8). Its default headers force `Accept: application/json` and the Bearer on every call: the SDK sends `*/*` on some methods and no auth on v3 history. Status is `OrderApi.get_order_status` (`/v2/order/details`); the SDK's `get_order_details` is `/order/history`. Place sends `is_amo: false` (the SDK model requires it). Failures raise `UpstoxHTTPError`, an `httpx.HTTPError`. The quote stays on httpx: the SDK sends `?symbol=`, the API documents `?instrument_key=`.
- `live_upstox.py::decode_feed_response` uses the SDK's generated `MarketDataFeedV3_pb2`; proto3 zeros read as absent (no `ltp` = no tick, no `vtt` = no volume). The transport stays the asyncio `websockets` loop (`::UpstoxMarketFeed._stream`), not the SDK's threaded streamer, so `add()` and resubscribe-on-reconnect keep working.
- LIMIT orders: all three adapters set `SUPPORTS_LIMIT` and send the price (Kite `price`, Angel One `ordertype: LIMIT` + `price`, Upstox); `chat/actions.py::_order_checks` refuses LIMIT on any adapter without it. Kite/Angel One payloads are unit-tested only (no live account).
- Upstox `_PRODUCT_MAP` maps NRML to `D` (delivery/carry-forward); `place_order` for options resolves the key via the option chain, refuses rather than guesses (`_option_key`).
- Position `unrealized_pnl` is never stored non-zero; reads mark at request time (`trading.py::get_positions`).
- `autopilot/service.py::_state` reads only the latest 1000 trades of the book and counts a SENT (unconfirmed) BUY as deployed/held until reconciled: not once its symbol is an open trade (no double count), nor once its `live_orders` row (by the log row's `order_id`, logged since 2026-10-28) left the pending states (rejected, cancelled, or filled and closed). A partly filled SENT order counts only its open trade.
- `autorun.py::tick` only runs the long-term/morning pass during 09:15-15:30 (`in_session`); the morning pass is `>= 09:20` and the catch-up for a missed 16:00 pass runs as a background task so the auto-run key does not lapse.
- Instrument tokens from NSE/BSE free lists are synthetic and cannot subscribe to ticks; a Kite sync overwrites them in place (`free_source.py::_synthetic_token`).

Open issues / possible bugs found while reading (not fixed):
- `paper_trades` has no index at all (`persistence.py:50-53` indexes only orders, fills, positions).

## Tests

All under `backend/tests/`:

- Ledger/execution: `test_portfolio.py`, `test_session.py`, `test_live_order_store.py`, `test_indian_costs.py`, `test_options_costs.py`, `test_ledger_store.py`, `test_ledger_venue.py`, `test_ledger_scoping.py`, `test_ledger_timestamps.py`, `test_reconcile.py`, `test_broker_recon.py`, `test_trade_lifecycle.py`.
- Autorun/router: `test_autorun.py`, `test_trading_router.py`, `test_broker_router.py`.
- Safety: `test_kill_switch_decision.py`, `test_kill_switch_store.py`, `test_no_datetime_now.py`.
- Autopilot: `test_autopilot.py` (fence + service), `test_autopilot_picks.py`.
- Brokers: `test_broker_registry.py`, `test_broker_roles.py`, `test_broker_expiry.py`, `test_kite_adapter.py`, `test_kite_orders.py`, `test_kite_provider.py`, `test_kite_ticker_feed.py`, `test_kite_instrument_source.py`, `test_upstox_adapter.py` (wire-level parity via `tests/upstox_wire.py`, which fakes httpx and urllib3), `test_upstox_market_feed.py`, `test_angel_one_adapter.py`, `test_broker_portfolio.py`.
- Data/instruments: `test_polling_live_feed.py`, `test_yfinance_provider.py`, `test_instrument_master.py`, `test_instrument_loader_kite_refresh.py`, `test_free_instrument_sources.py`, `test_resolve_symbol.py`.
- No direct tests found for: `engine/sweeps.py`, `data/feeds/tick_bars.py` (only via the Kite/Upstox feed tests), `data/providers/store.py`.
