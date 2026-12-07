"""The news pipeline: store every market-relevant item, score what it moves,
and keep per-symbol, per-sector and market-wide sentiment fresh.

    poll (60s)     sources -> dedupe into Mongo `news_items` (status NEW)
    process (5min) NEW -> triage (ONE fast call, up to 150 headlines) -> TRIAGED or IRRELEVANT
                   TRIAGED -> score (ONE scoring call, up to 40 items, NEWS_LLM_CALLS_PER_DAY)
                           -> SCORED with impacts[] on market/sectors/symbols
                   -> aggregate -> Redis sentiment:{SYM}, sector_sentiment:{S},
                      market:sentiment

`sentiment:{SYM}` is what the engine and scans already read for the AI half
of conviction (backend/ai/sentiment.py): 0.6 * company + 0.25 * the stock's
sector + 0.15 * the Indian market, each the impact- and recency-weighted
mean of the impacts on that target over WINDOW. Each impact is first scaled
by its item's learned theme weight (backend/datalayer/outcomes.py, 0.5-1.5). It is still the single
ai_score input composite.py caps at AI_CAP, not a second conviction formula.
"""

import asyncio
import hashlib
import json
import logging
import re
import time
from collections import defaultdict
from datetime import datetime, timedelta, timezone
from typing import Callable, Literal, Optional

import pandas as pd

from pydantic import BaseModel, ValidationError

from backend.ai.sentiment import weighted_sentiment
from backend.ai.analyst import _extract_json
from backend.datalayer.headlines import _title_key
from backend.configs.settings import settings
from backend.datalayer import lexicon, news_sources
from backend.datalayer.prices import priority_symbols
from backend.llm import llm_failed, llm_service
from backend.marks import QUOTE_KEY
from backend.prompts import prompt_id, render

logger = logging.getLogger(__name__)

# Impact (1-10) at or above which an item is material: alerts, catalysts, "what moved".
MATERIALITY_THRESHOLD = 6
COLLECTION = "news_items"
NEW, TRIAGED, SCORED, IRRELEVANT, FAILED, STALE = "NEW", "TRIAGED", "SCORED", "IRRELEVANT", "FAILED", "STALE"
DEAD = "DEAD"  # FAILED after every retry: never tried again
SCOPES = ("COMPANY", "SECTOR", "MARKET", "MACRO", "GLOBAL")
MARKET_TARGET = "INDIA"

IRRELEVANT_TTL = timedelta(days=7)
RELEVANT_TTL = timedelta(days=730)  # kept as learning data (news -> price outcomes)
MAX_ATTEMPTS = 3
# A FAILED item goes back to its queue once per wait (since its last
# failure), behind fresh items; after the last one it is DEAD. A capped
# number per pass, so a pile of failures never eats a day's budget at once.
RETRY_AFTER = (timedelta(hours=1), timedelta(hours=6), timedelta(hours=24))
RETRIES_PER_PASS = 20
# Stall alert (admin Telegram), in near_session only, once per condition per STALL_ALERT_TTL.
STALL_AFTER, STALL_BACKLOG, STALL_ALERT_TTL = timedelta(minutes=30), 500, 2 * 3600
# LLM calls are the cost, so each pass makes at most one call per stage
# over everything that piled up since the last pass: news reaches the
# scores within ~PROCESS_SECONDS instead of seconds, for ~2 calls a pass.
TRIAGE_BATCH, TRIAGE_CALLS_PER_PASS = 150, 1
SCORE_BATCH = 40
NOTE_SYMBOLS = 3  # price lines per item: an item tagging more is not about one stock
# A scoring call costs the same for 3 items as for 40, so scoring waits until a
# batch is worth it -- unless a held/watched name is waiting or the oldest
# item has waited SCORE_HOLD (market-wide news is at most one pass later).
SCORE_MIN_ITEMS = 20
SCORE_HOLD = timedelta(minutes=10)
SCORE_MAX_AGE = timedelta(days=3)  # older unscored items are not worth an LLM call
PROCESS_SECONDS = 5 * 60
# Outside the session (and its 45-min run-up) nothing trades on a score, so
# news is triaged and scored hourly in fuller batches instead of every pass.
OFF_PROCESS_SECONDS = 60 * 60
OFF_TRIAGE_CALLS = 2  # ~110 headlines/hour off-hours, one batch is usually enough

WINDOW = timedelta(days=60)
COMPANY_WEIGHT, SECTOR_WEIGHT, MARKET_WEIGHT = 0.6, 0.25, 0.15
SENTIMENT_TTL_SECONDS = 24 * 3600
AGGREGATE_EVERY_SECONDS = 10 * 60


# ---------------------------------------------------------------- following


def short_name(name: str) -> str:
    """'Reliance Industries Ltd.' -> 'Reliance Industries'."""
    return re.sub(r"\s+(ltd\.?|limited)$", "", name.strip(), flags=re.I).strip()


