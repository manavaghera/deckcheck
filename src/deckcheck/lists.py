"""Two lists made from finished results, without AI: every number in the deck, and what to ask the founder."""
from __future__ import annotations

import csv
import io
import re

from .compare import UNNAMED, Fact, nice_period

MAX_QUESTIONS = 12
_SAFE = re.compile(r"[+-][$€£₹]?[\d.,]+ ?(?:%|[kmb]|bn|thousand|million|billion)?", re.I)      # "-$2M" is only a number
_RANK = {"high": 0, "medium": 1, "low": 2}


def number_table(facts: list[Fact], findings: list[dict], others: list[Fact] = ()) -> list[dict]:
    """Every number with its slide. The same metric is kept together, and numbers in a problem come first."""
    flagged = {(e["page"], e["value"]): f["id"] for f in reversed(findings) for e in f["evidence"] if "value" in e}
    rows, seen = [], set()
    for fact in [*facts, *others]:
        place = fact.place
        page, value = place["page"], place["value"].lstrip("~≈ ")
        # A slide's words can come back twice, once from the PDF and once from its picture. List a number once.
        if (page, value) in seen if fact.metric == UNNAMED else (fact.metric, page, value) in seen:
            continue
        seen |= {(page, value), (fact.metric, page, value)}
        rows.append({"metric": fact.metric[:1].upper() + fact.metric[1:], "value": place["value"],
                     "period": nice_period(fact.period), "kind": fact.kind, "page": page,
                     "quote": place["quote"], "source": place["source"], "boxes": place["boxes"],
                     "finding": flagged.get((page, place["value"]), "")})
    order: dict[str, tuple] = {}
    for row in rows:
        mine = (row["metric"].lower() == UNNAMED, not row["finding"], row["page"])
        order[row["metric"]] = min(order.get(row["metric"], mine), mine)
    return sorted(rows, key=lambda r: (order[r["metric"]], r["metric"], r["page"]))


def to_csv(rows: list[dict]) -> str:
    out = io.StringIO()
    writer = csv.writer(out, lineterminator="\n")
    writer.writerow(["What it measures", "Value", "When", "Kind", "Slide", "Exact words", "In a problem"])
    for r in rows:
        writer.writerow([_plain(str(c)) for c in (r["metric"], r["value"], r["period"], r["kind"], r["page"],
                                                  r["quote"], "yes" if r["finding"] else "")])
    return out.getvalue()


def _plain(cell: str) -> str:
    """A spreadsheet would run a cell that starts like a formula, and this text comes from a stranger's file."""
    return f"'{cell}" if re.match(r"[=+\-@\t\r]", cell) and not _SAFE.fullmatch(cell) else cell


def founder_questions(findings: list[dict], gaps: list[dict]) -> list[dict]:
    """What to ask, most important first: numbers that clash, then what's missing, then claims without proof."""
    asked = []
    for f in findings:
        first, last = f["evidence"][0], f["evidence"][-1]
        if f["kind"] == "conflict":
            where = (f"Slide {first['page']} says {first['value']} and slide {last['page']} says {last['value']}"
                     if first["page"] != last["page"] else f"Slide {first['page']} says {first['value']} and {last['value']}")
            text, rank = f"{where} for {f['metric']}. Which one is right, and for what date?", 0
        elif f["kind"] == "maths":
            text, rank = (f"{f['calc'].replace(' = ', ' comes to about ')}, but slide {last['page']} says "
                          f"{f['expected']}. What explains the difference?"), 0
        else:
            wanted = re.sub(r"^(An?|The)\b", lambda m: m[0].lower(), f.get("ask_for", "").strip().rstrip(".?"))
            text = f"Slide {first['page']} says \"{_short(first['quote'])}\". " + (
                f"How do you know? We'd like to see {wanted}." if wanted else "How do you know?")
            rank = 0 if f["kind"] == "contradiction" else 2
        asked.append((rank, _RANK[f["severity"]], {"text": text, "about": f["title"], "pages": sorted({e["page"] for e in f["evidence"]})}))
    for gap in gaps:
        if gap["question"]:
            asked.append((1 if gap["status"] == "missing" else 3, 0, {
                "text": gap["question"], "about": gap["title"], "pages": [gap["evidence"]["page"]] if gap["evidence"] else []}))
    asked.sort(key=lambda a: a[:2])
    return [question for *_, question in asked[:MAX_QUESTIONS]]


def _short(quote: str, limit: int = 110) -> str:
    return quote.rstrip(".") if len(quote) <= limit else quote[:limit].rsplit(" ", 1)[0] + "..."
