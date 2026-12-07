"""Daily bars checked against NSE's own bhavcopy (reliability audit 2026-12-07, 1.1).

Yahoo, the deep source of `daily_bars`, sometimes applies a split or bonus from the wrong
day: TRENT's 2026-06-04 bonus from 2026-01-01 (a fake -33% day, every older close 1.5x too
high), CONCOR's 2025-07-04 bonus from 2025-01-01. And it never adjusts demergers.

- `check` (end of every `bars.loop` pass): every stored one-day move over JUMP since `since`
  is checked against NSE's closes on the same dates (`artifacts`). A move NSE does not show
  that holds from that day on is a misdated adjustment: a `bar_corrections` row scales every
  bar before that day so the store matches NSE, and the stored bars are fixed at once. A big
  move NSE agrees with is kept as `large_move` for review (a demerger, or a real crash); a
  single stale bar is kept as `bad_bar`. It also compares the latest session's
  closes with NSE (`latest`) for the data-quality check.
- `bars.write` re-applies corrections to every frame that still shows the raw jump, so the
  weekly full re-download from Yahoo cannot bring an artifact back, and a Yahoo fix is not
  corrected twice.
- `python -m backend.datalayer.bar_checks demerger SYMBOL YYYY-MM-DD` records a demerger
  from NSE's own prices: bars before the ex-date scale by ex-date open / previous close.

ponytail: bhavcopy UDiFF starts 2024-07-08; older history is unchecked. One file per
candidate day and the two sessions before it, fetched on demand.
"""

import io
import csv
import logging
import sys
import zipfile
from datetime import date, datetime, timezone
from typing import Optional

import httpx
import pandas as pd

logger = logging.getLogger(__name__)

URL = "https://nsearchives.nseindia.com/content/cm/BhavCopy_NSE_CM_0_0_0_{:%Y%m%d}_F_0000.csv.zip"
FIRST_DAY = date(2024, 7, 8)  # first UDiFF bhavcopy
CORRECTIONS = "bar_corrections"
LATEST = "bars:nse_check"  # Redis: JSON of the last latest-session comparison
JUMP = 0.15        # a stored one-day move this big is checked against NSE
DISAGREE = 0.05    # store and NSE returns further apart than this: the store is wrong
LATEST_TOLERANCE = 0.01
RAW_MATCH = 0.02   # a frame "still shows the raw jump" within this of the recorded store move
_cache: dict[date, Optional[dict]] = {}


def parse(blob: bytes) -> dict[str, dict]:
    """Bhavcopy zip -> {symbol: {open, high, low, close, prev, volume}} for EQ and BE series."""
    with zipfile.ZipFile(io.BytesIO(blob)) as z:
        text = z.read(z.namelist()[0]).decode()
    out = {}
    for r in csv.DictReader(io.StringIO(text)):
        if r.get("SctySrs") in ("EQ", "BE"):
            out[r["TckrSymb"]] = {"open": float(r["OpnPric"]), "high": float(r["HghPric"]), "low": float(r["LwPric"]),
                                  "close": float(r["ClsPric"]), "prev": float(r["PrvsClsgPric"]),
                                  "volume": float(r["TtlTradgVol"] or 0)}
    return out


async def fetch(day: date) -> Optional[dict]:
    """NSE's file for `day`, or None when there was no session (404)."""
    if day in _cache:
        return _cache[day]
    async with httpx.AsyncClient(timeout=30, headers={"User-Agent": "Mozilla/5.0"}) as client:
        r = await client.get(URL.format(day))
    if r.status_code == 404:
        _cache[day] = None
        return None
    r.raise_for_status()
    _cache[day] = parse(r.content)
    return _cache[day]


