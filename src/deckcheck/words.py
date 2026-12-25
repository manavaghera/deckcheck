"""Comparing text the way a reader would: spaces, capitals and fancy quotes don't matter."""

_SAME = {"\u2018": "'", "\u2019": "'", "\u201c": '"', "\u201d": '"', "\u2013": "-", "\u2014": "-",
         "\u2212": "-", "\u2011": "-", "\u2010": "-", "\u00a0": " ", "\u2022": " ", "\u25cf": " ",
         "\ufb01": "fi", "\ufb02": "fl", "\u2026": "..."}


def fold(text: str) -> tuple[str, list[int]]:
    """Lower-case, drop spaces and unify quotes and dashes. Also maps back to the original.

    Spaces are dropped because PDFs split and join words in odd places. Every letter,
    digit and symbol still has to match, in order.
    """
    out: list[str] = []
    where: list[int] = []
    for i, ch in enumerate(text):
        for c in _SAME.get(ch, ch).lower():
            if not c.isspace():
                out.append(c)
                where.append(i)
    return "".join(out), where


def tidy(text: str) -> str:
    return " ".join(text.split())


_ACRONYMS = {"ARR", "MRR", "GMV", "CAC", "LTV", "CLV", "ROI", "ARPU", "EBITDA", "IPO", "SAAS", "B2B", "B2C", "API",
             "AI", "IT", "US", "USA", "UK", "EU", "USD", "EUR", "GBP", "INR", "Q1", "Q2", "Q3", "Q4", "H1", "H2"}


def calm(text: str) -> str:
    """Slides often shout. "ANGEL ROUND" becomes "Angel round", but "ARR" stays "ARR"."""
    if not text.isupper():
        return text
    words = " ".join(w if w.strip("().,:;/") in _ACRONYMS else w.lower() for w in text.split())
    return words[:1].upper() + words[1:]
