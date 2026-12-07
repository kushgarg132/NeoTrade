# Reliability audit, 2026-12-07

Goal (owner): make NeoTrade trustworthy enough to act on, and to sell. Every claim below was
checked against production data (Atlas, the VM's `neotrade-mongo`, NSE's own bhavcopy files),
not against tests or mocks. Scripts live in the session scratchpad; each result names its query.

Status words: **WRONG** (bad output), **UNPROVEN** (no evidence it works), **STALE**,
**DEAD** (unused), **OK**.

Earlier audits (`2026-10-08-functional-audit.md`, `2026-10-24-trading-edge-audit.md`,
`2026-11-03-simplification-audit.md`) are not repeated. Items from them that are still open
and were re-checked here are marked "re-verified".

Phases: 0 inventory (done), 1 evidence (done, below), 2 AI audit, 3 fixes, 4 trim,
5 recommendations. Phases 2 to 5 are filled in as they land.

## Phase 0: every user-facing output and its chain

Chain = source data -> transform -> stored -> API -> UI. Anchors are `path::symbol`, from
`docs/wiki/` (current at `aabff53`).

| # | Output | Source | Transform | Stored | API | UI |
|---|---|---|---|---|---|---|
| 1 | Today | broker sessions, `mine_daily`, `autopilot_log`, `rotation_plans`, `alerts` | `routers/today.py::today` (`_needs_you`, `_mine_actions`, `portfolio/digest.py::pulse`) | none (per request; `core/request_memo.py`) | `GET /today`, `/today/attention` | `pages/Home.jsx`, `components/layout/StatusStrip.jsx` |
| 2 | Holdings + value curve + XIRR | Upstox `get_holdings`, `journal_trades`, `daily_bars` | `portfolio/service.py::scorecard_for`, `mine/history.py::write_all` | `portfolio_snapshots` (local), `mine_daily` | `GET /portfolio`, `/mine/*` | `pages/Money.jsx` |
| 3 | Holdings verdicts (hold/add/trim/sell) | snapshot, `stock_health`, `fundamentals` | `portfolio/rules.py::stock_verdict` through `scoring/composite.py` | `portfolio_snapshots.holdings[].verdict` | `GET /portfolio` (`routers/portfolio.py::mask_row`, admin only) | `Money.jsx` Holdings, `pages/Stock.jsx` |
| 4 | Suggestions (engine ideas) | `daily_bars`, strategies | `suggestions/scan.py::scan_universe`, `scoring/composite.py::score_intent` | `suggestions` | `GET /suggestions` (admin) | `pages/Ideas.jsx` |
| 5 | Picks | `daily_bars`, `results_dates` | `forecast/picks.py::run`, `forecast/study.py` | `picks`, `picks_study`, `lab_runs` | `GET /picks` (admin) | `Ideas.jsx`, `components/ideas/PickList.jsx` |
| 6 | News score and sentiment | RSS/Google/NSE feeds | `datalayer/news.py::triage/score` (LLM), `::aggregate` (gated by `accuracy.py::news_direction_trusted`) | `news_items`, Redis `sentiment:{SYM}` | `GET /news/feed`, `/news/trust` | `pages/NewsItem.jsx`, Market |
| 7 | Market regime | `market:sentiment`, `macro:*`, flows, `econ_calendar` | `datalayer/market.py::compute_regime` | Redis `market:regime` | `/today` backdrop | Home, Market |
| 8 | Strategy signals / backtests | `daily_bars`, 5m history | `engine/runner.py`, `engine/backtest.py::run_backtest`, `risk/gate_backtest.py::backtest_for_gate` | `strategy_backtests`, `lab_runs` | `GET /trading/backtests/{name}`, `/lab/runs` | `pages/Strategies.jsx`, `LabRuns.jsx` |
| 9 | Rotation autopilot | yfinance closes (`factor/data.py::closes`, **not** `daily_bars`) | `factor/model.py::target_book`, `autopilot/rotation.py`, `autopilot/fence.py::check` | `rotation_targets`, `rotation_plans`, `autopilot_log`, `paper_trades` | `GET /plan/today`, `/plan/scorecard` | `pages/Ai.jsx` |
| 10 | Alerts | news items, levels, guardrails | `datalayer/reactor.py::react`, `autorun.py::_level_pass`, `alerts.py::alert` | `alerts` | WS `alert`, Telegram | toasts, Telegram |
| 11 | Journal findings | `journal_trades` | `journal/roundtrips.py`, `journal/insights.py::build_insights` | none | `/journal/*` | `Money.jsx` Journal |
| 12 | AI chat | facts layer | `chat/agent.py::stream_chat` | `chat_actions` | WS `chat` | margin note |
| 13 | Summaries and weekly report | account facts | `summaries/*.py::generate`, `reports/weekly.py::send` | `ai_summaries` | `/summaries/*`, `/reports/weekly` | Home, `WeeklyReport.jsx` |
| 14 | Forward record | all of 3-6 | `forward/score.py`, `forward/scorecard.py::scorecard` | `forward_records` | `/forward/*` (admin) | `LabForward.jsx`, `ForwardBadge.jsx` |

## Phase 1: evidence

### 1.1 Prices (`daily_bars`, local Mongo, 1.35M rows, 365 symbols)

Independent source: NSE CM bhavcopy (UDiFF), all 597 sessions 2024-07-08 .. 2026-12-04, EQ and BE series.

