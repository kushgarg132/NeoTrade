"""backend/routers/trading.py: GET /trading/positions, /trading/fills and /trading/trades,
route-level via FastAPI TestClient against a seeded LedgerStore (mongomock_motor).
"""

import asyncio
from datetime import datetime, timedelta, timezone

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from mongomock_motor import AsyncMongoMockClient

from backend.auth.models import User
from backend.core.models import Fill, Position, Side
from backend.engine.persistence import LedgerStore
from backend.instruments.master import InstrumentMaster
from backend.instruments.models import Instrument
from backend.routers import market_data, trading

_USER = User(
    id="u1", google_sub="sub-1", email="u1@example.com", name="U One",
    picture=None, created_at=datetime(2024, 1, 1, tzinfo=timezone.utc),
)


@pytest.fixture
def ledger():
    client = AsyncMongoMockClient()
    return LedgerStore(client["test_db"], user_id="u1")


@pytest.fixture
def client(ledger, monkeypatch):
    async def no_quotes(db, symbols):
        return {}

    monkeypatch.setattr(trading, "mark_prices", no_quotes)

    app = FastAPI()
    app.include_router(trading.router, prefix="/api/v1")
    app.dependency_overrides[trading.get_ledger_store] = lambda: ledger
    return TestClient(app)


def test_get_positions_returns_open_positions(client, ledger):
    asyncio.run(ledger.snapshot_positions({
        "RELIANCE": Position(symbol="RELIANCE", quantity=10.0, avg_price=2500.0),
        "TCS": Position(symbol="TCS", quantity=0.0, avg_price=0.0),
    }))

    resp = client.get("/api/v1/trading/positions")
    assert resp.status_code == 200
    body = resp.json()
    assert set(body.keys()) == {"RELIANCE"}
    assert body["RELIANCE"]["quantity"] == 10.0


def _seed_trades(ledger, *rows):
    base = {"symbol": "SBIN", "status": "CLOSED", "entry_at": datetime(2026, 10, 1, tzinfo=timezone.utc),
            "quantity": 1, "entry_price": 1, "venue": "paper"}
    asyncio.run(ledger.trades.insert_many([{**base, **r} for r in rows]))


def test_trades_filter_by_strategy(client, ledger):
    _seed_trades(ledger,
                 {"user_id": "u1", "id": "t1", "strategy": "picks:pullback"},
                 {"user_id": "u1", "id": "t2", "strategy": "gap_and_go"})
    resp = client.get("/api/v1/trading/trades", params={"strategy": "picks:pullback"})
    assert [t["id"] for t in resp.json()] == ["t1"]


def test_trade_by_id_returns_the_users_trade(client, ledger):
    _seed_trades(ledger, {"user_id": "u1", "id": "t1", "strategy": "gap_and_go"})
    resp = client.get("/api/v1/trading/trades/t1")
    assert resp.status_code == 200
    assert resp.json()["id"] == "t1"


def test_trade_by_id_of_another_user_is_404(client, ledger):
    _seed_trades(ledger, {"user_id": "u2", "id": "t9", "strategy": "gap_and_go"})
    resp = client.get("/api/v1/trading/trades/t9")
    assert resp.status_code == 404
    assert resp.json()["detail"] == "Trade not found"


def test_trade_by_unknown_id_is_404(client):
    assert client.get("/api/v1/trading/trades/nope").status_code == 404


def test_open_trade_by_id_has_no_exit(client, ledger):
    _seed_trades(ledger, {"user_id": "u1", "id": "t3", "status": "OPEN", "strategy": "gap_and_go"})
    resp = client.get("/api/v1/trading/trades/t3")
    assert resp.status_code == 200
    assert resp.json().get("exit_at") is None


EXIT = datetime(2026, 11, 23, 3, 50, 15, tzinfo=timezone.utc)


def _log(ledger, **row):
    base = {"user_id": "u1", "status": "FILLED", "symbol": "SBIN", "side": "SELL", "strategy": "rotation",
            "at": EXIT, "reason": "Dropped out of the top ranks."}
    asyncio.run(ledger.trades.database["autopilot_log"].insert_one({**base, **row}))


def test_closed_trade_gets_its_exit_reason_from_the_autopilot_log(client, ledger):
    _seed_trades(ledger, {"user_id": "u1", "id": "c1", "strategy": "rotation", "side": "BUY", "exit_at": EXIT})
    _log(ledger, at=EXIT + timedelta(seconds=30))
    assert client.get("/api/v1/trading/trades/c1").json()["exit_reason"] == "Dropped out of the top ranks."


