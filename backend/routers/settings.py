"""/settings/* -- per-user preferences and broker credentials, plus the
deployment-wide LLM model an admin controls.

This router used to rewrite .env on disk and mutate the in-process `settings`
singleton from a plain signed-in request, which meant any user could overwrite
the broker credentials and model choice for everyone. Both of those endpoints
are gone: credentials are per-user and encrypted (backend/auth/broker_credentials.py),
and the deployment model lives in Mongo behind an admin check.
"""

import asyncio
import logging
import re
import time
from datetime import date, datetime, timezone
from typing import Literal, Optional

import httpx
from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel, Field, StrictBool, field_validator

from backend.app_settings import AppSettingsStore
from backend.auth.broker_credentials import (
    BrokerCredentialStore,
    CredentialEncryptionUnavailable,
    get_credential_store,
)
from backend.auth.dependency import get_current_user, require_admin
from backend.auth.models import User
from backend.brokers.registry import BROKERS
from backend.configs.settings import settings
from backend.database import db
from backend.engine.session import IST
from backend.llm import GOOGLE_PREFIX, route, sampling
from backend.prefs import SETUP_STEP_IDS, PrefsStore

router = APIRouter()
logger = logging.getLogger(__name__)


def get_prefs_store() -> PrefsStore:
    return PrefsStore(db.db)


def get_app_settings_store() -> AppSettingsStore:
    return AppSettingsStore(db.db)


class RebalanceTargets(BaseModel):
    rule: Literal["equal", "cap", "conviction"] = "cap"  # conviction: only where verdicts are visible
    max_stock_pct: float = Field(default=15, gt=0, le=100, allow_inf_nan=False)
    max_sector_pct: float = Field(default=30, gt=0, le=100, allow_inf_nan=False)
    overrides: dict[str, float] = Field(default_factory=dict, max_length=100)

    @field_validator("overrides")
    @classmethod
    def _overrides(cls, value):
        if any(not 0 < pct <= 100 for pct in value.values()):
            raise ValueError("each override is a percentage above 0 and at most 100")
        if sum(value.values()) > 100:
            raise ValueError("overrides add up to more than 100%")
        return value


class GoalIn(BaseModel):
    """value: portfolio worth `target` rupees; beat_nifty: `target` percentage points ahead of NIFTY."""
    kind: Literal["value", "beat_nifty"]
    target: float = Field(gt=0, allow_inf_nan=False)
    by: date

    @field_validator("by")
    @classmethod
    def _future(cls, value):
        if value <= datetime.now(IST).date():
            raise ValueError("the goal date must be in the future")
        return value


class PreferencesPatch(BaseModel):
    """Every field optional: the settings page saves one card at a time."""
    universe: Optional[list[str]] = None
    account_size: Optional[float] = Field(default=None, gt=0, allow_inf_nan=False)
    max_exposure: Optional[float] = Field(default=None, gt=0, allow_inf_nan=False)
    per_trade_cap: Optional[float] = Field(default=None, gt=0, allow_inf_nan=False)
    daily_loss_limit: Optional[float] = Field(default=None, ge=0, allow_inf_nan=False)  # 0 is off
    omniroute_model: Optional[str] = None
    guardrails_enabled: Optional[bool] = None
    max_trades_per_day: Optional[int] = Field(default=None, ge=0, le=500)
    cooldown_after_losses: Optional[int] = Field(default=None, ge=0, le=20)
    cooldown_minutes: Optional[int] = Field(default=None, ge=0, le=390)
    max_option_trades_per_day: Optional[int] = Field(default=None, ge=0, le=500)
    max_option_lots: Optional[int] = Field(default=None, ge=0, le=1000)
    warn_naked_options: Optional[bool] = None
    no_buy_before_results_days: Optional[int] = Field(default=None, ge=0, le=30)
    portfolio_max_loss_pct: Optional[float] = Field(default=None, gt=0, le=100)
    portfolio_max_weight_pct: Optional[float] = Field(default=None, gt=0, le=100)
    auto_square_off: Optional[Literal["off", "preview", "live"]] = None
    auto_paper_longterm: Optional[bool] = None
    broker_roles: Optional[dict[str, str]] = None
    autopilot_enabled: Optional[bool] = None
    autopilot_live: Optional[bool] = None
    autopilot_news: Optional[bool] = None
    picks_live: Optional[bool] = None
    rebalance_targets: Optional[RebalanceTargets] = None
    news_alerts: Optional[Literal["held", "held+watched", "all", "off"]] = None
    goal: Optional[GoalIn] = None
    setup_skipped: Optional[list[Literal[SETUP_STEP_IDS]]] = None
    alert_mute: Optional[dict[str, StrictBool]] = None
    breaking_news_min: Optional[int] = Field(default=None, ge=5, le=9)

    @field_validator("alert_mute")
    @classmethod
    def _mute(cls, value):
        from backend.alerts import KINDS
        if value is not None and set(value) - KINDS:
            raise ValueError("unknown alert kind")
        return value

    @field_validator("broker_roles")
    @classmethod
    def _roles(cls, value):
        from backend.brokers.roles import validate_roles
        return validate_roles(value) if value is not None else value


