"""Trade journal: broker trade books normalized, grouped into round trips,
stored idempotently, and Console CSV history imported."""

from datetime import datetime, timezone
from unittest.mock import AsyncMock, MagicMock, patch

import httpx
import pytest
from mongomock_motor import AsyncMongoMockClient

from backend.brokers.angel_one import AngelOneAdapter
from backend.brokers.kite_orders import KiteOrderClient
from backend.brokers.trades import parse_ist
from backend.core.models import BrokerTrade, Side
from backend.journal.console_csv import parse_console_tradebook
from backend.journal.roundtrips import build_round_trips, daily_pnl
from backend.journal.store import JournalStore


def _utc(h, m=0, day=1):
    """IST h:m on 2026-09-<day>, as UTC."""
    return parse_ist(datetime(2026, 9, day, h, m))


def _t(tid, side, qty, price, when, symbol="RELIANCE"):
    return {"_id": f"u:kite:{tid}", "broker": "kite", "exchange": "NSE", "symbol": symbol,
            "side": side, "quantity": qty, "price": price, "traded_at": when}


def _redis(token="tok"):
    redis = MagicMock()
    redis.get = AsyncMock(return_value=token)
    return redis


# -- timestamps -------------------------------------------------------------

def test_parse_ist_formats_all_land_on_the_same_utc_instant():
    expected = datetime(2026, 9, 1, 4, 0, tzinfo=timezone.utc)  # 09:30 IST
    assert parse_ist("2026-09-01 09:30:00") == expected
    assert parse_ist("01-Sep-2026 09:30:00") == expected
    assert parse_ist("2026-09-01T09:30:00") == expected
    assert parse_ist(datetime(2026, 9, 1, 9, 30)) == expected
    assert parse_ist("09:30:00", on_day=datetime(2026, 9, 1).date()) == expected
    with pytest.raises(ValueError):
        parse_ist("yesterday")


# -- round trips ------------------------------------------------------------

def test_long_round_trip_with_scaled_exit():
    trips = build_round_trips([
        _t(1, "BUY", 10, 100.0, _utc(9, 20)),
        _t(2, "SELL", 4, 110.0, _utc(10)),
        _t(3, "SELL", 6, 105.0, _utc(11)),
    ])
    assert len(trips) == 1
    trip = trips[0]
    assert trip["direction"] == "LONG"
    assert trip["quantity"] == 10
    assert trip["pnl"] == 4 * 10 + 6 * 5  # 70
    assert trip["exit_price"] == pytest.approx(107.0)
    assert trip["day"] == "2026-09-01"
    assert trip["trade_ids"] == ["u:kite:1", "u:kite:2", "u:kite:3"]


def test_short_round_trip_profits_when_price_falls():
    trips = build_round_trips([_t(1, "SELL", 5, 200.0, _utc(9, 20)), _t(2, "BUY", 5, 190.0, _utc(9, 40))])
    assert trips[0]["direction"] == "SHORT"
    assert trips[0]["pnl"] == 50.0


def test_fill_crossing_zero_closes_one_trip_and_opens_the_opposite():
    trips = build_round_trips([
        _t(1, "BUY", 10, 100.0, _utc(9, 20)),
        _t(2, "SELL", 15, 90.0, _utc(10)),
        _t(3, "BUY", 5, 80.0, _utc(11)),
    ])
    assert [(t["direction"], t["pnl"]) for t in trips] == [("LONG", -100.0), ("SHORT", 50.0)]


def test_unclosed_position_is_an_open_trip_without_pnl():
    trips = build_round_trips([_t(1, "BUY", 10, 100.0, _utc(9, 20)), _t(2, "SELL", 3, 101.0, _utc(10))])
    assert trips[0]["closed_at"] is None
    assert trips[0]["pnl"] is None
    assert daily_pnl(trips) == []


def test_symbols_are_matched_independently_and_calendar_groups_by_ist_day():
    trips = build_round_trips([
        _t(1, "BUY", 1, 100.0, _utc(9, 20), "TCS"),
        _t(2, "BUY", 1, 50.0, _utc(9, 21), "INFY"),
        _t(3, "SELL", 1, 90.0, _utc(10), "TCS"),
        _t(4, "SELL", 1, 60.0, _utc(10), "INFY"),
        _t(5, "BUY", 1, 100.0, _utc(9, 20, day=2), "TCS"),
        _t(6, "SELL", 1, 130.0, _utc(15, 20, day=2), "TCS"),
    ])
    assert daily_pnl(trips) == [
        {"day": "2026-09-01", "pnl": 0.0, "trips": 2, "wins": 1},
        {"day": "2026-09-02", "pnl": 30.0, "trips": 1, "wins": 1},
    ]


# -- store ------------------------------------------------------------------

def _bt(tid, side=Side.BUY):
    return BrokerTrade(trade_id=tid, symbol="RELIANCE", side=side, quantity=1, price=100.0,
                       traded_at=_utc(9, 30))


