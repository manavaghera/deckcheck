"""Ask the deck anything: search first, then answer only from the pieces that came back."""
from __future__ import annotations

import re
from typing import Iterator

from pydantic import BaseModel, Field

from .amounts import find_amounts
from .claims import Proof
from .figures import QUESTIONS, pieces_text, search_record
from .gaps import TOPICS
from .llm import Ai
from .quotes import QuoteChecker, fold
from .reader import Deck
from .search import DeckIndex

MAX_QUESTION = 300
CLOSE = 0.62          # how alike a question and a topic must be


class Answer(BaseModel):
    found: bool = Field(description="True only if the pieces answer the question")
    answer: str = Field(description="The answer in one to three short plain sentences. If the pieces don't answer it, "
                                    "one sentence saying what the deck doesn't tell")
    proof: list[Proof] = Field(description="The exact words you relied on, one quote for each fact. Empty if not found")


PROMPT = """<deck>
{pieces}
</deck>

Someone who is reading this deck asks:
<question>
{question}
</question>

Answer only from the pieces above. Copy every number exactly as the slide writes it, and do not work out new ones. \
Do not add advice, opinions or anything the deck does not say. If the pieces do not answer it, set found to false. \
Write about "the deck", never about "pieces"."""


def ask(question: str, deck: Deck, index: DeckIndex, ai: Ai) -> Iterator[dict]:
    """Yields what the search found as soon as it is there, then the checked answer."""
    question = " ".join(question.split())[:MAX_QUESTION]
    queries = [question, *_other_words(question, index)]
    hits = index.search(queries, top=7)
    yield {"type": "found", "search": search_record(question, queries, hits, [])}

    reply = ai.ask(PROMPT.format(pieces=pieces_text(hits), question=question), Answer, easy=True)
    checker = QuoteChecker(deck)
    evidence = [e for p in reply.proof if (e := checker.check(p.quote, p.page, question))] if reply.found else []
    text, found = reply.answer.strip(), bool(evidence)
    if reply.found and not evidence:
        text = "The AI gave an answer, but its quotes are not in the deck, so the answer was thrown out."
    yield {"type": "answer", "question": question, "found": found, "answer": text,
           "evidence": [e.as_dict() for e in evidence],
           "unchecked": _numbers_without_a_quote(text, question, [e.quote for e in evidence]) if found else [],
           "search": search_record(question, queries, hits, evidence)}


def _other_words(question: str, index: DeckIndex) -> list[str]:
    """People ask "how do they make money?" and slides say "10% commission". If the question is close to a topic
    we know, its search words are used as well."""
    topics = [(t.title, list(t.queries)) for t in (*TOPICS, *QUESTIONS)]
    near = index.closeness(question, [f"{title}: {', '.join(queries)}" for title, queries in topics])
    best = max(range(len(topics)), key=lambda i: near[i])
    return topics[best][1] if near[best] >= CLOSE else []


def _numbers_without_a_quote(answer: str, question: str, quotes: list[str]) -> list[str]:
    """Numbers in the answer that are not in any checked quote. They are shown with a warning."""
    said = re.sub(r"\bslides?\s+\d+(?:\s*(?:,|and)\s*\d+)*", "", answer, flags=re.I)
    known = " | ".join([question, *quotes])
    quoted, folded = find_amounts(known), fold(known)[0]
    lost = []
    for amount in find_amounts(said):
        core = re.sub(r"^[^\d$€£₹.]+", "", amount.raw)
        if fold(core)[0] not in folded and not any(q.unit == amount.unit and q.agrees_with(amount) for q in quoted):
            lost.append(core)
    return list(dict.fromkeys(lost))
