"""The daily post-close pass.

Tested through run_daily_jobs with an explicit `now`, so nothing here waits
on a clock. The scheduling arithmetic is tested separately -- getting "next
16:00 IST" wrong by a day is the kind of bug that only shows up as silence.
"""

from datetime import date, datetime, timedelta, timezone
from unittest.mock import AsyncMock

import pytest
from mongomock_motor import AsyncMongoMockClient

from backend import scheduler
from backend.engine.persistence import LedgerStore
from backend.engine.session import IST
from backend.instruments.master import InstrumentMaster
from backend.instruments.models import Instrument
from backend.prefs import PrefsStore
from backend.suggestions.store import SuggestionStore


@pytest.fixture(autouse=True)
def _no_retune_process(monkeypatch):
    """The daily pass starts the monthly re-tune as a real subprocess."""
    from backend.learning import retune
    monkeypatch.setattr(retune, "spawn", AsyncMock())


@pytest.fixture
def mongo():
    return AsyncMongoMockClient()["test_db"]


# ---------------------------------------------------------------------------
# Scheduling arithmetic
# ---------------------------------------------------------------------------

def test_next_run_is_later_today_when_the_hour_has_not_passed():
    now = datetime(2024, 1, 15, 9, 0, tzinfo=IST)
    assert scheduler.seconds_until_next_run(now) == 7 * 3600


def test_next_run_rolls_to_tomorrow_once_the_hour_has_passed():
    now = datetime(2024, 1, 15, 16, 30, tzinfo=IST)
    assert scheduler.seconds_until_next_run(now) == pytest.approx(23.5 * 3600)


def test_scheduling_is_computed_in_ist_not_utc():
    """23:00 IST is 17:30 UTC the same day; a UTC-based calculation would
    think 16:00 was still seven hours away instead of tomorrow."""
    now = datetime(2024, 1, 15, 23, 0, tzinfo=IST)
    assert scheduler.seconds_until_next_run(now) == pytest.approx(17 * 3600)


# ---------------------------------------------------------------------------
# The pass itself
# ---------------------------------------------------------------------------

async def _add_user(mongo, user_id: str) -> None:
    await mongo["users"].insert_one({"id": user_id, "google_sub": user_id, "email": f"{user_id}@x.com",
                                     "name": user_id, "picture": None,
                                     "created_at": datetime(2024, 1, 1, tzinfo=timezone.utc)})


@pytest.mark.asyncio
async def test_pass_scans_for_each_enabled_user(mongo, monkeypatch):
    await _add_user(mongo, "alice")
    await _add_user(mongo, "bob")
    scanned = []

    async def fake_scan(db, user_id, universe, **kwargs):
        scanned.append((user_id, kwargs["source"]))
        return []

    monkeypatch.setattr(scheduler, "scan_universe", fake_scan)

    result = await scheduler.run_daily_jobs(mongo, now=datetime(2024, 1, 15, tzinfo=timezone.utc))

    assert sorted(scanned) == [("alice", "scheduler"), ("bob", "scheduler")]
    assert result["users"] == 2


@pytest.mark.asyncio
async def test_pass_skips_users_who_turned_scanning_off(mongo, monkeypatch):
    await _add_user(mongo, "alice")
    await _add_user(mongo, "bob")
    await PrefsStore(mongo).update("bob", {"scan_enabled": False})
    scanned = []

    async def fake_scan(db, user_id, universe, **kwargs):
        scanned.append(user_id)
        return []

    monkeypatch.setattr(scheduler, "scan_universe", fake_scan)

    await scheduler.run_daily_jobs(mongo, now=datetime(2024, 1, 15, tzinfo=timezone.utc))

    assert scanned == ["alice"]


@pytest.mark.asyncio
async def test_one_users_failure_does_not_stop_the_others(mongo, monkeypatch):
    await _add_user(mongo, "alice")
    await _add_user(mongo, "bob")

    async def fake_scan(db, user_id, universe, **kwargs):
        if user_id == "alice":
            raise RuntimeError("yfinance said no")
        return []

    monkeypatch.setattr(scheduler, "scan_universe", fake_scan)

    result = await scheduler.run_daily_jobs(mongo, now=datetime(2024, 1, 15, tzinfo=timezone.utc))

    assert result["users"] == 1


