"""Step 5b. Do the deck's own numbers add up? Code always tries a few standard sums, the AI suggests more,
and code does all the maths."""
from __future__ import annotations

import ast
import math
import operator
import re
from itertools import product

from pydantic import BaseModel, Field

from .amounts import show
from .compare import Fact
from .llm import Ai


class Sum(BaseModel):
    title: str = Field(description='What is compared, in under 8 words, like "Subscribers times price against revenue"')
    formula: str = Field(description='Marks and plain numbers with + - * / ( ), like "n4 * n9 * 12"')
    should_match: str = Field(description='The mark of the number it should equal, like "n2"')


class Pair(BaseModel):
    pair: int = Field(description="The number of the pair")
    same: bool = Field(description="True only if both numbers claim to measure exactly the same thing")
    name: str = Field(description='What both measure, in 2-5 words, like "average price per night". Empty if not the same')


class Sums(BaseModel):
    sums: list[Sum]
    pairs: list[Pair]


PROMPT = """These numbers were found in one pitch deck.

<deck>
{facts}
</deck>

Suggest up to 10 sums that test whether these numbers fit together. Go through this list and use every one the \
numbers allow:
- paying customers x monthly revenue per customer x 12, against yearly revenue or revenue run rate
- monthly revenue per customer x months a customer stays, against lifetime value
- the parts of something against its total
- one year's revenue / the revenue of the year before, against a growth claim like "2X". One sum for each year \
the claim covers
- users x conversion rate, against paying customers

Rules:
- Every input and the result must be a mark from the list. Never put in a number of your own, except 12 for \
months, 100 for percent and 1000 for units.
- "57%" has the value 57, so divide it by 100 when you multiply.
- Do not work out the answer yourself, and do not leave a sum out because it looks wrong. Sums that fail are \
the ones we are looking for.
- Both sides must measure the same thing for the same length of time. Costs are not a test of revenue, and a \
monthly number must be multiplied by 12 before it meets a yearly one.
- If nothing fits, return an empty list.

Then judge each of these pairs. Do both numbers claim to measure exactly the same thing, just in other words? The \
values differ, and that is what we want to find, so it is no reason to say false. Say false for two different things, \
for parts of a whole, for one item against an average, and when you are not sure.
<pairs>
{pairs}
</pairs>"""

_OPS = {ast.Add: operator.add, ast.Sub: operator.sub, ast.Mult: operator.mul, ast.Div: operator.truediv}
_MARK = re.compile(r"\bn\d+\b")
TOO_FAR = 0.75           # more than 4 times apart: the AI mixed up two different things, the deck did not
_ALLOWED = {1, 2, 4, 12, 52, 100, 365, 1000}


def suggest_sums(facts: list[Fact], look_alikes: list[tuple[Fact, Fact]], ai: Ai) -> tuple[list[Sum], list[tuple[str, str, str]]]:
    """Returns (sums to try, pairs of numbers that should be equal). Code decides if they really are."""
    if len(facts) < 3:
        return [], []
    rows = [f'{f.id}: {f.metric} = {f.amount.raw} | slide {f.evidence.page} | {f.period or "no date"} | {f.kind} | '
            f'"{f.evidence.quote}"' for f in facts]
    pairs = [f'{n}. {a.metric} = {a.amount.raw}, from "{a.line}" (slide {a.evidence.page}) | '
             f'{b.metric} = {b.amount.raw}, from "{b.line}" (slide {b.evidence.page})'
             for n, (a, b) in enumerate(look_alikes, 1)]
    answer = ai.ask(PROMPT.format(facts="\n".join(rows), pairs="\n".join(pairs) or "(no pairs, return an empty list)"), Sums)
    same = {p.pair: p.name for p in answer.pairs if p.same and 1 <= p.pair <= len(look_alikes)}
    return answer.sums[:10], [(look_alikes[n - 1][0].id, look_alikes[n - 1][1].id, name) for n, name in same.items()]


def standard_sums(facts: list[Fact]) -> list[Sum]:
    """The sums every investor does. They don't depend on what the AI thinks of."""
    return _customers_times_price(facts) + _growth_by_year(facts) + shown_sums(facts)


def shown_sums(facts: list[Fact]) -> list[Sum]:
    """"84M trips, $25 fee, $2.1B revenue" on one slide: the deck shows how it got to its total.

    Only a sum that works counts here. If it doesn't, the three numbers may simply not belong together.
    """
    def money(f: Fact) -> bool:
        return f.amount.unit not in ("", "%", "x")

    sums = []
    for total in (f for f in facts if money(f) and re.search(r"revenue|sales|turnover", f.metric.lower())):
        near = [f for f in facts if f.evidence.page == total.evidence.page and f.amount.unit not in ("%", "x")]
        prices = [f for f in near if money(f) and re.search(r"\b(fee|price|per|average|avg)\b", f.metric.lower())]
        works = next(((many, each) for each in prices for many in near
                      if len({many.id, each.id, total.id}) == 3 and many.amount.middle >= 100
                      and math.isclose(many.amount.middle * each.amount.middle, total.amount.middle, rel_tol=.03)), None)
        if works:
            many, each = (f.metric for f in works)
            sums.append(Sum(title=f"{many[:1].upper()}{many[1:]} times {each[:1].lower()}{each[1:]}",
                            formula=f"{works[0].id} * {works[1].id}", should_match=total.id))
    return sums