| Check | Result | Status |
|---|---|---|
| OHLCV, 15 consecutive recent sessions (2026-11-13 .. 12-04), all symbols | 5,353 symbol-days; 5,320 exact on O/H/L/C/V. The rest are adjustment, see below | **OK** |
| 20 random symbol-days (COLPAL 11-25, SUZLON 12-04, HDFCBANK 11-23, BHEL 11-20, OFSS 11-20, ...) | 20 of 20 equal to the paisa on O/H/L/C and volume | **OK** |
| Daily return, store vs NSE, every session since 2024-07 | 205,599 symbol-days. >0.5% apart: 2,021 (dividend adjustment, expected for `auto_adjust=True`). >5% apart: 141, of which most are split/bonus ex-dates the store adjusts correctly (BAJFINANCE, HDFCBANK, KOTAKBANK, TECHM ...) | **OK** |
| Split/bonus dated wrongly by Yahoo | **TRENT**: real ex-date 2026-06-04, Yahoo (and so the store) applies it on 2026-01-01: a fake -33.0% day; every TRENT close before 2026 is 1.5x too high. **CONCOR**: real ex-date 2025-07-04, applied on 2025-01-01: fake -20.9%; pre-2025 closes 1.25x too high. Confirmed in Yahoo itself, so `factor/data.py` (rotation) has it too. Only these two fit the Jan-1 pattern | **WRONG** |
| Demergers | STAR 2024-12-06 (-54%), RAYMOND 2025-05-14 (-65%), ABFRL 2025-05-22 (-67%), QUESS 2025-04-15 (-51%), TMPV 2025-10-14 (-40%), VEDL 2026-04-30 (-65%): real price drops, but shareholders got the spun-off shares. Any return series (Picks study, rotation ranks, backtests) books them as losses | **WRONG** (for returns) |
| Holiday bars | 2026-01-15 (NSE holiday): 327 symbols carry a bar. Re-verified 10-08 item 12, still open | **WRONG** |
| Stale copy day | 2025-03-18: about 30 symbols carry the 03-17 close (store return 0.0%, NSE +5% to +16%); 03-19 then books two days | **WRONG** (minor) |
| Special sessions | 2025-02-01 (Budget Saturday) is stored; 2026-02-01 (Budget Sunday, 1 symbol) and 2026-11-08 (Muhurat, 0 symbols) are missing | **WRONG** (minor) |
| Calendar | `core/market_calendar.py::HOLIDAYS` holds 2026-27 only: 19 holidays in 2024-25 read as trading days, and 2025-02-01 as closed. Affects any historical day count (`busday`, horizons) | **WRONG** (history only) |
| Dead symbols | JETAIRWAYS, FRETAIL, FCONSUMER (zero volume all year), HDIL, RELINFRA in the store. They are not in `nifty200.csv`, so no live universe uses them | OK |
| Timezone | `bars.py::today_ist`, dates are IST strings; every recent session matched the IST trading date | **OK** |

### 1.2 Holdings vs ledger (Upstox, role `mine`; snapshot 2026-12-04 16:29 IST)

| Check | Result | Status |
|---|---|---|
| Broker qty vs journal FIFO qty, 29 holdings | 22 match. 7 do not | **WRONG** |
| Cause 1: symbol suffix | `brokers/upstox.py::get_trades` stored the day trade book's `ITC-EQ`, `JSWSTEEL-EQ`, `JINDALSAW-EQ` (4 fills, 2026-11-12 .. 12-02) while holdings and the history import say `ITC`. JINDALSAW (bought 52 as `JINDALSAW`, sold 52 as `JINDALSAW-EQ`) never closed: the value curve (`mine_daily` 12-04) still counted ₹12,307 of it, realised P&L and tax lots missed the round trip | **WRONG**, fixed (see Phase 3) |
| Cause 2: days the session was logged out | BIOCON 26, MEESHO 26, PERSISTENT 1 and WIPRO +6 appear in holdings on 12-04 with no journal fill. Upstox was logged out at the 12-03 16:00 sync (`broker_reconciliation` "not checked: logged out"), and `journal/sync.py::sync_user_trades` only reads today's book, so those fills are lost until someone runs the history import by hand | **WRONG** |
| Reconciliation job | `engine/broker_recon.py` reported `ok, mismatches 0` on 12-04 while the above was true: it does not compare holdings with the ledger. Logged out on 13 of the last 20 trading days for `mine`, every day for `ai` (Kite) | **UNPROVEN** |
| Avg price, realised P&L, charges | Broker avg = journal avg on the 22 matching symbols. Journal P&L is gross: charges are not imported (backlog idea "Net P&L from contract-note charges") | **UNPROVEN** |

### 1.3 News (live `news_outcomes` 8,792 rows, 2026-10-03 .. 12-07; backfill `news_history_outcomes` 82,900 rows, 2024-10 .. 2026-10)

Score = direction x impact. Hit = sign(direction) = sign(excess move). t is clustered by IST day.

