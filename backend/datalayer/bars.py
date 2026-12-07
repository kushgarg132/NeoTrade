"""Daily bars and fundamentals, stored once for every reader.

Bars: Mongo `daily_bars`, one doc per (symbol, IST date) with adjusted
open/high/low/close/volume. The `bars` loop runs once a day after the close
(15:45 IST), or right away when the store has never been filled. Stocks come
from the admin's broker session (Upstox, else Kite) when one is up: Yahoo
misdates some corporate actions (TRENT's 1.5 split, adjusted from the wrong
day, read as a 33% one-day fall) and keeps bars for exchange holidays. Yahoo
fills whatever the broker did not serve, and NIFTY. A new
symbol (NIFTY too) gets everything since DEEP_START (2009) from Yahoo --
brokers serve about five years, so their frame only overwrites the recent
part; a known one the last month (cheap, and it heals a missed day). Once a
week every symbol is re-downloaded in full, because adjusted prices shift
back in time after a split or dividend. Downloads and writes go CHUNK
tickers at a time.

Fundamentals: Mongo `fundamentals`, one doc per symbol (`_id`) holding the
FundamentalSnapshot fields plus `as_of`, refreshed once a day.

Covered symbols: the Nifty 200, the default scan list, every user's saved
scan universe, and anything held or watched. Readers
(backend/data/providers/store.py, the scanner, portfolio and analytics NIFTY
series) fall back to yfinance for anything missing or stale.
"""

import asyncio
import logging
from datetime import date, datetime, time, timedelta, timezone
from typing import Iterable, Optional

import pandas as pd
import yfinance as yf

from backend.core.market_calendar import HOLIDAYS, last_trading_day
from backend.engine.session import IST

logger = logging.getLogger(__name__)

BARS = "daily_bars"
FUNDAMENTALS = "fundamentals"
NIFTY = "^NSEI"
INDIA_VIX = "^INDIAVIX"  # Picks' VIX filter (forecast/conditions.py); stored beside NIFTY, never a stock
INDEXES = {NIFTY, INDIA_VIX}
AFTER_CLOSE = time(15, 45)
STALE_DAYS = 4  # newest bar older than this = stale (a weekend plus one holiday)
FUNDAMENTALS_MAX_AGE = timedelta(days=3)
FULL_EVERY = timedelta(days=7)
DEEP_START = "2009-01-01"  # a full pass's Yahoo start date
CHUNK = 50  # tickers per download + write round: bounds memory, logs progress
BARS_AS_OF_KEY = "bars:as_of"  # IST date of the last finished daily pass
# IST date of the last full re-download. Versioned by DEEP_START: a new
# start date makes the next after-close pass a full one, even on a day whose
# daily pass already ran; then the weekly cadence resumes.
BARS_FULL_KEY = f"bars:full_at:{DEEP_START}"
FUNDAMENTALS_AS_OF_KEY = "fundamentals:as_of"
_FUNDAMENTALS_CONCURRENCY = 4


def today_ist(now: Optional[datetime] = None) -> date:
    return (now or datetime.now(timezone.utc)).astimezone(IST).date()


def ticker(symbol: str) -> str:
    return symbol if symbol.startswith("^") else f"{symbol}.NS"


async def ensure_indexes(db) -> None:
    await db[BARS].create_index([("symbol", 1), ("date", 1)], unique=True)


async def symbols(db) -> set[str]:
    from backend.instruments.indian_stocks import ALL_SCAN_STOCKS
    from backend.datalayer.prices import _bare, priority_symbols
    from backend.factor.data import universe
    from backend.forecast.members import ever

    saved = await db["user_prefs"].distinct("universe")
    # Past index members too (forecast/members.py), so the Picks study sees the stocks that left; delisted ones fetch nothing.
    return {_bare(s) for s in [*universe(), *ALL_SCAN_STOCKS, *saved, *ever()] if s} | await priority_symbols(db)


# --- store ---------------------------------------------------------------

