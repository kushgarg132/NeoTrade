"""Deterministic news direction: a small finance lexicon (Loughran-McDonald style word lists,
written before looking at outcomes, docs/audits/lexicon.py) plus event phrases.

The reliability audit (2026-12-07, Phase 2) found it matches the LLM scorer: same forward hit
rate on 3,164 company items, 92% sign agreement. Neither has an edge; this one costs nothing.
"""
import re

VERSION = "lexicon-v1"  # stored as `prompt` on rule-scored items, like a prompt id

POS = frozenset("""beat beats beating surge surges surged soar soars soared jump jumps jumped rally rallies rallied
gain gains gained rise rises rose climb climbs climbed record upgrade upgrades upgraded outperform
strong stronger robust growth grows grew expand expands expansion profit profits profitable win wins won
order orders bags secures secured approval approves approved boost boosts boosted raises raised hike
dividend bonus buyback acquire acquires acquisition upbeat optimistic bullish recovery rebound rebounds
higher high highs best positive improve improves improved improvement exceeds tops""".split())
NEG = frozenset("""miss misses missed fall falls fell drop drops dropped slump slumps slumped plunge plunges plunged
crash crashes decline declines declined slide slides slid tumble tumbles tumbled sink sinks sank
downgrade downgrades downgraded underperform weak weaker weakness loss losses losing slowdown slows
cut cuts penalty fine fined probe raid fraud default defaults resign resigns resigned exit exits
lawsuit ban bans banned warning warns warned concern concerns bearish pessimistic lower low lows
worst negative decline pressure pledge pledged scam delay delayed halt halts suspended suspension
selloff sell-off""".split())
EVENTS = [(re.compile(p), v) for p, v in (
    (r"\bloss widen", -1), (r"\bprofit (falls|drops|declines|slips)", -1), (r"\bprofit (rises|jumps|surges|grows)", 1),
    (r"\bnet (loss)\b", -1), (r"\btarget (price )?(cut|lowered)", -1), (r"\btarget (price )?(raised|hiked)", 1),
    (r"\b(stake sale|block deal|offload)", -1), (r"\b(raises|ups|hikes) stake", 1), (r"\bmargin(s)? (expand|improve)", 1),
    (r"\bmargin(s)? (contract|shrink|squeeze)", -1), (r"\bbuy rating|\brated buy|\boverweight", 1),
    (r"\bsell rating|\brated sell|\bunderweight", -1), (r"\bcuts? target", -1))]
NEGATORS = frozenset({"not", "no", "never", "without", "fails", "failed"})


def score(text: str) -> int:
    """Signed strength: an event phrase counts 2, each lexicon word 1 (flipped after a negator)."""
    t = (text or "").lower()
    total = sum(v for pat, v in EVENTS if pat.search(t)) * 2
    words = re.findall(r"[a-z\-]+", t)
    for i, w in enumerate(words):
        sign = 1 if w in POS else -1 if w in NEG else 0
        if sign and i and words[i - 1] in NEGATORS:
            sign = -sign
        total += sign
    return total


def direction(text: str) -> int:
    s = score(text)
    return (s > 0) - (s < 0)