async def followed(db) -> tuple[dict[str, str], dict[str, str]]:
    """(symbol -> short company name, symbol -> sector) for the Nifty 200
    plus every held or watched symbol (those may have no sector)."""
    names, sector_of = {}, {}
    for row in news_sources.universe_rows():
        names[row["symbol"]] = short_name(row["name"])
        sector_of[row["symbol"]] = row["sector"]
    for symbol in await priority_symbols(db) - names.keys():
        doc = await db["instruments"].find_one({"exchange": "NSE", "tradingsymbol": symbol}, {"name": 1})
        names[symbol] = short_name((doc or {}).get("name") or symbol)
    return names, sector_of


# ------------------------------------------------------------------ tagging

# First words too common, or too often another company or thing, to stand
# for one followed company on their own ("Supreme Court", "Asian markets",
# "Federal Reserve", Oracle Corp, Hyundai Korea...).
_GENERIC = {"state", "power", "general", "national", "indian", "india", "united", "bharat", "union", "central",
            "global", "life", "new", "hindustan", "bank", "info", "max", "oil", "gas", "steel", "motor", "motors",
            "aditya", "asian", "avenue", "container", "federal", "indus", "multi", "oracle", "persistent", "premier",
            "solar", "supreme", "punjab", "eternal", "hitachi", "hyundai", "bosch", "varun", "vishal", "phoenix",
            "ashok", "kalyan", "cochin", "jindal", "mankind", "nestle", "colgate", "oberoi", "prestige"}
# Names that are also something else in market news (BSE the exchange and
# its Sensex): tagged only by filings and their own Google search.
_NO_ALIAS = {"BSE"}


def build_aliases(names: dict[str, str]) -> list[tuple[re.Pattern, str]]:
    """Regexes that find a company in a headline: its short name, its first
    word when no other followed company shares it, and its ticker (matched
    case-sensitively, 3+ characters)."""
    firsts = defaultdict(set)
    for symbol, name in names.items():
        firsts[name.split()[0].lower()].add(symbol)
    aliases = []
    for symbol, name in names.items():
        if symbol in _NO_ALIAS:
            continue
        words = {name.lower()}
        first = name.split()[0].lower()
        if len(firsts[first]) == 1 and len(first) >= 5 and first not in _GENERIC:
            words.add(first)
        for word in words:
            # "Reserve Bank of India" is not Bank of India.
            guard = r"(?<!reserve )" if word.startswith("bank") else ""
            aliases.append((re.compile(guard + r"\b" + re.escape(word) + r"\b", re.I), symbol))
        if len(symbol) >= 3:
            aliases.append((re.compile(r"\b" + re.escape(symbol) + r"\b"), symbol))
    return aliases


# Words of a company name that say nothing about which company it is.
_CORPORATE = {"ltd", "limited", "industries", "technologies", "enterprises", "corporation", "corp", "company",
              "services", "finance", "financial", "holdings", "and", "the"}


def names_company(text: str, name: str, symbol: str) -> bool:
    """A company search result that names the company searched for: its
    ticker, or any distinctive word of its name as a word prefix ("Airtel"
    for Bharti Airtel, "HCL" in "HCLTech"). Looser than `tag`, which must
    pick a company out of every headline; here the search already did."""
    words = [w for w in re.findall(r"[A-Za-z]+", name) if len(w) >= 3 and w.lower() not in _GENERIC | _CORPORATE]
    return (any(re.search(r"\b" + re.escape(w), text, re.I) for w in words)
            or re.search(r"\b" + re.escape(symbol) + r"\b", text) is not None)


def tag(text: str, aliases) -> list[str]:
    return sorted({symbol for pattern, symbol in aliases if pattern.search(text)})


# ------------------------------------------------------------------- ingest


def item_id(title: str) -> str:
    """One document per story, however many sources carry it."""
    return hashlib.sha1(_title_key(title).encode()).hexdigest()


REF_IMPACTS = 4


def ref(doc: dict) -> dict:
    """What a list page needs to show a stored item's analysis like the News tab: its id (for /news/:id) and
    its strongest impacts, {type, target, direction, impact} each, strongest first."""
    top = sorted(doc.get("impacts") or [], key=lambda i: -(i.get("impact") or 0))[:REF_IMPACTS]
    _id = doc.get("_id")
    return {"id": None if _id is None else str(_id), "impacts": [{k: i.get(k) for k in ("type", "target", "direction", "impact")} for i in top]}


async def ensure_indexes(db) -> None:
    coll = db[COLLECTION]
    await coll.create_index("expire_at", expireAfterSeconds=0)
    await coll.create_index([("status", 1), ("fetched_at", 1)])
    await coll.create_index([("impacts.target", 1), ("published_at", -1)])
    await coll.create_index([("symbols", 1), ("published_at", -1)])
    await coll.create_index([("published_at", -1)])
    await db["news_outcomes"].create_index("base_at")