@router.get("/settings/preferences")
async def get_preferences(
    user: User = Depends(get_current_user),
    prefs: PrefsStore = Depends(get_prefs_store),
):
    return await prefs.get(user.id)


@router.put("/settings/preferences")
async def update_preferences(
    patch: PreferencesPatch,
    user: User = Depends(get_current_user),
    prefs: PrefsStore = Depends(get_prefs_store),
):
    fields = patch.model_dump(exclude_none=True)
    # No AI account means nothing for the autopilot to trade: switch it off.
    if "broker_roles" in fields and "ai" not in fields["broker_roles"].values():
        fields["autopilot_enabled"] = False
    if "goal" in fields:
        fields["goal"] = await _stamp_goal(user.id, fields["goal"], (await prefs.get(user.id)).get("goal"))
    return await prefs.update(user.id, fields)


@router.delete("/settings/goal")
async def remove_goal(
    user: User = Depends(get_current_user),
    prefs: PrefsStore = Depends(get_prefs_store),
):
    return await prefs.unset(user.id, "goal")


async def _stamp_goal(user_id: str, goal: dict, old: Optional[dict]) -> dict:
    """Start date and value are the server's: editing the target keeps the
    original start (progress is not reset), a new kind starts from today."""
    goal["by"] = goal["by"].isoformat()
    if old and old.get("kind") == goal["kind"] and old.get("start"):
        return {**goal, "start": old["start"], "start_value": old.get("start_value")}
    from backend.portfolio import digest

    try:
        pulse = await digest.pulse(db.db, user_id, datetime.now(timezone.utc))
    except Exception:  # no snapshot yet: the goal still saves, progress falls back to the target alone
        pulse = None
    return {**goal, "start": datetime.now(IST).date().isoformat(), "start_value": (pulse or {}).get("value")}


@router.get("/settings/autopilot/log")
async def autopilot_log(user: User = Depends(get_current_user), limit: int = Query(30, ge=1, le=500)):
    """The autopilot's last `limit` orders and refusals, newest first (AI -> Activity asks for 200)."""
    from backend.database import db

    rows = await db.db["autopilot_log"].find({"user_id": user.id}, {"_id": 0, "user_id": 0}) \
        .sort("at", -1).limit(limit).to_list(length=limit)
    for row in rows:  # Mongo hands back naive UTC; say so to the browser
        if row.get("at") is not None and row["at"].tzinfo is None:
            row["at"] = row["at"].replace(tzinfo=timezone.utc)
    return {"rows": rows}


class PortfolioVerdictsRequest(BaseModel):
    audience: Literal["admin", "all"]


@router.get("/settings/portfolio-verdicts")
async def get_portfolio_verdicts(
    app_settings: AppSettingsStore = Depends(get_app_settings_store),
    _admin: User = Depends(require_admin),
):
    return {"audience": await app_settings.get_portfolio_verdicts()}