async def test_store_is_idempotent_and_scoped_per_user():
    store = JournalStore(AsyncMongoMockClient()["test_db"])
    assert await store.add_trades("alice", "kite", [_bt("1"), _bt("2", Side.SELL)], source="sync") == 2
    assert await store.add_trades("alice", "kite", [_bt("1"), _bt("3")], source="sync") == 1
    assert await store.add_trades("bob", "kite", [_bt("1")], source="sync") == 1

    alice = await store.list_trades("alice")
    assert len(alice) == 3
    assert {t["side"] for t in alice} == {"BUY", "SELL"}
    assert alice[0]["traded_at"].tzinfo is not None
    assert build_round_trips(alice)[0]["pnl"] == 0.0


async def test_notes_are_per_user():
    store = JournalStore(AsyncMongoMockClient()["test_db"])
    await store.set_note("alice", "alice:kite:1", "chased the open", ["fomo"])
    assert await store.notes_for("alice") == {"alice:kite:1": {"note": "chased the open", "tags": ["fomo"]}}
    assert await store.notes_for("bob") == {}


# -- Console CSV ------------------------------------------------------------

_CSV = """symbol,isin,trade_date,exchange,segment,series,trade_type,auction,quantity,price,trade_id,order_id,order_execution_time
RELIANCE,INE002A01018,2024-04-01,NSE,EQ,EQ,buy,false,10.000000,2950.500000,55001,1100000001,2024-04-01T09:15:23
RELIANCE,INE002A01018,2024-04-01,NSE,EQ,EQ,sell,false,10.000000,2960.000000,55002,1100000002,2024-04-01T14:02:10
BROKEN,,2024-04-01,NSE,EQ,EQ,hold,false,x,1,55003,1,2024-04-01T14:02:10
"""


def test_console_csv_parses_rows_and_skips_bad_ones():
    trades, skipped = parse_console_tradebook("﻿" + _CSV)
    assert skipped == 1
    assert [(t.trade_id, t.side, t.quantity) for t in trades] == [("55001", Side.BUY, 10), ("55002", Side.SELL, 10)]
    assert trades[0].traded_at == datetime(2024, 4, 1, 3, 45, 23, tzinfo=timezone.utc)


def test_console_csv_rejects_a_different_file():
    with pytest.raises(ValueError, match="missing columns"):
        parse_console_tradebook("date,amount\n2024-01-01,5\n")


# -- adapters ---------------------------------------------------------------

async def test_kite_get_trades_maps_the_sdk_rows():
    kite = MagicMock()
    kite.trades.return_value = [{
        "trade_id": "10000000", "order_id": "200000", "exchange": "NSE", "tradingsymbol": "SBIN",
        "transaction_type": "SELL", "quantity": 5, "average_price": 800.5,
        "fill_timestamp": datetime(2026, 9, 1, 10, 0), "exchange_timestamp": datetime(2026, 9, 1, 10, 0),
    }]
    client = KiteOrderClient(kite_client_factory=lambda: kite)
    with patch("backend.brokers.kite_orders.asyncio.to_thread", new=AsyncMock(side_effect=lambda fn: fn())):
        trades = await client.get_trades()
    assert trades[0].side == Side.SELL
    assert trades[0].traded_at == _utc(10)


async def test_angel_one_get_trades_dates_bare_fill_time_today(monkeypatch):
    adapter = AngelOneAdapter(api_key="k", api_secret=None, redis=_redis(), user_id="alice")

    async def fake_get(self, url, **kwargs):
        assert url.endswith("/order/v1/getTradeBook")
        return httpx.Response(200, json={"status": True, "data": [{
            "tradingsymbol": "SBIN-EQ", "exchange": "NSE", "transactiontype": "BUY", "fillsize": "3",
            "fillprice": "801.2", "orderid": "o9", "fillid": "f9", "filltime": "13:27:53",
        }]}, request=httpx.Request("GET", url))

    monkeypatch.setattr(httpx.AsyncClient, "get", fake_get)
    monkeypatch.setattr("backend.brokers.angel_one.today_ist", lambda: datetime(2026, 9, 1).date())
    trades = await adapter.get_trades()
    assert trades[0].symbol == "SBIN"
    assert trades[0].quantity == 3
    assert trades[0].traded_at == parse_ist(datetime(2026, 9, 1, 13, 27, 53))


async def test_connected_brokers_lists_only_active_sessions(monkeypatch):
    from backend.brokers.protocol import BrokerSessionState
    from backend.journal import sync

    class _A:
        def __init__(self, state):
            self._state = state

        async def state(self):
            return self._state

    states = {"kite": BrokerSessionState.NEEDS_LOGIN, "upstox": BrokerSessionState.ACTIVE,
              "angel_one": BrokerSessionState.UNCONFIGURED}
    monkeypatch.setattr(sync, "get_broker_adapter", AsyncMock(side_effect=lambda b, *a: _A(states[b])))
    assert await sync.connected_brokers(None, None, "alice") == ["upstox"]


def _hist(tid, side, qty, price, when):
    return BrokerTrade(trade_id=tid, order_id="", symbol="INFY", exchange="NSE", side=side,
                       quantity=qty, price=price, traded_at=when)