def artifacts(moves: list[tuple], nse: dict[str, Optional[dict]]) -> list[dict]:
    """Pure. `moves` = (symbol, day, store return, [(date, store close)] for the two sessions
    before `day` and `day`); `nse` = date -> parsed file (None: no session).

    Each store close is divided by NSE's close on the same date (r2, r1, r0). The store
    agrees with NSE over the move (r0 ~ r1), or NSE's raw close moved over JUMP as well (a
    split the store already adjusts, ADANIPOWER 2025-09-22): `large_move`, kept for review. The ratio steps
    at `day` and holds before it (r1 ~ r2): a misdated adjustment, factor r0/r1. Neither:
    the store's previous bar alone is off (`bad_bar`, the stale 2025-03-18), not corrected.
    Same-date closes, not NSE's previous-close field: the store can miss a session (Sunday
    budget session 2026-02-01) and still be right."""
    out = []
    for symbol, day, sret, window in moves:
        rows = [(nse.get(d) or {}).get(symbol) for d, _ in window]
        if len(window) < 3 or not all(r and r["close"] for r in rows):
            continue
        r2, r1, r0 = (c / r["close"] for (_, c), r in zip(window, rows))
        nret = rows[2]["close"] / rows[1]["close"] - 1
        doc = {"_id": f"{symbol}:{day}", "symbol": symbol, "before": day,
               "store_ret": round(sret, 6), "nse_ret": round(nret, 6)}
        # NSE's raw close moved over JUMP too: a split the store already adjusts, or a real move.
        if abs(r0 / r1 - 1) <= DISAGREE or abs(nret) > JUMP:
            out.append({**doc, "kind": "large_move", "factor": None})
        elif abs(r1 / r2 - 1) <= DISAGREE:
            out.append({**doc, "kind": "misdated_adjustment", "factor": r0 / r1})
        else:
            out.append({**doc, "kind": "bad_bar", "bar": window[1][0], "factor": None})
    return out


def apply(df: pd.DataFrame, fixes: list[dict]) -> pd.DataFrame:
    """Scales a raw frame's bars before each correction's day, only while the frame still shows
    the raw move there (so a source that fixed itself is not corrected twice)."""
    out = df.astype({c: float for c in ("open", "high", "low", "close", "volume") if c in df})
    for fix in sorted(fixes, key=lambda f: f["before"], reverse=True):
        if not fix.get("factor"):
            continue
        day = pd.Timestamp(fix["before"])
        if day not in out.index:
            continue
        pos = out.index.get_loc(day)
        if pos == 0:
            continue
        raw = out["close"].iat[pos] / out["close"].iat[pos - 1] - 1
        if abs(raw - fix["store_ret"]) > RAW_MATCH:
            continue
        before = out.index < day
        for col in ("open", "high", "low", "close"):
            out.loc[before, col] = out.loc[before, col] * fix["factor"]
        if "volume" in out:
            out.loc[before, "volume"] = out.loc[before, "volume"] / fix["factor"]
    return out


async def corrections(db) -> dict[str, list[dict]]:
    by_symbol: dict[str, list[dict]] = {}
    async for fix in db[CORRECTIONS].find({"factor": {"$ne": None}}):
        by_symbol.setdefault(fix["symbol"], []).append(fix)
    return by_symbol


async def _scale_stored(db, symbol: str, before: str, factor: float) -> None:
    from backend.datalayer.bars import BARS

    async for bar in db[BARS].find({"symbol": symbol, "date": {"$lt": before}}, {"_id": 1, "open": 1, "high": 1,
                                                                                "low": 1, "close": 1, "volume": 1}):
        await db[BARS].update_one({"_id": bar["_id"]}, {"$set": {
            **{c: bar[c] * factor for c in ("open", "high", "low", "close")},
            "volume": (bar.get("volume") or 0) / factor}})


async def _moves(db, since: date) -> list[tuple]:
    from backend.datalayer.bars import BARS

    out, last = [], {}
    cursor = db[BARS].find({"date": {"$gte": since.isoformat()}, "symbol": {"$not": {"$regex": r"^\^"}}},
                           {"_id": 0, "symbol": 1, "date": 1, "close": 1}).sort([("symbol", 1), ("date", 1)])
    async for b in cursor:
        window = last.setdefault(b["symbol"], [])
        if len(window) == 2 and window[1][1] and b["date"] >= FIRST_DAY.isoformat():
            ret = b["close"] / window[1][1] - 1
            if abs(ret) > JUMP:
                out.append((b["symbol"], b["date"], ret, [*window, (b["date"], b["close"])]))
        window.append((b["date"], b["close"]))
        del window[:-2]
    return out