async def store(db, items: list[dict], aliases, now: Optional[datetime] = None,
                names: Optional[dict[str, str]] = None, coll: str = COLLECTION) -> int:
    """Upserts `items`; returns how many were new. A story seen again only
    gains the new feed and symbols. NSE filings skip triage: they are about
    the named company by construction."""
    now = now or datetime.now(timezone.utc)
    new = 0
    for item in items:
        text = f"{item['title']} {item['content'][:200]}"
        given = set(item["symbols"])
        if item["feed"] == "gnews_symbol":
            # A Google search for one company also returns stories that never
            # name it (a US T-bill story under "Adani Power"): keep its tag only
            # when the story does.
            given = {s for s in given if s in _NO_ALIAS or names_company(text, (names or {}).get(s, s), s)}
        symbols = sorted(given | set(tag(text, aliases)))
        filing = item["feed"] == "nse"
        insert = {
            "title": item["title"], "url": item["url"], "source": item["source"],
            "published_at": item["published_at"], "content": item["content"], "scope_hint": item["scope_hint"],
            "fetched_at": now, "attempts": 0,
            "status": TRIAGED if filing else NEW,
            "expire_at": now + (RELEVANT_TTL if filing else IRRELEVANT_TTL),
            **({"relevant": True, "scope": "COMPANY", "themes": [], "region": "IN", "triaged_at": now} if filing else {}),
        }
        result = await db[coll].update_one(
            {"_id": item_id(item["title"])},
            {"$setOnInsert": insert, "$addToSet": {"symbols": {"$each": symbols}, "feeds": item["feed"]}},
            upsert=True,
        )
        new += result.upserted_id is not None
    return new


# ---------------------------------------------------------------------- LLM


class _Triage(BaseModel):
    index: int
    scope: str = "MARKET"
    themes: list[str] = []
    region: str = "OTHER"


class _Triages(BaseModel):
    items: list[_Triage] = []


class _Impact(BaseModel):
    type: Literal["market", "sector", "symbol"]
    target: str
    direction: float
    impact: float
    horizon: str = "days"
    priced_in: Optional[float] = None


class _Scored(BaseModel):
    index: int
    event: str = ""
    impacts: list[_Impact] = []


class _Scores(BaseModel):
    items: list[_Scored] = []


async def _fast(system: str, user: str) -> str:
    # Triage only sorts headlines into relevant or not: the cheap model.
    return await llm_service.get_completion(user, system_prompt=system, task="news.triage")


async def _score(system: str, user: str) -> str:
    # Replay of 400 outcomes, 2026-11-08: the standard model at low thinking matched the deep one at 36% of its cost.
    return await llm_service.get_completion(user, system_prompt=system, task="news.score")


_OUTAGE = object()  # the LLM never answered: not the items' fault, so no attempt is counted


async def _ask(prompt: str, complete, model, **values):
    """One prompt, retried once on invalid JSON; None if still invalid,
    _OUTAGE if the provider is down or disabled."""
    system, user = render(prompt, **values)
    for attempt in (1, 2):
        response = await complete(system, user)
        if llm_failed(response):
            logger.warning("%s: LLM unavailable, batch left for the next tick: %s", prompt, response[:200])
            return _OUTAGE
        try:
            return model.model_validate_json(_extract_json(response))
        except (ValueError, ValidationError) as exc:
            logger.warning("%s: invalid response (attempt %d): %s", prompt, attempt, exc)
    return None


async def _failed(db, ids: list[str], now: datetime, coll: str = COLLECTION) -> None:
    await db[coll].update_many({"_id": {"$in": ids}}, {"$inc": {"attempts": 1}})
    await db[coll].update_many({"_id": {"$in": ids}, "attempts": {"$gte": MAX_ATTEMPTS}},
                                     {"$set": {"status": FAILED, "failed_at": now}})


async def retry_failed(db, now: datetime) -> int:
    """Requeues FAILED items whose next retry is due (one more attempt each,
    back to the stage that failed); too old to score is STALE, out of
    retries is DEAD. Returns how many were requeued."""
    coll = db[COLLECTION]
    await coll.update_many({"status": FAILED, "published_at": {"$lt": now - SCORE_MAX_AGE}},
                           {"$set": {"status": STALE}})
    await coll.update_many({"status": FAILED, "retries": {"$gte": len(RETRY_AFTER)}}, {"$set": {"status": DEAD}})
    # Rows failed before failed_at existed start the schedule now.
    await coll.update_many({"status": FAILED, "failed_at": {"$exists": False}}, {"$set": {"failed_at": now}})
    due = [{"retries": n or None, "failed_at": {"$lte": now - wait}} for n, wait in enumerate(RETRY_AFTER)]
    docs = await coll.find({"status": FAILED, "$or": due}, {"triaged_at": 1}).sort("failed_at", 1).limit(
        RETRIES_PER_PASS).to_list(length=None)
    for doc in docs:
        await coll.update_one({"_id": doc["_id"]}, {
            "$set": {"status": TRIAGED if doc.get("triaged_at") else NEW, "attempts": MAX_ATTEMPTS - 1},
            "$inc": {"retries": 1}})
    return len(docs)