| Sample | Horizon | n | days | Hit | Spearman | D10-D1 | t |
|---|---|---|---|---|---|---|---|
| Live, all scopes | 1d forward | 6,970 | 54 | 47.3% | +0.05 | +0.48% | -0.10 |
| Live, all scopes | 5d forward | 8,267 | 53 | 45.4% | -0.03 | +0.10% | -1.32 |
| Live, COMPANY | 1d forward | 3,474 | 51 | 48.4% | +0.06 | +0.59% | -1.00 |
| Live, COMPANY | 5d forward | 3,963 | 53 | 42.7% | +0.03 | +0.29% | -2.01 |
| Live, COMPANY | move **before** scoring (pre_move_1d) | 2,106 | 29 | **57.7%** | **+0.31** | **+5.79%** | +2.42 |
| Live, SECTOR / MARKET | pre_move_1d | 271 / 650 | | 64.6% / 64.3% | +0.43 / +0.35 | | |
| Backfill (flash-lite), all | 1d / 5d / 20d | 82k / 80k / 74k | 756 | 51.2 / 50.7 / 51.1% | +0.06 / +0.03 / +0.01 | +0.68 / +0.63 / +0.61% | +7.0 / +4.1 / +4.5 |

Reading: the live scorer describes the move that already happened (the headline says
"shares fall 5%"), it does not forecast the next one. The backfill's small positive edge is
suspect: the model scoring 2024-25 headlines may know how they ended (training-data look-ahead),
and +0.6% spread is below a 5k CNC round trip (0.81%). Per model, no scorer clears 50% on 5d
company items with n > 200.

| Check | Result | Status |
|---|---|---|
| News direction as a signal | No forward edge on 54 live days | **UNPROVEN**, correctly gated: `accuracy.py::news_direction_trusted` is False, so no `sentiment:` key is written and the brief names no tilt |
| Look-ahead in outcome rows | `published_at` 12:48 IST, `fetched_at` 18:16, `scored_at` 18:30, base = snapshot after scoring, `pre_base` = close before publication. Correct | **OK** |
| Latency, 15,089 items scored since 11-07 | publication to fetch: median 42 min, p90 10.4 h (Google symbol/business/world searches 79-269 min; NSE, SEBI, PIB under 2 min). Fetch to score: median 34 min, p90 42 h (off-session batching). A "breaking" alert is often an hour old | **STALE** |
| Symbol mapping, dedupe | Not re-measured this pass; previous fixes `fbf8a27`, `6a38654` | carried to Phase 2 |

### 1.4 Suggestions, verdicts, Picks (forward record, `forward_records`)

Net = recorded outcome net of modelled charges, entry at the next open. Random = the
equal-weight Nifty 200 over the same entry and exit dates, less the same 0.81% charge.

| Source | Scored n | Days | Net | vs Nifty | Hit | vs random | Status |
|---|---|---|---|---|---|---|---|
| Picks momentum | 9 | 1 | +6.1% | -2.7% | 78% | +0.8% | **UNPROVEN** (1 entry day) |
| Picks pullback | 9 | 4 | +0.9% | -10.9% | 44% | -6.0% | **UNPROVEN** |
| Picks other 6 setups | 0 of 151 | | | | | | **UNPROVEN** (horizons not due) |
| Suggestions (5 strategies) | 82 | 9 | +5.3% | -6.4% | 68% | -1.9% (t -1.96) | **UNPROVEN**, leaning negative |
| News | 12 | 8 | +2.7% | -1.7% | 92% | -0.2% | **UNPROVEN** |
| Holdings verdicts (`review`) | 0 of 18 | | | | | | **UNPROVEN** |

The Nifty leg was recomputed from `^NSEI` bars for every record and matches (open at entry to
close at exit). Oct-Nov 2026 was a large-cap rally (Nifty +10.9% over the 10-21 .. 11-19
window) that the equal-weight universe lagged, so every source trails the Nifty and none
beats a random pick. Nothing here has the 100 scored records the app's own bar asks for.

Look-ahead replay: Picks are built after the 16:00 bars of their date and enter at the next
session's open (`forward/score.py`); verified on the 10-19 records (entry 10-21; 10-20 was a holiday). **OK**.

### 1.5 Backtests and studies (`lab_runs`, 500 rows)

| Check | Result | Status |
|---|---|---|
| Re-run determinism | `python -m backend.lab rerun` on the latest momentum and rs_leaders_regime studies: same n, metrics differ in the 4th-6th decimal (rs_leaders_regime OOS t 3.783186 then, 3.783188 now). Cause: the weekly full re-download re-adjusts history for new dividends | **OK** (reproducible up to data revisions) |
| Same fingerprint, different metrics | 21 of 21 repeated fingerprints differ, by a constant shift (code changed the cost model the same afternoon) | **WRONG** (provenance) |
| Code version | `code_sha` is `unknown` on all 493 study runs: no run can be tied to the code that produced it | **WRONG** |
| Survivorship, costs, fills, walk-forward | 2026-10-24 audit T6/T7/P1-3 still apply: universe is today's Nifty 200 plus some delisted names, not point-in-time | re-verified, **UNPROVEN** |

### 1.6 Rotation autopilot, fence, kill switch, gates