def _customers_times_price(facts: list[Fact]) -> list[Sum]:
    def newest(pattern: str, money: bool) -> Fact | None:
        fits = [f for f in facts if re.search(pattern, f.metric) and f.kind not in ("forecast", "target", "price")
                and (f.amount.unit not in ("", "%", "x")) == money and f.amount.unit != "%"]
        return max(fits, key=lambda f: f.period or "9999", default=None)     # no date means now

    customers = newest(r"^(?!.*(email|free|trial|registered|churn|per|new)\b).*(subscriber|customer|paying user)", False)
    price = newest(r"revenue per |\barp[ua]\b", True)
    yearly = newest(r"run rate|\barr\b|annual recurring", True)
    if not customers or not price or not yearly:
        return []
    said = f"{price.metric} {price.line}".lower()
    times = " * 12" if "month" in said else "" if re.search(r"year|annual", said) else None
    if times is None:
        return []
    return [Sum(title="Customers times price against yearly revenue",
                formula=f"{customers.id} * {price.id}{times}", should_match=yearly.id)]


def _growth_by_year(facts: list[Fact]) -> list[Sum]:
    sums = []
    for claim in (f for f in facts if "growth" in f"{f.metric} {f.line}".lower() and f.amount.unit == "x"):
        if re.search(r"user|customer|subscriber|visit|traffic", f"{claim.metric} {claim.line}".lower()):
            continue
        told = re.search(r"(\d+)\s+(?:\w+\s+)?years", claim.line)
        years_back = int(told[1]) if told else 99 if re.search(r"every|each year", claim.line, re.I) else 1
        by_metric: dict[str, dict[int, Fact]] = {}
        for f in facts:
            if re.search(r"revenue|sales", f.metric) and " per " not in f.metric and re.fullmatch(r"\d{4}", f.period):
                by_metric.setdefault(f.metric, {}).setdefault(int(f.period), f)
        if by_metric:                    # the main revenue line: the one that is biggest in its last year
            metric, years = max(by_metric.items(), key=lambda m: m[1][max(m[1])].amount.middle)
            pairs = [(years[y - 1], years[y]) for y in sorted(years) if y - 1 in years][-years_back:]
            sums += [Sum(title=f"{metric.capitalize()} growth, {a.period} to {b.period}",
                         formula=f"{b.id} / {a.id}", should_match=claim.id) for a, b in pairs]
    return sums


def check_sums(sums: list[Sum], facts: list[Fact]) -> tuple[list[dict], list[dict]]:
    """Returns (sums that don't work, sums that do)."""
    by_id = {f.id: f for f in facts}
    worst: dict[tuple[str, str], dict] = {}
    right: dict[str, dict] = {}
    for item in sums:
        result = _check(item, by_id)
        if not result:
            continue
        if result.pop("wrong"):          # a growth claim tested year by year is one finding: show the worst year
            growth = by_id[item.should_match.strip("[] ")].amount.unit in ("x", "%")
            test = ("" if growth else _MARK.sub("n", item.formula), item.should_match)
            if test not in worst or result["gap"] > worst[test]["gap"]:
                worst[test] = result
        else:
            right[result["calc"]] = result
    return list(worst.values()), list(right.values())


def _check(item: Sum, by_id: dict[str, Fact]) -> dict | None:
    marks = list(dict.fromkeys(_MARK.findall(item.formula)))
    target = by_id.get(item.should_match.strip("[] "))
    if not target or not 1 <= len(marks) <= 5 or target.id in marks or any(m not in by_id for m in marks):
        return None
    years = {f.period[:4] for f in [target, *(by_id[m] for m in marks)] if f.period}
    if len(years) > 1 and target.amount.unit not in ("x", "%"):
        return None                      # 2007's parts are no test of 2008's total. Growth does span years
    try:
        tree = ast.parse(item.formula.strip(), mode="eval").body
        ends = [_calculate(tree, dict(zip(marks, values)))
                for values in product(*((_low(by_id[m]), _high(by_id[m])) for m in marks))]
        middle = _calculate(tree, {m: by_id[m].amount.middle for m in marks})
    except (SyntaxError, ValueError, ZeroDivisionError):
        return None
    if not all(map(math.isfinite, [middle, *ends])):
        return None
    amount = target.amount
    apart = min(ends) > amount.high or max(ends) < amount.low
    gap = abs(middle - amount.middle) / max(abs(middle), abs(amount.middle), 1e-9)
    readable = _MARK.sub(lambda m: by_id[m[0]].amount.raw.lstrip("~≈ "), item.formula)
    readable = " ".join(readable.replace("*", "×").replace("/", "÷").split())
    answer = show(middle, amount.unit)
    evidence = [by_id[m].place for m in marks] + [target.place]
    is_wrong = apart and gap > 0.05
    if is_wrong and gap > TOO_FAR:
        return None
    return {"wrong": is_wrong, "kind": "maths", "title": item.title, "calc": f"{readable} = {answer}",
            "expected": amount.raw, "gap": round(gap, 4), "evidence": evidence,
            "severity": "high" if gap > 0.25 else "medium" if gap > 0.1 else "low",
            "explanation": (f"{readable} comes to about {answer}. Slide {target.evidence.page} says {amount.raw}."
                            if is_wrong else f"{readable} comes to about {answer}, which fits {amount.raw}.")}


def _low(fact: Fact) -> float:
    return fact.amount.low


def _high(fact: Fact) -> float:
    return fact.amount.high if math.isfinite(fact.amount.high) else fact.amount.low * 1.25


def _calculate(node: ast.expr, values: dict[str, float]) -> float:
    """A tiny calculator. Anything other than + - * / on known marks is refused."""
    if isinstance(node, ast.BinOp) and type(node.op) in _OPS:
        return _OPS[type(node.op)](_calculate(node.left, values), _calculate(node.right, values))
    if isinstance(node, ast.Name) and node.id in values:
        return values[node.id]
    if isinstance(node, ast.Constant) and type(node.value) in (int, float) and node.value in _ALLOWED:
        return float(node.value)
    raise ValueError("not allowed in a sum")
