"""Deterministic news direction: a small finance lexicon (Loughran-McDonald style word lists,
written before looking at outcomes) plus event phrases. Returns -1, 0 or +1."""
import re

POS = """beat beats beating surge surges surged soar soars soared jump jumps jumped rally rallies rallied
gain gains gained rise rises rose climb climbs climbed record upgrade upgrades upgraded outperform
strong stronger robust growth grows grew expand expands expansion profit profits profitable win wins won
order orders bags secures secured approval approves approved boost boosts boosted raises raised hike
dividend bonus buyback acquire acquires acquisition upbeat optimistic bullish recovery rebound rebounds
higher high highs best positive improve improves improved improvement exceeds tops""".split()
NEG = """miss misses missed fall falls fell drop drops dropped slump slumps slumped plunge plunges plunged
crash crashes decline declines declined slide slides slid tumble tumbles tumbled sink sinks sank
downgrade downgrades downgraded underperform weak weaker weakness loss losses losing slowdown slows
cut cuts penalty fine fined probe raid fraud default defaults resign resigns resigned exit exits
lawsuit ban bans banned warning warns warned concern concerns bearish pessimistic lower low lows
worst negative decline pressure pledge pledged scam delay delayed halt halts suspended suspension
selloff sell-off""".split()
EVENTS = [(r"\bloss widen", -1), (r"\bprofit (falls|drops|declines|slips)", -1), (r"\bprofit (rises|jumps|surges|grows)", 1),
          (r"\bnet (loss)\b", -1), (r"\btarget (price )?(cut|lowered)", -1), (r"\btarget (price )?(raised|hiked)", 1),
          (r"\b(stake sale|block deal|offload)", -1), (r"\b(raises|ups|hikes) stake", 1), (r"\bmargin(s)? (expand|improve)", 1),
          (r"\bmargin(s)? (contract|shrink|squeeze)", -1), (r"\bbuy rating|\brated buy|\boverweight", 1),
          (r"\bsell rating|\brated sell|\bunderweight", -1)]
NEGATORS = {"not", "no", "never", "without", "fails", "failed"}


def direction(text: str) -> int:
    t = (text or "").lower()
    score = sum(v for pat, v in EVENTS if re.search(pat, t)) * 2
    words = re.findall(r"[a-z\-]+", t)
    for i, w in enumerate(words):
        sign = 1 if w in POS else -1 if w in NEG else 0
        if sign and i and words[i - 1] in NEGATORS:
            sign = -sign
        score += sign
    return (score > 0) - (score < 0)


if __name__ == "__main__":
    assert direction("TCS shares surge 5% after Q2 profit beats estimates") == 1
    assert direction("Infosys slumps as margin squeeze hits outlook") == -1
    assert direction("RBI keeps repo rate unchanged") == 0
    assert direction("Company did not miss estimates") == 1
    print("ok")