async def check(db, since: date, now: Optional[datetime] = None) -> dict:
    """See the module docstring. Returns {corrected: [...], large_moves: n}."""
    now = now or datetime.now(timezone.utc)
    moves = await _moves(db, max(since, FIRST_DAY))
    known = {d["_id"] async for d in db[CORRECTIONS].find({}, {"_id": 1})}
    moves = [m for m in moves if f"{m[0]}:{m[1]}" not in known]
    nse = {}
    for day in sorted({d for m in moves for d, _ in m[3]}):
        try:
            nse[day] = await fetch(date.fromisoformat(day))
        except Exception as exc:  # NSE down: those moves wait for the next pass
            logger.warning("bar check: bhavcopy %s not read: %s", day, exc)
    corrected, found = [], artifacts(moves, nse)
    for doc in found:
        await db[CORRECTIONS].replace_one({"_id": doc["_id"]}, {**doc, "found_at": now}, upsert=True)
        if doc["factor"]:
            await _scale_stored(db, doc["symbol"], doc["before"], doc["factor"])
            corrected.append(doc["_id"])
            logger.warning("bar check: %s %s store %.1f%% vs NSE %.1f%%: bars before scaled by %.4f",
                           doc["symbol"], doc["before"], doc["store_ret"] * 100, doc["nse_ret"] * 100, doc["factor"])
    return {"corrected": corrected, "large_moves": sum(1 for d in found if not d["factor"])}


async def latest(db, day: date) -> Optional[dict]:
    """The stored closes of `day` vs NSE's: {day, compared, mismatched: [(symbol, store, nse)]}."""
    from backend.datalayer.bars import BARS

    nse = await fetch(day)
    if not nse:
        return None
    mismatched, n = [], 0
    async for b in db[BARS].find({"date": day.isoformat()}, {"_id": 0, "symbol": 1, "close": 1}):
        row = nse.get(b["symbol"])
        if not row:
            continue
        n += 1
        if abs(b["close"] / row["close"] - 1) > LATEST_TOLERANCE:
            mismatched.append((b["symbol"], round(b["close"], 2), row["close"]))
    return {"day": day.isoformat(), "compared": n, "mismatched": mismatched}


async def record_demerger(db, symbol: str, day: date) -> dict:
    """Bars before `day` scale by NSE's ex-date open / previous close (the spun-off part)."""
    row = (await fetch(day) or {}).get(symbol)
    if not row:
        raise ValueError(f"NSE has no {symbol} row on {day}")
    factor = row["open"] / row["prev"]
    doc = {"_id": f"{symbol}:{day.isoformat()}", "symbol": symbol, "before": day.isoformat(), "kind": "demerger",
           "factor": factor, "nse_ret": row["close"] / row["prev"] - 1, "store_ret": row["close"] / row["prev"] - 1,
           "found_at": datetime.now(timezone.utc)}
    await db[CORRECTIONS].replace_one({"_id": doc["_id"]}, doc, upsert=True)
    await _scale_stored(db, symbol, doc["before"], factor)
    return doc


async def _main(argv: list[str]) -> None:
    from backend.database import db

    await db.connect_to_database()
    if argv[:1] == ["demerger"] and len(argv) == 3:
        print(await record_demerger(db.db, argv[1], date.fromisoformat(argv[2])))
    elif argv[:1] == ["check"]:
        print(await check(db.db, date.fromisoformat(argv[1]) if len(argv) > 1 else FIRST_DAY))
    else:
        print("usage: python -m backend.datalayer.bar_checks check [SINCE] | demerger SYMBOL YYYY-MM-DD")


if __name__ == "__main__":
    import asyncio

    asyncio.run(_main(sys.argv[1:]))