def _download(tickers: list[str], period: str) -> dict[str, pd.DataFrame]:
    """ticker -> frame with lower-case ohlcv columns, from one batched call.
    `period` is a Yahoo period ("1mo") or a start date ("2009-01-01")."""
    if not tickers:
        return {}
    span = {"start": period} if "-" in period else {"period": period}
    raw = yf.download(
        tickers, **span, interval="1d", group_by="ticker",
        auto_adjust=True, threads=True, progress=False,
    )
    frames = {}
    for t in tickers:
        if isinstance(raw.columns, pd.MultiIndex):
            if t not in raw.columns.get_level_values(0):
                continue
            df = raw[t]
        elif len(tickers) == 1:
            df = raw
        else:
            continue
        df = df.rename(columns=str.lower).dropna(subset=["close"])
        if not df.empty:
            frames[t] = df
    return frames


def _candle_frame(candles) -> pd.DataFrame:
    return pd.DataFrame(
        [{"open": c.open, "high": c.high, "low": c.low, "close": c.close, "volume": c.volume} for c in candles],
        index=pd.to_datetime([c.timestamp.astimezone(IST).date() for c in candles]),
    )


async def _broker_session(db, redis):
    """(broker name, adapter) serving daily history from the admin's session, or (None, None):
    Upstox first (free), else Kite (needs Kite Connect's paid historical data)."""
    from backend.auth.broker_credentials import get_credential_store
    from backend.brokers.protocol import BrokerSessionState
    from backend.brokers.registry import get_broker_adapter

    admin = await db["users"].find_one({"role": "admin"}, {"id": 1})
    if admin is None or redis is None:
        return None, None
    for name in ("upstox", "kite"):
        adapter = await get_broker_adapter(name, admin["id"], get_credential_store(), redis)
        if await adapter.state() == BrokerSessionState.ACTIVE:
            return name, adapter
    return None, None


async def _broker_download(db, redis, tickers: list[str], period: str) -> dict[str, pd.DataFrame]:
    """ticker -> frame from the admin's broker session, one history call per
    stock. Empty when there is no session, or when the first call fails (a
    session that does not serve daily history, e.g. Kite without the paid
    add-on): Yahoo then takes the whole batch."""
    from backend.instruments.master import InstrumentMaster

    stocks = [t for t in tickers if not t.startswith("^")]
    name, adapter = await _broker_session(db, redis) if stocks else (None, None)
    if adapter is None:
        return {}
    master = InstrumentMaster(db)
    frames = {}
    for t in stocks:
        instrument = await master.get("NSE", t.removesuffix(".NS"))
        if instrument is None:
            continue
        try:
            candles = await adapter.history(instrument, "1d", period)
        except Exception as exc:
            logger.warning("bars: %s daily history failed for %s: %s", name, t, exc)
            if not frames:
                return {}
            continue
        if candles:
            frames[t] = _candle_frame(candles)
    return frames


async def write(db, symbol: str, df: pd.DataFrame, fixes: Optional[list[dict]] = None) -> int:
    """Replaces the symbol's bars over the frame's date range. Delete then
    insert, not bulk upserts: two round trips per symbol, and pymongo's
    UpdateOne doesn't run on the mongomock fake (see instruments/master.py).
    A reader landing between the two misses the symbol and falls back.
    `fixes` (`bar_checks.corrections`) re-apply known Yahoo artifacts; bars on an
    NSE weekday holiday (Yahoo keeps some, 2026-01-15) are dropped."""
    from backend.datalayer import bar_checks

    if fixes:
        df = bar_checks.apply(df, fixes)
    df = df[[not (d.weekday() < 5 and d.date() in HOLIDAYS) for d in df.index]]
    docs = [
        {
            "symbol": symbol, "date": index.strftime("%Y-%m-%d"),
            "open": float(row["open"]), "high": float(row["high"]), "low": float(row["low"]),
            "close": float(row["close"]), "volume": float(row.get("volume") or 0),
        }
        for index, row in df.iterrows()
    ]
    if docs:
        await db[BARS].delete_many({"symbol": symbol, "date": {"$gte": docs[0]["date"]}})
        await db[BARS].insert_many(docs, ordered=False)
    return len(docs)


