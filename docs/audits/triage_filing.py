import asyncio, re
from datetime import datetime, timedelta, timezone
import pandas as pd
from backend.database import db

MARKET = re.compile(r"\b(sensex|nifty|stock|stocks|shares?|market|ipo|rbi|sebi|repo|inflation|gdp|rupee|crude|oil|fed|yield|bond|"
                    r"tariff|earnings|profit|revenue|q[1-4]|quarter|results?|dividend|order|deal|acquisition|merger|stake|fii|dii|"
                    r"bank|banks|psu|fund|funds|economy|economic|fiscal|budget|gst|tax|exports?|imports?|trade|war|sanctions|"
                    r"gold|silver|metal|steel|auto|pharma|it|telecom|cement|fmcg|power|infra|brokerage|target price|rating)\b", re.I)
FILING = [("results", r"financial result|results? for the quarter|outcome of board meeting.*result|unaudited|audited"),
          ("deal", r"acquisition|amalgamation|merger|scheme of arrangement|joint venture|stake"),
          ("order", r"\border\b|contract|letter of award|bagging|award"),
          ("capital", r"allotment|preferential|qip|rights issue|buyback|dividend|record date|esop|fund rais|debenture|ncd"),
          ("management", r"resign|appointment|cessation|director|ceo|cfo|key managerial"),
          ("legal", r"litigation|penalty|order passed|tribunal|nclt|court|show cause|sebi order"),
          ("regulatory", r"credit rating|regulation 30|disclosure|trading window|loss of share|newspaper|compliance certificate")]

def filing_kind(t):
    t = (t or "").lower()
    return next((k for k, p in FILING if re.search(p, t)), "other")

async def main():
    await db.connect_to_database()
    d = db.db
    since = datetime.now(timezone.utc) - timedelta(days=30)
    rows = [x async for x in d["news_items"].find({"triaged_at": {"$gte": since}},
            {"title": 1, "symbols": 1, "relevant": 1, "scope": 1, "scope_hint": 1, "source": 1})]
    t = pd.DataFrame(rows)
    t["llm"] = t["relevant"].fillna(False).astype(bool)
    t["rule"] = t["symbols"].map(lambda s: bool(s)) | t["title"].fillna("").map(lambda s: bool(MARKET.search(s)))
    n = len(t); tp = (t.llm & t.rule).sum()
    print(f"== news.triage, last 30 d: {n} triaged items, LLM keeps {t.llm.mean():.0%}, rule keeps {t.rule.mean():.0%}")
    print(f"  rule recall of LLM-kept {tp / t.llm.sum():.0%}, precision {tp / t.rule.sum():.0%}, agreement {(t.llm == t.rule).mean():.0%}")
    print("  LLM-kept that the rule drops (sample):", t[t.llm & ~t.rule]["title"].head(6).tolist())
    print("  rule-kept that the LLM drops (sample):", t[~t.llm & t.rule]["title"].head(6).tolist())
    k = t[t.llm & t.scope_hint.notna()]
    print(f"  scope = feed scope_hint on LLM-kept items with a hint: {(k.scope == k.scope_hint).mean():.0%} (n {len(k)})")
    k2 = t[t.llm]
    rs = k2["symbols"].map(lambda s: "COMPANY" if s else None)
    print(f"  scope COMPANY when the feed mapped symbols: {(k2[rs.notna()].scope == 'COMPANY').mean():.0%} (n {rs.notna().sum()})")

    f = pd.DataFrame([x async for x in d["filing_scores"].find({"status": "scored", "measured": True}, {"title": 1, "text": 1, "score": 1, "moved_net": 1})])
    f["llm_event"] = f["score"].map(lambda s: (s or {}).get("event_type"))
    f["llm_impact"] = f["score"].map(lambda s: (s or {}).get("impact") or 0).astype(float)
    f["rule_event"] = (f["title"].fillna("") + " " + f["text"].fillna("").str[:300]).map(filing_kind)
    f["rule_impact"] = f["rule_event"].map({"results": 3, "deal": 2, "order": 2}).fillna(0)
    f["moved"] = pd.to_numeric(f["moved_net"], errors="coerce").abs()
    x = f.dropna(subset=["moved"])
    print(f"\n== news.filing magnitude, n {len(x)}: rho(|move|) LLM impact {x.llm_impact.corr(x.moved, method='spearman'):+.3f}, rule impact {x.rule_impact.corr(x.moved, method='spearman'):+.3f}")
    print(f"  event_type agreement LLM vs rule {(x.llm_event == x.rule_event).mean():.0%}")
    top_llm = x[x.llm_impact >= 4]; top_rule = x[x.rule_impact >= 3]
    print(f"  flagged as big: LLM impact>=4 n {len(top_llm)} median |move| {top_llm.moved.median():.2%}; rule results n {len(top_rule)} median {top_rule.moved.median():.2%}; rest {x.moved.median():.2%}")
    print("  rule median |move| by kind:", x.groupby("rule_event")["moved"].apply(lambda s: f"{s.median():.2%} (n {len(s)})").to_dict())
asyncio.run(main())
