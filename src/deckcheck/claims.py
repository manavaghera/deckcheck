"""Step 5a. Big claims with no proof. For each claim, search the deck again for anything that backs it up."""
from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Literal

from pydantic import BaseModel, Field

from .figures import pieces_text, search_record
from .llm import Ai
from .quotes import Evidence, QuoteChecker, fold
from .search import DeckIndex, Hit

QUERIES = ("we are the leader, number one, best, first, only", "market size and market share estimate",
           "fastest growing, growth rate, doubled, tripled", "customers love us, testimonials, satisfaction",
           "our technology is unique, better than competitors", "we will become a billion dollar company, forecast",
           "low cost, never paid for marketing, profitable, high margins")
MAX_CLAIMS = 10


class Claim(BaseModel):
    quote: str = Field(description="Only the words that make this one claim, copied exactly from one piece")
    page: int
    short: str = Field(description="The claim in under 10 plain words, no stronger than the slide says it")
    proof_search: str = Field(description='Search words that would find the proof if the deck has it, like '
                                          '"revenue by year 2008 2009 2010"')


class Claims(BaseModel):
    claims: list[Claim]


class Proof(BaseModel):
    quote: str
    page: int


class Verdict(BaseModel):
    claim: int = Field(description="The claim's number")
    verdict: Literal["backed up", "partly backed up", "no proof", "contradicted"]
    reason: str = Field(description="One or two short plain sentences an investor can act on")
    proof: list[Proof] = Field(description="Exact words from the pieces that back up or contradict the claim")
    ask_for: str = Field(description="What the founder should show to settle it, as a noun phrase of under 15 "
                         'words, like "audited accounts for 2008 to 2011". Empty if backed up')


class Verdicts(BaseModel):
    verdicts: list[Verdict]


FIND = """<deck>
{pieces}
</deck>

List the strong claims an investor should not take on trust, up to {limit}. Most decks have 4 to 10. Look for all of these:
- being the leader, the first, the only one or the best, also in a title or in the middle of a sentence
- the size of the market, or the share of it
- facts about the market, the problem, customers or competitors
- growth, results and forecasts
- what the product can do that others can't
Skip:
- plain facts about the company's history, and plans ("we will hire")
- plain numbers the company reports about itself, such as subscribers, churn, costs or profit. They are checked \
separately
- jokes, slogans that claim nothing, and words put in the mouth of a typical customer
If the same claim is on several slides, list it once."""

JUDGE = """Below are claims from one pitch deck. Under each one are the slide it is on, and the pieces of the same \
deck that a search found for it.

<deck>
{claims}
</deck>

For each claim, decide using only its pieces:
- "backed up": the deck gives real evidence, such as a named source, a measured number with a date, or a customer \
result. A source or date printed next to the claim on its own slide counts. The same claim in other words is not \
evidence. Neither is something the company only \
"believes" or "estimates" without saying how.
- "partly backed up": there is some evidence, but it leaves out the source, the date or part of the claim.
- "no proof": nothing in the pieces supports it.
- "contradicted": another piece says something that cannot be true at the same time.
If a claim covers several years or parts, each one has to hold, not only the total.
Quote the exact words you relied on in proof. Give one verdict for every claim. In the reason, write about \
"the deck", never about "pieces"."""


@dataclass
class Checked:
    claim: Claim
    evidence: Evidence
    hits: list[Hit]
    own: list[Hit]           # the piece the claim came from


def find_claims(index: DeckIndex, ai: Ai) -> tuple[list[Hit], list[Claim]]:
    hits = index.search_each(list(QUERIES), each=4)
    prompt = FIND.format(pieces=pieces_text(sorted(hits, key=lambda h: h.chunk.page)), limit=MAX_CLAIMS)
    return hits, ai.ask(prompt, Claims).claims[:MAX_CLAIMS]


def look_for_proof(claims: list[Claim], index: DeckIndex, checker: QuoteChecker) -> list[Checked]:
    """Search again for every claim. The piece the claim itself came from is kept apart."""
    checked, seen = [], set()
    for claim in claims:
        evidence = checker.check(claim.quote, claim.page, "Claim")
        if not evidence or evidence.quote in seen:
            continue
        seen.add(evidence.quote)
        needle = fold(evidence.quote)[0]
        ranked = index.search([evidence.quote, claim.short, claim.proof_search], top=len(index.chunks))
        own = [h for h in ranked if h.chunk.page == evidence.page and needle in fold(h.chunk.text)[0]]
        checked.append(Checked(claim, evidence, [h for h in ranked if h not in own][:5], own))
    return checked


