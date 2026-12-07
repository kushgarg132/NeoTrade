import asyncio, re, sys
sys.path.insert(0, "/tmp")
import pandas as pd
from lexicon import direction as lex
from backend.database import db

def hit(df, s, m):
    x = df[(df[s] != 0) & df[m].notna() & (df[m] != 0)]
    return f"n {len(x):4} hit {100*((x[s] > 0) == (x[m] > 0)).mean():5.1f}%"

async def main():
    await db.connect_to_database()
    d = db.db
    o = pd.DataFrame([x async for x in d["news_outcomes"].find({"type": "symbol", "scope": "COMPANY"},
                     {"impact": 1, "move_1d": 1, "pre_move_1d": 1, "move_5d": 1})])
    for c in ("impact", "move_1d", "pre_move_1d", "move_5d"):
        o[c] = pd.to_numeric(o[c], errors="coerce")
    print("== news.score impact vs |move| (COMPANY), Spearman:")
    for m in ("pre_move_1d", "move_1d", "move_5d"):
        x = o[["impact", m]].dropna()
        print(f"  {m:12} n {len(x):5} rho {x['impact'].corr(x[m].abs(), method='spearman'):+.3f}")
    x = o.dropna(subset=["impact", "move_1d"])
    print("  |move_1d| by impact bucket:", x.groupby(pd.cut(x["impact"], [0, 3, 5, 7, 10]), observed=True)["move_1d"].apply(lambda s: f"{s.abs().median():.2%} (n {len(s)})").to_dict())

    f = pd.DataFrame([x async for x in d["filing_scores"].find({"status": "scored", "measured": True},
                     {"title": 1, "text": 1, "score": 1, "moved_net": 1, "published_at": 1})])
    f["llm_dir"] = f["score"].map(lambda s: (s or {}).get("direction") or 0).astype(float).map(lambda v: (v > 0) - (v < 0))
    f["llm_impact"] = f["score"].map(lambda s: (s or {}).get("impact") or 0).astype(float)
    f["event"] = f["score"].map(lambda s: (s or {}).get("event_type"))
    f["moved_net"] = pd.to_numeric(f["moved_net"], errors="coerce")
    f["lex_dir"] = (f["title"].fillna("") + " " + f["text"].fillna("").str[:600]).map(lex)
    print(f"\n== news.filing: {len(f)} measured filings, {f['published_at'].min()} .. {f['published_at'].max()}")
    print("  LLM nonzero direction:", f"{(f.llm_dir != 0).mean():.0%}", " lexicon nonzero:", f"{(f.lex_dir != 0).mean():.0%}")
    print("  direction vs moved_net:  LLM", hit(f, "llm_dir", "moved_net"), "|  lexicon", hit(f, "lex_dir", "moved_net"))
    x = f.dropna(subset=["moved_net"])
    print(f"  LLM impact vs |moved_net| rho {x['llm_impact'].corr(x['moved_net'].abs(), method='spearman'):+.3f} (n {len(x)})")
    print("  median |moved_net| by LLM impact:", x.groupby(pd.cut(x["llm_impact"], [-1, 2, 4, 6, 10]), observed=True)["moved_net"].apply(lambda s: f"{s.abs().median():.2%} (n {len(s)})").to_dict())
    print("  median |moved_net| by event_type:", x.groupby("event")["moved_net"].apply(lambda s: f"{s.abs().median():.2%} (n {len(s)})").to_dict())
asyncio.run(main())