async def test_upstox_history_import_is_idempotent_and_skips_days_already_synced(monkeypatch):
    from datetime import date
    from backend.brokers.protocol import BrokerSessionState
    from backend.journal import sync

    db = AsyncMongoMockClient()["test_db"]
    store = JournalStore(db)
    # Aug 14 was synced live already, with its own trade ids.
    await store.add_trades("alice", "upstox", [_hist("live1", Side.BUY, 5, 100, datetime(2026, 8, 14, 5, tzinfo=timezone.utc))], source="sync")

    history = [
        _hist("h1", Side.BUY, 5, 100, datetime(2026, 8, 14, 3, 45, tzinfo=timezone.utc)),
        _hist("h2", Side.BUY, 5, 100, datetime(2026, 8, 20, 3, 45, tzinfo=timezone.utc)),
    ]

    class _Upstox:
        async def state(self):
            return BrokerSessionState.ACTIVE

        async def get_trade_history(self, start, end):
            return [t for t in history if start <= t.traded_at.date() <= end]

    monkeypatch.setattr(sync, "get_broker_adapter", AsyncMock(return_value=_Upstox()))
    first = await sync.import_upstox_history(db, None, None, "alice", date(2026, 8, 1), date(2026, 8, 31))
    second = await sync.import_upstox_history(db, None, None, "alice", date(2026, 8, 1), date(2026, 8, 31))
    assert (first["imported"], first["skipped_synced_days"]) == (1, 1)
    assert second["imported"] == 0
    assert {t["trade_id"] for t in await store.list_trades("alice")} == {"live1", "h2"}


async def test_upstox_import_failure_does_not_leak_the_exception_text(monkeypatch):
    from fastapi import HTTPException
    from backend.routers import journal as journal_router

    async def boom(*args, **kwargs):
        raise RuntimeError("https://api.upstox.com/v2?token=SECRET")

    monkeypatch.setattr(journal_router, "import_upstox_history", boom)
    with pytest.raises(HTTPException) as err:
        await journal_router.import_upstox(journal_router.HistoryRequest(), MagicMock(id="alice"), None)
    assert err.value.status_code == 502 and "SECRET" not in err.value.detail


def test_tied_synthesized_stamps_put_the_buy_first_but_real_fills_keep_their_order():
    """History/CSV fills all carry 09:15: a same-day sell must not open a SHORT; a synced short stays one."""
    when = _utc(9, 15)
    hist = [dict(_t(1, "SELL", 5, 110.0, when), source="upstox_history"),
            dict(_t(2, "BUY", 5, 100.0, when), source="upstox_history")]
    trips = build_round_trips(hist)
    assert [(t["direction"], t["pnl"]) for t in trips] == [("LONG", 50.0)]
    live = [dict(_t(1, "SELL", 5, 200.0, when), source="sync"), dict(_t(2, "BUY", 5, 190.0, when), source="sync")]
    assert build_round_trips(live)[0]["direction"] == "SHORT"


class _DictRedis:
    def __init__(self, **kv):
        self.kv = dict(kv)

    async def get(self, key):
        return self.kv.get(key)

    async def set(self, key, value, **_):
        self.kv[key] = value


async def test_sync_after_a_logged_out_day_imports_the_missed_days_from_history(monkeypatch):
    # Prod 2026-12-03: Upstox was logged out at the 16:00 sync, so that day's buys
    # (BIOCON, MEESHO, ...) never reached the journal.
    from datetime import date
    from backend.brokers.protocol import BrokerSessionState
    from backend.journal import sync as journal_sync

    missed = BrokerTrade(trade_id="h1", symbol="BIOCON", side=Side.BUY, quantity=26, price=375.3,
                         traded_at=datetime(2026, 12, 3, 4, 0, tzinfo=timezone.utc))
    adapter = MagicMock()
    adapter.state = AsyncMock(return_value=BrokerSessionState.ACTIVE)
    adapter.get_trades = AsyncMock(return_value=[])
    adapter.get_trade_history = AsyncMock(return_value=[missed])
    monkeypatch.setattr(journal_sync, "BROKERS", {"upstox": None})
    monkeypatch.setattr(journal_sync, "get_broker_adapter", AsyncMock(return_value=adapter))
    redis = _DictRedis(**{"journal:synced:alice:upstox": "2026-12-02"})
    db = AsyncMongoMockClient()["test_db"]

    await journal_sync.sync_user_trades(db, redis, None, "alice", today=date(2026, 12, 4))

    assert adapter.get_trade_history.await_args.args == (date(2026, 12, 2), date(2026, 12, 3))
    assert [t["symbol"] for t in await JournalStore(db).list_trades("alice")] == ["BIOCON"]
    assert redis.kv["journal:synced:alice:upstox"] == "2026-12-04"

    # Next sync the same day: no gap, no history call.
    adapter.get_trade_history.reset_mock()
    await journal_sync.sync_user_trades(db, redis, None, "alice", today=date(2026, 12, 4))
    adapter.get_trade_history.assert_not_awaited()
