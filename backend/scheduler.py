"""The daily post-close pass: journal sync, broker reconciliation, portfolio
reviews, Picks and forward scoring, digests.

A single asyncio task rather than a scheduler dependency: every job runs on
the same daily tick. The work itself lives in `run_daily_jobs`,
which takes `now` explicitly so it can be tested without waiting for 16:00.
"""

import asyncio
import json
import logging
import uuid
from datetime import date, datetime, time, timedelta, timezone
from typing import Optional

from backend.core.market_calendar import is_last_trading_day_of_week, is_trading_day
from backend.engine.session import IST
from backend.auth.broker_credentials import BrokerCredentialStore, fernet_from_settings
from backend.journal.sync import sync_user_trades
from backend.prefs import PrefsStore
from backend import alerts
from backend.system.jobs import DAILY_PASS, mark

logger = logging.getLogger(__name__)

# 16:00 IST: half an hour after the 15:30 close, so the day's final daily
# candle is settled before anything reads it.
RUN_HOUR = 16
RUN_MINUTE = 0

# Distributed lock so two workers running scheduler_loop concurrently
# produce exactly one daily pass, not two.
LOCK_KEY = "scheduler:daily_lock"
# IST date of the last finished daily pass. The 09:20 check
# (backend/engine/autorun.py) re-runs the pass when this is stale,
# e.g. a deploy restarted the process across 16:00.
LAST_PASS_KEY = "scheduler:last_pass"
LOCK_TTL_MS = 2 * 60 * 60 * 1000  # 2 hours: covers a full pass, including
# per-user LLM calls, rather than a heartbeat/renewal loop -- a crashed
# holder self-heals at TTL expiry instead of leaving the pass permanently
# blocked.


def seconds_until_next_run(now: datetime) -> float:
    now_ist = now.astimezone(IST)
    target = now_ist.replace(hour=RUN_HOUR, minute=RUN_MINUTE, second=0, microsecond=0)
    if target <= now_ist:
        target += timedelta(days=1)
    return (target - now_ist).total_seconds()


async def run_daily_jobs(db, redis=None, now=None, pass_day: Optional[date] = None) -> dict:
    now = now or datetime.now(timezone.utc)
    # The IST day the pass counts for: a Monday catch-up for Friday still does Friday's weekly work.
    pass_day = pass_day or now.astimezone(IST).date()
    journal_imported = await _sync_journals(db, redis)
    reconcile_mismatches = await _reconcile_brokers(db, redis, now, pass_day)
    # AI > Activity's "what the AI did today and why", after the close (summaries/activity.py).
    if redis is not None and pass_day == now.astimezone(IST).date() and now.astimezone(IST).time() >= time(15, 30):
        try:
            from backend.summaries import activity

            await activity.run_all(db, redis, now)
        except Exception as exc:
            logger.warning("activity summaries failed: %s", exc)
    # Daily portfolio review, after the journal sync, while the day's broker
    # sessions are still valid. The mirror stays weekly (Fridays).
    portfolios = 0
    from backend.portfolio.service import daily_reviews
    try:
        portfolios = await daily_reviews(db, redis)
    except Exception as exc:
        logger.exception("daily portfolio reviews failed: %s", exc)
    # Today's row of the Mine value curve, from the journal and the day's closes (mine/history.py).
    try:
        from backend.mine import history
        await history.write_all(db, now)
    except Exception as exc:
        logger.exception("mine history failed: %s", exc)
    # Picks: today's setups stored before their outcome, matured ones scored (forecast/picks.py).
    try:
        from backend.forecast import picks
        await picks.run(db, now)
    except Exception as exc:
        logger.exception("picks failed: %s", exc)
    # Forward record: score due candidates against the same bars (forward/score.py).
    try:
        from backend.forward import score as forward_score
        scored, failed = await forward_score.score_due(db, now)
        await mark(redis, "forward", not failed, f"{scored} scored" + (f", {failed} failed" if failed else ""))
    except Exception as exc:
        logger.exception("forward scoring failed: %s", exc)
        await mark(redis, "forward", False, str(exc))
    if is_last_trading_day_of_week(pass_day):
        await _weekly_mirrors(db)
        if redis is not None:  # Journal > Habits' "what your trades say" (summaries/habits.py)
            try:
                from backend.summaries import habits

                await habits.run_all(db, redis, pass_day)
            except Exception as exc:
                logger.warning("habits summaries failed: %s", exc)
    # The evening answer, from the review just done (portfolio/digest.py).
    from backend.portfolio.digest import send_postclose
    try:
        await send_postclose(db, now, redis)
    except Exception as exc:
        logger.exception("post-close digests failed: %s", exc)

    logger.info("daily pass: %d journal trade(s) imported, %d portfolio(s) reviewed", journal_imported, portfolios)
    return {"journal_imported": journal_imported, "portfolios_reviewed": portfolios,
            "reconcile_mismatches": reconcile_mismatches}


