"""The once-a-minute pass on every jobs worker: session times, and what must run during the session.

During the session it closes approved long-term positions at their stop or target every 15 minutes
(backend/suggestions/exits.py), from 09:20 rebalances the factor portfolio on paper once a month
(backend/factor/paper.py), and re-runs the 16:00 daily pass if it was missed. It also trades the weekly
rotation on the AI account, sends the pre-market digest and login reminders, and writes holding notes.

The strategy engine (intraday runs, long-term proposals) was deleted on 2026-12-07: no strategy showed
an edge after charges (docs/audits/2026-12-07-reliability-audit.md).
"""

import asyncio
import logging
import uuid
from datetime import datetime, time, timedelta, timezone
from typing import Optional


from backend.core.market_calendar import is_trading_day, previous_trading_day
from backend.core.clock import SystemClock
from backend.engine.session import IST
from backend.prefs import PrefsStore
from backend.system.jobs import mark

logger = logging.getLogger(__name__)
_TOKEN = str(uuid.uuid4())  # this process, in the locks below

INTERVAL_SECONDS = 60
SESSION_OPEN, SESSION_CLOSE = time(9, 15), time(15, 30)
LOGIN_REMIND, LOGIN_REMIND_AGAIN = time(8, 30), time(9, 5)
AUTO_LOGIN_FROM = time(7, 30)  # before the 08:30 reminder, which then covers a failed one
AUTO_LOGIN_RETRY_MS = 5 * 60_000

LONGTERM_PREF = "auto_paper_longterm"
EXIT_CHECK_MINUTES = 15
MORNING = time(9, 20)

def in_session(now: datetime) -> bool:
    local = now.astimezone(IST)
    return is_trading_day(local.date()) and SESSION_OPEN <= local.time() < SESSION_CLOSE


def near_session(now: datetime, lead: timedelta = timedelta(minutes=45)) -> bool:
    """The session plus `lead` before the open: when background AI work is
    worth paying for, so scores and the brief are fresh at 09:15."""
    return in_session(now) or in_session(now + lead)


async def tick(db, redis, now: Optional[datetime] = None) -> dict:
    """One pass. Returns what it did, for logs and tests."""
    now = now or SystemClock().now()
    done: dict = {}
    if redis is None:
        return done

    try:
        await _auto_logins(db, redis, now)
    except Exception as exc:
        logger.warning("auto-logins failed: %s", exc)
    try:
        await _login_reminders(db, redis, now)
    except Exception as exc:
        logger.warning("login reminders failed: %s", exc)
    try:
        from backend.portfolio.digest import send_premarket
        await send_premarket(db, redis, now)
    except Exception as exc:
        logger.warning("pre-market digest failed: %s", exc)
    try:
        from backend.reports.weekly import send as send_weekly
        await send_weekly(db, redis, now)
    except Exception as exc:
        logger.warning("weekly report failed: %s", exc)

    try:
        from backend.summaries import holding
        await holding.run_all(db, redis, now)  # a note under each bad-news / results-soon action
    except Exception as exc:
        logger.warning("holding notes failed: %s", exc)

    if not in_session(now):
        return done

    # The autopilot acts in this pass (09:20 rotation, its exits), so it
    # keeps the pass running even with the long-term switch off -- and with
    # both off while it still holds something, so its exits still run.
    users = {doc["user_id"] for doc in await db["user_prefs"].find(
        {"$or": [{LONGTERM_PREF: True}, {"autopilot_enabled": True}]}).to_list(length=None)}
    # Likewise anyone with app-placed positions on their own account: their exit alerts.
    users |= {u.split(":")[0] for u in await db["paper_trades"].distinct(
        "user_id", {"status": "OPEN", "$or": [{"via": {"$regex": "^autopilot:"}}, {"user_id": {"$regex": ":mine$"}}]})}
    for user_id in sorted(users):
        try:
            if await _longterm_pass(db, redis, user_id, now):
                done.setdefault("longterm", []).append(user_id)
        except Exception as exc:
            logger.exception("long-term pass failed for %s: %s", user_id, exc)

    # The owner's own stop / target on a holding: a step of its own, not the
    # long-term pass (that would start a factor book).
    for user_id in sorted(await db["holding_theses"].distinct(
            "user_id", {"$or": [{"stop": {"$gt": 0}}, {"target": {"$gt": 0}}]})):
        try:
            await _level_pass(db, redis, user_id, now)
        except Exception as exc:
            logger.warning("level alerts failed for %s: %s", user_id, exc)

    return done


