"""Step 6. The same number, two values. Goes through every slide, not only the search results.

Search returns a handful of pieces, so it can miss the second mention of a number. Here code
collects every number in the deck, the AI only names what each one measures, and code decides
whether two of them disagree.
"""
from __future__ import annotations

import re
from collections import defaultdict
from dataclasses import dataclass
from itertools import combinations
from typing import Callable, Literal

import numpy as np
from pydantic import BaseModel, Field

from .amounts import Amount, find_amounts
from .chunks import slide_lines
from .llm import Ai
from .quotes import Evidence, QuoteChecker, fold, tidy
from .reader import Deck

BATCH_CHARS = 24_000
UNNAMED = "other numbers"
_FUTURE = re.compile(r"\b(will|plan\w*|expect\w*|target\w*|goals?|aim\w*|forecast\w*|project(?:ed|ions?)|estimate\w*|next"
                     r"|future|reach|grow to|by (?:the end of )?20\d\d)\b", re.I)
_PLAN_NEARBY = re.compile(r"\b(projected|projections?|forecast\w*|targets?|goals?|by 20\d\d"
                          r"|(?:over|next|in|within) (?:the next )?\d+ (?:months|years))\b", re.I)
# Only these can be below zero. Before anything else, like "Customers -2,000", the minus is most likely a dash. A loss
# is not here either: "loss: $2M" and "loss: -$2M" say the same thing.
_BELOW_ZERO = re.compile(r"profit|income|earnings|ebit|margin|cash ?flow|growth|change|return|\broi\b|net .*churn", re.I)


class Label(BaseModel):
    id: str = Field(description='The number\'s mark, like "n12"')
    metric: str = Field(description='What it measures, like "gross margin" or "paying subscribers"')
    period: str = Field(description='"2011", "2011-04", "2011-Q2", or empty if the slide gives no date')
    kind: Literal["actual", "estimate", "forecast", "target", "price", "other"]
    quote: str = Field(description="The shortest exact words that show the number and what it is")


class Labels(BaseModel):
    numbers: list[Label]


PROMPT = """Below is a pitch deck, slide by slide. Every number has a mark, like [[n12]]82%.

<deck>
{deck}
</deck>

List each number that describes this company's own business or its market: money, customers, growth, prices, \
margins, costs, team, funding, traffic, shares. Skip dates, slide numbers, list numbers, addresses, examples and \
spending or habits of other companies.

Name the metric so that the same thing always gets the same name, even when slides word it differently ("GM" and \
"gross margins" are both "gross margin"). Give different things different names: paying subscribers and email \
subscribers are not the same, and neither are monthly and yearly figures. When a slide splits something into \
groups, put the group in the name: "share of members in-house", "share of members agency".{known}
Leave the marks out of the quotes."""


@dataclass
class Fact:
    id: str
    metric: str
    period: str
    kind: str
    amount: Amount
    evidence: Evidence
    line: str = ""           # the whole line it was on
    near: str = ""           # the lines around it

    @property
    def is_plan(self) -> bool:
        """The AI's word is not enough: "we maintain margins of 83%" is a claim about today."""
        return self.kind in ("forecast", "target") and bool(
            _FUTURE.search(self.evidence.quote) or _PLAN_NEARBY.search(self.near))

    @property
    def place(self) -> dict:
        return {"value": self.amount.raw, "period": self.period, "kind": self.kind, **self.evidence.as_dict()}


@dataclass
class _Candidate:
    amount: Amount
    page: int
    line: str
    near: str


def mark_numbers(deck: Deck) -> tuple[list[str], dict[str, _Candidate]]:
    """The deck as text with a mark before each number, plus what each mark stands for."""
    slides, found = [], {}
    for number, lines in slide_lines(deck).items():
        out = []
        dashes = any(re.match(r"[-–−][^\W\d]", line) for line in lines)     # this slide starts its lines with a dash
        for i, line in enumerate(lines):
            marked, at = "", 0
            for amount in find_amounts(line):
                if dashes and amount.start == 0:
                    amount = amount.without_sign()
                key = f"n{len(found) + 1}"
                found[key] = _Candidate(amount, number, tidy(line), " ".join(lines[max(0, i - 1):i + 3]))
                marked += f"{line[at:amount.start]}[[{key}]]{amount.raw}"
                at = amount.end
            out.append(marked + line[at:])
        body = "\n".join(l for l in out if l.strip())
        if body:
            slides.append(f'<slide number="{number}">\n{body}\n</slide>')
    return slides, found


