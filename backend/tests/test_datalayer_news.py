import json
from datetime import datetime, timedelta, timezone

import pytest
from mongomock_motor import AsyncMongoMockClient

import pandas as pd

from backend.datalayer import bars, news, news_sources
from backend.prompts import prompt_id
from backend.scoring.composite import score_intent
from backend.core.models import Intent, Side

NOW = datetime(2026, 10, 5, 8, 0, tzinfo=timezone.utc)
NAMES = {"BANKINDIA": "Bank of India", "RELIANCE": "Reliance Industries", "IOC": "Indian Oil Corporation", "TCS": "Tata Consultancy Services",
         "TATASTEEL": "Tata Steel"}
SECTOR_OF = {"RELIANCE": "Oil Gas & Consumable Fuels", "IOC": "Oil Gas & Consumable Fuels",
             "TCS": "Information Technology", "TATASTEEL": "Metals & Mining"}


class FakeRedis:
    def __init__(self):
        self.data = {}

    async def set(self, key, value, ex=None, nx=False, **_):
        if nx and key in self.data:
            return None
        self.data[key] = value
        return True

    async def get(self, key):
        return self.data.get(key)

    async def hset(self, key, mapping):
        self.data.setdefault(key, {}).update({k: str(v) for k, v in mapping.items()})

    async def hgetall(self, key):
        return dict(self.data.get(key) or {})

    async def scan_iter(self, match="*", **_):
        import fnmatch
        for key in list(self.data):
            if fnmatch.fnmatch(key, match):
                yield key

    async def mget(self, keys):
        return [self.data.get(k) for k in keys]

    async def delete(self, *keys):
        for key in keys:
            self.data.pop(key, None)

    async def incrby(self, key, n):
        self.data[key] = int(self.data.get(key, 0)) + n
        return self.data[key]  # as real Redis does

    async def expire(self, key, seconds):
        pass

    def pipeline(self, transaction=False):
        redis = self

        class _Pipe:
            async def __aenter__(self):
                self.ops = []
                return self

            async def __aexit__(self, *exc):
                return False

            def set(self, *a, **kw):
                self.ops.append((a, kw))

            async def execute(self):
                for a, kw in self.ops:
                    await redis.set(*a, **kw)

        return _Pipe()


@pytest.fixture
def mongo():
    return AsyncMongoMockClient()["test_db"]


@pytest.fixture(autouse=True)
def sectors(monkeypatch):
    monkeypatch.setattr(news_sources, "sectors", lambda: sorted(set(SECTOR_OF.values())))


def _item(title, feed="et_markets", symbols=(), published=NOW, scope="MARKET"):
    return {"title": title, "url": "https://x/" + title, "source": "ET", "published_at": published,
            "content": "", "feed": feed, "scope_hint": scope, "symbols": list(symbols)}


def _llm(monkeypatch, *responses):
    calls = []
    replies = list(responses)

    async def complete(system, user):
        calls.append(user)
        return json.dumps(replies.pop(0))

    monkeypatch.setattr(news, "_fast", complete)
    monkeypatch.setattr(news, "_score", complete)
    return calls


def test_tagging_finds_names_unique_first_words_and_tickers_only():
    aliases = news.build_aliases(NAMES)
    assert news.tag("Reliance shares jump after Jio deal", aliases) == ["RELIANCE"]
    assert news.tag("TCS wins a $1bn order", aliases) == ["TCS"]
    assert news.tag("Tata group plans new fab", aliases) == []          # "Tata" is shared: no guess
    assert news.tag("Indian equities fall", aliases) == []              # generic first word
    assert news.tag("tcs is not a ticker in lower case", aliases) == []
    assert news.tag("Reserve Bank of India holds rates", aliases) == []
    assert news.tag("Bank of India raises MCLR", aliases) == ["BANKINDIA"]