async def _triage_batch(db, docs: list[dict], now: datetime, coll: str = COLLECTION) -> None:
    listing = "\n".join(f"[{i}] [{d['scope_hint']}] {d['title']} ({d['source']})" for i, d in enumerate(docs))
    result = await _ask("triage_news", _fast, _Triages, items=listing)
    if result is _OUTAGE:
        return
    if result is None:
        await _failed(db, [d["_id"] for d in docs], now, coll)
        return
    kept = {t.index: t for t in result.items}
    for i, doc in enumerate(docs):
        t = kept.get(i)
        if t is not None:
            await db[coll].update_one({"_id": doc["_id"]}, {"$set": {
                "status": TRIAGED, "attempts": 0, "relevant": True, "scope": t.scope if t.scope in SCOPES else doc["scope_hint"],
                "themes": t.themes[:3], "region": t.region, "triaged_at": now, "expire_at": now + RELEVANT_TTL}})
        else:
            await db[coll].update_one({"_id": doc["_id"]}, {"$set": {
                "status": IRRELEVANT, "relevant": False, "triaged_at": now}})


# D10 hybrid (owner, 2026-12-07): the rules decide the clear cases, the LLM only the rest. The audit
# measured no lift for the LLM over these rules (docs/audits/2026-12-07-reliability-audit.md, Phase 2).
MARKET_WORDS = re.compile(r"\b(nifty|sensex|bse|nse|stocks?|shares?|markets?|ipos?|sebi|rbi|repo rate|rupee|fiis?|diis?|"
                          r"inflation|gdp|earnings|q[1-4]|dividends?|buyback|crude|brent)\b", re.I)


def rule_scope(doc: dict) -> Optional[str]:
    """The scope the rules give an item they keep (a followed symbol, or a market word in the title), else
    None: the LLM triages it. Scope is the feed's hint, else COMPANY when it names a stock."""
    if not (doc.get("symbols") or MARKET_WORDS.search(doc.get("title") or "")):
        return None
    hint = doc.get("scope_hint")
    return hint if hint in SCOPES else ("COMPANY" if doc.get("symbols") else "MARKET")


async def triage(db, now: Optional[datetime] = None, calls: int = TRIAGE_CALLS_PER_PASS) -> int:
    now = now or datetime.now(timezone.utc)
    await retry_failed(db, now)
    kept = 0
    async for doc in db[COLLECTION].find({"status": NEW}):
        scope = rule_scope(doc)
        if scope:
            kept += 1
            await db[COLLECTION].update_one({"_id": doc["_id"]}, {"$set": {
                "status": TRIAGED, "attempts": 0, "relevant": True, "scope": scope, "themes": [],
                "region": "OTHER" if scope == "GLOBAL" else "IN", "triaged_by": "rule", "triaged_at": now,
                "expire_at": now + RELEVANT_TTL}})
    # Retried items (retries set) after fresh ones; a missing field sorts first.
    docs = await db[COLLECTION].find({"status": NEW}).sort([("retries", 1), ("fetched_at", 1)]).limit(
        TRIAGE_BATCH * calls).to_list(length=None)
    batches = [docs[i:i + TRIAGE_BATCH] for i in range(0, len(docs), TRIAGE_BATCH)]
    await asyncio.gather(*(_triage_batch(db, b, now) for b in batches))
    await _prune(db, now)
    return kept + len(docs)


# Measured on 3 days of prod (2,443 scored): 0.7 caught 71 rewrites of one
# story and nothing else; 0.5 merged different companies' filings.
DUP_JACCARD, DUP_WINDOW = 0.7, timedelta(hours=24)
_STOP = {"the", "and", "for", "from", "with", "its", "after", "over", "amid", "says", "said", "india", "indian"}


def _words(title: str) -> set[str]:
    return {w for w in re.findall(r"[a-z0-9]+", _title_key(title)) if len(w) > 2 and w not in _STOP}


def _skip_reason(doc: dict, seen: list[set[str]]) -> Optional[str]:
    """Why a triaged item is not worth a scoring call, or None. Hindi/regional
    copies repeat English stories; a company we follow no symbol of moves no
    score; a rewrite of a story already scored or queued adds nothing."""
    if sum(ord(c) > 0x2FF for c in doc["title"]) > 5:
        return "other_script"
    if doc.get("scope") == "COMPANY" and not doc.get("symbols"):
        return "unfollowed"
    words = _words(doc["title"])
    if words and any(len(words & s) / len(words | s) >= DUP_JACCARD for s in seen):
        return "duplicate"
    seen.append(words)
    return None