@router.put("/settings/portfolio-verdicts")
async def set_portfolio_verdicts(
    body: PortfolioVerdictsRequest,
    app_settings: AppSettingsStore = Depends(get_app_settings_store),
    _admin: User = Depends(require_admin),
):
    """Deployment-wide: switching to "all" shows verdicts to every user,
    which needs SEBI Research Analyst registration first."""
    await app_settings.set_portfolio_verdicts(body.audience)
    return {"audience": body.audience}


async def _gateway_models() -> list[dict]:
    """OmniRoute's OpenAI-compatible GET /models, full entries."""
    # The gateway requires its key on /models too, same as on completions.
    headers = {"Authorization": f"Bearer {settings.OMNIROUTE_API_KEYS[0]}"} if settings.OMNIROUTE_API_KEYS else {}
    try:
        async with httpx.AsyncClient(timeout=10.0) as client:
            resp = await client.get(f"{settings.OMNIROUTE_BASE_URL}/models", headers=headers)
            resp.raise_for_status()
    except httpx.HTTPError as e:
        logger.error(f"Failed to fetch OmniRoute model list: {e}")
        raise HTTPException(status_code=502, detail="Could not reach OmniRoute gateway")
    return resp.json().get("data", [])


_GOOGLE_NOT_CHAT = re.compile(r"tts|image|banana|audio|embed|transcribe|live|robotics|computer-use", re.I)


async def _google_models() -> list[dict]:
    """Google's Gemini chat models as google/<name> ids ([] with no key or on an error)."""
    if not settings.GEMINI_API_KEY:
        return []
    try:
        async with httpx.AsyncClient(timeout=10.0) as client:
            resp = await client.get(f"{settings.GEMINI_BASE_URL}/models",
                                    headers={"Authorization": f"Bearer {settings.GEMINI_API_KEY}"})
            resp.raise_for_status()
    except httpx.HTTPError as e:
        logger.error(f"Failed to fetch Google model list: {type(e).__name__}")
        return []
    names = (m["id"].removeprefix("models/") for m in resp.json().get("data", []))
    return [{"id": f"{GOOGLE_PREFIX}{n}"} for n in names if "gemini" in n and not _GOOGLE_NOT_CHAT.search(n)]


async def _all_models() -> list[dict]:
    """Both providers' models. One being down still lists the other; 502 only when nothing is left."""
    gateway, google = await asyncio.gather(_gateway_models(), _google_models(), return_exceptions=True)
    if isinstance(google, Exception):
        google = []
    if isinstance(gateway, Exception):
        if not google:
            raise gateway
        return google
    return gateway + google


@router.get("/settings/omniroute-models")
async def list_omniroute_models():
    """Every model id the providers list, for the picker's Search all."""
    return [{"id": m["id"]} for m in await _all_models()]


@router.get("/settings/omniroute-catalog")
async def omniroute_catalog():
    """The same list as a Family -> Model line -> Version tree, chat models
    only, for the step-by-step picker (backend/model_catalog.py)."""
    from backend.model_catalog import build_catalog

    return build_catalog(await _all_models())


@router.get("/settings/omniroute-model")
async def get_omniroute_model(
    app_settings: AppSettingsStore = Depends(get_app_settings_store),
):
    return {"model": await app_settings.get_llm_model() or settings.OMNIROUTE_MODEL}


class ModelUpdate(BaseModel):
    model: str


@router.post("/settings/omniroute-model")
async def set_omniroute_model(
    update: ModelUpdate,
    _admin: User = Depends(require_admin),
    app_settings: AppSettingsStore = Depends(get_app_settings_store),
):
    """Deployment-wide: every user's requests go through the chosen model, so
    only an admin may change it."""
    new_model = update.model.strip()
    if not new_model:
        raise HTTPException(status_code=400, detail="Model cannot be empty")

    await app_settings.set_llm_model(new_model)
    logger.info(f"OmniRoute model updated to {new_model!r}.")
    return {"message": "Model updated successfully"}