def test_a_stored_exit_reason_wins(client, ledger):
    _seed_trades(ledger, {"user_id": "u1", "id": "c2", "strategy": "rotation", "side": "BUY", "exit_at": EXIT, "exit_reason": "stop"})
    _log(ledger)
    assert client.get("/api/v1/trading/trades/c2").json()["exit_reason"] == "stop"


def test_log_rows_of_another_strategy_or_far_in_time_are_ignored(client, ledger):
    _seed_trades(ledger, {"user_id": "u1", "id": "c3", "strategy": "rotation", "side": "BUY", "exit_at": EXIT})
    _log(ledger, strategy="chat")
    _log(ledger, at=EXIT + timedelta(minutes=5))
    _log(ledger, side="BUY")
    assert "exit_reason" not in client.get("/api/v1/trading/trades/c3").json()


def test_open_buy_trade_is_marked_to_market(client, ledger, monkeypatch):
    async def quotes(db, symbols): return {"SBIN": 110.0}
    monkeypatch.setattr(trading, "mark_prices", quotes)
    _seed_trades(ledger, {"user_id": "u1", "id": "o1", "status": "OPEN", "side": "BUY", "quantity": 10, "entry_price": 100.0, "costs": 5.0})
    body = client.get("/api/v1/trading/trades/o1").json()
    assert body["mark"] == 110.0 and body["unrealized"] == 95.0


def test_open_sell_trade_gains_when_price_falls(client, ledger, monkeypatch):
    async def quotes(db, symbols): return {"SBIN": 90.0}
    monkeypatch.setattr(trading, "mark_prices", quotes)
    _seed_trades(ledger, {"user_id": "u1", "id": "o2", "status": "OPEN", "side": "SELL", "quantity": 10, "entry_price": 100.0, "costs": 5.0})
    assert client.get("/api/v1/trading/trades/o2").json()["unrealized"] == 95.0


def test_open_trade_without_a_quote_has_no_mark(client, ledger):
    _seed_trades(ledger, {"user_id": "u1", "id": "o3", "status": "OPEN", "side": "BUY", "strategy": "rotation"})
    body = client.get("/api/v1/trading/trades/o3").json()
    assert "mark" not in body and "unrealized" not in body


def test_closed_trade_is_never_marked(client, ledger, monkeypatch):
    async def quotes(db, symbols): return {"SBIN": 110.0}
    monkeypatch.setattr(trading, "mark_prices", quotes)
    _seed_trades(ledger, {"user_id": "u1", "id": "c4", "side": "BUY", "exit_at": EXIT})
    assert "mark" not in client.get("/api/v1/trading/trades/c4").json()


def test_ledger_routes_split_paper_from_live(client, ledger):
    """The Paper tab asks for venue=paper and the real-money statement for
    venue=live; neither may see the other's positions, fills or trades."""
    ts = datetime(2024, 1, 1, tzinfo=timezone.utc)
    asyncio.run(ledger.snapshot_positions({
        "RELIANCE": Position(symbol="RELIANCE", quantity=10.0, avg_price=2500.0, venue="live"),
        "TCS": Position(symbol="TCS", quantity=5.0, avg_price=3500.0, venue="paper"),
    }))
    for order_id, symbol, venue in (("o1", "RELIANCE", "live"), ("o2", "TCS", "paper")):
        fill = Fill(order_id=order_id, symbol=symbol, side=Side.BUY, quantity=1.0, price=1.0,
                    timestamp=ts, venue=venue)
        asyncio.run(ledger.on_fill(fill, 0.0, Position(symbol=symbol, quantity=1.0, avg_price=1.0)))

    for venue, symbol in (("live", "RELIANCE"), ("paper", "TCS")):
        assert set(client.get("/api/v1/trading/positions", params={"venue": venue}).json()) == {symbol}
        assert [f["symbol"] for f in client.get("/api/v1/trading/fills", params={"venue": venue}).json()] == [symbol]
        assert [t["symbol"] for t in client.get("/api/v1/trading/trades", params={"venue": venue}).json()] == [symbol]
    assert len(client.get("/api/v1/trading/trades").json()) == 2
    assert client.get("/api/v1/trading/trades", params={"venue": "demo"}).status_code == 422