| Check | Result | Status |
|---|---|---|
| Every broker order call site | 5: `engine/execution/broker.py::BrokerExecutionClient.submit`, `suggestions/service.py::execute_live_order` (via approve, chat, autopilot), `chat/account_actions.py` (mine, after confirm), `guardrails/monitor.py::square_off` (mine only, user's own `auto_square_off`). Each runs behind fence + role (`ai`) or second-tap token + kill switch + market hours (`mine`) | **OK** |
| Autopilot entries since 2026-11-02 | 0 non-rotation buys filled. Rotation: 9 FILLED, 439 REFUSED, all paper; `autopilot_live` false; `live_orders` holds only 2 chat buys on `mine` (ITC, JSWSTEEL), both with confirm | **OK** |
| Refusal noise | 25 refusals a day (DLF and others over the cap) until `a4556e5` today | fixed by the other session |
| Autopilot loss trip | The fence's daily-loss flag comes from `autopilot/service.py::_state` (`autopilot_state.tripped_day`), not `KillSwitchStore`. It tripped on 11-16 and 11-19 (31 refused entries). `/today` and the status strip read only `KillSwitchStore`, so the UI never said entries were stopped | **WRONG** (silent state) |
| Loss limit size | `daily_loss_limit` ₹1,000 on a ₹200,000 book: a -0.5% day of unrealised loss stops a weekly rotation's buys. Owner decision, not changed | owner question |
| Rotation inputs | yfinance directly, not the validated `daily_bars`; carries the Yahoo artifacts in 1.1 | **UNPROVEN** |

### 1.7 Jobs and scheduler (last 30 days)

| Check | Result | Status |
|---|---|---|
| Ingest loops | All 19 heartbeats fresh at 15:21 UTC | **OK** |
| Daily pass | Failed today 16:19 IST (`ServerSelectionTimeoutError mongo:27017` during the disk-full incident); `scheduler:last_pass` still 12-04. The 09:20 catch-up should run it tomorrow. 11-27 left no recon, Picks, forward or summaries rows | **WRONG** (no same-day retry) |
| Data quality | Last ran 12-04 (failed: flows heartbeat); skipped today because the pass died before it | **STALE** |
| Admin alert on a failed pass | "NeoTrade data problem" alert at 18:09 IST; no alert names the daily pass itself | **UNPROVEN** |
| `strategy_builder`, `paper_orders` marks | last 10-16 / 10-14: Lab is off and paper orders were removed | **DEAD** |

### 1.8 UI freshness

Pages with no "as of", stale or unproven label in their own file: Market, AI activity,
Strategies, Weekly report, Round trip, AI trade (components may still carry one; a browser
pass is in Phase 3). Unproven labels exist only on Ideas, Picks and AI strategy pages.
Holdings verdict stamps show SELL/HOLD/ADD with no track record shown. **UNPROVEN**.

## Phase 1 summary

| Flow | Status | Evidence |
|---|---|---|
| Recent prices | OK | 5,353 symbol-days exact vs NSE bhavcopy |
| Historical prices | WRONG | TRENT, CONCOR misdated; 6 demergers; holiday bars 2026-01-15 |
| Holdings vs ledger | WRONG | 7 of 29 holdings mismatched; 2 root causes |
| News direction | UNPROVEN (gated) | live 5d hit 45%, pre-score hit 58% |
| Picks, suggestions, verdicts | UNPROVEN | n 0-82, all behind the Nifty |
| Backtests | OK (determinism), WRONG (provenance) | rerun drift 1e-6; `code_sha` unknown |
| Order gates | OK | 5 call sites, all fenced |
| Autopilot trip in UI | WRONG | 2 silent trips |
| Daily pass | WRONG | failed today, missed 11-27 |
| UI freshness | UNPROVEN | 6 pages without labels |

## Phase 2: AI audit

Volumes are from `gemini_usage` over the 27 days 2026-11-08 to 2026-12-07. Most calls go through the OmniRoute gateway, which does not price them, so "$" is the metered part only.

### Where AI sits relative to money

AI cannot size or place an order. The code shows this:
- `scoring/composite.py::AI_SIZING_WEIGHT = 0.0`.
- `routers/portfolio.py::rebalance_ai` says "Nothing is placed".
- The rotation's veto on bad news sentiment reads `sentiment:*` keys. There are 0 of them, because `news_direction_trusted` is False, so the veto never fires. Only the results-due veto, which uses the calendar and no AI, is active.
- The single AI idea source, `AnalystVerdictStrategy`, made its last suggestion on 2026-10-19 (82 in total, 11 scored forward). Yet `scheduler.py::_refresh_analyst_verdicts` still calls the LLM daily.

### Call sites

| Site (task) | Purpose | Calls/day | Avg tokens in / out (+thinking) | $ metered | On failure | Deterministic replacement | Measured | Verdict |
|---|---|---|---|---|---|---|---|---|
| `datalayer/news.py` (`news.triage`) | keep or drop a headline; scope, themes, region | 62.4 | 2,442 / 2,535 (+1,479) | 0.25 | Each batch is retried up to 3 times, then FAILED. An item too old to score goes STALE: 8,997 of 37,601 items (24%) in 30 days | Keep the item if the feed mapped a symbol or the title has a market keyword. Scope comes from the feed hint or the symbols | Agreement only (there is no label): the rule keeps 77%, the LLM 64%. The rule recovers 83% of what the LLM keeps, at 69% precision. On the 24k items that carry a hint, the hint's scope matches the LLM's 65% of the time | **Replace** (no measurable lift; 43% of all calls) |
| `datalayer/news.py` (`news.score`) | direction, impact, target | 26.9 | 4,226 / 2,032 (+720) | 0.26 | same as triage | Finance lexicon + event phrases (`docs/audits/lexicon.py`, written before the test) | Same 3,164 COMPANY items. Forward hit 1d: LLM 50.2%, lexicon 49.7%. 5d: 44.6% vs 45.0%. Explaining the move before publication: 61.2% vs 60.5%. The two agree on 92% of signs. Impact vs size of the move: rho -0.01 to +0.04, so impact carries no information | **Replace** direction with the lexicon (no lift; the LLM covers 100% of items, the lexicon 77%). **Drop** impact |
| `datalayer/filings.py` (`news.filing`) | event type, direction and impact of an NSE filing | 33.6 | 773 / 131 | 0.01 | Gives up after outages: 367 of 1,273 failed in 30 days, all during the provider outages of 11-09 to 11-13 and 11-27 | Rules on the title category (results, deal, order, capital, management, legal, regulatory) | 1,364 measured filings. Ranking move size: LLM impact rho +0.107, rule +0.084. LLM impact 4+ flags 163 filings with a median move of 0.87%, against 0.56% for the rest. The rule's "results" flags 25 filings at 2.04%. Direction: LLM 54.0% (n 411), lexicon 52.8% (n 199), neither significant | **Keep** (a small measured lift in ranking magnitude, at about 900 tokens a call). Direction carries no edge |
| `datalayer/market.py` (`news.brief`) | pre- and post-market brief text | 4.8 | 2,782 / 1,449 | 0.03 | no brief | Template from regime, index moves, top movers, calendar, top scored stories | nothing to score it against | **Template** |
| `ai/analyst.py` (`research.report`) | stock note, on demand | 6.7 | 2,184 / 1,607 | 0.03 | grounding check `checked`; on failure no note | Facts layer as a table | nothing to score it against | **Keep, labelled experimental** (explains, decides nothing) |
| `ai/analyst.py` (`research.analyst_score`) | daily verdict per F&O underlying | 0.7 | 554 / 463 | 0.00 | cache miss, so no idea | none needed | the strategy that reads it has been silent since 10-19 | **Drop** (Phase 4) |
| `chat/agent.py` (`chat.answer`, `chat.followups`) | chat over the facts layer | 1.5 | 14,319 / 930 | 0.41 | error message | none: free-form questions | nothing to score it against | **Keep** (the largest metered cost, on demand) |
| `summaries/core.py` (`summary.holding/day/activity/weekly`) | summary cards | 3.0 | 684-3,096 / 656-1,190 | 0.01 | None (the card is hidden) | Templates over the same figures | nothing to score it against | **Template** |
| `portfolio/review.py` (`portfolio.review`) | per-holding notes and a sell/trim/add plan; the verdicts themselves come from `portfolio/rules.py` | 0.6 | 11,389 / 5,636 | 0.00 (Opus via the gateway) | retried once, then no write-up | the rule verdicts already exist | plan calls: 0 of 18 scored (1.4) | **Keep the notes; label the plan experimental** until it is scored |
| `portfolio/ai_rebalance.py` (`portfolio.rebalance`) | AI targets next to the formula plan | ~0 | | | | the formula plan | unused | **Drop** (Phase 4) |
| `research/index_move.py` (`research.index_move`) | why the index moved | 0.1 | 12,173 / 10,533 | 0.14 | none | contributions by index weight times return, plus the day's top stories | nothing to score it against | **Template** |
| `instruments/resolve.py`, `research/search.py` (`research.resolve`, `research.peers`) | resolve a symbol, find peers | rare | | | | fuzzy match on `instruments`; peers by NSE industry | | **Replace** |
| `learning/*`, `builder/draft.py` (`learning.*`) | lab hypotheses, reports, draft strategies | 0.3 | | 0.05 | | | Lab is off | Phase 4 |

### Reading

- 85% of the volume is the news pipeline, and it shows no forecasting edge.
- The direction from the lexicon matches the LLM's on every horizon, on the same items.
- Replacing triage and score with rules would remove about 89 of the roughly 145 daily calls. The only loss is the remaining 23% of items to which the lexicon gives no sign. That doesn't matter while direction stays gated.
- The one place with a measured lift is ranking a filing's impact: +0.107 vs +0.084, a small and noisy gain. Keep that call.
- Chat, the stock note and the review notes explain things to people and decide nothing. Keep them as long as they are labelled experimental.

### Limits of this measurement

- The lexicon (`docs/audits/lexicon.py`) is about 150 words and 12 event phrases, not the full Loughran-McDonald list. A fuller list could only help the baseline.
- Triage has no ground truth, so only agreement was measured.
- Every number above is from 52 to 54 trading days, one market regime.

## Phase 3: fixes

| # | Fix | Commit | Test that failed before |
|---|---|---|---|
| F1 | `brokers/upstox.py::_plain`: the day trade book's `-EQ`/`-BE` suffix is stripped; the 4 stored rows renamed (backup `~/backups/neotrade-reliability-20261207/`). `mine_daily` heals at the next 16:00 pass (`mine/history.py::write_all` recomputes the whole curve) | 5383bc5 | `tests/test_upstox_adapter.py::test_get_trades_strips_series_suffix` |
| 1 | `journal/sync.py::_fill_gap`: the first Upstox sync after a logged-out day imports the missed days from trade history (marker `journal:synced:{user}:{broker}`). Backfill in prod imported 5 fills; every holding now reconciles | d92a411 | `test_journal.py::test_sync_after_a_logged_out_day_imports_the_missed_days_from_history` |
| 2 | `engine/broker_recon.py::journal_quantities`: role `mine` holdings are compared with the journal's net open quantities (`where: journal_holdings`, `missing_in_journal` / `missing_at_broker` / `quantity_differs`) | a88c729 | `test_broker_recon.py::test_the_users_holdings_must_match_the_journals_open_quantities` |
| 3 | `routers/today.py::_ai_stopped`: the autopilot's own daily-loss trip is a Needs-you item and an `ai-loss` status alert (`utils/home.js::alerts`) | ee5de66 | `home.test.js` alerts order; `test_today` needs-you item |
| 4 | `scheduler.py::_run_with_retry`: a failed daily pass retries 3 times 15 min apart, then sends one admin alert naming the pass | abc061b | `test_scheduler.py::test_a_failed_daily_pass_is_retried_the_same_day_then_alerts` |
| 5 | `datalayer/bar_checks.py`: stored moves over 15% checked against NSE's bhavcopy on the same dates; misdated adjustments corrected and kept across re-downloads (`bars.write`), holiday bars dropped, 19 missing 2024-25 holidays added, latest-session closes vs NSE in `data_quality` | adb61ab, 9e88dc7, 127294e | `test_bar_checks.py` (7), `test_data_quality.py::test_closes_that_differ_from_nse_are_a_failure` |
| 6 | `docker-compose.yml`: `jobs` and `ingest` get the `GIT_SHA` build arg, so lab runs from nightly learning record `code_sha`; the Direct deploy steps build all three images | 35e8745 | `test_lab_runs.py::test_every_image_built_from_backend_gets_the_commit_for_code_sha` |
| 7 | `ui/Badge.jsx::Experimental` "Experimental, no track record yet" on Ideas (hero, holdings lane), verdicts (Position, DetailsTab, Holdings tab), RotationScorecard, news AI read; every user, also before a pick is scored | a72d500 | `forward.test.js` experimental label |

### Fix 5 in production

The first two rules were wrong in production and were corrected:
- `adb61ab` compared the store's move with NSE's previous-close field. It scaled RAYMOND before 2025-03-19 (the 03-18 bar is a stale copy of 03-17) and SILVERCASE before 2026-02-02 (the store has no bar for the Sunday budget session).
- `9e88dc7` compared store/NSE ratios on the same dates. It scaled ADANIPOWER before 2025-09-22 by 5: that was a real 1:5 split, which the store had already adjusted.

Each wrong correction was reverted by hand with its recorded factor. `127294e` is the final rule. On a full re-run since 2024-07-08 it found:

| Kind | Count | Rows | Action |
|---|---|---|---|
| `misdated_adjustment` | 2 | TRENT 2026-01-01 (factor 0.667), CONCOR 2025-01-01 (0.800) | Corrected |
| `bad_bar` | 1 | RAYMOND 2025-03-18 | Flagged, not corrected |
| `large_move` | 170 | | Kept for review |

Five demergers were recorded from NSE's ex-date open / previous close: STAR 2024-12-06, RAYMOND 2025-05-14, ABFRL 2025-05-22, QUESS 2025-04-15 and VEDL 2026-04-30. Before recording, each was checked: the store's move equalled NSE's, so the store had no adjustment.

The 327 bars dated 2026-01-15 (an NSE holiday) were deleted.

Known limits:
- TMPV (the Tata Motors demerger, 2025-10-14, symbol renamed that day) is not recorded.
- The rotation reads yfinance directly (`factor/data.py`), so it does not get these corrections.
- The 2025-03-18 stale day is flagged but not repaired.
- Data before 2024-07-08 is unchecked, because the UDiFF bhavcopy starts then.

## Phase 4: trim (proposal, nothing deleted until the owner approves)

How each item was checked:
- Line counts include the item's tests and its frontend.
- "Last ran" is the newest document the item wrote.
- Each item's symbols were grepped across the whole tree, tests included.

| # | Item | Lines | Last ran / use | Running cost | Why it can go | Proposal |
|---|---|---|---|---|---|---|
| D1 | Weekly strategy builder: `backend/builder/`, `components/strategies/` (MyStrategies, NewStrategySheet), `builder_runs`, `built_strategies` | 968 + 1,289 tests + 311 UI | 2026-10-16; gated by Lab, which is off | none while Lab is off | No built strategy has a forward record. It is an LLM idea source behind the 10-24 gate | Delete |
| D2 | Nightly learning and monthly re-tune: `backend/learning/`; `strategy_hypotheses`, `strategy_retunes`, `retune_runs`, `learning_changes` (0 rows), `learning_state` | 824 + 678 tests | 2026-10-07 | none while Lab is off | Tunes strategies that show no edge (1.4). An LLM writes the hypotheses | Delete |
| D3 | Intraday engine: `strategies/intraday/` (10 strategies), `engine/autorun.py`, `engine/session.py`, `trading_runs` | 692 + 179 tests + 310 | 15 runs in total, the last on 2026-10-16; Lab gate | heartbeat only | Paper only, no forward record, and the 10-24 audit found no edge | Delete strategies and autorun. **Ask first** about `engine/runner.py` (730) and `engine/execution/` (536): they are order paths |
| D4 | Options: `backend/options/`, `orb_options.py`, `longterm/cash_secured_put.py`, `routers/options.py`, `pages/OptionChain.jsx`, `close_expired_option_positions` in the daily pass | 454 + 73 + 233 UI + 653 tests | Lab page; no options trades in the journal | one daily-pass step | Unused by the owner's book | Delete |
| D5 | `AnalystVerdictStrategy`: `ai/analyst_verdict.py`, `strategies/longterm/analyst_verdict.py`, `scheduler.py::_refresh_analyst_verdicts` | 147 + hook | last suggestion 2026-10-19 (82 in total, 11 scored) | 0.7 LLM calls a day for 10 cached verdicts nobody reads | An AI idea source with no record | Delete |
| D6 | AI rebalance: `portfolio/ai_rebalance.py`, `POST /portfolio/rebalance/ai`, its UI button | 122 + 112 tests | about 0 calls in 27 days | none | The formula plan already covers it | Delete |
| D7 | Orphan collections that no code reads or writes: `insider_trades` (22,946 rows, 3.8 MB, last write 11-17), `delivery` (4,144 rows, 19.9 MB), `trade_plans` (14), `plan_scorecards` (6) | 0 | none | disk | Left behind by retired code | Dump to `~/backups`, then drop |
| D8 | News backfill: `datalayer/backfill_news.py`, `news_history` (129 MB), `news_history_outcomes` (38 MB), `news_history_fetch` | 368 | finished 2026-10-26 | none | A one-off study. Its small edge is suspect (possible look-ahead, 1.3) | Dump, then drop the collections and the script |
| D9 | The daily scan's long-term suggestion strategies: `macd_crossover`, `technical_breakout`, `mean_reversion`, `quality_momentum`, `breakout` | (keep the code) | 525 suggestions stored (macd_crossover 288, technical_breakout 117, quality_momentum 66, mean_reversion 54); latest 2026-12-07 | the daily pass | Forward record -1.9% vs Nifty, t -1.96, n 82 (1.4) | **Park** (stop the scan's suggestions) until 100 scored, rather than delete |
| D10 | LLM news triage and scoring (`news.triage`, `news.score`) | swap, not delete | 89 calls a day | 61% of all LLM calls | No lift over rules (Phase 2) | Replace with the rule triage and the lexicon |