USAGE_CACHE_SECONDS = 60
_USAGE_CACHE: dict = {}  # {"at": monotonic seconds, "body": dict}
_USAGE_REFRESH: "asyncio.Task | None" = None  # the one background refresh in flight


def _family(name: str) -> str:
    lowered = name.lower()
    if lowered.startswith("gemini"):
        return "Gemini"
    if lowered.startswith(("claude", "gpt")):
        return "Claude & GPT"
    return name.replace("_", " ").capitalize()


def _pools(quotas: dict) -> list[dict]:
    """A provider's quotas grouped the way its limits actually work: every
    Gemini model draws on one pool, Claude and GPT on another, and a
    `*_weekly` entry is that family's weekly cap. Counters with no reset
    time (antigravity's `chat_<n>`) are internal and left out."""
    pools: dict[str, dict] = {}
    for name, quota in quotas.items():
        pct = quota.get("remainingPercentage")
        if pct is None or (name.startswith("chat_") and not quota.get("resetAt")):
            continue
        weekly = name.endswith("_weekly")
        label = _family(name) + (" · weekly" if weekly else "")
        pool = pools.setdefault(label, {"label": label, "remaining_pct": pct, "reset_at": quota.get("resetAt"), "models": []})
        pool["remaining_pct"] = min(pool["remaining_pct"], pct)
        if quota.get("resetAt") and (not pool["reset_at"] or quota["resetAt"] < pool["reset_at"]):
            pool["reset_at"] = quota["resetAt"]
        if not weekly:
            pool["models"].append(name)
    for pool in pools.values():
        pool["models"].sort()
    order = {"Gemini": 0, "Claude & GPT": 1}
    return sorted(pools.values(), key=lambda p: (" · weekly" in p["label"], order.get(p["label"].split(" · ")[0], 2), p["label"]))


def _shape_usage(status: dict) -> dict:
    tokens = (status.get("usage") or {}).get("tokens") or {}
    cost = (status.get("usage") or {}).get("cost") or {}
    providers = []
    for account in status.get("accountQuotas") or []:
        quotas = [
            {"name": name, "remaining_pct": quota.get("remainingPercentage"), "reset_at": quota.get("resetAt")}
            for name, quota in (account.get("quotas") or {}).items()
        ]
        providers.append({
            "provider": account.get("provider"), "plan": account.get("plan"),
            "available": account.get("available", True) is not False, "reason": account.get("reason"),
            "quotas": quotas, "pools": _pools(account.get("quotas") or {}),
        })
    return {
        "key_name": (status.get("apiKey") or {}).get("name"),
        "tokens": {
            "input": tokens.get("inputTokens", 0), "output": tokens.get("outputTokens", 0),
            "reasoning": tokens.get("reasoningTokens", 0), "total": tokens.get("totalTokens", 0),
            "since": tokens.get("periodStartAt"),
        },
        "cost": {"used_usd": cost.get("usedUsd"), "limit_usd": cost.get("limitUsd"), "reset_at": cost.get("resetAt")},
        "providers": providers,
    }


class UsageUnavailable(Exception):
    def __init__(self, status: int, detail: str):
        super().__init__(detail)
        self.status, self.detail = status, detail