async def _level_pass(db, redis, user_id: str, now: datetime) -> None:
    """Stop / target hits on the owner's holdings, once per EXIT_CHECK_MINUTES
    bucket on one worker; Telegram once per level (`actions.level_alerts`)."""
    from backend import alerts
    from backend.mine import actions

    local = now.astimezone(IST)
    bucket = (local.hour * 60 + local.minute) // EXIT_CHECK_MINUTES
    if await redis.set(f"levels:{user_id}:{local.date().isoformat()}:{bucket}", _TOKEN, nx=True,
                       px=EXIT_CHECK_MINUTES * 60_000 * 2):
        for a in await actions.level_alerts(db, redis, user_id, now):
            s = a["symbol"]
            title = f"{'Sell' if a['kind'] == 'stop_hit' else 'Target'} · {s}"
            if not await alerts.alert(db, user_id, "exit", title, [a["detail"]], symbol=s, buttons=alerts.sell_buttons(
                    s, a["action"]["quantity"], f"/mine/stock/{s}")):
                await redis.delete(f"mine:alert:{user_id}:{a['id']}")  # unsent: free the once-per-level key so the next pass retries


async def _longterm_pass(db, redis, user_id: str, now: datetime) -> bool:
    """Exit checks once per EXIT_CHECK_MINUTES bucket, and once a day from
    MORNING the missed-pass catch-up, factor rebalance and rotation plan. Redis SET NX makes each happen on
    one worker only. Returns whether this worker did anything."""
    from backend.scheduler import LAST_PASS_KEY
    from backend.suggestions.exits import check_exits
    from backend import alerts
    from backend.suggestions.notify import exit_line

    local = now.astimezone(IST)
    day = local.date().isoformat()
    did = False

    bucket = (local.hour * 60 + local.minute) // EXIT_CHECK_MINUTES
    if await redis.set(f"longterm:{user_id}:{day}:{bucket}", _TOKEN, nx=True, px=EXIT_CHECK_MINUTES * 60_000 * 2):
        did = True
        closed = await check_exits(db, user_id, now=now)
        for c in closed:
            await alerts.alert(db, user_id, "exit", f"Sell · {c['symbol']}", [exit_line(c)], symbol=c["symbol"],
                               buttons=alerts.sell_buttons(c["symbol"], int(c["quantity"]), f"/mine/stock/{c['symbol']}"))
        # Off or on, the autopilot's open positions keep their exits.
        from backend.autopilot.service import check_exits as autopilot_exits
        await autopilot_exits(db, redis, user_id, now=now)
        from backend.autopilot import picks as picks_trading
        try:  # Picks: out at their stop or target, else the close of their horizon (backend/autopilot/picks.py)
            await picks_trading.exit_due(db, redis, user_id, now)
        except Exception as exc:
            logger.exception("picks exits failed for %s: %s", user_id, exc)
        if local.time() >= MORNING:  # the rotation book trades toward this week's target; retries refused buys
            await _rotation(db, redis, user_id, now, morning=False)

    if local.time() >= MORNING and await redis.set(f"longterm:{user_id}:{day}:morning", _TOKEN, nx=True, px=86_400_000):
        did = True
        last_pass = await redis.get(LAST_PASS_KEY)
        last_pass = last_pass.decode() if isinstance(last_pass, bytes) else last_pass
        missed = previous_trading_day(local.date())
        if last_pass is None or last_pass < missed.isoformat():
            # The data checks and outcome jobs are lost when a deploy kills 16:00.
            # Under the daily lock, so other users' morning passes skip it; in
            # the background, so it never holds this tick.
            logger.info("16:00 pass missed (last pass %s); catching up for %s", last_pass, missed)
            asyncio.create_task(_catch_up(db, redis, missed))
        # The factor portfolio is the automatic long-term strategy: rebalanced
        # on paper at the first morning pass of each month (backend/factor/).
        from backend.factor import paper as factor_paper
        if await factor_paper.due(db, user_id, now):
            try:
                summary = await factor_paper.rebalance(db, user_id, now=now)
                await alerts.alert(db, user_id, "learning", "Factor portfolio rebalanced (paper)",
                                   factor_paper.summary_text(summary).splitlines())
            except Exception as exc:
                logger.exception("factor rebalance failed for %s: %s", user_id, exc)
        # The AI account's only entries: the weekly rotation (backend/autopilot/rotation.py).
        await _rotation(db, redis, user_id, now, morning=True)
    return did


async def _rotation(db, redis, user_id: str, now: datetime, morning: bool) -> None:
    """Morning: today's plan (Telegram), then trades. Later passes: trades only.
    Runs for a user with the autopilot on, or with rotation positions still open."""
    from backend import alerts
    from backend.autopilot import rotation

    try:
        enabled = (await PrefsStore(db).get(user_id)).get("autopilot_enabled")
        if not enabled and not await rotation.rotation_trades(db, user_id):
            return
        if morning:
            plan = await rotation.plan(db, redis, user_id, now)
            await alerts.alert(db, user_id, "money", f"AI plan · {plan['date']}", rotation.plan_text(plan))
        await rotation.rebalance(db, redis, user_id, now, buy=enabled)
    except Exception as exc:
        logger.exception("rotation failed for %s: %s", user_id, exc)