@pytest.mark.asyncio
async def test_pass_expires_stale_pending_suggestions(mongo, monkeypatch):
    now = datetime(2024, 1, 15, tzinfo=timezone.utc)
    store = SuggestionStore(mongo)
    await mongo["suggestions"].insert_one({
        "id": "s1", "user_id": "alice", "symbol": "RELIANCE", "mode": "LONGTERM",
        "status": "PENDING", "created_at": now - timedelta(days=9),
        "expires_at": now - timedelta(days=6),
    })

    async def fake_scan(db, user_id, universe, **kwargs):
        return []

    monkeypatch.setattr(scheduler, "scan_universe", fake_scan)

    result = await scheduler.run_daily_jobs(mongo, now=now)

    assert result["expired"] == 1
    assert (await store.get("alice", "s1"))["status"] == "EXPIRED"


@pytest.mark.asyncio
async def test_new_suggestions_get_a_thesis(mongo, monkeypatch):
    await _add_user(mongo, "alice")
    created = [{"id": "s1", "symbol": "RELIANCE"}]

    async def fake_scan(db, user_id, universe, **kwargs):
        await mongo["suggestions"].insert_one({
            "id": "s1", "user_id": "alice", "symbol": "RELIANCE", "mode": "LONGTERM",
            "status": "PENDING", "ai_thesis": None,
        })
        return created

    class _Agent:
        async def run(self, symbol):
            return type("R", (), {"thesis": f"{symbol} is compounding.", "analyst_summary": ""})()

    monkeypatch.setattr(scheduler, "scan_universe", fake_scan)
    monkeypatch.setattr(
        scheduler, "attach_theses",
        lambda db, user_id, suggestions: __import__(
            "backend.suggestions.thesis", fromlist=["attach_theses"]
        ).attach_theses(db, user_id, suggestions, agent=_Agent()),
    )

    await scheduler.run_daily_jobs(mongo, now=datetime(2024, 1, 15, tzinfo=timezone.utc))

    assert (await SuggestionStore(mongo).get("alice", "s1"))["ai_thesis"] == "RELIANCE is compounding."


# ---------------------------------------------------------------------------
# close_expired_option_positions (Phase 5b)
# ---------------------------------------------------------------------------

async def _seed_option_position(mongo, tradingsymbol: str, expiry: datetime, strike: float) -> None:
    await _add_user(mongo, "alice")
    master = InstrumentMaster(mongo)
    await master.upsert_many([Instrument(
        exchange="NFO", tradingsymbol=tradingsymbol, name="RELIANCE",
        instrument_token=1, exchange_token=1, instrument_type="PE", segment="NFO-OPT",
        lot_size=250, tick_size=0.05, expiry=expiry, strike=strike,
    )])
    ledger = LedgerStore(mongo, user_id="alice")
    await ledger.positions.insert_one({
        "user_id": "alice", "run_id": None, "symbol": tradingsymbol,
        "quantity": -250.0, "avg_price": 45.0, "realized_pnl": 0.0, "unrealized_pnl": 0.0,
    })


@pytest.mark.asyncio
async def test_closes_an_expired_otm_position_worthless(mongo):
    # Instrument.expiry is stored/read as a NAIVE UTC datetime -- see
    # backend/instruments/kite_source.py's mapping and
    # backend/instruments/loader.py's own documented note that Motor hands
    # back naive UTC datetimes regardless of what was stored.
    await _seed_option_position(mongo, "RELIANCE24NOV2800PE", datetime(2024, 11, 28), 2800.0)

    async def fake_spot(symbol: str) -> float:
        return 3200.0  # far OTM: spot >> strike for a put

    closed = await scheduler.close_expired_option_positions(
        mongo, now=datetime(2024, 12, 1, tzinfo=timezone.utc), spot_lookup=fake_spot,
    )

    assert closed == 1
    positions = await LedgerStore(mongo, user_id="alice").get_open_positions()
    assert "RELIANCE24NOV2800PE" not in positions


@pytest.mark.asyncio
async def test_leaves_unexpired_positions_untouched(mongo):
    await _seed_option_position(mongo, "RELIANCE25JAN2800PE", datetime(2025, 1, 30), 2800.0)

    async def fake_spot(symbol: str) -> float:
        return 3200.0

    closed = await scheduler.close_expired_option_positions(
        mongo, now=datetime(2024, 12, 1, tzinfo=timezone.utc), spot_lookup=fake_spot,
    )
    assert closed == 0


# ---------------------------------------------------------------------------
# Analyst verdict refresh (Phase 6)
# ---------------------------------------------------------------------------