async def _read_usage() -> dict:
    if not settings.OMNIROUTE_API_KEYS:
        raise UsageUnavailable(409, "No gateway key configured")
    features = settings.OMNIROUTE_FEATURE_KEYS or {}

    async def status(client, key):
        resp = await client.get(f"{settings.OMNIROUTE_BASE_URL}/me/status",
                                headers={"Authorization": f"Bearer {key}"})
        resp.raise_for_status()
        return resp.json()

    try:
        async with httpx.AsyncClient(timeout=15.0) as client:
            main, *rest = await asyncio.gather(
                status(client, settings.OMNIROUTE_API_KEYS[0]),
                *(status(client, k) for k in features.values()),
                return_exceptions=True,
            )
        if isinstance(main, Exception):
            raise main
    except httpx.HTTPError as e:
        logger.error(f"Failed to fetch OmniRoute usage: {e}")
        raise UsageUnavailable(502, "Could not read usage from the OmniRoute gateway")
    body = _shape_usage(main)
    # Each feature calls through its own key (Phase 17.2.5), so the shared
    # key alone misses nearly all traffic: the totals add every key's month.
    # A feature key that fails is left out of the sum, not fatal.
    read = [_shape_usage(r) for r in rest if not isinstance(r, Exception)]
    if features:
        for part in read:
            for k in ("input", "output", "reasoning", "total"):
                body["tokens"][k] += part["tokens"][k]
            body["cost"]["used_usd"] = (body["cost"]["used_usd"] or 0) + (part["cost"]["used_usd"] or 0)
        body["cost"]["limit_usd"] = None  # each feature key has its own limit; no one cap applies to the sum
        body["key_name"] = f"{body['key_name']} + {len(read)} of {len(features)} feature keys"
    body["as_of"] = datetime.now(timezone.utc).isoformat()
    _USAGE_CACHE.update(at=time.monotonic(), body=body)
    return body


async def _refresh_usage_quietly() -> None:
    try:
        await _read_usage()
    except UsageUnavailable:
        pass  # already logged; the last reading keeps being served


async def fetch_usage() -> dict:
    """This deployment's gateway key: its tokens and cost this month, and each
    provider account's remaining quota, from OmniRoute's self-service
    GET /v1/me/status (the key's default `self:usage` scope -- no management
    key needed). Provider quotas are the gateway's shared accounts, not this
    key's share. Shared by the Settings sheet and Telegram's /usage; raises
    UsageUnavailable.

    OmniRoute polls every provider's quota API live on that call (3-5 s), so
    a reading older than a minute is still answered at once, with its
    `as_of` and `refreshing: true` (the page asks again), while one
    background refresh fetches the next. Only the first call of a process
    waits on the gateway."""
    global _USAGE_REFRESH
    body = _USAGE_CACHE.get("body")
    if body is None:
        return await _read_usage()
    if time.monotonic() - _USAGE_CACHE["at"] < USAGE_CACHE_SECONDS:
        return body
    if _USAGE_REFRESH is None or _USAGE_REFRESH.done():
        _USAGE_REFRESH = asyncio.create_task(_refresh_usage_quietly())
    return {**body, "refreshing": True}


FEATURE_USAGE_SECONDS = 300  # each read polls every provider's quota (3-5 s)
FEATURE_ALERT = 0.8
_FEATURE_USAGE: dict = {}


async def fetch_feature_usage() -> dict:
    """Per feature (Phase 17.2.5): its own gateway key's tokens and cost in
    the key's budget window (the day, once OmniRoute has a daily limit on it;
    else the month), and `alert` at FEATURE_ALERT of that limit. A key that
    cannot be read is {"error": ...}."""
    keys = settings.OMNIROUTE_FEATURE_KEYS
    if not keys:
        return {}
    if _FEATURE_USAGE and time.monotonic() - _FEATURE_USAGE["at"] < FEATURE_USAGE_SECONDS:
        return _FEATURE_USAGE["body"]

    async def one(client, key):
        try:
            resp = await client.get(f"{settings.OMNIROUTE_BASE_URL}/me/status",
                                    headers={"Authorization": f"Bearer {key}"})
            resp.raise_for_status()
        except httpx.HTTPError as e:
            return {"error": f"unreadable ({type(e).__name__})"}
        shaped = _shape_usage(resp.json())
        used, limit = shaped["cost"]["used_usd"] or 0, shaped["cost"]["limit_usd"]
        return {"tokens": shaped["tokens"]["total"], "used_usd": used, "limit_usd": limit,
                "alert": bool(limit) and used >= FEATURE_ALERT * limit}

    names = sorted(keys)
    async with httpx.AsyncClient(timeout=15.0) as client:
        rows = await asyncio.gather(*(one(client, keys[n]) for n in names))
    body = dict(zip(names, rows))
    _FEATURE_USAGE.update(at=time.monotonic(), body=body)
    return body


