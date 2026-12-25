"""Step 3. Find revenue, users and the funding ask, using only the pieces that search returned."""
from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Literal

from pydantic import BaseModel, Field

from .llm import Ai
from .quotes import Evidence, QuoteChecker, fold, tidy
from .search import DeckIndex, Hit
from .words import calm


class Figure(BaseModel):
    value: str = Field(description='The number as the deck writes it, like "$12-13 million"')
    label: str = Field(description='What exactly it counts, in 2-6 plain words, like "Paying subscribers"')
    period: str = Field(description='When it applies, like "June 2011". Empty if the deck does not say')
    kind: Literal["actual", "estimate", "forecast", "target"] = Field(
        description="A year that was not over yet when the deck was made is an estimate, not an actual")
    quote: str = Field(description="The exact words from the piece, including the number")
    page: int


class FigureAnswer(BaseModel):
    figures: list[Figure] = Field(description="Best answer first, then other values for the same question. "
                                              "At most 6, newest first. Empty if the pieces do not contain an answer")
    note: str = Field(description="One short sentence if the answer needs care. Otherwise empty")


class FigureAnswers(BaseModel):
    revenue: FigureAnswer
    users: FigureAnswer
    ask: FigureAnswer


@dataclass(frozen=True)
class Question:
    id: str
    title: str
    ask: str
    queries: tuple[str, ...]


QUESTIONS = (
    Question("revenue", "Revenue",
             "What is the company's own revenue? Prefer the most recent actual figure or run rate over a forecast. "
             "Not market size, not funding, not profit, not price per customer.",
             ("company revenue, annual recurring revenue, ARR, MRR, run rate", "total sales and revenue this year",
              "financial metrics revenue growth")),
    Question("users", "Users",
             "How many users or customers does the company have? Prefer paying customers, then active users, then "
             "sign-ups. Not website visits, not the size of the market.",
             ("number of paying customers and subscribers", "active users, members, sign-ups",
              "traction: how many people use the product")),
    Question("ask", "Funding ask",
             "How much money is the company asking investors for in this round? Not money raised in the past and not "
             "how the money will be split.",
             ("raising funding round amount", "we are seeking investment, the ask", "use of funds, equity, new capital",
              "how much money we want to raise")),
)

PROMPT = """<deck>
{parts}
</deck>

Answer each question only from the pieces found for it. If they do not answer it, return no figures for that \
question. Do not guess and do not calculate a number the deck does not state."""


def pieces_text(hits: list[Hit]) -> str:
    return "\n\n".join(f'<piece slide="{h.chunk.page}">\n{h.chunk.text}\n</piece>' for h in hits)


def ask_questions(index: DeckIndex, ai: Ai) -> list[tuple[Question, list[Hit], FigureAnswer]]:
    """Every question gets its own search. The questions share one request, because free requests are scarce."""
    hits = {q.id: index.search(list(q.queries), top=6) for q in QUESTIONS}
    parts = "\n\n".join(f'<question id="{q.id}">\n{q.ask}\nPieces found for this question:\n{pieces_text(hits[q.id])}\n'
                        f"</question>" for q in QUESTIONS)
    answers = ai.ask(PROMPT.format(parts=parts), FigureAnswers, easy=True)
    return [(q, hits[q.id], getattr(answers, q.id)) for q in QUESTIONS]


def check_answer(question: Question, hits: list[Hit], answer: FigureAnswer, checker: QuoteChecker) -> dict:
    """Keep only figures whose quote is really in the deck and really contains the number."""
    figures, evidence = [], []
    for figure in answer.figures:
        found = checker.check(figure.quote, figure.page, question.title)
        if not found:
            continue
        if fold(figure.value)[0] not in fold(found.quote)[0]:
            checker.reject(figure.quote, figure.page, f"{question.title}: the quote does not contain {figure.value}")
            continue
        evidence.append(found)
        figures.append({"value": _as_written(figure.value, found.quote), "label": calm(figure.label), "period": figure.period,
                        "kind": "target" if question.id == "ask" else figure.kind,
                        "evidence": found.as_dict()})
    return {"id": question.id, "title": question.title, "best": figures[0] if figures else None,
            "others": figures[1:], "note": answer.note if figures else "",
            "lost_quotes": bool(answer.figures) and not figures,
            "search": search_record(question.title, question.queries, hits, evidence)}


def _as_written(value: str, quote: str) -> str:
    """Put back the "~" in front of a number, or the "+" behind it, if the AI left it off."""
    told = re.search(rf"([~≈]\s?)?{re.escape(value)}(\+)?", quote)
    return tidy(told[0]) if told else value


def search_record(question: str, queries, hits: list[Hit], evidence: list[Evidence]) -> dict:
    """What was searched, what came back, and which pieces the answer really used."""
    def plain(text: str) -> str:
        return fold(text)[0].replace(":", "")

    used = [(e.page, plain(e.quote)) for e in evidence]
    rows = []
    for hit in hits:
        body = plain(hit.chunk.text)
        rows.append({**hit.as_dict(), "used": any(p == hit.chunk.page and q in body for p, q in used)})
    return {"question": question, "queries": list(queries), "chunks": rows}
