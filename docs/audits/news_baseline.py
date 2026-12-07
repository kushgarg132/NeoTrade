import asyncio, math, sys
from collections import defaultdict
sys.path.insert(0, "/tmp")
from lexicon import direction as lex
from backend.database import db

def stats(rows, key, sign_of):
    """rows: dicts; sign_of(row) -> -1/0/1. Hit = sign == sign(row[key]). Day-clustered t on hit-0.5."""
    by_day = defaultdict(list)
    for r in rows:
        s, m = sign_of(r), r.get(key)
        if not s or m is None or m == 0:
            continue
        by_day[r["day"]].append(1.0 if (s > 0) == (m > 0) else 0.0)
    hits = [h for v in by_day.values() for h in v]
    if not hits:
        return "n 0"
    means = [sum(v) / len(v) - 0.5 for v in by_day.values()]
    k = len(means); mu = sum(means) / k
    sd = math.sqrt(sum((x - mu) ** 2 for x in means) / (k - 1)) if k > 1 else 0
    t = mu / (sd / math.sqrt(k)) if sd else 0
    return f"n {len(hits):5} days {k:3} hit {100*sum(hits)/len(hits):5.1f}% t {t:+.2f}"

async def main():
    await db.connect_to_database()
    d = db.db
    outs = [o async for o in d["news_outcomes"].find({"type": "symbol"})]
    ids = list({o["item_id"] for o in outs})
    items = {}
    for i in range(0, len(ids), 2000):
        async for it in d["news_items"].find({"_id": {"$in": ids[i:i+2000]}}, {"title": 1, "content": 1}):
            items[it["_id"]] = it
    rows = []
    for o in outs:
        it = items.get(o["item_id"])
        if not it:
            continue
        rows.append({**o, "day": str(o["published_at"])[:10],
                     "lex_title": lex(it.get("title")), "lex_full": lex(f'{it.get("title","")} {it.get("content","")[:600]}'),
                     "llm": (o.get("direction") or 0) and (1 if float(o["direction"]) > 0 else -1)})
    print("symbol outcome rows with item text:", len(rows), "of", len(outs))
    for scope in ("COMPANY", "ALL"):
        rs = [r for r in rows if scope == "ALL" or r.get("scope") == scope]
        cov = lambda f: sum(1 for r in rs if r[f]) / max(len(rs), 1)
        print(f"\n== {scope}: {len(rs)} rows; nonzero LLM {cov('llm'):.0%}, lex_title {cov('lex_title'):.0%}, lex_full {cov('lex_full'):.0%}")
        for key in ("pre_move_1d", "move_1d", "move_5d"):
            for f in ("llm", "lex_title", "lex_full"):
                print(f"  {key:12} {f:10} {stats(rs, key, lambda r: r[f])}")
            both = [r for r in rs if r["llm"] and r["lex_full"]]
            print(f"  {key:12} {'agree':10} {stats([r for r in both if r['llm']==r['lex_full']], key, lambda r: r['llm'])}")
        agree = [r for r in rs if r["llm"] and r["lex_full"]]
        print(f"  LLM vs lex_full sign agreement where both nonzero: {sum(r['llm']==r['lex_full'] for r in agree)/max(len(agree),1):.0%} (n {len(agree)})")
asyncio.run(main())