def judge(checked: list[Checked], ai: Ai, shown: list[dict] = ()) -> list[Verdict]:
    """`shown` are sums on a slide that work. The AI must not say that such a number comes from nowhere."""
    if not checked:
        return []

    def sum_for(claim: Checked) -> str:
        works = next((s for s in shown if _same_words(claim.evidence.as_dict(), s["evidence"][-1])), None)
        return "" if not works else (
            f'The slide shows how it got this number: {works["calc"]}. The sum works, so judge the numbers that went '
            "into it, not whether the total is explained.\n\n")

    blocks = [f'<claim number="{n}" slide="{c.evidence.page}">\n"{c.evidence.quote}"\n\n{sum_for(c)}The slide it is on:\n'
              f'{pieces_text(c.own)}\n\nFound in the rest of the deck:\n{pieces_text(c.hits)}\n</claim>'
              for n, c in enumerate(checked, 1)]
    return ai.ask(JUDGE.format(claims="\n\n".join(blocks)), Verdicts).verdicts


def make_findings(checked: list[Checked], verdicts: list[Verdict], checker: QuoteChecker
                  ) -> tuple[list[dict], list[dict]]:
    """Returns (claims to question, claims the deck backs up)."""
    by_number = {v.claim: v for v in verdicts}
    problems, backed = [], []
    for number, item in enumerate(checked, 1):
        verdict = by_number.get(number)
        if not verdict:
            continue
        proof = [e for p in verdict.proof if (e := checker.check(p.quote, p.page, item.claim.short))
                 and not _same_words(e.as_dict(), item.evidence.as_dict())]      # a claim can't prove itself
        state, reason = verdict.verdict, _about_the_deck(verdict.reason)
        if state in ("backed up", "contradicted") and not proof:     # it can't point to any evidence
            state, reason = "no proof", "The deck says this, but gives no source or evidence for it."
        entry = {
            "kind": "contradiction" if state == "contradicted" else "claim", "verdict": state,
            "title": item.claim.short[:1].upper() + item.claim.short[1:], "explanation": reason, "ask_for": verdict.ask_for,
            "severity": {"contradicted": "high", "no proof": "medium"}.get(state, "low"),
            "evidence": [item.evidence.as_dict()], "proof": [e.as_dict() for e in proof],
            "search": search_record(item.claim.short, [item.evidence.quote, item.claim.proof_search], item.own + item.hits, proof),
        }
        (backed if state == "backed up" else problems).append(entry)
    return problems, backed


def _about_the_deck(reason: str) -> str:
    """Small models write "the provided pieces", which means nothing to a reader."""
    return re.sub(r"\b(?:provided |given |retrieved |available )?pieces\b(?: for this claim)?", "slides", reason)


def drop_repeats(claims: list[dict], others: list[dict], same_problem: bool = True) -> list[dict]:
    """Leave out a claim if a conflict or a failed sum is about the same words.

    With same_problem, the claim's proof must also be part of that conflict or sum, unless a sum tested
    this very claim: then the sum says it better. A claim that seems backed up is left out either way:
    it can't be fine and be in a conflict.
    """
    def tested(claim: dict, other: dict) -> bool:
        return other.get("kind") == "maths" and _same_words(claim, other["evidence"][-1])

    kept = []
    for item in claims:
        claim, proof = item["evidence"][0], item["proof"]
        twin = next((o for o in others if any(_same_words(claim, e) for e in o["evidence"]) and (
            not same_problem or tested(claim, o) or any(_same_words(p, e) for p in proof for e in o["evidence"]))), None)
        if not twin:
            kept.append(item)
        elif item["ask_for"]:
            twin.setdefault("ask_for", item["ask_for"])
    return kept


def _same_words(a: dict, b: dict) -> bool:
    one, two = fold(a["quote"])[0], fold(b["quote"])[0]
    return a["page"] == b["page"] and (one in two or two in one)