D1 to D8 total about 7,400 lines (code, tests and UI). D3's order paths are left out until the owner answers.

### Phase 4 applied (2026-12-07, owner-approved)

- **D1, D2, D3, D4, D5, D9: deleted** (`41a778c`): the builder, learning and re-tune, the intraday and long-term
  engine with its runner, gates and run store, options, analyst verdicts, the suggestions scan and inbox, and the
  news scan loop. Kept on purpose, because live features use them: `autopilot/service.py` (submit and exits, including
  exits of old engine trades), `suggestions/service.py::execute_live_order` and `::fill_on_paper`,
  `suggestions/exits.py`, the fence, the kill switch and `risk/live_confirm.py`. The fence's `paused` and
  `BACKTESTED_SOURCES` checks were left as they are (no gate change without the owner).
- **D6: deleted** (`58dba30`). Follow-ups that read the deleted scan: the weekly ideas card and the review's
  Add list (`5565337`).
- **D7:** `delivery`, `trade_plans`, `plan_scorecards` dumped to `~/backups/neotrade-phase4-20261207/` and dropped.
  `insider_trades` kept for a rebuilt feed (owner). The rebuild is blocked: NSE's `corporates-pit` API returns
  no rows to this VM on either domain, with or without cookies.
- **D8:** `news_history`, `news_history_outcomes`, `news_history_fetch` dumped to the same folder and dropped.
- **D10: hybrid** (owner's choice). Rules keep items with a followed symbol or a market word; the lexicon
  (`datalayer/lexicon.py`) scores every signed title. The LLM triages and scores only what the rules leave.
  Filing scoring (`datalayer/filings.py`) is unchanged.

## Phase 5: recommendations, ranked by impact over effort

### 1. Trust

1. **Public track-record page** (impact high, effort S).
   - `forward_records` already timestamps every call before its outcome. Make the collection append-only: a write after `scored_at` is refused.
   - Publish a daily hash of the day's calls, so an edit would show.
   - Show every source with n, its baselines (Nifty, equal-weight, random), and the label "Experimental" until n is 100.
2. **Data provenance on every number** (high, S).
   - Show `bars:nse_check` (closes vs NSE) and the `bar_corrections` count on the Data page.
   - Every price shows its source and its "as of" time; 6 pages still have neither (1.8).
3. **Calibration** (medium, M). Show grade A/B/C against the realised hit rate, with n, once each grade has 30 scored calls. Until then, say "not enough data".

### 2. Edge and profit

Nothing has shown an out-of-sample edge net of costs:
- Picks: n = 9 and 9.
- Suggestions: -1.9% vs Nifty (t -1.96).
- News direction: no edge.
- Rotation: negative skill in the backtest.
- Analyst verdicts: silent.

Recommendations:
- **Double down** on what pays with no edge needed: the journal, the discipline findings, the guardrails and the portfolio review. Keep measuring Picks until n = 100.
- **Drop** news direction as a signal, analyst verdicts and the intraday strategies (D3, D5, D10).
- **Park** the suggestions (D9).

The cheapest way to an edge is to remove costs and mistakes: charges imported from contract notes (net P&L), tax-aware exits, and guardrails that stop revenge trades. The journal can measure each of these on the owner's own trades.

### 3. A premium product inside "tool / analytics" (no RA registration, owner decision 2026-10-18)

SEBI context:
- The RA regulations need registration for research or recommendations on specific securities given for a fee.
- The 2024 amendment adds disclosure of AI use; the RA stays responsible for AI output.
- SEBI's RA FAQs say AI-generated research must carry the RA's registration details, and that aggregators using algorithmic or AI tools come under oversight.
- A Research Analysts (Amendment) Regulations 2026 is in force from 2026-11-09; read it before launch.

| Stays a tool (sellable) | Crosses the line (needs RA, or must stay free and admin-only) |
|---|---|
| Journal auto-import, P&L net of charges, tax lots, LTCG timing facts | Picks shown to paying users as buy ideas |
| Behaviour findings on the user's own trades (overtrading, revenge, holding losers) | Holdings verdicts worded hold/add/trim/sell (today `portfolio_verdicts: admin`, so keep them admin-only) |
| Guardrails the user sets (loss limits, cooldowns, max trades) | The review's sell/trim/add plan and the stock note's AI "view" |
| Screeners on criteria the user defines, and charts | Suggestions, the rotation autopilot for anyone but the owner (adds PMS issues) |
| Portfolio analytics (concentration, sector, drawdown, vs Nifty), no actions | AI chat that names a security to buy or sell |

Pricing tiers (to be tested, not measured):
- **Free:** one broker, journal, basic findings.
- **Pro, about ₹299–499 a month:** all brokers, guardrails with Telegram alerts, review analytics, tax and charges.
- **B2B:** the Picks engine as software for registered analysts, who carry the RA duty (the 10-18 direction).

### 4. Open source to reuse

| Library | Use here | Licence | Maintenance | Advice |
|---|---|---|---|---|
| jugaad-data | NSE bhavcopy as the EOD source | public-domain (YOLO) | releases into 2026, one maintainer | Use for EOD bars instead of Yahoo. This removes the Yahoo artifacts at the root. `bar_checks.fetch` already does the same in 15 lines, so adopt it only if more NSE endpoints are needed |
| pandera | Validate `daily_bars` and journal frames (types, OHLC order, no holiday dates) | MIT | active | Adopt at `bars.write` and the journal imports |
| quantstats / empyrical-reloaded | Track-record metrics (Sharpe, drawdown, tearsheets) | Apache-2.0 | empyrical-reloaded 0.5.12 (2025); quantstats releases are irregular | Use empyrical-reloaded for metrics in place of `lab/metrics.py` |
| backtesting.py | Single-strategy backtests | AGPL-3.0 | 0.6.x | Avoid in a paid product (copyleft) |
| vectorbt (open source) | Vectorised backtests, walk-forward | Apache-2.0 + Commons Clause | PRO version is paid and current | Avoid: you may not sell a product that consists mainly of it; the engine already does walk-forward |
| pandas-ta | Indicators | MIT | the original announced archiving unless funded by 2026-07-01; forks exist (pandas-ta-classic) | Keep `strategies/indicators.py` (small, tested) |

### 5. Large changes worth making

| Change | Cost | Risk |
|---|---|---|
| Switch EOD bars to the NSE bhavcopy (jugaad-data or `bar_checks.fetch`), keep Yahoo only for history before 2024-07 | M (1–2 days) | Splits must then be adjusted from NSE corporate actions; `bar_checks` already holds the comparison |
| Rotation and factor read `daily_bars`, not yfinance, so they get the corrections | S–M | backtest results change; rerun the rotation study |
| Replace news triage and scoring with rules (D10) | M | feed quality: the rule keeps 77% vs 64%; needs a short manual review of a sample |
| Import contract-note charges, so P&L is net | M | depends on the broker's statement format |
| Point-in-time universe for backtests (survivorship) | L | needs historical index membership, partly in `forecast/members.py` |
| Public track-record page with a published hash | M | none to money; exposes a weak record publicly, which is the point |

## Final summary

| Flow | Status before | Status after | Evidence |
|---|---|---|---|
| Recent prices | OK | OK, now checked every pass | `bars:nse_check` vs bhavcopy; failure "Bars differ from NSE" (127294e) |
| Historical prices | WRONG | OK since 2024-07-08 except TMPV; earlier data unchecked | TRENT and CONCOR corrected, 5 demergers recorded, 327 holiday bars deleted, RAYMOND bad bar flagged (Phase 3, fix 5) |
| Holdings vs ledger | WRONG | OK | `-EQ` stripped (5383bc5), gap import (d92a411), recon against journal quantities (a88c729); every holding reconciles |
| Realised P&L, charges | UNPROVEN | UNPROVEN | charges not imported (recommendation 5) |
| News direction | UNPROVEN (gated) | UNPROVEN, labelled experimental | lexicon = LLM on the same 3,164 items, no forward edge (Phase 2) |
| Picks, suggestions, verdicts | UNPROVEN | UNPROVEN, labelled experimental | n 0–82, behind the Nifty; "Experimental, no track record yet" (a72d500) |
| Backtests | OK (determinism), WRONG (provenance) | OK (determinism), provenance fixed for new runs | `code_sha` from `GIT_SHA` in every image (35e8745) |
| Order gates | OK | OK | 5 call sites fenced; no AI path to sizing or orders (Phase 2) |
| Autopilot trip in UI | WRONG | OK | Today item and status alert (ee5de66) |
| Daily pass | WRONG | OK | same-day retry, then an admin alert (abc061b) |
| UI freshness | UNPROVEN | UNPROVEN | 6 pages without labels (recommendation 1.2) |
| AI calls | not measured | measured | 13 call sites; keep the filing impact, chat, notes; replace triage and scoring (Phase 2) |