async def _prune(db, now: datetime) -> None:
    """Marks TRIAGED items that scoring would waste a scoring call on IRRELEVANT."""
    # ponytail: O(pending x day's stories) title compare, ~1k x 1k per pass; index by word if news volume grows 10x.
    seen = [_words(d["title"]) async for d in db[COLLECTION].find(
        {"status": SCORED, "scored_at": {"$gte": now - DUP_WINDOW}}, {"title": 1})]
    async for doc in db[COLLECTION].find({"status": TRIAGED}).sort("published_at", 1):
        reason = _skip_reason(doc, seen)
        if reason:
            await db[COLLECTION].update_one({"_id": doc["_id"]}, {"$set": {
                "status": IRRELEVANT, "relevant": False, "skip_reason": reason,
                "expire_at": now + IRRELEVANT_TTL}})


def valid_impacts(impacts: list[_Impact], symbols: set[str], sectors: set[str]) -> list[dict]:
    """Drops targets outside the known market/sectors/symbols and clamps the
    numbers: a hallucinated sector or a 12/10 impact never reaches a score."""
    out = []
    for i in impacts:
        if (i.type == "market" and i.target.upper() != MARKET_TARGET) or \
           (i.type == "sector" and i.target not in sectors) or \
           (i.type == "symbol" and i.target.upper() not in symbols):
            continue
        out.append({
            "type": i.type, "target": MARKET_TARGET if i.type == "market" else
            (i.target.upper() if i.type == "symbol" else i.target),
            "direction": max(-1.0, min(1.0, i.direction)), "impact": max(0.0, min(10.0, i.impact)),
            "horizon": i.horizon if i.horizon in ("intraday", "days", "weeks") else "days",
            "priced_in": None if i.priced_in is None else max(0.0, min(1.0, i.priced_in)),
        })
    return out


async def price_notes(db, docs, ltp_of: Callable[[dict, str], Optional[float]]) -> dict[str, str]:
    """item id -> what its tagged stocks' prices did, as of before the model reads it: the move from
    the last close before publication to `ltp_of(doc, symbol)`, and the 5 sessions before that. Only
    prices at or before publication plus that one quote, so a replay of old news sees no future. A
    failed read leaves the item without a note, which the prompt reads as "no price given"."""
    from backend.datalayer import bars
    from backend.datalayer.outcomes import CLOSE
    from backend.engine.session import IST

    def last_close_day(doc):
        published = doc["published_at"]
        at = (published if published.tzinfo else published.replace(tzinfo=timezone.utc)).astimezone(IST)
        return at.date() if at.time() >= CLOSE else at.date() - timedelta(days=1)

    tagged = {d["_id"]: d.get("symbols", [])[:NOTE_SYMBOLS] for d in docs}
    symbols = sorted({s for group in tagged.values() for s in group})
    if not symbols:
        return {}
    try:
        days = [last_close_day(d) for d in docs]
        frames = await bars.read(db, symbols, min(days) - timedelta(days=14), today=max(days))
    except Exception as exc:
        logger.warning("news price notes: %s", exc)
        return {}
    notes = {}
    for doc, day in zip(docs, days):
        parts = []
        for symbol in tagged[doc["_id"]]:
            frame = frames.get(symbol)
            closes = frame[frame.index <= pd.Timestamp(day)]["close"] if frame is not None else ()
            if not len(closes):
                continue
            close, ltp = float(closes.iloc[-1]), ltp_of(doc, symbol)
            bits = [f"{ltp / close - 1:+.1%} since the last close before this news"] if ltp else []
            if len(closes) > 5:
                bits.append(f"{close / float(closes.iloc[-6]) - 1:+.1%} over the 5 sessions before it")
            if bits:
                parts.append(f"{symbol} " + ", ".join(bits))
        if parts:
            notes[doc["_id"]] = "; ".join(parts)
    return notes


def score_lines(docs, names, sector_of, notes: dict[str, str]) -> str:
    lines = []
    for i, d in enumerate(docs):
        tagged = "; ".join(f"{s} ({names.get(s, s)}, {sector_of.get(s, 'sector unknown')})" for s in d.get("symbols", []))
        price = f"\nPrice: {notes[d['_id']]}" if d["_id"] in notes else ""
        lines.append(f"[{i}] ({d.get('scope', d.get('scope_hint'))}) {d['title']}\n{(d.get('content') or '')[:400]}\n"
                     f"Tagged: {tagged or 'none'}{price}")
    return "\n\n".join(lines)