def test_rss_and_nse_parsing():
    from email.utils import format_datetime

    fresh = (datetime.now(timezone.utc) - timedelta(hours=1)).replace(microsecond=0)
    xml = b"""<rss><channel>
      <item><title>Brent jumps 6%</title><link>https://a</link><pubDate>""" + format_datetime(fresh, usegmt=True).encode() + b"""</pubDate>
            <description>&lt;p&gt;Oil &lt;b&gt;up&lt;/b&gt;&lt;/p&gt;</description></item>
      <item><title>Old story</title><pubDate>Mon, 01 Jan 2024 07:00:00 GMT</pubDate></item>
    </channel></rss>"""
    [item] = news_sources.parse_rss(xml, "cnbc_world", "GLOBAL")
    assert item["title"] == "Brent jumps 6%" and item["content"] == "Oil up"
    assert item["published_at"] == fresh

    rows = [{"symbol": "TCS", "desc": "Outcome of Board Meeting", "sm_name": "TCS Ltd", "sort_date": "2026-10-05 13:30:00",
             "attchmntText": "Dividend declared", "attchmntFile": "https://f"},
            {"symbol": "TCS", "desc": "Copy of Newspaper Publication", "sort_date": "2026-10-05 13:30:00"},
            {"symbol": "ZZZ", "desc": "Outcome of Board Meeting", "sort_date": "2026-10-05 13:30:00"}]
    [filing] = news_sources.parse_nse(rows, {"TCS"})
    assert filing["symbols"] == ["TCS"] and filing["published_at"] == datetime(2026, 10, 5, 8, 0, tzinfo=timezone.utc)


async def test_store_dedupes_across_sources_and_filings_skip_triage(mongo):
    aliases = news.build_aliases(NAMES)
    assert await news.store(mongo, [_item("Reliance hits record - ET"), _item("Reliance hits record - Mint", feed="mint")],
                            aliases, now=NOW) == 1
    doc = await mongo[news.COLLECTION].find_one()
    assert doc["symbols"] == ["RELIANCE"] and sorted(doc["feeds"]) == ["et_markets", "mint"]
    assert doc["status"] == news.NEW and doc["expire_at"] == NOW + news.IRRELEVANT_TTL

    await news.store(mongo, [_item("TCS: Outcome of Board Meeting", feed="nse", symbols=["TCS"], scope="COMPANY")],
                     aliases, now=NOW)
    filing = await mongo[news.COLLECTION].find_one({"feeds": "nse"})
    assert filing["status"] == news.TRIAGED and filing["expire_at"] == NOW + news.RELEVANT_TTL


async def test_store_keeps_a_company_search_tag_only_when_the_story_names_it(mongo):
    aliases = news.build_aliases(NAMES)
    await news.store(mongo, [
        _item("US Treasury bill yields rise", feed="gnews_symbol", symbols=["RELIANCE"]),
        _item("Reliance shares slip on refining margins", feed="gnews_symbol", symbols=["RELIANCE"]),
        _item("TCS: Outcome of Board Meeting", feed="nse", symbols=["TCS"], scope="COMPANY"),
    ], aliases, now=NOW)
    by_title = {d["title"]: d["symbols"] async for d in mongo[news.COLLECTION].find()}
    assert by_title["US Treasury bill yields rise"] == []
    assert by_title["Reliance shares slip on refining margins"] == ["RELIANCE"]
    assert by_title["TCS: Outcome of Board Meeting"] == ["TCS"]  # filings name their company by construction


def test_a_search_result_names_its_company_by_any_distinctive_word():
    assert news.names_company("Airtel hikes postpaid tariffs", "Bharti Airtel", "BHARTIARTL")
    assert news.names_company("HCLTech wins a deal", "HCL Technologies", "HCLTECH")
    assert news.names_company("BHARTIARTL hits a high", "Bharti Airtel", "BHARTIARTL")
    assert not news.names_company("RBI rate hike: what happens to deposits", "HCL Technologies", "HCLTECH")
    assert not news.names_company("Indian equities fall", "Indian Oil Corporation", "IOC")  # generic words only


async def test_triage_keeps_listed_drops_the_rest_in_one_call(mongo, monkeypatch):
    await news.store(mongo, [_item("Fed signals hike"), _item("Cricket final tonight"), _item("Gold rate today")],
                     [], now=NOW)
    calls = _llm(monkeypatch, {"items": [{"index": 0, "scope": "GLOBAL", "themes": ["rates"], "region": "US"}]})
    await news.triage(mongo, now=NOW)
    assert len(calls) == 1
    by_title = {d["title"]: d async for d in mongo[news.COLLECTION].find()}
    assert by_title["Fed signals hike"]["status"] == news.TRIAGED
    assert by_title["Fed signals hike"]["expire_at"] == NOW + news.RELEVANT_TTL
    assert by_title["Cricket final tonight"]["status"] == news.IRRELEVANT
    assert by_title["Gold rate today"]["status"] == news.IRRELEVANT