def test_get_fills_optionally_filters_by_symbol(client, ledger):
    asyncio.run(ledger.record_fill(Fill(
        order_id="o1", symbol="RELIANCE", side=Side.BUY, quantity=10.0,
        price=2500.0, timestamp=datetime(2024, 1, 1, tzinfo=timezone.utc), costs=12.5,
    )))
    asyncio.run(ledger.record_fill(Fill(
        order_id="o2", symbol="TCS", side=Side.BUY, quantity=5.0,
        price=3500.0, timestamp=datetime(2024, 1, 1, tzinfo=timezone.utc), costs=8.0,
    )))

    resp = client.get("/api/v1/trading/fills", params={"symbol": "RELIANCE"})
    assert resp.status_code == 200
    body = resp.json()
    assert len(body) == 1
    assert body[0]["symbol"] == "RELIANCE"

    resp_all = client.get("/api/v1/trading/fills")
    assert len(resp_all.json()) == 2


class _FakeMaster:
    def __init__(self, _db) -> None:
        pass

    async def get(self, exchange: str, tradingsymbol: str):
        return Instrument(
            exchange=exchange, tradingsymbol=tradingsymbol, name=tradingsymbol,
            instrument_token=hash(tradingsymbol) % 100000, exchange_token=1,
            instrument_type="EQ", segment="NSE", lot_size=1, tick_size=0.05,
        )


class _FakeDb:
    # A real (mongomock) database so the router can build its stores;
    # this test never queries them, just proves start/stop.
    db = AsyncMongoMockClient()["test_db"]
    redis = None


# ---------------------------------------------------------------------------
# GET /trading/instruments (wraps InstrumentMaster.search; lives on market_data, public)
# ---------------------------------------------------------------------------

@pytest.fixture
def instruments_client(monkeypatch):
    fake_db = AsyncMongoMockClient()["test_db"]
    monkeypatch.setattr(market_data, "db", type("_Db", (), {"db": fake_db})())

    async def _seed():
        master = InstrumentMaster(fake_db)
        await master.upsert_many([
            Instrument(
                exchange="NSE", tradingsymbol="RELIANCE", name="Reliance Industries",
                instrument_token=1, exchange_token=1, instrument_type="EQ",
                segment="NSE", lot_size=1, tick_size=0.05,
            ),
            Instrument(
                exchange="NSE", tradingsymbol="TCS", name="Tata Consultancy Services",
                instrument_token=2, exchange_token=2, instrument_type="EQ",
                segment="NSE", lot_size=1, tick_size=0.05,
            ),
        ])
    asyncio.run(_seed())

    app = FastAPI()
    app.include_router(market_data.router, prefix="/api/v1")
    return TestClient(app)


def test_search_instruments_returns_matches(instruments_client):
    resp = instruments_client.get("/api/v1/trading/instruments", params={"q": "RELI"})
    assert resp.status_code == 200
    body = resp.json()
    assert len(body) == 1
    assert body[0]["tradingsymbol"] == "RELIANCE"


def test_search_instruments_no_matches_returns_empty_list(instruments_client):
    resp = instruments_client.get("/api/v1/trading/instruments", params={"q": "NOSUCHSYMBOL"})
    assert resp.status_code == 200
    assert resp.json() == []


def test_live_trade_carries_its_journal_round_trip_id(client, ledger):
    db, t0 = ledger.trades.database, datetime(2026, 10, 1, 5, 0, tzinfo=timezone.utc)
    _seed_trades(ledger,
                 {"user_id": "u1:mine", "id": "a", "venue": "live", "entry_at": t0},
                 {"user_id": "u1:mine", "id": "b", "venue": "live", "entry_at": t0 + timedelta(days=1)},
                 {"user_id": "u1:mine", "id": "p", "venue": "paper"})
    ledger.user_id = "u1:mine"
    asyncio.run(db["paper_fills"].insert_one(
        {"user_id": "u1:mine", "venue": "live", "symbol": "SBIN", "timestamp": t0, "order_id": "o1"}))
    asyncio.run(db["live_orders"].insert_many([
        {"_id": "o1", "user_id": "u1", "broker_order_id": "B1"},
        {"_id": "o9", "user_id": "u2", "broker_order_id": "B1"}]))
    fill = lambda i, side, qty: {"_id": f"u1:upstox:{i}", "user_id": "u1", "broker": "upstox", "exchange": "NSE", "symbol": "SBIN",
                                 "side": side, "quantity": qty, "price": 100.0, "traded_at": t0 + timedelta(hours=i), "order_id": f"B{i}"}
    asyncio.run(db["journal_trades"].insert_many([fill(1, "BUY", 5), fill(2, "SELL", 5)]))
    rows = {t["id"]: t["round_trip_id"] for t in client.get("/api/v1/trading/trades").json()}
    assert rows == {"a": "u1:upstox:1", "b": None, "p": None}