@router.get("/settings/omniroute-usage")
async def omniroute_usage(_admin: User = Depends(require_admin)):
    try:
        return await fetch_usage()
    except UsageUnavailable as exc:
        raise HTTPException(status_code=exc.status, detail=exc.detail)


@router.get("/settings/gemini-usage")
async def gemini_usage(_admin: User = Depends(require_admin)):
    from backend.database import db
    from backend.gemini_chat import read_usage

    return await read_usage(db.db, db.redis)


MODEL_TEST_TIMEOUT_SECONDS = 30


@router.post("/settings/omniroute-model/test")
async def test_omniroute_model(update: ModelUpdate, _admin: User = Depends(require_admin)):
    """One tiny prompt to `model` through the gateway, before anyone saves it.
    Calls the model directly: LLMService.get_completion turns a failure into
    a reply string, which would read as a pass here."""
    from langchain_core.messages import HumanMessage, SystemMessage
    from langchain_openai import ChatOpenAI

    from backend.prompts import render

    model = update.model.strip()
    if not model:
        raise HTTPException(status_code=400, detail="Model cannot be empty")
    name, base_url, keys = route(model, settings.OMNIROUTE_API_KEYS)
    if not keys:
        error = "No Gemini API key configured" if model.startswith(GOOGLE_PREFIX) else "No gateway key configured"
        return {"ok": False, "model": model, "latency_ms": None, "reply": None, "error": error}

    system, prompt = render("model_test")
    llm = ChatOpenAI(model=name, api_key=keys[0], base_url=base_url, **sampling(name), max_retries=0)
    started = time.monotonic()
    try:
        response = await asyncio.wait_for(
            llm.ainvoke([SystemMessage(content=system), HumanMessage(content=prompt)]),
            timeout=MODEL_TEST_TIMEOUT_SECONDS,
        )
    except asyncio.TimeoutError:
        error = f"No answer within {MODEL_TEST_TIMEOUT_SECONDS}s"
    except Exception as e:
        error = str(e)[:300]
    else:
        latency = round((time.monotonic() - started) * 1000)
        reply = (response.content or "").strip()[:200] if isinstance(response.content, str) else str(response.content)[:200]
        if not reply:
            return {"ok": False, "model": model, "latency_ms": latency, "reply": None, "error": "Empty reply"}
        return {"ok": True, "model": model, "latency_ms": latency, "reply": reply, "error": None}
    logger.warning(f"Model test failed for {model!r}: {error}")
    return {"ok": False, "model": model, "latency_ms": round((time.monotonic() - started) * 1000), "reply": None, "error": error}


class TierUpdate(BaseModel):
    tier: Literal["fast", "standard", "deep"]
    model: Optional[str] = None


@router.get("/settings/omniroute-tiers")
async def get_omniroute_tiers(app_settings: AppSettingsStore = Depends(get_app_settings_store)):
    """Which model each kind of task runs on. A tier left unset uses
    `fallback`, the single model below it. Fast: event tagging, symbol
    resolution, per-article sentiment. Standard: research reports and
    theses, index explanations. Deep: chat, portfolio review, news scoring
    and peers (see backend/tests/test_llm_call_tiers.py)."""
    return {
        "tiers": await app_settings.get_llm_tiers(),
        "fallback": await app_settings.get_llm_model() or settings.OMNIROUTE_MODEL,
        "features_off": await app_settings.get_features_off(),
    }


@router.post("/settings/omniroute-tiers")
async def set_omniroute_tier(
    update: TierUpdate,
    _admin: User = Depends(require_admin),
    app_settings: AppSettingsStore = Depends(get_app_settings_store),
):
    model = (update.model or "").strip() or None
    await app_settings.set_llm_tier(update.tier, model)
    logger.info(f"OmniRoute {update.tier} tier set to {model!r}.")
    return {"tier": update.tier, "model": model}