async def test_an_invalid_batch_is_retried_whole_then_failed(mongo, monkeypatch):
    await news.store(mongo, [_item("Fed signals hike")], [], now=NOW)

    async def garbage(system, user):
        return "not json"

    monkeypatch.setattr(news, "_fast", garbage)
    for _ in range(news.MAX_ATTEMPTS):
        await news.triage(mongo, now=NOW)
    assert (await mongo[news.COLLECTION].find_one())["status"] == news.FAILED


async def test_a_provider_outage_counts_no_attempt(mongo, monkeypatch):
    await news.store(mongo, [_item("Fed signals hike")], [], now=NOW)

    async def down(system, user):
        return "Error generating response: Error code: 401 - No active credentials"

    monkeypatch.setattr(news, "_fast", down)
    for _ in range(news.MAX_ATTEMPTS + 1):
        await news.triage(mongo, now=NOW)
    doc = await mongo[news.COLLECTION].find_one()
    assert doc["status"] != news.FAILED and not doc.get("attempts")


async def test_scoring_validates_targets_and_flags_material(mongo, monkeypatch):
    await news.store(mongo, [_item("Brent jumps 8% after Gulf strike", symbols=["IOC"], scope="GLOBAL")], [], now=NOW)
    await mongo[news.COLLECTION].update_many({}, {"$set": {"status": news.TRIAGED, "scope": "GLOBAL"}})
    calls = _llm(monkeypatch, {"items": [{"index": 0, "event": "Brent spikes", "impacts": [
        {"type": "market", "target": "INDIA", "direction": -0.4, "impact": 6},
        {"type": "sector", "target": "Oil Gas & Consumable Fuels", "direction": -0.6, "impact": 7},
        {"type": "sector", "target": "Airlines", "direction": -0.8, "impact": 7},        # not a known sector
        {"type": "symbol", "target": "ioc", "direction": -3.0, "impact": 12},          # clamped
        {"type": "symbol", "target": "NOTREAL", "direction": 1.0, "impact": 9},
    ]}]})
    assert await news.score(mongo, NAMES, SECTOR_OF, set(), calls=1, now=NOW) == 1
    assert "IOC (Indian Oil Corporation, Oil Gas & Consumable Fuels)" in calls[0]
    doc = await mongo[news.COLLECTION].find_one()
    assert doc["status"] == news.SCORED and doc["material"] is True and doc["event"] == "Brent spikes"
    assert doc["model"]  # the scoring model, for the accuracy report
    assert [(i["type"], i["target"]) for i in doc["impacts"]] == [
        ("market", "INDIA"), ("sector", "Oil Gas & Consumable Fuels"), ("symbol", "IOC")]
    assert doc["impacts"][2]["direction"] == -1.0 and doc["impacts"][2]["impact"] == 10.0


async def test_old_unscored_items_go_stale_without_an_llm_call(mongo, monkeypatch):
    await news.store(mongo, [_item("Week-old story", published=NOW - timedelta(days=5))], [], now=NOW)
    await mongo[news.COLLECTION].update_many({}, {"$set": {"status": news.TRIAGED}})
    calls = _llm(monkeypatch)
    assert await news.score(mongo, NAMES, SECTOR_OF, set(), calls=1, now=NOW) == 0
    assert calls == [] and (await mongo[news.COLLECTION].find_one())["status"] == news.STALE


