"""D10 hybrid news: the lexicon reads direction, the rules keep and score the clear cases,
and the LLM sees only what the rules cannot decide."""
import json
from datetime import datetime, timezone

from mongomock_motor import AsyncMongoMockClient

from backend.datalayer import lexicon, news

NOW = datetime(2026, 12, 7, 6, 0, tzinfo=timezone.utc)
NAMES = {"TCS": "Tata Consultancy Services", "INFY": "Infosys"}


def test_lexicon_reads_direction_from_words_events_and_negation():
    assert lexicon.direction("TCS shares surge 5% after Q2 profit beats estimates") == 1
    assert lexicon.direction("Infosys slumps as margin squeeze hits outlook") == -1
    assert lexicon.direction("RBI keeps repo rate unchanged") == 0
    assert lexicon.direction("Company did not miss estimates") == 1
    assert lexicon.score("Brokerage cuts target price") < 0 and abs(lexicon.score("profit rises")) >= 2


def test_rule_scope_keeps_symbols_and_market_words_only():
    assert news.rule_scope({"title": "TCS board meets", "symbols": ["TCS"], "scope_hint": "COMPANY"}) == "COMPANY"
    assert news.rule_scope({"title": "Sensex ends flat", "symbols": [], "scope_hint": "MARKET"}) == "MARKET"
    assert news.rule_scope({"title": "TCS board meets", "symbols": ["TCS"], "scope_hint": None}) == "COMPANY"
    assert news.rule_scope({"title": "Fed signals hike", "symbols": [], "scope_hint": "GLOBAL"}) is None


def _item(title, symbols=(), scope="MARKET"):
    return {"title": title, "url": "https://x/" + title, "source": "ET", "published_at": NOW, "content": "",
            "feed": "et_markets", "scope_hint": scope, "symbols": list(symbols)}


async def test_triage_sends_only_undecided_headlines_to_the_llm(monkeypatch):
    db = AsyncMongoMockClient()["t"]
    await news.store(db, [_item("TCS wins deal", ["TCS"], "COMPANY"), _item("Sensex ends flat"),
                          _item("Fed signals hike", scope="GLOBAL")], [], now=NOW)
    calls = []

    async def complete(system, user):
        calls.append(user)
        return json.dumps({"items": [{"index": 0, "scope": "GLOBAL"}]})
    monkeypatch.setattr(news, "_fast", complete)
    await news.triage(db, now=NOW)
    assert len(calls) == 1 and "Fed signals hike" in calls[0] and "TCS wins" not in calls[0] and "Sensex" not in calls[0]
    docs = {d["title"]: d async for d in db[news.COLLECTION].find()}
    assert docs["TCS wins deal"]["status"] == news.TRIAGED and docs["TCS wins deal"]["triaged_by"] == "rule"
    assert docs["Sensex ends flat"]["scope"] == "MARKET"
    assert docs["Fed signals hike"]["status"] == news.TRIAGED and "triaged_by" not in docs["Fed signals hike"]


async def test_rule_score_scores_signed_items_and_leaves_the_rest_for_the_llm():
    db = AsyncMongoMockClient()["t"]
    base = {"status": news.TRIAGED, "published_at": NOW, "triaged_at": NOW, "content": ""}
    await db[news.COLLECTION].insert_many([
        {**base, "_id": "a", "title": "TCS profit rises 12%, beats estimates", "symbols": ["TCS"], "scope": "COMPANY"},
        {**base, "_id": "b", "title": "Sensex slumps as FIIs sell", "symbols": [], "scope": "MARKET"},
        {**base, "_id": "c", "title": "TCS board meeting on Friday", "symbols": ["TCS"], "scope": "COMPANY"},
        {**base, "_id": "d", "title": "Steel sector rallies", "symbols": [], "scope": "SECTOR"},
    ])
    assert await news.rule_score(db, NAMES, NOW) == 2
    a, b, c, d = [await db[news.COLLECTION].find_one({"_id": k}) for k in "abcd"]
    assert a["status"] == news.SCORED and a["model"] == "lexicon" and a["prompt"] == lexicon.VERSION
    assert [(i["type"], i["target"]) for i in a["impacts"]] == [("symbol", "TCS")] and a["impacts"][0]["direction"] > 0
    assert a["material"] is True                       # an event phrase plus words
    assert b["impacts"][0]["target"] == news.MARKET_TARGET and b["impacts"][0]["direction"] < 0
    assert c["status"] == news.TRIAGED and d["status"] == news.TRIAGED   # no sign / no target: the LLM's