@pytest.mark.asyncio
async def test_pass_refreshes_analyst_verdicts_for_curated_symbols(mongo, monkeypatch):
    async def fake_scan(db, user_id, universe, **kwargs):
        return []
    monkeypatch.setattr(scheduler, "scan_universe", fake_scan)

    refreshed = []

    async def fake_refresh(symbol, redis, **kwargs):
        refreshed.append(symbol)
        return {}
    monkeypatch.setattr(scheduler, "refresh_analyst_verdict", fake_refresh)

    redis = AsyncMock()
    result = await scheduler.run_daily_jobs(mongo, redis=redis, now=datetime(2024, 1, 15, tzinfo=timezone.utc))

    from backend.options.resolver import FO_UNDERLYINGS
    assert set(refreshed) == set(FO_UNDERLYINGS)
    assert result["verdicts_refreshed"] == len(FO_UNDERLYINGS)


@pytest.mark.asyncio
async def test_pass_skips_analyst_verdict_refresh_without_redis(mongo, monkeypatch):
    async def fake_scan(db, user_id, universe, **kwargs):
        return []
    monkeypatch.setattr(scheduler, "scan_universe", fake_scan)

    called = []

    async def fake_refresh(symbol, redis, **kwargs):
        called.append(symbol)
        return {}
    monkeypatch.setattr(scheduler, "refresh_analyst_verdict", fake_refresh)

    result = await scheduler.run_daily_jobs(mongo, redis=None, now=datetime(2024, 1, 15, tzinfo=timezone.utc))

    assert called == []
    assert result["verdicts_refreshed"] == 0


@pytest.mark.asyncio
async def test_one_symbols_verdict_refresh_failure_does_not_stop_the_others(mongo, monkeypatch):
    async def fake_scan(db, user_id, universe, **kwargs):
        return []
    monkeypatch.setattr(scheduler, "scan_universe", fake_scan)

    async def flaky_refresh(symbol, redis, **kwargs):
        if symbol == "TCS":
            raise RuntimeError("LLM timeout")
        return {}
    monkeypatch.setattr(scheduler, "refresh_analyst_verdict", flaky_refresh)

    from backend.options.resolver import FO_UNDERLYINGS
    redis = AsyncMock()
    result = await scheduler.run_daily_jobs(mongo, redis=redis, now=datetime(2024, 1, 15, tzinfo=timezone.utc))

    assert result["verdicts_refreshed"] == len(FO_UNDERLYINGS) - 1


# ---------------------------------------------------------------------------
# Distributed lock (Phase 7)
# ---------------------------------------------------------------------------

from unittest.mock import ANY


@pytest.mark.asyncio
async def test_redis_none_always_runs_the_pass_with_no_lock(mongo, monkeypatch):
    async def fake_scan(db, user_id, universe, **kwargs):
        return []
    monkeypatch.setattr(scheduler, "scan_universe", fake_scan)

    result = await scheduler._run_locked(mongo, None)

    assert result is not None
    assert result["users"] == 0


@pytest.mark.asyncio
async def test_a_second_worker_skips_the_pass_while_the_lock_is_held(mongo, monkeypatch):
    async def fake_scan(db, user_id, universe, **kwargs):
        return []
    monkeypatch.setattr(scheduler, "scan_universe", fake_scan)

    redis = AsyncMock()
    redis.set = AsyncMock(return_value=None)  # NX failed: someone else holds it

    result = await scheduler._run_locked(mongo, redis)

    assert result is None
    redis.set.assert_awaited_once_with(scheduler.LOCK_KEY, ANY, nx=True, px=scheduler.LOCK_TTL_MS)


@pytest.mark.asyncio
async def test_the_lock_is_released_after_the_pass_completes(mongo, monkeypatch):
    async def fake_scan(db, user_id, universe, **kwargs):
        return []
    monkeypatch.setattr(scheduler, "scan_universe", fake_scan)
    monkeypatch.setattr(scheduler.uuid, "uuid4", lambda: "fixed-token")

    redis = AsyncMock()
    redis.set = AsyncMock(return_value=True)
    redis.get = AsyncMock(side_effect=lambda key: None if key == scheduler.LAST_PASS_KEY else "fixed-token")

    result = await scheduler._run_locked(mongo, redis)

    assert result is not None
    redis.delete.assert_awaited_once_with(scheduler.LOCK_KEY)