async def test_triage_drops_repeats_unfollowed_companies_and_other_scripts_before_scoring(mongo, monkeypatch):
    await news.store(mongo, [
        _item("Iran says Strait of Hormuz will not reopen until conditions are met - Reuters", scope="GLOBAL"),
        _item("Iran says Strait of Hormuz will not reopen until conditions are met, says reports - The Hindu",
              scope="GLOBAL"),
        _item("Cupid promoter declares no encumbrance of shares in FY26", scope="COMPANY"),
        _item("TCS wins $1 billion deal", symbols=["TCS"], scope="COMPANY"),
        _item("रक्षा मंत्री श्री राजनाथ सिंह विशाखापत्तनम में उद्घाटन करेंगे", scope="MACRO"),
    ], [], now=NOW)
    # The first story was already scored a pass earlier: its rewrite is a repeat too.
    await news.store(mongo, [_item("Brent jumps 8% after Gulf strike")], [], now=NOW)
    await mongo[news.COLLECTION].update_one({"title": "Brent jumps 8% after Gulf strike"},
                                            {"$set": {"status": news.SCORED, "scored_at": NOW}})
    await news.store(mongo, [_item("Brent jumps 8% after Gulf strike, says report")], [], now=NOW)
    _llm(monkeypatch, {"items": [{"index": i, "scope": s} for i, s in
                                 enumerate(["GLOBAL", "GLOBAL", "COMPANY", "COMPANY", "MACRO", "GLOBAL"])]})
    await news.triage(mongo, now=NOW)
    docs = {d["title"]: d async for d in mongo[news.COLLECTION].find()}
    reason = {t: (d["status"], d.get("skip_reason")) for t, d in docs.items()}
    assert reason["Iran says Strait of Hormuz will not reopen until conditions are met - Reuters"] == (news.TRIAGED, None)
    assert reason["Iran says Strait of Hormuz will not reopen until conditions are met, says reports - The Hindu"] == \
        (news.IRRELEVANT, "duplicate")
    assert reason["Cupid promoter declares no encumbrance of shares in FY26"] == (news.IRRELEVANT, "unfollowed")
    assert reason["TCS wins $1 billion deal"] == (news.TRIAGED, None)
    assert reason["रक्षा मंत्री श्री राजनाथ सिंह विशाखापत्तनम में उद्घाटन करेंगे"] == (news.IRRELEVANT, "other_script")
    assert reason["Brent jumps 8% after Gulf strike, says report"] == (news.IRRELEVANT, "duplicate")
    skipped = docs["Cupid promoter declares no encumbrance of shares in FY26"]
    assert skipped["expire_at"] == NOW + news.IRRELEVANT_TTL


@pytest.mark.real_news_gate
async def test_an_unproven_scorer_writes_no_sentiment_and_clears_the_old(mongo):
    await mongo[news.COLLECTION].insert_one({"_id": "w", "title": "TCS big win", "status": news.SCORED,
                                             "published_at": NOW - timedelta(hours=1), "event": "w",
                                             "impacts": [{"type": "symbol", "target": "TCS", "direction": 0.9, "impact": 8}]})
    redis = FakeRedis()
    redis.data.update({"sentiment:TCS": "0.5", "market:sentiment": "{}",
                       "sector_sentiment:Oil Gas & Consumable Fuels": "{}", "quote:TCS": "kept"})
    out = await news.aggregate(mongo, redis, NAMES, SECTOR_OF, now=NOW)  # no accuracy report: not measured
    assert out["trusted"] is False and out["symbols"] == {}
    assert list(redis.data) == ["quote:TCS"]


async def test_aggregate_blends_company_sector_and_market(mongo):
    def scored(title, impacts):
        return {"_id": title, "title": title, "status": news.SCORED, "published_at": NOW - timedelta(hours=1),
                "event": title, "impacts": impacts}

    await mongo[news.COLLECTION].insert_many([
        scored("crude spike", [{"type": "market", "target": "INDIA", "direction": -0.5, "impact": 6},
                               {"type": "sector", "target": "Oil Gas & Consumable Fuels", "direction": -0.8, "impact": 7}]),
        scored("TCS big win", [{"type": "symbol", "target": "TCS", "direction": 0.9, "impact": 8}]),
    ])
    redis = FakeRedis()
    out = await news.aggregate(mongo, redis, NAMES, SECTOR_OF, now=NOW)

    # IOC has no company news: its sector and the market still move it.
    assert out["symbols"]["IOC"] == pytest.approx(0.25 * -0.8 + 0.15 * -0.5)
    assert out["symbols"]["TCS"] == pytest.approx(0.6 * 0.9 + 0.15 * -0.5)
    assert float(redis.data["sentiment:IOC"]) == pytest.approx(-0.275)
    assert json.loads(redis.data["sector_sentiment:Oil Gas & Consumable Fuels"])["score"] == pytest.approx(-0.8)
    assert not [k for k in redis.data if k.startswith("analyst_verdict:")]  # the daily refresh owns that key

    # A name with no news at any level is "no data", not a 0.0 neutral reading.
    empty = FakeRedis()
    await mongo[news.COLLECTION].delete_many({})
    out = await news.aggregate(mongo, empty, NAMES, SECTOR_OF, now=NOW)
    assert out["symbols"] == {} and not [k for k in empty.data if k.startswith("sentiment:")]

    # Still one capped ai_score; AI_SIZING_WEIGHT=0 means it no longer moves conviction.
    intent = Intent(symbol="TCS", side=Side.BUY, strength=0.5, reason_codes=["x"])
    assert score_intent(intent, 1.0).final == score_intent(intent, -1.0).final