class FeatureSwitch(BaseModel):
    feature: Literal["news", "plan", "research", "chat", "portfolio", "learning"]  # app_settings.FEATURES
    enabled: bool


@router.post("/settings/llm-feature")
async def set_llm_feature(
    update: FeatureSwitch,
    _admin: User = Depends(require_admin),
    app_settings: AppSettingsStore = Depends(get_app_settings_store),
):
    """Phase 17.4.2: an LLM feature off makes no model calls anywhere (each
    caller takes its "LLM disabled" path); the handbook's AI panel shows its
    cost beside the switch. Other workers see it within 30 s."""
    await app_settings.set_feature(update.feature, update.enabled)
    logger.info(f"LLM feature {update.feature} {'on' if update.enabled else 'off'}.")
    return {"feature": update.feature, "enabled": update.enabled}


class LabSwitch(BaseModel):
    enabled: bool


@router.post("/settings/lab")
async def set_lab(
    update: LabSwitch,
    _admin: User = Depends(require_admin),
    app_settings: AppSettingsStore = Depends(get_app_settings_store),
):
    """The Lab switch (app_settings.lab_on): news
    entries, the strategy builder, the re-tune and nightly
    learning run only while it is on. Other workers see it within 30 s."""
    await app_settings.set_lab_enabled(update.enabled)
    logger.info(f"Lab {'on' if update.enabled else 'off'}.")
    return {"enabled": update.enabled}


# Angel One's REST flow needs no long-lived secret: the account password and
# TOTP are supplied fresh at connect time (backend/brokers/angel_one.py),
# never stored. Every other broker needs a real secret.
_NO_SECRET_REQUIRED = {"angel_one"}


class BrokerCredentialsUpdate(BaseModel):
    broker: str = "kite"
    api_key: str = Field(max_length=512)
    api_secret: Optional[str] = Field(default=None, max_length=512)
    extra: Optional[str] = Field(default=None, max_length=512)  # e.g. Upstox's registered redirect_uri

    @field_validator("broker")
    @classmethod
    def _known_broker(cls, value):
        if value not in BROKERS:
            raise ValueError("Unknown broker")
        return value


@router.get("/settings/broker-credentials")
async def get_broker_credentials(
    broker: str = "kite",
    user: User = Depends(get_current_user),
    store: BrokerCredentialStore = Depends(get_credential_store),
):
    """Never returns the secret -- only whether one is stored, and enough of
    the key to recognise which account it is."""
    return await store.status(user.id, broker)


@router.post("/settings/broker-credentials")
async def set_broker_credentials(
    update: BrokerCredentialsUpdate,
    user: User = Depends(get_current_user),
    store: BrokerCredentialStore = Depends(get_credential_store),
):
    api_key = update.api_key.strip()
    api_secret = (update.api_secret or "").strip()
    secret_required = update.broker not in _NO_SECRET_REQUIRED

    if not api_key or (secret_required and not api_secret):
        raise HTTPException(
            status_code=400,
            detail="API key is required" if not secret_required else "Both API key and secret are required",
        )

    try:
        await store.save(
            user.id, update.broker, api_key=api_key,
            api_secret=api_secret or "unused", extra=update.extra,
        )
    except CredentialEncryptionUnavailable:
        logger.error("Refused to store broker credentials: CREDENTIAL_ENCRYPTION_KEY unset")
        raise HTTPException(
            status_code=503,
            detail="Server is missing its credential encryption key; credentials were not saved",
        )

    return await store.status(user.id, update.broker)


@router.delete("/settings/broker-credentials")
async def delete_broker_credentials(
    broker: str = "kite",
    user: User = Depends(get_current_user),
    store: BrokerCredentialStore = Depends(get_credential_store),
):
    await store.delete(user.id, broker)
    return await store.status(user.id, broker)