async def _sync_journals(db, redis) -> int:
    """Every broker only serves today's trade book, so a day nobody syncs is
    a day missing from the journal. 16:00 IST is after the close and before
    any broker's token expiry (Angel One midnight, Upstox 03:30, Kite 06:00)."""
    if redis is None:
        return 0  # broker sessions live in Redis; nothing is connected without it
    credentials = BrokerCredentialStore(db, fernet_from_settings())
    total = 0
    for user in await db["users"].find({}).to_list(length=None):
        try:
            total += (await sync_user_trades(db, redis, credentials, user["id"]))["imported"]
        except Exception as exc:
            logger.exception("journal sync failed for %s: %s", user["id"], exc)
    return total


async def _reconcile_brokers(db, redis, now: datetime, pass_day: date) -> Optional[int]:
    """Broker trades and holdings vs the ledger and journal (engine/broker_recon.py),
    right after the journal sync. Brokers serve only today's book, so a catch-up
    pass for an earlier day skips it (None)."""
    if redis is None or pass_day != now.astimezone(IST).date():
        return None
    from backend.engine import broker_recon

    try:
        return await broker_recon.run_all(db, redis, pass_day, now)
    except Exception as exc:
        logger.exception("broker reconciliation failed: %s", exc)
        return None


async def _data_quality(db, redis) -> None:
    """Never fails the pass: the check reports, it does not gate. Marked failed
    when it finds a failure (stale bars, dead ingest, missed pass or picks)."""
    from backend.system.data_quality import check
    from backend.system.jobs import DATA_QUALITY

    try:
        report = await check(db, redis)
        await mark(redis, DATA_QUALITY, not report["failures"], json.dumps(report))
    except Exception as exc:
        logger.exception("data quality check failed: %s", exc)
        await mark(redis, DATA_QUALITY, False, f"{type(exc).__name__}: {exc}")


async def _run_locked(db, redis, pass_day: Optional[date] = None) -> Optional[dict]:
    """Acquires a Redis lock before running the daily pass. Returns None
    (pass skipped) if another worker already holds it. When `redis` is None
    the lock is skipped and the pass always runs -- matches every existing
    test's redis=None/mocked-redis calling convention for run_daily_jobs.

    `pass_day` is the IST day the pass counts for: today at 16:00, or the
    missed day when 09:20 catches up (backend/engine/autorun.py), so that
    day's own 16:00 pass still runs."""
    if redis is None:
        return await run_daily_jobs(db, redis=redis, pass_day=pass_day)

    token = str(uuid.uuid4())
    acquired = await redis.set(LOCK_KEY, token, nx=True, px=LOCK_TTL_MS)
    if not acquired:
        logger.info("daily pass already running on another worker, skipping")
        return None

    try:
        # A worker that woke late can take the lock after the pass already
        # ran and released it: that day's pass is done, so skip.
        day = (pass_day or datetime.now(timezone.utc).astimezone(IST).date()).isoformat()
        last = await redis.get(LAST_PASS_KEY)
        last = last.decode() if isinstance(last, bytes) else last
        if last is not None and last >= day:
            logger.info("daily pass for %s already done, skipping", day)
            return None
        try:
            result = await run_daily_jobs(db, redis=redis, pass_day=pass_day)
        except Exception as exc:
            await mark(redis, DAILY_PASS, False, f"{type(exc).__name__}: {exc}")
            raise
        await redis.set(LAST_PASS_KEY, day)
        await mark(redis, DAILY_PASS, True, json.dumps(result, default=str))
        await _data_quality(db, redis)
        return result
    finally:
        # Only release if we still hold it -- never delete a lock some other
        # worker has since acquired after this one's TTL expired.
        current = await redis.get(LOCK_KEY)
        if current == token:
            await redis.delete(LOCK_KEY)