async def test_analysis_reads_the_layer_and_reuses_an_up_to_date_note(mongo, monkeypatch):
    from backend.database import db
    from backend.datalayer import analysis
    from backend.ai import analyst as agent

    redis = FakeRedis()
    monkeypatch.setattr(db, "db", mongo)
    monkeypatch.setattr(db, "redis", redis)
    monkeypatch.setattr(news, "followed", lambda _db: _async((NAMES, SECTOR_OF)))
    redis.data["ingest:heartbeat:news_process"] = str(int(datetime.now(timezone.utc).timestamp()))
    redis.data["sentiment:TCS"] = "0.465"
    await mongo[news.COLLECTION].insert_one({
        "_id": "a", "title": "TCS big win", "status": news.SCORED, "published_at": datetime.now(timezone.utc),
        "event": "order", "impacts": [{"type": "symbol", "target": "TCS", "direction": 0.9, "impact": 8}]})
    reports = []

    async def report(**values):
        reports.append(values)
        return "Bullish.", "Thesis."

    monkeypatch.setattr(agent, "_report", report)
    notes = {}

    async def read(symbol):
        return notes.get(symbol)

    async def store(symbol, output):
        notes[symbol] = output

    first = await analysis.from_layer("TCS", read, store)
    assert first["sentiment_score"] == pytest.approx(0.465) and first["news_articles"][0]["impact_score"] == 8
    assert await analysis.from_layer("TCS", read, store) == first
    assert len(reports) == 1                       # second call reused the note
    assert await analysis.from_layer("ZOMATO", read, store) is None   # not followed: caller fetches
    del redis.data["ingest:heartbeat:news_process"]
    assert await analysis.from_layer("TCS", read, store) is None      # ingest down: caller fetches


async def test_gated_direction_gives_no_score_not_a_neutral_zero(mongo, monkeypatch):
    """News direction gated (the blend key deleted): the note carries no score and no label, and its prompt
    gets no per-headline direction either. A missing key once read as 0.0 and showed "Neutral" on every stock."""
    from backend.database import db
    from backend.datalayer import analysis
    from backend.ai import analyst as agent

    redis = FakeRedis()
    monkeypatch.setattr(db, "db", mongo)
    monkeypatch.setattr(db, "redis", redis)
    monkeypatch.setattr(news, "followed", lambda _db: _async((NAMES, SECTOR_OF)))
    redis.data["ingest:heartbeat:news_process"] = str(int(datetime.now(timezone.utc).timestamp()))
    await mongo[news.COLLECTION].insert_one({
        "_id": "a", "title": "TCS big win", "status": news.SCORED, "published_at": datetime.now(timezone.utc),
        "event": "order", "impacts": [{"type": "symbol", "target": "TCS", "direction": 0.9, "impact": 8}]})
    reports = []

    async def report(**values):
        reports.append(values)
        return "Summary.", "Thesis."

    monkeypatch.setattr(agent, "_report", report)
    notes = {}

    async def read(symbol):
        return notes.get(symbol)

    async def store(symbol, output):
        notes[symbol] = output

    out = await analysis.from_layer("TCS", read, store)
    assert out["sentiment_score"] is None
    assert out["sentiment_analysis"]["score"] is None and out["sentiment_analysis"]["label"] is None
    assert out["basis"].endswith(":-")
    assert reports[0]["sentiment_score"] == agent.UNMEASURED
    assert "bullish" not in reports[0]["news"] and "(impact 8)" in reports[0]["news"]


async def _async(value):
    return value


async def test_deep_budget_stops_at_the_daily_cap(monkeypatch):
    monkeypatch.setattr(news.settings, "NEWS_LLM_CALLS_PER_DAY", 7)
    redis = FakeRedis()
    assert [await news._deep_budget(redis, 5) for _ in range(3)] == [5, 2, 0]


