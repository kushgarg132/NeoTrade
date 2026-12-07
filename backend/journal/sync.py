"""Pull today's trade book from every broker a user has an ACTIVE session
with into their journal. Run on demand (POST /journal/sync) and by the
16:00 IST daily pass, since no broker serves yesterday's trades."""

import logging
from datetime import date, datetime, timedelta

from backend.brokers.protocol import BrokerSessionState
from backend.brokers.registry import BROKERS, get_broker_adapter
from backend.engine.session import IST
from backend.journal.store import JournalStore

logger = logging.getLogger(__name__)


async def connected_brokers(redis, credentials, user_id: str) -> list[str]:
    """Brokers this user has a live session with right now."""
    return [
        broker for broker in BROKERS
        if await (await get_broker_adapter(broker, user_id, credentials, redis)).state() == BrokerSessionState.ACTIVE
    ]


async def sync_user_trades(db, redis, credentials, user_id: str, include_pnl: bool = False,
                           skip: frozenset = frozenset(), today: date | None = None) -> dict:
    """`include_pnl` also sums each synced broker's own day P&L (realised +
    unrealised across its position book) -- what guardrails check the daily
    loss limit against. Brokers in `skip` are left alone (guardrails skip the
    AI account)."""
    store = JournalStore(db)
    imported, synced, failed, day_pnl = 0, [], [], 0.0
    for broker in BROKERS:
        if broker in skip:
            continue
        adapter = await get_broker_adapter(broker, user_id, credentials, redis)
        if await adapter.state() != BrokerSessionState.ACTIVE:
            continue
        try:
            trades = await adapter.get_trades()
            if include_pnl:
                positions = await adapter.get_positions()
                day_pnl += sum(p.realized_pnl + p.unrealized_pnl for p in positions.values())
        except Exception as exc:
            # One broker's outage must not stop the others from syncing.
            logger.warning("journal sync: %s failed for %s: %s", broker, user_id, exc)
            failed.append(broker)
            continue
        imported += await store.add_trades(user_id, broker, trades, source="sync")
        imported += await _fill_gap(db, redis, credentials, user_id, broker,
                                    today or datetime.now(IST).date())
        synced.append(broker)
    result = {"imported": imported, "brokers": synced, "failed": failed}
    if include_pnl:
        result["day_pnl"] = round(day_pnl, 2)
    return result


SYNCED_KEY = "journal:synced:{}:{}"  # IST date of the broker's last good sync


async def _fill_gap(db, redis, credentials, user_id: str, broker: str, today: date) -> int:
    """The day book holds today only, so a day the session was logged out at the sync lost its
    fills (2026-12-03: BIOCON, MEESHO...). Upstox serves history: the first sync after a gap
    imports from the last good day (again: the import skips days the sync covered) to yesterday.
    ponytail: Upstox only; other brokers have no history API here."""
    if redis is None or broker != "upstox":
        return 0
    key = SYNCED_KEY.format(user_id, broker)
    last = await redis.get(key)
    imported = 0
    if last and date.fromisoformat(last) < today - timedelta(days=1):
        try:
            imported = (await import_upstox_history(db, redis, credentials, user_id,
                                                    date.fromisoformat(last), today - timedelta(days=1)))["imported"]
        except Exception as exc:
            logger.warning("journal gap fill failed for %s %s..: %s", user_id, last, exc)
            return 0  # marker kept: the next sync tries again
    await redis.set(key, today.isoformat())
    return imported


HISTORY_CHUNK_DAYS = 31


async def import_upstox_history(db, redis, credentials, user_id: str, start: date, end: date) -> dict:
    """Backfills the journal from Upstox's trade history, a month per request.
    A day that already has fills from the live sync is left alone: the two
    sources may number the same fill differently, and the sync's own copy
    has real times. Importing twice adds nothing (store ids)."""
    adapter = await get_broker_adapter("upstox", user_id, credentials, redis)
    if await adapter.state() != BrokerSessionState.ACTIVE:
        raise ValueError("Upstox is not connected. Log in to Upstox in Settings first.")
    trades, chunk = [], start
    while chunk <= end:
        chunk_end = min(chunk + timedelta(days=HISTORY_CHUNK_DAYS - 1), end)
        trades += await adapter.get_trade_history(chunk, chunk_end)
        chunk = chunk_end + timedelta(days=1)

    store = JournalStore(db)
    synced_days = {
        t["traded_at"].astimezone(IST).date() for t in await store.list_trades(user_id)
        if t["broker"] == "upstox" and t.get("source") != "upstox_history"
    }
    fresh = [t for t in trades if t.traded_at.astimezone(IST).date() not in synced_days]
    skipped_days = {t.traded_at.astimezone(IST).date() for t in trades} & synced_days
    imported = await store.add_trades(user_id, "upstox", fresh, source="upstox_history")
    return {"imported": imported, "fetched": len(trades), "skipped_synced_days": len(skipped_days)}
