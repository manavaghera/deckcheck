"""Step 5c. What the deck leaves out. Ten things investors ask about: which are in the deck, and which aren't?"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Literal

from pydantic import BaseModel, Field

from .figures import pieces_text, search_record
from .llm import Ai
from .quotes import QuoteChecker, fold
from .search import DeckIndex, Hit


@dataclass(frozen=True)
class Topic:
    id: str
    title: str
    covered_if: str
    queries: tuple[str, ...]
    needs_number: bool = False


TOPICS = (
    Topic("team", "Who runs the company", "it names the founders or leaders and what they did before",
          ("our team, founders, CEO, background, experience", "board members and advisors")),
    Topic("market", "Size of the market", "it gives a market size as a number and names the source",
          ("market size, total addressable market, TAM", "industry spending, number of potential customers, source"), True),
    Topic("model", "How it makes money", "it says who pays, for what, and how much",
          ("business model, pricing, commission, fee, subscription price", "how we make money"), True),
    Topic("growth", "Growth so far", "it gives revenue or users for at least two different dates",
          ("revenue by year, growth, traction", "users and customers over time"), True),
    Topic("winning", "What a new customer costs", "it says what it costs to win one customer",
          ("customer acquisition cost, CAC, cost of paid acquisition", "marketing channels, how we get customers"), True),
    Topic("staying", "Whether customers stay", "it gives churn, retention, repeat use or how long customers stay",
          ("churn rate, retention, cancel", "customer life in months, repeat customers, lifetime value"), True),
    Topic("costs", "Costs and profit", "it gives margins, running costs, burn rate, or profit or loss",
          ("gross margin, costs, expenses, burn rate, runway", "net profit, loss, EBITDA, staffing costs"), True),
    Topic("rivals", "Competitors", "it names real competitors and says how the company is different",
          ("competitors, competition, alternatives", "how we are different, competitive advantage")),
    Topic("spending", "Use of the money", "it says how the money from this round will be split or what it will pay for",
          ("use of funds, how we will spend the investment", "hiring plan, marketing budget, balance sheet, new capital")),
    Topic("goal", "What the money will achieve", "it gives a goal with a number or a date that this round should reach",
          ("milestones, roadmap, goals for the next 12 months", "forecast, projections, targets after the round"), True),
)


class Entry(BaseModel):
    id: str = Field(description="The topic's id")
    status: Literal["covered", "partly", "missing"]
    quote: str = Field(description="The exact words from one piece that cover it best. Empty if missing")
    page: int = Field(description="The slide the quote is on. 0 if missing")
    still_unknown: str = Field(description="What an investor still can't tell from the deck, as one plain sentence "
                                           "under 16 words. Empty if covered")
    question: str = Field(description="One short, direct question to the founder that fills the gap. Empty if covered")


class Checklist(BaseModel):
    topics: list[Entry]


PROMPT = """<deck>
{pieces}
</deck>

Go through this list of things investors ask about. For each one, decide from the pieces above if the deck covers it.
{topics}

- "covered": the pieces really say it. A heading or a promise is not enough.
- "partly": some of it is there, but an important part is not, such as the source, the date or the amount.
- "missing": the pieces don't say it.
Numbers about other companies don't cover a topic about this company. Give every topic once, in this order. \
In still_unknown and question, write in plain words about "the deck", never about "pieces"."""


def find_gaps(index: DeckIndex, ai: Ai) -> tuple[dict[str, list[Hit]], Checklist]:
    """Every topic has its own search. All pieces found go into one request, each piece once."""
    ranked = {t.id: index.search(list(t.queries), top=len(index.chunks)) for t in TOPICS}
    found = {h.chunk.id: h for hits in ranked.values() for h in hits[:4]}
    pieces = pieces_text(sorted(found.values(), key=lambda h: (h.chunk.page, h.chunk.id)))
    topics = "\n".join(f'- id "{t.id}": {t.title}. Covered if {t.covered_if}.' for t in TOPICS)
    return ranked, ai.ask(PROMPT.format(pieces=pieces, topics=topics), Checklist, easy=True)


def check_gaps(ranked: dict[str, list[Hit]], answer: Checklist, checker: QuoteChecker) -> list[dict]:
    """The AI's word is not enough: a topic only counts as covered if its quote is in the deck."""
    said = {f.id: f for f in answer.topics}
    rows = []
    for topic in TOPICS:
        finding = said.get(topic.id)
        if not finding:
            continue
        status, evidence, unknown = finding.status, None, finding.still_unknown.strip()
        if status != "missing":
            evidence = (checker.locate(finding.quote, finding.page) and checker.check(finding.quote, finding.page)
                        or checker.longest_part(finding.quote, finding.page)
                        or checker.check(finding.quote, finding.page, topic.title))
            if not evidence:
                status, unknown = "missing", unknown or "The AI said it is there, but its quote is not in the deck."
            elif status == "covered" and topic.needs_number and not any(c.isdigit() for c in evidence.quote):
                status, unknown = "partly", unknown or "The deck talks about it but gives no number."
        hits = ranked[topic.id][:4]
        if evidence:                     # the best words may have come up in another topic's search
            needle = fold(evidence.quote)[0]
            hits = hits + [h for h in ranked[topic.id][4:] if h.chunk.page == evidence.page
                           and needle in fold(h.chunk.text)[0]][:1]
        rows.append({"id": topic.id, "title": topic.title, "status": status,
                     "evidence": evidence.as_dict() if evidence else None,
                     "still_unknown": "" if status == "covered" else unknown,
                     "question": "" if status == "covered" else finding.question.strip(),
                     "search": search_record(topic.title, topic.queries, hits, [evidence] if evidence else [])})
    return rows