async def test_off_hours_llm_pass_runs_hourly_in_fuller_batches(monkeypatch):
    seen = []

    async def fake_triage(db, now=None, calls=None):
        seen.append(calls)
        return 0

    async def followed(db):
        return {}, {}

    async def _none():
        return set()

    class NoTriaged:
        async def count_documents(self, *a, **kw):
            return 0

    monkeypatch.setattr(news, "triage", fake_triage)
    monkeypatch.setattr(news, "rule_score", lambda db, names: _async(0))
    monkeypatch.setattr(news, "followed", followed)
    monkeypatch.setattr(news, "priority_symbols", lambda db: _none())
    monkeypatch.setattr(news, "_score_due", lambda db, priority, now: _none())
    monkeypatch.setattr(news, "_last_aggregate", float("inf"))
    monkeypatch.setattr(news, "_last_llm_pass", 0.0)
    monkeypatch.setattr("backend.engine.autorun.near_session", lambda now: False)

    async def enabled(feature, db=None):
        return True

    monkeypatch.setattr("backend.app_settings.feature_enabled", enabled)
    db = {news.COLLECTION: NoTriaged()}
    await news.process_loop(db, None)
    await news.process_loop(db, None)               # within the hour: no LLM
    assert seen == [news.OFF_TRIAGE_CALLS]
    monkeypatch.setattr("backend.engine.autorun.near_session", lambda now: True)
    await news.process_loop(db, None)               # session: every pass
    assert seen == [news.OFF_TRIAGE_CALLS, news.TRIAGE_CALLS_PER_PASS]


async def test_scoring_waits_for_a_worthwhile_batch(mongo):
    def doc(i, symbols=(), age=timedelta(minutes=1)):
        return {"_id": str(i), "status": news.TRIAGED, "symbols": list(symbols), "triaged_at": NOW - age}

    await mongo[news.COLLECTION].insert_many([doc(i) for i in range(3)])
    assert not await news._score_due(mongo, {"TCS"}, NOW)                       # 3 fresh items: wait
    await mongo[news.COLLECTION].insert_one(doc(10, symbols=["TCS"]))
    assert await news._score_due(mongo, {"TCS"}, NOW)                           # a watched name: now
    assert not await news._score_due(mongo, set(), NOW)
    await mongo[news.COLLECTION].insert_one(doc(11, age=news.SCORE_HOLD))
    assert await news._score_due(mongo, set(), NOW)                             # waited long enough
    await mongo[news.COLLECTION].delete_many({"_id": {"$in": ["10", "11"]}})
    await mongo[news.COLLECTION].insert_many([doc(i) for i in range(100, 100 + news.SCORE_MIN_ITEMS)])
    assert await news._score_due(mongo, set(), NOW)                             # a full enough batch


def test_rss_dates_without_a_zone_are_ist_and_never_in_the_future():
    """RBI's feed writes `Tue, 06 Oct 2026 19:20:00` in IST with no zone; read
    as UTC it lands 5h30 in the future and tops every newest-first list."""
    from datetime import datetime, timedelta, timezone
    from email.utils import format_datetime

    ist = timezone(timedelta(hours=5, minutes=30))
    hour_ago_ist = (datetime.now(ist) - timedelta(hours=1)).replace(microsecond=0)
    naive = format_datetime(hour_ago_ist.replace(tzinfo=None))  # no zone, like RBI
    ahead = format_datetime(datetime.now(timezone.utc) + timedelta(hours=2))
    xml = (f"<rss><channel><item><title>RBI release</title><link>https://x/1</link><pubDate>{naive}</pubDate></item>"
           f"<item><title>Clock skew</title><link>https://x/2</link><pubDate>{ahead}</pubDate></item></channel></rss>").encode()
    first, second = news_sources.parse_rss(xml, "rbi", "MACRO")
    assert first["published_at"] == hour_ago_ist.astimezone(timezone.utc)
    assert second["published_at"] <= datetime.now(timezone.utc)


async def _garbage(system, user):
    return "not json"