def label_numbers(deck: Deck, ai: Ai) -> tuple[list[Label], dict[str, _Candidate]]:
    slides, found = mark_numbers(deck)
    labels: list[Label] = []
    batch: list[str] = []
    for slide in [*slides, None]:
        if batch and (slide is None or sum(map(len, batch)) + len(slide) > BATCH_CHARS):
            names = sorted({l.metric for l in labels})
            known = f"\nReuse these names where they fit: {', '.join(names)}." if names else ""
            if "[[" in "".join(batch):
                labels += ai.ask(PROMPT.format(deck="\n".join(batch), known=known), Labels, easy=True).numbers
            batch = []
        if slide:
            batch.append(slide)
    return labels, found


def make_facts(labels: list[Label], found: dict[str, _Candidate], checker: QuoteChecker) -> list[Fact]:
    facts = []
    for label in labels:
        candidate = found.get(label.id.strip("[] "))
        if not candidate or not label.metric.strip():
            continue
        amount = candidate.amount if _BELOW_ZERO.search(label.metric) else candidate.amount.without_sign()
        # The number came from the page itself, so a clumsy AI quote falls back to the whole line.
        evidence = checker.locate(re.sub(r"\[\[n\d+\]\]", "", label.quote), candidate.page)
        if not evidence or fold(amount.raw)[0] not in fold(evidence.quote)[0]:
            evidence = checker.locate(candidate.line, candidate.page)
        elif len(evidence.quote) - len(amount.raw) < 4:      # a bare "~82%": show what it is as well
            evidence = checker.locate(candidate.line, candidate.page) or evidence
        if evidence:
            facts.append(Fact(label.id.strip("[] "), " ".join(label.metric.lower().split()), label.period.strip(),
                              label.kind, amount, evidence, candidate.line, candidate.near))
    return facts


def unnamed(found: dict[str, _Candidate], facts: list[Fact], checker: QuoteChecker) -> list[Fact]:
    """Numbers the AI did not think worth naming. They are only listed, so that the list is complete."""
    named = {f.id for f in facts}
    rest = [(key, c) for key, c in found.items() if key not in named and (c.amount.unit or abs(c.amount.middle) >= 100)]
    return [Fact(key, UNNAMED, "", "other", c.amount, e, c.line) for key, c in rest
            if (e := checker.locate(c.line, c.page))]


def compare(facts: list[Fact], same_thing: list[tuple[str, str, str]] = ()) -> tuple[list[dict], list[dict]]:
    """Returns (conflicts, differences that have a good reason).

    `same_thing` holds pairs that measure the same thing under different names: (mark, mark, common name).
    """
    groups: dict[tuple[str, str], list[Fact]] = defaultdict(list)
    for fact in facts:
        if fact.kind != "price" and not re.search(r"\b(price|pricing|plan|tier)\b", fact.metric):
            groups[(fact.metric, fact.amount.unit)].append(fact)
    conflicts, explained = [], []
    for (metric, _), group in groups.items():
        newest = max((f.period for f in group if f.period and not f.is_plan), default="")
        pairs = [(a, b) for a, b in combinations(group, 2) if not a.amount.agrees_with(b.amount)
                 and not _same_list(a, b, group)]
        clashes = [p for p in pairs if not _reason(*p, newest)]
        if clashes:
            conflicts.append(_conflict(metric, group, max(clashes, key=lambda p: p[0].amount.gap(p[1].amount))))
        elif pairs:
            a, b = max(pairs, key=lambda p: p[0].amount.gap(p[1].amount))
            explained.append({"metric": metric, "reason": _reason(a, b, newest), "places": [a.place, b.place]})
    by_id = {f.id: f for f in facts}
    for first, second, name in same_thing:
        a, b = by_id.get(first), by_id.get(second)
        if a and b and _could_clash(a, b, facts):
            conflicts.append(_conflict(name.strip().lower() or a.metric, [a, b], (a, b)))
    conflicts.sort(key=lambda c: -c["gap"])
    return conflicts, explained