async def _score_batch(db, docs, names, sector_of, sectors, now, coll: str = COLLECTION, tier: str = "standard", redis=None) -> None:
    ltps = {}
    if redis is not None:
        wanted = sorted({s for d in docs for s in d.get("symbols", [])[:NOTE_SYMBOLS]})
        raws = await redis.mget([QUOTE_KEY.format(s) for s in wanted]) if wanted else []
        ltps = {s: json.loads(r)["ltp"] for s, r in zip(wanted, raws) if r}
    notes = await price_notes(db, docs, lambda _doc, symbol: ltps.get(symbol))
    result = await _ask("score_market_news", _score if tier == "standard" else _fast, _Scores, sectors=", ".join(sectors), items=score_lines(docs, names, sector_of, notes))
    if result is _OUTAGE:
        return
    if result is None:
        await _failed(db, [d["_id"] for d in docs], now, coll)
        return
    scored = {s.index: s for s in result.items}
    # The model that scored (tier's, or a use_model override), so the accuracy report can compare scorers.
    from backend.llm import model_for

    model = await model_for(tier, "news.score" if tier == "standard" else "news.triage")
    for i, doc in enumerate(docs):
        s = scored.get(i)
        impacts = valid_impacts(s.impacts, set(names), set(sectors)) if s else []
        await db[coll].update_one({"_id": doc["_id"]}, {"$set": {
            "status": SCORED, "impacts": impacts, "event": (s.event if s else "")[:120], "scored_at": now,
            "model": model, "prompt": prompt_id("score_market_news"), "material": any(i["impact"] >= MATERIALITY_THRESHOLD for i in impacts)}})


def rule_impacts(doc: dict, names: dict[str, str]) -> Optional[list[dict]]:
    """The lexicon's read of a title, as impacts on its followed symbols (or on the market for market-wide
    news), or None when the lexicon finds no sign or there is no target: the LLM scores it then.
    ponytail: impact = 3 + 2 x |strength|, so an event phrase or two lexicon words reach MATERIALITY_THRESHOLD;
    the audit found the LLM's impact uncorrelated with move size, so neither is measured better."""
    strength = lexicon.score(doc.get("title") or "")
    if not strength:
        return None
    symbols = [s for s in doc.get("symbols", []) if s in names][:NOTE_SYMBOLS]
    if symbols:
        targets = [("symbol", s) for s in symbols]
    elif doc.get("scope") in ("MARKET", "MACRO", "GLOBAL"):
        targets = [("market", MARKET_TARGET)]
    else:
        return None
    direction, impact = max(-1.0, min(1.0, strength / 4)), min(10.0, 3.0 + 2 * abs(strength))
    return [{"type": t, "target": x, "direction": direction, "impact": impact, "horizon": "days", "priced_in": None}
            for t, x in targets]


async def rule_score(db, names: dict[str, str], now: Optional[datetime] = None) -> int:
    """Scores every waiting item the lexicon can read, with no LLM call; the rest wait for `score`."""
    now = now or datetime.now(timezone.utc)
    done = 0
    async for doc in db[COLLECTION].find({"status": TRIAGED, "published_at": {"$gte": now - SCORE_MAX_AGE}}):
        impacts = rule_impacts(doc, names)
        if impacts is None:
            continue
        done += 1
        await db[COLLECTION].update_one({"_id": doc["_id"]}, {"$set": {
            "status": SCORED, "impacts": impacts, "event": doc["title"][:120], "scored_at": now, "model": "lexicon",
            "prompt": lexicon.VERSION, "material": any(i["impact"] >= MATERIALITY_THRESHOLD for i in impacts)}})
    return done


async def score(db, names, sector_of, priority: set[str], calls: int, now: Optional[datetime] = None, redis=None) -> int:
    """Scores up to `calls` batches, held/watched names first, then market,
    macro and global news, then the rest; newest first within each; retried
    items after every fresh one."""
    now = now or datetime.now(timezone.utc)
    await db[COLLECTION].update_many({"status": TRIAGED, "published_at": {"$lt": now - SCORE_MAX_AGE}},
                                     {"$set": {"status": STALE}})
    docs = await db[COLLECTION].find({"status": TRIAGED}).sort("published_at", -1).limit(500).to_list(length=None)
    docs.sort(key=lambda d: (bool(d.get("retries")), 0 if priority & set(d.get("symbols", [])) else
                             1 if d.get("scope") in ("MARKET", "MACRO", "GLOBAL") else 2))
    docs = docs[:SCORE_BATCH * calls]
    sectors = news_sources.sectors()
    batches = [docs[i:i + SCORE_BATCH] for i in range(0, len(docs), SCORE_BATCH)]
    await asyncio.gather(*(_score_batch(db, b, names, sector_of, sectors, now, redis=redis) for b in batches))
    return len(docs)


# ---------------------------------------------------------------- aggregate


def _blend(company: Optional[float], sector: Optional[float], market: Optional[float]) -> float:
    value = COMPANY_WEIGHT * (company or 0.0) + SECTOR_WEIGHT * (sector or 0.0) + MARKET_WEIGHT * (market or 0.0)
    return max(-1.0, min(1.0, value))


