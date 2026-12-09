"""/trading/* -- read-only ledger queries: the AI account's paper book and the
app-placed orders on the user's own account (venue=live), plus today's
kill-switch state. Every route is scoped to the authenticated user.

The paper strategy engine that used to start and stop runs here was deleted on
2026-12-07 (docs/audits/2026-12-07-reliability-audit.md).
"""

from datetime import datetime, timedelta, timezone
from typing import Literal, Optional

from fastapi import APIRouter, Depends, HTTPException, Query

from backend.auth.dependency import get_current_user
from backend.auth.models import User
from backend.core.models import Venue
from backend.database import db
from backend.engine.persistence import LedgerStore, mine_book
from backend.journal.links import attach_round_trip_ids
from backend.engine.portfolio import Portfolio
from backend.engine.session import IST
from backend.marks import mark_prices
from backend.risk.kill_switch import KillSwitchStore
from backend.ws.publish import publisher_for

router = APIRouter(prefix="/trading", tags=["Trading"])


def get_ledger_store(venue: Optional[Venue] = None, user: User = Depends(get_current_user)) -> LedgerStore:
    """venue=live reads the user's own account's book of app-placed orders;
    otherwise the AI account's paper book."""
    return LedgerStore(db.db, user_id=mine_book(user.id) if venue == "live" else user.id,
                       on_change=publisher_for(user.id))


@router.get("/positions")
async def get_positions(venue: Optional[Venue] = None, ledger: LedgerStore = Depends(get_ledger_store)):
    """The stored unrealized_pnl is always 0 -- the engine loop never marks a
    position to market -- so this route marks it here, at read time, with a
    best-effort live quote per symbol."""
    positions = await ledger.get_open_positions(venue=venue)
    quotes = await mark_prices(db.db, positions.keys())
    portfolio = Portfolio()
    portfolio.positions = positions
    portfolio.equity(quotes)
    return {symbol: position.model_dump() for symbol, position in positions.items()}


@router.get("/kill-switch")
async def get_kill_switch(user: User = Depends(get_current_user)):
    """Today's (IST calendar date) daily-loss kill-switch state for this
    user. Never re-arms itself -- a tripped switch stays tripped until
    tomorrow's date rolls over."""
    trading_day = datetime.now(IST).date()
    trip = await KillSwitchStore(db.db).is_tripped(user.id, trading_day)
    if trip is None:
        return {"tripped": False}
    return {
        "tripped": True,
        "reason": trip["reason"],
        "equity": trip["equity"],
        "tripped_at": trip["tripped_at"],
    }


@router.get("/fills")
async def get_fills(
    symbol: Optional[str] = None,
    since: Optional[datetime] = None,
    venue: Optional[Venue] = None,
    ledger: LedgerStore = Depends(get_ledger_store),
):
    fills = await ledger.get_fills(symbol=symbol, since=since, venue=venue)
    return [fill.model_dump(mode="json") for fill in fills]


@router.get("/trades")
async def get_trades(
    status: Optional[Literal["OPEN", "CLOSED"]] = None,
    limit: int = Query(200, ge=1, le=1000),
    venue: Optional[Venue] = None,
    mode: Optional[Literal["INTRADAY", "LONGTERM"]] = None,
    strategy: Optional[str] = None,
    ledger: LedgerStore = Depends(get_ledger_store),
):
    """Round trips, not executions: `status=OPEN` is what the Active tab
    shows, `CLOSED` the Completed one. `venue` picks the paper or live book;
    omitted, both. `mode` narrows to the intraday or long-term engine;
    `strategy` to one strategy's trades. Each row carries `round_trip_id`, the journal
    round trip it is (live trades only; None when no broker fill links to it)."""
    rows = await ledger.get_trades(status=status, limit=limit, venue=venue, mode=mode, strategy=strategy)
    await attach_round_trip_ids(ledger.trades.database, ledger.user_id, rows)
    return rows


@router.get("/trades/{trade_id}")
async def get_trade(trade_id: str, ledger: LedgerStore = Depends(get_ledger_store)):
    trade = await ledger.get_trade(trade_id)
    if trade is None:
        raise HTTPException(status_code=404, detail="Trade not found")
    side, symbol = trade.get("side"), trade.get("symbol")
    if trade.get("status") == "OPEN" and not trade.get("exit_at"):
        mark = (await mark_prices(db.db, [symbol])).get(symbol)
        if mark is not None:
            sign = 1 if side == "BUY" else -1
            trade["mark"] = mark
            trade["unrealized"] = round(
                (mark - trade["entry_price"]) * trade["quantity"] * sign - (trade.get("costs") or 0), 2)
    elif trade.get("exit_at") and not trade.get("exit_reason"):
        exit_at = trade["exit_at"]
        if exit_at.tzinfo is None:
            exit_at = exit_at.replace(tzinfo=timezone.utc)
        near = timedelta(minutes=2)
        row = await ledger.trades.database["autopilot_log"].find_one({
            "user_id": trade["user_id"].split(":")[0], "status": "FILLED", "symbol": symbol,
            "strategy": trade.get("strategy"), "side": "SELL" if side == "BUY" else "BUY",
            "at": {"$gte": exit_at - near, "$lte": exit_at + near}})
        if row and row.get("reason"):
            trade["exit_reason"] = row["reason"]
    return trade