def look_alikes(facts: list[Fact], likeness: Callable[[list[str]], np.ndarray], most: int = 8) -> list[tuple[Fact, Fact]]:
    """Pairs that may be one thing under two names, like "price per night" and "average room price", closest names
    first. Code finds the pairs, so none is overlooked. The AI then only says yes or no to each."""
    pairs = {(a.metric, a.amount.raw, b.metric, b.amount.raw): (a, b)
             for a, b in combinations(facts, 2) if _could_clash(a, b, facts)}
    if not pairs:
        return []
    names = sorted({f.metric for pair in pairs.values() for f in pair})
    close, at = likeness(names), {name: i for i, name in enumerate(names)}
    ranked = sorted(((float(close[at[a.metric], at[b.metric]]), a, b) for a, b in pairs.values()), key=lambda r: -r[0])
    return [(a, b) for score, a, b in ranked if score >= 0.6][:most]


def _could_clash(a: Fact, b: Fact, facts: list[Fact]) -> bool:
    return (a.metric != b.metric and a.amount.unit == b.amount.unit and not a.amount.agrees_with(b.amount)
            and a.amount.gap(b.amount) < 0.5 and a.line != b.line and not (a.kind == b.kind == "price")
            and not _reason(a, b, "") and not _has_many(a, facts) and not _has_many(b, facts))


def _has_many(fact: Fact, facts: list[Fact]) -> bool:
    """A metric with three or more values, like the prices of example listings, is not one number."""
    return len({f.amount.raw.lstrip("~≈ ") for f in facts
                if f.metric.startswith(fact.metric) or fact.metric.startswith(f.metric)}) > 2


def _same_list(a: Fact, b: Fact, group: list[Fact]) -> bool:
    """Two values side by side in one line, or three or more on one slide, are parts of a list, not a clash."""
    if a.evidence.page != b.evidence.page:
        # "~5% as paying customers and ~15% as registered members": a 5-10% elsewhere is about the first one.
        return any(one.amount.agrees_with(f.amount) for one, other in ((a, b), (b, a)) for f in group
                   if f is not other and f.line == other.line and f.evidence.page == other.evidence.page)
    here = {f.amount.raw.lstrip("~≈ ") for f in group if f.evidence.page == a.evidence.page}
    return a.line == b.line or len(here) > 2


def _reason(a: Fact, b: Fact, newest: str) -> str:
    """Why two different values can both be true, or "" if there is no good reason."""
    if a.period and b.period and not a.period.startswith(b.period) and not b.period.startswith(a.period):
        return f"Different dates: {nice_period(a.period)} and {nice_period(b.period)}."
    dated = a.period or b.period
    if bool(a.period) != bool(b.period) and dated[:len(newest)] < newest[:len(dated)]:
        return f"One is for {nice_period(dated)}. The other has no date, so it is read as today's number."
    if a.is_plan != b.is_plan:
        return "One is a plan for the future and the other is today's number."
    if a.is_plan and a.period != b.period:
        return "Both are plans, but not for the same date."
    if a.amount.times_apart(b.amount) > 10 and not (a.period and a.period == b.period):
        return "They are more than ten times apart, so they most likely measure different things."
    return ""


def _conflict(metric: str, group: list[Fact], worst: tuple[Fact, Fact]) -> dict:
    a, b = sorted(worst, key=lambda f: f.evidence.page)
    gap = a.amount.gap(b.amount)
    same_date = bool(a.period) and a.period == b.period
    where = (f"Slide {a.evidence.page} says {a.amount.raw}. Slide {b.evidence.page} says {b.amount.raw}."
             if a.evidence.page != b.evidence.page else
             f"Slide {a.evidence.page} says both {a.amount.raw} and {b.amount.raw}.")
    why = (f"Both are for {nice_period(a.period)}, so they can't both be right." if same_date
           else "The deck gives no dates that would explain the difference.")
    others = [f for f in group if f not in (a, b)]
    return {"kind": "conflict", "metric": metric, "title": f"Two values for {metric}",
            "explanation": f"{where} {why}", "gap": round(gap, 4),
            "severity": "high" if gap > 0.25 else "medium" if gap > 0.05 else "low",
            "evidence": [a.place, b.place], "also": [f.place for f in others][:4]}


def nice_period(period: str) -> str:
    months = "January February March April May June July August September October November December".split()
    match = re.fullmatch(r"(\d{4})-(\d{2})", period)
    if match and 1 <= int(match[2]) <= 12:
        return f"{months[int(match[2]) - 1]} {match[1]}"
    match = re.fullmatch(r"(\d{4})-(Q\d)", period)
    return f"{match[2]} {match[1]}" if match else period