async def _weekly_mirrors(db) -> int:
    """Friday: each user with journal trades gets what charges took and how
    they compare with the Nifty (backend/journal/mirror.py)."""
    from backend.journal import mirror
    from backend.journal.roundtrips import build_round_trips
    from backend.journal.store import JournalStore
    from backend.portfolio.service import _nifty

    sent = 0
    nifty = await _nifty()
    for user_id in await db["journal_trades"].distinct("user_id"):
        try:
            trades = await JournalStore(db).list_trades(user_id)
            trips = build_round_trips(trades)
            capital = (await PrefsStore(db).get(user_id))["account_size"]
            costs = mirror.costs(trades, trips, capital)
            first = min(t["traded_at"] for t in trades)
            # Same as the journal page: the benchmark uses closed trips only (mirror.realized).
            bench = mirror.benchmark(mirror.realized(trades, trips, capital)["net_pnl"], capital,
                                     first.date(), max(d for d, _ in nifty), nifty) if nifty else None
            text = mirror.text(costs, bench)
            prefs = await PrefsStore(db).get(user_id)
            roles = prefs.get("broker_roles") or {}
            if "ai" in roles.values() and "mine" in roles.values():
                from backend.journal.accounts import ai_vs_me
                month = ai_vs_me(trades, roles, {"ai": prefs["account_size"], "mine": prefs["account_size"]}, nifty)
                if month:
                    last = month[-1]
                    text += (f"\nThis month — AI account ₹{last['ai']['net_pnl']:+,.0f}, "
                             f"your account ₹{last['mine']['net_pnl']:+,.0f} (after charges).")
            sent += bool(await alerts.alert(db, user_id, "review", "Charges and returns this week", text.splitlines()))
        except Exception as exc:
            logger.warning("weekly mirror failed for %s: %s", user_id, exc)
    return sent


RETRIES = 3            # a failed pass runs again the same evening (2026-12-07: a Mongo DNS blip
RETRY_SECONDS = 15 * 60  # killed it and nothing ran until next morning's catch-up)


async def _run_with_retry(db, redis, sleep=asyncio.sleep) -> None:
    """`_run_locked`, again after RETRY_SECONDS when it raises (it sets `last_pass` only on success,
    so a retry runs the whole pass); the admins hear when every try failed."""
    error = None
    for attempt in range(RETRIES + 1):
        try:
            await _run_locked(db, redis)
            return
        except Exception as exc:
            error = exc
            # Never let one bad day kill the loop for every day after it.
            logger.exception("daily pass failed (try %d of %d): %s", attempt + 1, RETRIES + 1, exc)
            if attempt < RETRIES:
                await sleep(RETRY_SECONDS)
    try:
        from backend.system.data_quality import _send_admins
        await _send_admins(db, f"⚠️ NeoTrade daily pass failed {RETRIES + 1} times\n"
                               f"Last error: {type(error).__name__}: {str(error)[:200]}. The 09:20 catch-up runs it next.")
    except Exception as alert_exc:
        logger.warning("daily pass failure alert not sent: %s", alert_exc)


async def scheduler_loop(db, redis=None) -> None:
    while True:
        await asyncio.sleep(seconds_until_next_run(datetime.now(timezone.utc)))
        if not is_trading_day(datetime.now(timezone.utc).astimezone(IST).date()):
            # No session (weekend or NSE holiday), so nothing to scan, review or report -- and a Sunday
            # last_pass hid a missed Friday from Monday's catch-up.
            continue
        await _run_with_retry(db, redis)


def start(db, redis=None) -> asyncio.Task:
    return asyncio.create_task(scheduler_loop(db, redis))