async def aggregate(db, redis, names: dict[str, str], sector_of: dict[str, str], now: Optional[datetime] = None) -> dict:
    """Recomputes every followed symbol's sentiment, every sector's, and
    the market's from the scored items in WINDOW, and writes them."""
    from backend.datalayer.accuracy import news_direction_trusted
    from backend.datalayer.outcomes import item_weight, load_weights

    if not await news_direction_trusted(db):
        # Unproven direction is not a reading: absent keys are what every reader already treats as no news.
        stale = ["market:sentiment", *(f"sector_sentiment:{s}" for s in news_sources.sectors()),
                 *(f"sentiment:{s}" for s in names)]
        await redis.delete(*stale)
        return {"market": None, "sectors": {}, "symbols": {}, "trusted": False}
    now = now or datetime.now(timezone.utc)
    weights = await load_weights(redis)
    points = defaultdict(list)
    cursor = db[COLLECTION].find({"status": SCORED, "published_at": {"$gte": now - WINDOW}},
                                 {"impacts": 1, "published_at": 1, "event": 1, "title": 1, "scope": 1, "themes": 1})
    async for doc in cursor:
        published = doc["published_at"]
        if published.tzinfo is None:
            published = published.replace(tzinfo=timezone.utc)
        for i in doc.get("impacts", []):
            weight = item_weight(weights, doc.get("scope"), doc.get("themes"), i["direction"])
            points[(i["type"], i["target"])].append((published, i["direction"], i["impact"] * weight))

    def mean(key):
        return weighted_sentiment(points.get(key, []), now)

    market = mean(("market", MARKET_TARGET))
    sectors = {s: mean(("sector", s)) for s in news_sources.sectors()}
    # No company, sector or market news at all is "no data" (key absent), not a 0.0 neutral reading.
    symbols = {}
    for s in names:
        parts = (mean(("symbol", s)), sectors.get(sector_of.get(s)), market)
        if any(v is not None for v in parts):
            symbols[s] = _blend(*parts)

    async with redis.pipeline(transaction=False) as pipe:
        pipe.set("market:sentiment", json.dumps({"score": market, "n": len(points.get(("market", MARKET_TARGET), [])),
                                                 "at": now.timestamp()}), ex=SENTIMENT_TTL_SECONDS)
        for sector, value in sectors.items():
            pipe.set(f"sector_sentiment:{sector}", json.dumps({
                "score": value, "n": len(points.get(("sector", sector), [])), "at": now.timestamp()}),
                ex=SENTIMENT_TTL_SECONDS)
        for symbol, value in symbols.items():
            pipe.set(f"sentiment:{symbol}", value, ex=SENTIMENT_TTL_SECONDS)
        await pipe.execute()
    return {"market": market, "sectors": sectors, "symbols": symbols}


# -------------------------------------------------------------------- loops

_indexed = False
_aliases: tuple[frozenset, list] = (frozenset(), [])
_last_aggregate = 0.0
_last_llm_pass = 0.0


async def poll_loop(db, redis) -> None:
    global _indexed, _aliases
    if not _indexed:
        await ensure_indexes(db)
        _indexed = True
    names, _ = await followed(db)
    key = frozenset(names.items())
    if key != _aliases[0]:
        _aliases = (key, build_aliases(names))
    items = await news_sources.poll(await priority_symbols(db), names)
    new = await store(db, items, _aliases[1], names=names)
    if new:
        logger.info("ingest news: %d new of %d fetched", new, len(items))


async def _deep_budget(redis, wanted: int) -> int:
    """Reserves up to `wanted` scoring calls from today's (IST) allowance,
    NEWS_LLM_CALLS_PER_DAY; past it the backlog waits for tomorrow (and goes
    STALE after SCORE_MAX_AGE) rather than eating the shared LLM quota."""
    from backend.engine.session import IST

    key = f"news:deep_calls:{datetime.now(timezone.utc).astimezone(IST).date().isoformat()}"
    used = int(await redis.get(key) or 0)
    granted = max(0, min(wanted, settings.NEWS_LLM_CALLS_PER_DAY - used))
    if granted:
        await redis.incrby(key, granted)
        await redis.expire(key, 2 * 86400)
    return granted


async def _score_due(db, priority: set[str], now: datetime) -> bool:
    pending = {"status": TRIAGED}
    return bool(
        await db[COLLECTION].count_documents(pending, limit=SCORE_MIN_ITEMS) >= SCORE_MIN_ITEMS
        or await db[COLLECTION].count_documents({**pending, "symbols": {"$in": list(priority)}}, limit=1)
        or await db[COLLECTION].count_documents({**pending, "triaged_at": {"$lte": now - SCORE_HOLD}}, limit=1))


def _minutes(now: datetime, at: Optional[datetime]) -> Optional[int]:
    if at is None:
        return None
    return int((now - (at if at.tzinfo else at.replace(tzinfo=timezone.utc))) / timedelta(minutes=1))