async def test_failed_items_retry_on_schedule_then_die(mongo, monkeypatch):
    monkeypatch.setattr(news, "_fast", _garbage)
    await news.store(mongo, [_item("Fed signals hike")], [], now=NOW)
    coll = mongo[news.COLLECTION]
    for _ in range(news.MAX_ATTEMPTS):
        await news.triage(mongo, now=NOW)
    assert (await coll.find_one())["failed_at"] == NOW

    at = NOW
    for n, wait in enumerate(news.RETRY_AFTER, 1):
        assert await news.retry_failed(mongo, at + wait - timedelta(minutes=1)) == 0   # not due yet
        at += wait
        await news.triage(mongo, now=at)                  # requeued for one attempt, fails again
        doc = await coll.find_one()
        assert (doc["status"], doc["retries"], doc["failed_at"]) == (news.FAILED, n, at)
    assert await news.retry_failed(mongo, at + timedelta(days=1)) == 0
    assert (await coll.find_one())["status"] == news.DEAD
    assert await news.retry_failed(mongo, at + timedelta(days=1)) == 0


async def test_a_score_failure_retries_into_scoring_behind_fresh_items(mongo, monkeypatch):
    coll = mongo[news.COLLECTION]
    await coll.insert_many([
        {"_id": "old", "title": "Retried story", "status": news.FAILED, "triaged_at": NOW, "symbols": ["TCS"],
         "scope": "COMPANY", "scope_hint": "COMPANY", "published_at": NOW, "failed_at": NOW},
        {"_id": "new", "title": "Fresh story", "status": news.TRIAGED, "triaged_at": NOW, "symbols": [],
         "scope": "OTHER", "scope_hint": "MARKET", "published_at": NOW - timedelta(hours=1)},
    ])
    later = NOW + news.RETRY_AFTER[0]
    assert await news.retry_failed(mongo, later) == 1
    doc = await coll.find_one({"_id": "old"})
    assert (doc["status"], doc["attempts"], doc["retries"]) == (news.TRIAGED, news.MAX_ATTEMPTS - 1, 1)
    calls = _llm(monkeypatch, {"items": []})
    await news.score(mongo, NAMES, SECTOR_OF, {"TCS"}, calls=1, now=later)
    assert calls[0].index("Fresh story") < calls[0].index("Retried story")  # behind fresh, even a held name


async def test_legacy_failed_rows_retry_from_now_capped_per_pass(mongo):
    coll = mongo[news.COLLECTION]
    await coll.insert_many([{"_id": str(i), "status": news.FAILED, "published_at": NOW}
                            for i in range(news.RETRIES_PER_PASS + 5)]
                           + [{"_id": "old", "status": news.FAILED, "published_at": NOW - timedelta(days=5)}])
    assert await news.retry_failed(mongo, NOW) == 0                     # the schedule starts now
    assert (await coll.find_one({"_id": "old"}))["status"] == news.STALE
    later = NOW + news.RETRY_AFTER[0]
    assert await news.retry_failed(mongo, later) == news.RETRIES_PER_PASS
    assert await coll.count_documents({"status": news.NEW}) == news.RETRIES_PER_PASS
    assert await news.retry_failed(mongo, later) == 5                   # the rest on the next pass


async def test_stall_alert_fires_once_per_condition_per_two_hours(mongo, monkeypatch):
    sent = []

    async def send(db, text):
        sent.append(text)

    monkeypatch.setattr("backend.system.data_quality._send_admins", send)
    redis = FakeRedis()
    coll = mongo[news.COLLECTION]
    await coll.insert_one({"_id": "a", "status": news.NEW, "fetched_at": NOW - timedelta(minutes=10)})
    await coll.insert_one({"_id": "s", "status": news.SCORED, "fetched_at": NOW, "scored_at": NOW - timedelta(minutes=5)})
    assert await news.stall_alert(mongo, redis, NOW) == [] and sent == []       # healthy

    await coll.update_one({"_id": "a"}, {"$set": {"fetched_at": NOW - timedelta(minutes=45)}})
    await coll.insert_one({"_id": "r", "status": news.NEW, "retries": 1, "fetched_at": NOW - timedelta(days=2)})
    lag = await news.lag(mongo, NOW)
    assert (lag["oldest_new_minutes"], lag["new_backlog"]) == (45, 1)            # retried items wait on purpose
    assert set(lag["stalls"]) == {"triage"}
    await coll.update_one({"_id": "s"}, {"$set": {"scored_at": NOW - timedelta(minutes=40)}})
    assert len(await news.stall_alert(mongo, redis, NOW)) == 2 and len(sent) == 1
    assert "triage" in sent[0] and "scoring stalled" in sent[0]
    assert await news.stall_alert(mongo, redis, NOW) == [] and len(sent) == 1   # within 2h: quiet
    redis.data.pop("news:stall_alert:triage")                                   # its TTL ran out
    assert len(await news.stall_alert(mongo, redis, NOW)) == 1


