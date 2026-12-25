"""Runs every step in order and reports progress while it works."""
from __future__ import annotations

import time
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
from typing import Callable

from . import claims, compare, figures, gaps, lists, maths
from .chunks import make_chunks
from .config import EMBED_MODEL
from .llm import Ai, Gemini
from .pictures import read_pictures
from .quotes import QuoteChecker
from .reader import Deck, DeckError
from .search import DeckIndex, Embedder

Emit = Callable[[dict], None]
_ORDER = {"high": 0, "medium": 1, "low": 2}


def analyse(deck: Deck, emit: Emit = lambda event: None, ai: Ai | None = None,
            embedder: Embedder | None = None) -> dict:
    started = time.time()
    ai = ai or Gemini(deck.sha, on_wait=lambda message: emit({"type": "wait", "message": message}))

    def step(name: str, detail: str) -> None:
        emit({"type": "step", "step": name, "detail": detail})

    waiting = {p.number for p in deck.pages if p.needs_picture_reading}
    step("read", f"Reading {len(deck.pages)} slides" + (f", {len(waiting)} from pictures" if waiting else ""))
    for page in deck.pages:
        if page.number not in waiting:
            emit({"type": "page", "page": page.number})
    read_pictures(deck, ai, lambda n: emit({"type": "page", "page": n}))

    chunks = make_chunks(deck)
    if not chunks:
        raise DeckError("There is no readable text in this deck.")
    step("cut", f"Cutting the deck into {len(chunks)} pieces")
    index = DeckIndex(chunks, embedder)
    checker = QuoteChecker(deck)

    step("numbers", "Looking for revenue, users and the funding ask")
    with ThreadPoolExecutor(5) as pool:
        asking = pool.submit(figures.ask_questions, index, ai)
        labelling = pool.submit(compare.label_numbers, deck, ai)
        claiming = pool.submit(claims.find_claims, index, ai)
        missing = pool.submit(gaps.find_gaps, index, ai)
        answers = [figures.check_answer(*answer, checker) for answer in asking.result()]

        step("compare", "Comparing every number in the deck")
        labels, marked = labelling.result()
        facts = compare.make_facts(labels, marked, checker)
        others = compare.unnamed(marked, facts, checker)
        summing = pool.submit(maths.suggest_sums, facts, compare.look_alikes(facts, index.likeness), ai)

        step("claims", "Looking for proof behind the big claims")
        claim_hits, found_claims = claiming.result()
        checked = claims.look_for_proof(found_claims, index, checker)
        shown = maths.check_sums(maths.shown_sums(facts), facts)[1]
        judging = pool.submit(claims.judge, checked, ai, shown)
        sums, same_thing = summing.result()
        conflicts, explained = compare.compare(facts, same_thing)
        wrong_sums, right_sums = maths.check_sums(maths.standard_sums(facts + others) + sums, facts + others)
        problems, backed = claims.make_findings(checked, judging.result(), checker)

        step("gaps", "Looking for what the deck leaves out")
        checklist = gaps.check_gaps(*missing.result(), checker)

    problems = claims.drop_repeats(problems, conflicts + wrong_sums)
    backed = claims.drop_repeats(backed, conflicts + wrong_sums, same_problem=False)
    # Numbers that clash were proven by code, so they come before claims that only lack proof.
    findings = sorted(conflicts + wrong_sums + problems, key=lambda f: (f["kind"] == "claim", _ORDER[f["severity"]]))
    for n, finding in enumerate(findings, 1):
        finding["id"] = f"f{n}"
    step("check", f"Checked {checker.kept + len(checker.rejected)} quotes against the slides")

    claim_search = figures.search_record("Big claims", claims.QUERIES, claim_hits, [c.evidence for c in checked])
    return {
        "deck": {"id": deck.sha, "name": deck.name, "pages": len(deck.pages)},
        "made": {"at": datetime.now(timezone.utc).isoformat(timespec="seconds"), "models": ai.used,
                 "search_model": EMBED_MODEL, "seconds": round(time.time() - started, 1),
                 "saved_answers": getattr(ai, "saved", 0)},
        "figures": answers,
        "findings": findings,
        "fine": {"different_dates": explained, "sums": right_sums, "claims": backed},
        "gaps": checklist,
        "numbers": lists.number_table(facts, findings, others),
        "questions": lists.founder_questions(findings, checklist),
        "asked": [],
        "searches": [a.pop("search") for a in answers] + [claim_search],
        "quotes": checker.summary(),
        "counts": {"chunks": len(chunks), "numbers": len(facts), "picture_slides": len(waiting)},
        "pages": [{"page": p.number, "ratio": round(p.width / p.height, 4),
                   "read_from": "picture" if p.number in waiting else "text"} for p in deck.pages],
    }