async def _catch_up(db, redis, day) -> None:
    from backend import scheduler

    try:
        await scheduler._run_locked(db, redis, pass_day=day)
    except Exception as exc:
        logger.exception("catch-up daily pass for %s failed: %s", day, exc)


async def _auto_logins(db, redis, now: datetime, get_adapter=None) -> None:
    """Trading days 07:30 to the close: logs in every user who turned on
    auto-login (backend/routers/broker.py) and whose session is not ACTIVE,
    at most once per broker every 5 minutes. Two failures in a row turn it
    off and send an alert; the 08:30 reminder then asks for a manual login."""
    from backend import alerts
    from backend.auth.broker_credentials import get_credential_store
    from backend.brokers.registry import get_broker_adapter

    local = now.astimezone(IST)
    if not is_trading_day(local.date()) or not (AUTO_LOGIN_FROM <= local.time() < SESSION_CLOSE):
        return
    get_adapter = get_adapter or get_broker_adapter
    store = get_credential_store()
    for user_id, broker in await store.auto_login_targets():
        if not await redis.set(f"autologin:try:{user_id}:{broker}", _TOKEN, nx=True, px=AUTO_LOGIN_RETRY_MS):
            continue
        try:
            adapter = await get_adapter(broker, user_id, store, redis)
            if (await adapter.state()).value == "ACTIVE":
                continue
            secrets = await store.get_auto_login(user_id, broker)
            if not secrets:
                continue
            await adapter.auto_connect(**secrets)
        except Exception as exc:
            error = str(exc)[:200] if isinstance(exc, RuntimeError) else type(exc).__name__
            logger.warning("auto-login: %s for %s failed: %s", broker, user_id, error)
            if await store.record_auto_login(user_id, broker, error=error):
                name = broker.replace("_", " ").title()
                await alerts.alert(db, user_id, "action", f"{name} auto-login turned off",
                                   [error, "It failed twice. Log in by hand, then turn it on again in Settings."],
                                   buttons=[row] if (row := alerts.open_button("/settings")) else None)
            continue
        await store.record_auto_login(user_id, broker)
        logger.info("auto-login: %s for %s ok", broker, user_id)


async def _login_reminders(db, redis, now: datetime, get_adapter=None) -> None:
    """Weekdays 08:30 and again 09:05 IST: one Telegram message listing each
    broker not logged in today, with its login link. Without a session
    nothing runs that day: no holdings prices, journal, plan or AI trading."""
    from backend import alerts
    from backend.auth.broker_credentials import get_credential_store
    from backend.brokers.registry import get_broker_adapter
    from backend.brokers.roles import LABELS

    local = now.astimezone(IST)
    if not is_trading_day(local.date()) or not (LOGIN_REMIND <= local.time() < SESSION_OPEN):
        return
    slot = "late" if local.time() >= LOGIN_REMIND_AGAIN else "early"
    get_adapter = get_adapter or get_broker_adapter
    for doc in await db["user_prefs"].find({"broker_roles": {"$exists": True, "$ne": {}}}).to_list(length=None):
        user_id = doc["user_id"]
        if not await redis.set(f"login:remind:{user_id}:{local.date()}:{slot}", _TOKEN, nx=True, px=86_400_000):
            continue
        lines, buttons = [], []
        for broker, role in sorted(doc["broker_roles"].items()):
            try:
                adapter = await get_adapter(broker, user_id, get_credential_store(), redis)
                if (await adapter.state()).value == "ACTIVE":
                    continue
                url = await adapter.login_url()
            except Exception as exc:
                logger.warning("login reminder: %s for %s failed: %s", broker, user_id, exc)
                continue
            name = f"{broker.replace('_', ' ').title()} ({LABELS.get(role, role)})"
            lines.append(name)
            if url:
                buttons.append([{"text": name, "url": url}])
        if lines:
            if len(buttons) < len(lines) and (row := alerts.open_button("/settings")):
                buttons.append(row)  # one Open row for the brokers without a login link
            await alerts.alert(db, user_id, "action", "Log in before 9:15", lines, buttons=buttons or None)


async def autorun_loop(db, redis) -> None:
    while True:
        try:
            await tick(db, redis)
            await mark(redis, "autorun", True, "ok")
        except Exception as exc:
            logger.exception("auto-run tick failed: %s", exc)
            await mark(redis, "autorun", False, f"{type(exc).__name__}: {exc}")
        await asyncio.sleep(INTERVAL_SECONDS)


def start(db, redis) -> asyncio.Task:
    return asyncio.create_task(autorun_loop(db, redis))