async def read(
    db, symbols: Iterable[str], since: date, today: Optional[date] = None,
) -> dict[str, pd.DataFrame]:
    """symbol -> frame (DatetimeIndex of dates, ohlcv columns) from `since`.
    A symbol whose newest bar is older than STALE_DAYS is left out."""
    wanted = list(symbols)
    if not wanted:
        return {}
    rows: dict[str, list] = {}
    cursor = db[BARS].find(
        {"symbol": {"$in": wanted}, "date": {"$gte": since.isoformat()}}, {"_id": 0},
    # Index order: a global date sort over 17 years of bars is an in-memory sort that Atlas
    # refuses past 32 MB (picks.load failed on it). Only per-symbol date order is needed.
    ).sort([("symbol", 1), ("date", 1)])
    async for doc in cursor:
        rows.setdefault(doc.pop("symbol"), []).append(doc)
    cutoff = ((today or today_ist()) - timedelta(days=STALE_DAYS)).isoformat()
    frames = {}
    for symbol, docs in rows.items():
        if docs[-1]["date"] < cutoff:
            continue
        df = pd.DataFrame(docs)
        df.index = pd.to_datetime(df.pop("date"))
        frames[symbol] = df
    return frames


async def prev_closes(db, symbols: Iterable[str], day: date) -> dict[str, float]:
    """symbol -> its last stored close before `day` (the gap strategies'
    previous close: a live intraday feed only carries today's bars).
    Adjusted closes: a dividend shifts them a little, which a gap
    threshold of 1.5-2% absorbs."""
    wanted = list(symbols)
    if not wanted:
        return {}
    closes: dict[str, float] = {}
    cursor = db[BARS].find(
        {"symbol": {"$in": wanted}, "date": {"$lt": day.isoformat(), "$gte": (day - timedelta(days=10)).isoformat()}},
        {"_id": 0, "symbol": 1, "close": 1},
    ).sort([("symbol", 1), ("date", 1)])  # index order; the last close per symbol wins
    async for doc in cursor:
        closes[doc["symbol"]] = float(doc["close"])
    return closes


async def nifty_closes(db, since: date) -> list[tuple[date, float]]:
    frame = (await read(db, [NIFTY], since)).get(NIFTY)
    if frame is None:
        return []
    return [(index.date(), float(close)) for index, close in frame["close"].items()]


# --- ingest loops ----------------------------------------------------------

async def _check_against_nse(db, redis, today: date, session: date, full: bool) -> None:
    """`bar_checks.check` over the last 40 days (all since 2024-07 on a full pass), then the
    session's closes vs NSE into `bar_checks.LATEST` for data quality. Never fails the pass."""
    import json
    from backend.datalayer import bar_checks

    try:
        found = await bar_checks.check(db, bar_checks.FIRST_DAY if full else today - timedelta(days=40))
        if found["corrected"]:
            logger.warning("ingest bars: corrected from NSE: %s", found["corrected"])
        result = await bar_checks.latest(db, session)
        if result is not None:
            await redis.set(bar_checks.LATEST, json.dumps(result))
    except Exception as exc:
        logger.warning("ingest bars: NSE check failed: %s", exc)


def _due(as_of: Optional[str], now: datetime, full_at: Optional[str] = "") -> bool:
    if as_of is None:
        return True  # never filled: fill now, whatever the time
    local = now.astimezone(IST)
    if local.time() < AFTER_CLOSE:
        return False
    return as_of < local.date().isoformat() or full_at is None  # a new BARS_FULL_KEY: run again today