async def lag(db, now: datetime) -> dict:
    """How far the pipeline is behind, and which stall conditions hold
    (`stalls`: {condition: text}). Retried items are excluded: they wait on purpose."""
    coll = db[COLLECTION]
    fresh_new, fresh_triaged = {"status": NEW, "retries": None}, {"status": TRIAGED, "retries": None}
    oldest_new = await coll.find_one(fresh_new, {"fetched_at": 1}, sort=[("fetched_at", 1)])
    oldest_triaged = await coll.find_one(fresh_triaged, {"triaged_at": 1}, sort=[("triaged_at", 1)])
    # Anything scored was published (so fetched) within SCORE_MAX_AGE: keeps the sort to a few days of rows.
    last = await coll.find_one({"status": SCORED, "fetched_at": {"$gte": now - SCORE_MAX_AGE - STALL_AFTER}},
                               {"scored_at": 1}, sort=[("scored_at", -1)])
    out = {
        "new_backlog": await coll.count_documents(fresh_new),
        "oldest_new_minutes": _minutes(now, (oldest_new or {}).get("fetched_at")),
        "triaged_waiting": await coll.count_documents(fresh_triaged),
        "oldest_triaged_minutes": _minutes(now, (oldest_triaged or {}).get("triaged_at")),
        "last_scored_minutes": _minutes(now, (last or {}).get("scored_at")),
        "failed": await coll.count_documents({"status": FAILED}),
        "dead": await coll.count_documents({"status": DEAD}),
    }
    limit = STALL_AFTER // timedelta(minutes=1)
    waited = max(out["oldest_new_minutes"] or 0, out["oldest_triaged_minutes"] or 0)
    stalls = {}
    if (out["oldest_new_minutes"] or 0) > limit:
        stalls["triage"] = f"News triage behind: oldest NEW item waited {out['oldest_new_minutes']} min"
    if out["new_backlog"] > STALL_BACKLOG:
        stalls["backlog"] = f"News backlog: {out['new_backlog']} NEW items waiting for triage"
    # An item has waited past the limit, so a quiet half hour with nothing to score is not a stall.
    if waited > limit and (out["last_scored_minutes"] is None or out["last_scored_minutes"] > limit):
        last_text = "none in the last 3 days" if out["last_scored_minutes"] is None else f"{out['last_scored_minutes']} min ago"
        stalls["score"] = f"News scoring stalled: last item scored {last_text}, items waiting {waited} min"
    return {**out, "stalls": stalls}


async def stall_alert(db, redis, now: datetime) -> list[str]:
    """Sends the admins one Telegram per stall condition per STALL_ALERT_TTL
    (the 2026-10-20..23 triage stall went unnoticed). Returns what was sent."""
    from backend.system.data_quality import _send_admins

    stalls = (await lag(db, now))["stalls"]
    sent = [text for key, text in stalls.items()
            if await redis.set(f"news:stall_alert:{key}", "1", nx=True, ex=STALL_ALERT_TTL)]
    if sent:
        await _send_admins(db, "⚠️ NeoTrade news pipeline\n" + "\n".join(f"• {t}" for t in sent))
    return sent


async def process_loop(db, redis) -> None:
    global _last_aggregate, _last_llm_pass
    from backend.engine.autorun import near_session

    names, sector_of = await followed(db)
    triaged = scored = 0
    now = datetime.now(timezone.utc)
    active = near_session(now)
    from backend.app_settings import feature_enabled

    # Switched off (Phase 17.4.2): no triage or scoring; items wait, then go STALE.
    enabled = await feature_enabled("news", db)
    if (active or time.time() - _last_llm_pass >= OFF_PROCESS_SECONDS) and enabled:
        _last_llm_pass = time.time()
        triaged = await triage(db, calls=TRIAGE_CALLS_PER_PASS if active else OFF_TRIAGE_CALLS)
        scored = await rule_score(db, names)
        priority = await priority_symbols(db)
        # Off-hours the pass is already hourly, so it scores whatever waits.
        calls = await _deep_budget(redis, 1) if await (_score_due(db, priority, now) if active else
                                                       db[COLLECTION].count_documents({"status": TRIAGED}, limit=1)) else 0
        scored += await score(db, names, sector_of, priority, calls, redis=redis) if calls else 0
    if scored or time.time() - _last_aggregate >= AGGREGATE_EVERY_SECONDS:
        await aggregate(db, redis, names, sector_of)
        _last_aggregate = time.time()
    if triaged or scored:
        logger.info("ingest news: triaged %d, scored %d", triaged, scored)
    # Off session the pass is hourly by design; switched off, waiting is intended.
    if active and enabled and redis is not None:
        try:
            await stall_alert(db, redis, datetime.now(timezone.utc))
        except Exception as exc:
            logger.exception("news stall check failed: %s", exc)