async def test_stall_alert_runs_in_session_only(monkeypatch):
    checked = []

    async def followed(db):
        return {}, {}

    async def stall(db, redis, now):
        checked.append(now)

    async def enabled(feature, db=None):
        return True

    async def nothing(*a, **kw):
        return 0

    monkeypatch.setattr(news, "followed", followed)
    monkeypatch.setattr(news, "stall_alert", stall)
    monkeypatch.setattr(news, "triage", nothing)
    monkeypatch.setattr(news, "rule_score", lambda db, names: _async(0))
    monkeypatch.setattr(news, "priority_symbols", lambda db: _async(set()))
    monkeypatch.setattr(news, "_score_due", nothing)
    monkeypatch.setattr(news, "_last_aggregate", float("inf"))
    monkeypatch.setattr(news, "_last_llm_pass", float("inf"))
    monkeypatch.setattr("backend.app_settings.feature_enabled", enabled)
    monkeypatch.setattr("backend.engine.autorun.near_session", lambda now: False)
    await news.process_loop({}, FakeRedis())
    assert checked == []                                                        # off session: no alert
    monkeypatch.setattr("backend.engine.autorun.near_session", lambda now: True)
    await news.process_loop({}, FakeRedis())
    assert len(checked) == 1


async def test_triage_success_resets_attempts_so_scoring_gets_its_own(mongo, monkeypatch):
    await news.store(mongo, [_item("Fed signals hike")], [], now=NOW)
    await mongo[news.COLLECTION].update_many({}, {"$set": {"attempts": news.MAX_ATTEMPTS - 1}})
    _llm(monkeypatch, {"items": [{"index": 0, "scope": "GLOBAL", "themes": ["rates"], "region": "US"}]})
    await news.triage(mongo, now=NOW)
    doc = await mongo[news.COLLECTION].find_one()
    assert doc["status"] == news.TRIAGED and doc["attempts"] == 0


async def test_scoring_keeps_priced_in_and_stamps_the_prompt(mongo, monkeypatch):
    await news.store(mongo, [_item("IOC profit doubles", symbols=["IOC"], scope="COMPANY")], [], now=NOW)
    await mongo[news.COLLECTION].update_many({}, {"$set": {"status": news.TRIAGED, "scope": "COMPANY"}})
    _llm(monkeypatch, {"items": [{"index": 0, "event": "x", "impacts": [
        {"type": "symbol", "target": "IOC", "direction": 0.6, "impact": 6, "priced_in": 1.7}]}]})
    await news.score(mongo, NAMES, SECTOR_OF, set(), calls=1, now=NOW)
    doc = await mongo[news.COLLECTION].find_one()
    assert doc["prompt"] == prompt_id("score_market_news")
    assert doc["impacts"][0]["priced_in"] == 1.0  # clamped
    assert doc["impacts"][0]["direction"] == 0.6  # what the news means stays as scored


async def test_price_notes_use_only_closes_before_publication(mongo):
    days = pd.bdate_range("2026-09-14", periods=10)  # Mon 14 .. Fri 25 Sep
    await bars.write(mongo, "IOC", pd.DataFrame(
        {"open": 1.0, "high": 1.0, "low": 1.0, "volume": 1, "close": [100.0 + i for i in range(10)]}, index=days))
    published = datetime(2026, 9, 23, 5, 0, tzinfo=timezone.utc)  # Wed 23 Sep 10:30 IST: last close is Tue 22 (106)
    doc = {"_id": "a", "symbols": ["IOC"], "published_at": published}
    notes = await news.price_notes(mongo, [doc], lambda _d, _s: 111.3)
    assert notes["a"] == "IOC +5.0% since the last close before this news, +5.0% over the 5 sessions before it"


async def test_a_missing_quote_or_no_bars_leaves_the_note_out(mongo):
    published = datetime(2026, 9, 23, 5, 0, tzinfo=timezone.utc)
    assert await news.price_notes(mongo, [{"_id": "a", "symbols": ["IOC"], "published_at": published}], lambda _d, _s: None) == {}
    assert await news.price_notes(mongo, [{"_id": "b", "symbols": [], "published_at": published}], lambda _d, _s: 1.0) == {}
