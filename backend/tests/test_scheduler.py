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
from backend.engine.session import IST
from backend.prefs import PrefsStore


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


from unittest.mock import ANY


@pytest.mark.asyncio
async def test_redis_none_always_runs_the_pass_with_no_lock(mongo, monkeypatch):

    result = await scheduler._run_locked(mongo, None)

    assert result is not None


@pytest.mark.asyncio
async def test_a_second_worker_skips_the_pass_while_the_lock_is_held(mongo, monkeypatch):

    redis = AsyncMock()
    redis.set = AsyncMock(return_value=None)  # NX failed: someone else holds it

    result = await scheduler._run_locked(mongo, redis)

    assert result is None
    redis.set.assert_awaited_once_with(scheduler.LOCK_KEY, ANY, nx=True, px=scheduler.LOCK_TTL_MS)


@pytest.mark.asyncio
async def test_the_lock_is_released_after_the_pass_completes(mongo, monkeypatch):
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
