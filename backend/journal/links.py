"""Which journal round trip a live ledger trade is. The ledger keeps no broker
ids on a trade, so follow the chain from its opening fill:
`paper_fills` (same user, symbol, timestamp) -> `live_orders.broker_order_id`
-> `journal_trades.order_id` -> the round trip holding that journal fill.
Read-only; a trade with no link in the chain gets None."""

from backend.journal.roundtrips import build_round_trips
from backend.journal.store import JournalStore


async def attach_round_trip_ids(db, ledger_user: str, trades: list[dict]) -> None:
    """Adds `round_trip_id` (or None) to every trade dict in place."""
    user_id = ledger_user.split(":")[0]
    live = [t for t in trades if t.get("venue") == "live" and t.get("entry_at")]
    for t in trades:
        t["round_trip_id"] = None
    if not live:
        return
    store = JournalStore(db)
    trip_of: dict[str, str] = {}
    for trip in build_round_trips(await store.list_trades(user_id)):
        for tid in trip["trade_ids"]:
            trip_of[tid] = trip["id"]
    # ponytail: three small lookups per live trade (<= the 1000-row limit); batch with $in if it gets slow
    for t in live:
        fill = await db["paper_fills"].find_one(
            {"user_id": ledger_user, "venue": "live", "symbol": t["symbol"], "timestamp": t["entry_at"]})
        order = fill and await db["live_orders"].find_one({"_id": fill["order_id"], "user_id": user_id})
        if not order or not order.get("broker_order_id"):
            continue
        row = await store.trades.find_one({"user_id": user_id, "order_id": order["broker_order_id"]}, {"_id": 1})
        t["round_trip_id"] = trip_of.get(row["_id"]) if row else None