@pytest.mark.asyncio
async def test_a_worker_never_releases_a_lock_it_no_longer_owns(mongo, monkeypatch):
    """The TTL can expire and another worker can acquire the lock before this
    worker's release runs; the release must check ownership first."""
    async def fake_scan(db, user_id, universe, **kwargs):
        return []
    monkeypatch.setattr(scheduler, "scan_universe", fake_scan)
    monkeypatch.setattr(scheduler.uuid, "uuid4", lambda: "fixed-token")

    redis = AsyncMock()
    redis.set = AsyncMock(return_value=True)
    redis.get = AsyncMock(return_value="someone-elses-token")

    await scheduler._run_locked(mongo, redis)

    redis.delete.assert_not_awaited()


@pytest.mark.asyncio
async def test_a_late_waking_worker_skips_a_pass_already_done_today(mongo, monkeypatch):
    """Worker A finished and released the lock; worker B wakes late, takes the
    free lock, and must not run a second pass."""
    scanned = []

    async def fake_scan(db, user_id, universe, **kwargs):
        scanned.append(user_id)
        return []
    monkeypatch.setattr(scheduler, "scan_universe", fake_scan)
    monkeypatch.setattr(scheduler.uuid, "uuid4", lambda: "fixed-token")
    today = datetime.now(timezone.utc).astimezone(scheduler.IST).date().isoformat()

    redis = AsyncMock()
    redis.set = AsyncMock(return_value=True)
    redis.get = AsyncMock(side_effect=lambda key: today if key == scheduler.LAST_PASS_KEY else "fixed-token")

    assert await scheduler._run_locked(mongo, redis) is None
    assert scanned == []
    redis.delete.assert_awaited_once_with(scheduler.LOCK_KEY)


@pytest.mark.asyncio
async def test_a_catch_up_pass_counts_for_the_day_it_missed(mongo, monkeypatch):
    """09:20's catch-up runs Friday's pass: it records Friday, so Monday's own
    16:00 pass still runs, and a second catch-up for Friday is skipped."""
    from datetime import date

    from backend.tests.test_autorun import _Redis

    passes = []

    async def fake_pass(db, redis=None, now=None, pass_day=None):
        passes.append(now)
        return {}
    monkeypatch.setattr(scheduler, "run_daily_jobs", fake_pass)
    redis = _Redis()
    redis.data[scheduler.LAST_PASS_KEY] = "2026-09-24"

    assert await scheduler._run_locked(mongo, redis, pass_day=date(2026, 9, 25)) is not None
    assert redis.data[scheduler.LAST_PASS_KEY] == "2026-09-25"
    assert await scheduler._run_locked(mongo, redis, pass_day=date(2026, 9, 25)) is None
    assert len(passes) == 1


@pytest.mark.asyncio
async def test_monday_catch_up_for_friday_runs_fridays_weekly_work(mongo, monkeypatch):
    mirrors = []

    async def fake_mirrors(db):
        mirrors.append(1)
    monkeypatch.setattr(scheduler, "_weekly_mirrors", fake_mirrors)
    monday = datetime(2026, 9, 28, 4, tzinfo=timezone.utc)  # 09:30 IST

    await scheduler.run_daily_jobs(mongo, now=monday)
    assert mirrors == []
    await scheduler.run_daily_jobs(mongo, now=monday, pass_day=date(2026, 9, 25))  # the Friday it missed
    assert mirrors == [1]


async def test_broker_reconciliation_runs_for_todays_pass_only(mongo, monkeypatch):
    """Brokers serve only today's trade book: a catch-up pass for an earlier day can't reconcile it."""
    from backend.engine import broker_recon

    days = []

    async def fake_run_all(db, redis, day, now):
        days.append(day)
        return 2
    monkeypatch.setattr(broker_recon, "run_all", fake_run_all)
    now = datetime(2026, 10, 16, 10, 30, tzinfo=timezone.utc)  # 16:00 IST Friday

    assert await scheduler._reconcile_brokers(mongo, AsyncMock(), now, date(2026, 10, 16)) == 2
    assert await scheduler._reconcile_brokers(mongo, AsyncMock(), now, date(2026, 10, 15)) is None
    assert await scheduler._reconcile_brokers(mongo, None, now, date(2026, 10, 16)) is None
    assert days == [date(2026, 10, 16)]


@pytest.mark.asyncio
async def test_a_failing_early_step_does_not_abort_the_pass(mongo, monkeypatch):
    async def fake_scan(db, user_id, universe, **kwargs):
        return []

    async def boom(*a, **k):
        raise RuntimeError("yfinance down")

    monkeypatch.setattr(scheduler, "scan_universe", fake_scan)
    monkeypatch.setattr(scheduler, "close_expired_option_positions", boom)
    await _add_user(mongo, "alice")
    result = await scheduler.run_daily_jobs(mongo, now=datetime(2024, 1, 15, tzinfo=timezone.utc))
    assert result["users"] == 1 and result["options_closed"] == 0