async def loop(db, redis, now: Optional[datetime] = None) -> None:
    now = now or datetime.now(timezone.utc)
    full_at = await redis.get(BARS_FULL_KEY)
    if not _due(await redis.get(BARS_AS_OF_KEY), now, full_at):
        return
    await ensure_indexes(db)
    today = today_ist(now)
    full = full_at is None or date.fromisoformat(full_at) <= today - FULL_EVERY
    known = set() if full else set(await db[BARS].distinct("symbol"))

    wanted = await symbols(db)
    batches = [  # (broker period, Yahoo period or start, tickers)
        ("5y", DEEP_START, [ticker(s) for s in sorted(wanted) if s not in known]),
        ("1mo", "1mo", [ticker(s) for s in sorted(wanted) if s in known]),
        *(("1mo", "1mo" if index in known else DEEP_START, [index]) for index in sorted(INDEXES)),
    ]
    # Upstox's daily history stops at yesterday until the next day, so a
    # broker frame without the latest session's bar is topped up from Yahoo
    # (2026-10-15: every stock's close was a day late). Holidays refetch too.
    # A deep batch takes Yahoo for every ticker, then lays a current broker
    # frame (about five years) over its recent part: `write` replaces from
    # the frame's first date on.
    session = last_trading_day(today)
    from backend.datalayer import bar_checks
    fixes = await bar_checks.corrections(db)
    written = stored = 0
    for broker_period, yahoo_period, all_tickers in batches:
        for i in range(0, len(all_tickers), CHUNK):
            tickers = all_tickers[i:i + CHUNK]
            broker = await _broker_download(db, redis, tickers, broker_period)
            broker = {t: df for t, df in broker.items() if df.index[-1].date() >= session}
            fetch = tickers if yahoo_period == DEEP_START else [t for t in tickers if t not in broker]
            yahoo = await asyncio.to_thread(_download, fetch, yahoo_period)
            for t in tickers:
                frames = [df for df in (yahoo.get(t), broker.get(t)) if df is not None]
                for df in frames:
                    written += await write(db, t.removesuffix(".NS"), df, fixes.get(t.removesuffix(".NS")))
                stored += bool(frames)
            if len(all_tickers) > CHUNK:
                logger.info("ingest bars: %s %d/%d ticker(s), %d bar(s) so far",
                            yahoo_period, i + len(tickers), len(all_tickers), written)
    if not stored:
        raise RuntimeError(f"bars: no data for any of {len(wanted)} symbol(s)")  # retry next pass
    await _check_against_nse(db, redis, today, session, full)
    await redis.set(BARS_AS_OF_KEY, today.isoformat())
    if full:
        await redis.set(BARS_FULL_KEY, today.isoformat())
    logger.info("ingest bars: %d symbol(s), %d bar(s)%s", stored, written, " (full)" if full else "")


async def fundamentals_loop(db, redis, now: Optional[datetime] = None) -> None:
    from backend.data.fundamentals.yfinance import YFinanceFundamentalsProvider

    now = now or datetime.now(timezone.utc)
    today = today_ist(now).isoformat()
    if await redis.get(FUNDAMENTALS_AS_OF_KEY) == today:
        return
    from backend.instruments.master import InstrumentMaster

    master = InstrumentMaster(db)
    provider = YFinanceFundamentalsProvider()
    semaphore = asyncio.Semaphore(_FUNDAMENTALS_CONCURRENCY)

    async def one(symbol: str) -> bool:
        async with semaphore:
            instrument = await master.get("NSE", symbol)
            snapshot = instrument and await provider.snapshot(instrument)
        if not snapshot:
            return False
        await db[FUNDAMENTALS].replace_one(
            {"_id": symbol}, {**snapshot.model_dump(), "as_of": now}, upsert=True,
        )
        return True

    wanted = await symbols(db)
    stored = sum(await asyncio.gather(*(one(s) for s in wanted)))
    if not stored:
        raise RuntimeError(f"fundamentals: none of {len(wanted)} symbol(s) fetched")
    await redis.set(FUNDAMENTALS_AS_OF_KEY, today)
    logger.info("ingest fundamentals: %d/%d symbol(s)", stored, len(wanted))
