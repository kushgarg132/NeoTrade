"""Daily broker auto-login: the TOTP maths, the encrypted store (tenancy and
the off-switch after two failures), Upstox's TOTP login on the wire, and the
autorun pass that uses them. Nothing here touches a network."""

from datetime import datetime
from types import SimpleNamespace

import httpx
import pytest
from cryptography.fernet import Fernet
from mongomock_motor import AsyncMongoMockClient

from backend.auth.broker_credentials import BrokerCredentialStore
from backend.auth.totp import normalize_secret, totp_now
from backend.engine import autorun
from backend.engine.session import IST
from backend.tests.test_upstox_adapter import _adapter

RFC_SECRET = "GEZDGNBVGY3TQOJQGEZDGNBVGY3TQOJQ"  # base32 of "12345678901234567890", RFC 6238 appendix B
MONDAY = datetime(2026, 9, 28, tzinfo=IST)


def test_totp_matches_rfc_6238_vectors():
    assert totp_now(RFC_SECRET, at=59) == "287082"
    assert totp_now(RFC_SECRET, at=1111111109) == "081804"
    assert totp_now("gezd gnbv gy3t qojq gezd gnbv gy3t qojq", at=59) == "287082"  # as pasted


def test_non_base32_secret_is_rejected():
    with pytest.raises(ValueError):
        normalize_secret("not a secret 1890!")


def _store():
    return BrokerCredentialStore(AsyncMongoMockClient()["test_db"], Fernet(Fernet.generate_key()))


@pytest.mark.asyncio
async def test_store_round_trip_is_per_user_and_encrypted():
    store = _store()
    for user in ("alice", "bob"):
        await store.save(user, "upstox", api_key="k", api_secret="s")
    await store.save_auto_login("alice", "upstox", "123456", RFC_SECRET)

    assert await store.get_auto_login("alice", "upstox") == {"pin": "123456", "totp_secret": RFC_SECRET}
    assert await store.get_auto_login("bob", "upstox") is None
    assert await store.auto_login_targets() == [("alice", "upstox")]
    raw = str(await store.collection.find_one({"user_id": "alice"}))
    assert "123456" not in raw and RFC_SECRET not in raw

    await store.clear_auto_login("alice", "upstox")
    assert await store.get_auto_login("alice", "upstox") is None
    assert (await store.get("alice", "upstox")).api_key == "k"  # the API keys stay


@pytest.mark.asyncio
async def test_two_failures_in_a_row_turn_it_off_and_a_success_resets():
    store = _store()
    await store.save("alice", "upstox", api_key="k", api_secret="s")
    await store.save_auto_login("alice", "upstox", "123456", RFC_SECRET)

    assert await store.record_auto_login("alice", "upstox", error="bad pin") is False
    await store.record_auto_login("alice", "upstox")  # success resets the count
    assert await store.record_auto_login("alice", "upstox", error="bad pin") is False
    assert await store.record_auto_login("alice", "upstox", error="bad pin") is True
    status = await store.auto_login_status("alice", "upstox")
    assert status["enabled"] is False and status["last_error"] == "bad pin"
    assert await store.auto_login_targets() == []


def _client(response, sent):
    class _Client:
        def __init__(self, **_):
            pass

        async def __aenter__(self):
            return self

        async def __aexit__(self, *_):
            return False

        async def post(self, url, json=None, headers=None):
            sent.append((url, json, headers))
            return httpx.Response(response[0], request=httpx.Request("POST", url), json=response[1])
    return _Client


@pytest.mark.asyncio
async def test_upstox_auto_connect_sends_pin_and_fresh_totp_and_stores_the_token(monkeypatch):
    sent = []
    monkeypatch.setattr("backend.brokers.upstox.httpx.AsyncClient", _client((200, {"access_token": "tok"}), sent))
    adapter = _adapter()
    assert await adapter.auto_connect(pin="123456", totp_secret=RFC_SECRET) == "tok"

    url, body, headers = sent[0]
    assert url == "https://api.upstox.com/v2/totp-login/authorization/token"
    assert body == {"totp": totp_now(RFC_SECRET), "pin": "123456"}
    assert headers["x-api-key"] == "client-id"
    assert await adapter.get_access_token() == "tok"


@pytest.mark.asyncio
async def test_upstox_auto_connect_surfaces_upstox_error_message(monkeypatch):
    error = {"status": "error", "errors": [{"errorCode": "UDAPI100097", "message": "Invalid Credentials"}]}
    monkeypatch.setattr("backend.brokers.upstox.httpx.AsyncClient", _client((401, error), []))
    with pytest.raises(RuntimeError, match="Invalid Credentials"):
        await _adapter().auto_connect(pin="123456", totp_secret=RFC_SECRET)


@pytest.fixture
def pass_world(monkeypatch):
    store = _store()
    states = {"alice": "NEEDS_LOGIN"}
    calls, alerts = [], []

    async def get_adapter(broker, user_id, credentials, redis):
        async def state():
            return SimpleNamespace(value=states[user_id])

        async def auto_connect(pin, totp_secret):
            calls.append((user_id, pin))
            if pin != "123456":
                raise RuntimeError("Upstox rejected the auto-login: Invalid Credentials")
            states[user_id] = "ACTIVE"
        return SimpleNamespace(state=state, auto_connect=auto_connect)

    async def alert(db, user_id, kind, title, lines=(), **kw):
        alerts.append((user_id, title))
        return True

    monkeypatch.setattr("backend.auth.broker_credentials.get_credential_store", lambda: store)
    monkeypatch.setattr("backend.alerts.alert", alert)

    class _Redis:
        def __init__(self):
            self.keys = set()

        async def set(self, key, value, nx=False, px=None):
            if nx and key in self.keys:
                return None
            self.keys.add(key)
            return True

    async def run(hour, minute, redis=None):
        await autorun._auto_logins(None, redis or _Redis(), MONDAY.replace(hour=hour, minute=minute),
                                   get_adapter=get_adapter)
    return SimpleNamespace(store=store, states=states, calls=calls, alerts=alerts, run=run, Redis=_Redis)


@pytest.mark.asyncio
async def test_pass_logs_in_once_and_leaves_an_active_session_alone(pass_world):
    w = pass_world
    await w.store.save("alice", "upstox", api_key="k", api_secret="s")
    await w.store.save_auto_login("alice", "upstox", "123456", RFC_SECRET)

    await w.run(7, 29)  # too early
    assert w.calls == []
    await w.run(7, 30)
    await w.run(7, 40)  # now ACTIVE: no second login
    assert w.calls == [("alice", "123456")]
    assert w.alerts == []


@pytest.mark.asyncio
async def test_pass_turns_off_and_alerts_after_two_failures(pass_world):
    w = pass_world
    await w.store.save("alice", "upstox", api_key="k", api_secret="s")
    await w.store.save_auto_login("alice", "upstox", "000000", RFC_SECRET)
    redis = w.Redis()

    await w.run(8, 0, redis)
    await w.run(8, 1, redis)  # within 5 minutes: not retried
    assert len(w.calls) == 1 and w.alerts == []
    await w.run(8, 10)  # a fresh window
    assert w.alerts == [("alice", "Upstox auto-login turned off")]
    await w.run(8, 20)
    assert len(w.calls) == 2  # off: never tried again