@pytest.mark.asyncio
async def test_a_failing_spot_lookup_skips_only_that_position(mongo):
    await _seed_option_position(mongo, "NIFTY24JAN100PE", datetime(2024, 1, 10), 100.0)

    async def boom(symbol):
        raise RuntimeError("yfinance down")

    assert await scheduler.close_expired_option_positions(
        mongo, now=datetime(2024, 1, 15, tzinfo=timezone.utc), spot_lookup=boom) == 0


@pytest.mark.asyncio
async def test_a_catch_up_pass_replays_and_learns_for_its_own_day(mongo, monkeypatch):
    seen = {}

    async def fake_learn(db, now, pass_day=None):
        seen["learn"] = pass_day
        return 0

    monkeypatch.setattr(scheduler, "_learn", fake_learn)
    monkeypatch.setattr(scheduler, "_weekly_mirrors", AsyncMock(return_value=0))  # the pass day is a Friday
    monday = datetime(2024, 1, 15, 4, tzinfo=timezone.utc)
    await scheduler.run_daily_jobs(mongo, now=monday, pass_day=date(2024, 1, 12))
    assert seen == {"learn": date(2024, 1, 12)}


@pytest.mark.asyncio
async def test_weekly_mirror_benchmarks_closed_trips_only(mongo, monkeypatch):
    from backend.journal import mirror
    from backend.journal.roundtrips import build_round_trips
    from backend.journal.store import JournalStore
    await _add_user(mongo, "alice")
    t0 = datetime(2026, 9, 1, 4, tzinfo=timezone.utc)

    def fill(i, side, qty, price, at, symbol="INFY"):
        return {"_id": f"t{i}", "user_id": "alice", "broker": "upstox", "exchange": "NSE", "symbol": symbol,
                "side": side, "quantity": qty, "price": price, "traded_at": at}
    await mongo["journal_trades"].insert_many([
        fill(1, "BUY", 10, 1500.0, t0), fill(2, "SELL", 10, 1510.0, t0 + timedelta(hours=3)),
        fill(3, "BUY", 100, 2500.0, t0, "RELIANCE"),  # still held
    ])
    nifty = [(date(2026, 9, 1), 25000.0), (date(2026, 9, 2), 25100.0)]

    async def fake_nifty():
        return nifty
    import backend.portfolio.service as service
    monkeypatch.setattr(service, "_nifty", fake_nifty)
    sent = []

    async def fake_notify(db, user_id, kind, title, lines=(), **kw):
        sent.append("\n".join([title, *lines]))
        return True
    monkeypatch.setattr("backend.alerts.alert", fake_notify)

    trades = await JournalStore(mongo).list_trades("alice")
    trips = build_round_trips(trades)
    capital = (await PrefsStore(mongo).get("alice"))["account_size"]
    want = mirror.benchmark(mirror.realized(trades, trips, capital)["net_pnl"], capital,
                            date(2026, 9, 1), date(2026, 9, 2), nifty)
    await scheduler._weekly_mirrors(mongo)
    assert f"Return on capital {want['your_return']:+.1%}" in sent[0]



async def test_a_failed_daily_pass_is_retried_the_same_day_then_alerts(monkeypatch):
    # Prod 2026-12-07: the 16:00 pass died on a Mongo DNS error during the disk-full
    # incident and nothing ran again until the next morning's catch-up.
    from unittest.mock import AsyncMock
    from backend import scheduler as sched

    calls = AsyncMock(side_effect=[RuntimeError("mongo:27017 name resolution"), {"ok": 1}])
    monkeypatch.setattr(sched, "_run_locked", calls)
    sleep = AsyncMock()
    send = AsyncMock()
    monkeypatch.setattr("backend.system.data_quality._send_admins", send)
    await sched._run_with_retry(None, None, sleep=sleep)
    assert calls.await_count == 2 and sleep.await_args.args == (sched.RETRY_SECONDS,)
    send.assert_not_awaited()

    calls = AsyncMock(side_effect=RuntimeError("down"))
    monkeypatch.setattr(sched, "_run_locked", calls)
    await sched._run_with_retry(None, None, sleep=AsyncMock())
    assert calls.await_count == sched.RETRIES + 1
    assert "daily pass failed" in send.await_args.args[1]
