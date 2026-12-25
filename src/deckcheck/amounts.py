"""Read numbers the way a person would: "$12-13M" is a range, "83%+" means 83 or more.

Each number becomes an interval. Two numbers disagree only if their intervals don't touch,
so "10K+" and "13,500" agree, while "83%+" and "~82%" don't.
"""
from __future__ import annotations

import math
import re
from dataclasses import dataclass, replace

_SCALES = {"k": 1e3, "thousand": 1e3, "m": 1e6, "mm": 1e6, "mn": 1e6, "mil": 1e6, "million": 1e6,
           "b": 1e9, "bn": 1e9, "billion": 1e9, "t": 1e12, "tn": 1e12, "trillion": 1e12,
           "lakh": 1e5, "lakhs": 1e5, "lac": 1e5, "cr": 1e7, "crore": 1e7, "crores": 1e7}
_CURRENCY = {"$": "USD", "us$": "USD", "usd": "USD", "€": "EUR", "eur": "EUR", "£": "GBP", "gbp": "GBP",
             "₹": "INR", "rs": "INR", "rs.": "INR", "inr": "INR"}

_CUR = r"(?:US\$|\$|€|£|₹|USD|EUR|GBP|INR|Rs\.?)"
_NUM = r"(?:\d{1,3}(?:,\d{2,3})+(?:\.\d+)?|\d+(?:\.\d+)?|\.\d+)"
_SCALE = r"(?:thousand|million|billion|trillion|crores?|lakhs?|lac|mil|mm|mn|bn|tn|cr|k|m|b|t)(?![A-Za-z])"
_NUMBER = re.compile(rf"""
    (?<![\w.,/])
    (?P<hedge>(?:~|≈|c\.|>|<|≥|≤|about|approx(?:imately|\.)?|around|nearly|almost|roughly|over|more\s+than|above
        |at\s+least|under|less\s+than|below|up\s+to)\s*)?
    (?P<sign>(?<![\w)%+–—−-])[-–−](?=(?:{_CUR}\s?)?\.?\d))?
    (?:(?P<cur>{_CUR}\s?)(?P<sign2>[-−])?)?
    (?P<a>{_NUM})(?P<p1>\+)?
    (?:\s?(?P<sa>%|{_SCALE}))?(?P<p2>\+)?
    (?:\s?(?:-|–|—|\bto\b)\s?(?:{_CUR}\s?)?(?P<b>{_NUM})(?:\s?(?P<sb>%|{_SCALE}))?(?P<p3>\+)?)?
    (?P<times>\s?[xX](?![A-Za-z]))?(?P<p4>\+)?
    (?![A-Za-z0-9]|\s*-?\s*figures?\b)""", re.X | re.I)

# "2000 customers" is a count and "2010 customers" is most likely the title of a column. Only numbers that are unlikely
# as the year of a deck are read as a count, and only right before something you can count.
_COUNTED = re.compile(r"""\s+(?:(?:paying|paid|active|registered|new|total|unique|happy|loyal|daily|weekly|monthly|business
    |corporate|enterprise|retail|small|local|beta|early)\s+){0,2}
    (?:users?|customers?|clients?|members?|subscribers?|people|companies|businesses|employees|teams?|downloads?|installs?
    |orders?|sales|transactions?|bookings?|visits?|visitors?|stores?|shops?|hotels?|restaurants?|schools?|students?|patients?
    |doctors?|partners?|merchants?|sellers?|buyers?|drivers?|listings?|locations?|cities|countries|units?|products?|leads?
    |investors?|developers?|startups?)\b
    (?!\s*[:=|–—-]?\s*[~≈$€£₹]?\s?\d)""", re.X | re.I)
_DATED = re.compile(r"\b(?:in|since|during|until|till|before|after|year|fy|end\s+of|start\s+of|q[1-4]|(?:jan|feb|mar|apr|may|jun"
                    r"|jul|aug|sep|oct|nov|dec)[a-z]*\.?)\s*$", re.I)

_MORE = ("over", "more", "above", "at least", ">", "≥")
_LESS = ("under", "less", "below", "up to", "<", "≤", "nearly", "almost")


@dataclass(frozen=True)
class Amount:
    raw: str
    low: float
    high: float
    unit: str            # "USD", "EUR", "GBP", "INR", "%", "x" or "" for a plain count
    approximate: bool
    start: int = 0
    end: int = 0

    @property
    def middle(self) -> float:
        """The number a reader would repeat: 83 for "83%+", 12.5M for "$12-13M"."""
        if math.isinf(self.high) or self.high == 0:
            return self.low
        if math.isinf(self.low) or self.low == 0:
            return self.high
        return (self.low + self.high) / 2

    def without_sign(self) -> "Amount":
        """The same number, read as if the minus in front of it was only a dash."""
        if self.high > 0:
            return self
        raw = re.sub("[-–−]", "", self.raw, count=1).lstrip()
        return replace(self, raw=raw, low=-self.high, high=-self.low, start=self.end - len(raw))

    def agrees_with(self, other: "Amount") -> bool:
        return self.low <= other.high and other.low <= self.high

    def gap(self, other: "Amount") -> float:
        """How far apart the two are, as a share of the bigger one."""
        big = max(abs(self.middle), abs(other.middle))
        return abs(self.middle - other.middle) / big if big else 0.0

    def times_apart(self, other: "Amount") -> float:
        """How many times bigger one is than the other. A minus doesn't count."""
        small, big = sorted((abs(self.middle), abs(other.middle)))
        return big / small if small else math.inf if big else 1.0


def find_amounts(text: str) -> list[Amount]:
    return [a for m in _NUMBER.finditer(text) if (a := _to_amount(m))]


def parse_amount(text: str) -> Amount | None:
    found = find_amounts(text)
    return found[0] if found else None


def _to_amount(m: re.Match) -> Amount | None:
    a, b = m["a"], m["b"]
    scale_a, scale_b = (m["sa"] or "").lower(), (m["sb"] or "").lower()
    plus = m["p1"] or m["p2"] or m["p3"] or m["p4"]
    if not (m["cur"] or scale_a or scale_b or m["times"]) and _is_year(a) and (not b or _is_year(b)):
        if b or not _is_count(a, bool(plus), m):
            return None
    percent = "%" in (scale_a, scale_b)
    by_a = _SCALES.get(scale_a or scale_b, 1.0)      # "$20-25M": the M belongs to both ends
    by_b = _SCALES.get(scale_b or scale_a, 1.0)
    low, half = _value(a, by_a, bool(scale_a or scale_b))
    high = low
    negative, to = bool(m["sign"] or m["sign2"]), bool(re.search(r"\bto\b", m[0], re.I))
    if b:
        high, _ = _value(b, by_b, bool(scale_b or scale_a))
        if high < low and not (negative and to):     # "24-7", or a dash that isn't a range
            return None
    hedge = " ".join((m["hedge"] or "").lower().split())
    if plus or hedge.startswith(_MORE):
        high = math.inf
    elif hedge.startswith(_LESS) and not b:
        low = 0.0 if not hedge.startswith(("nearly", "almost")) else low * 0.95
    elif not b:
        if hedge:                                    # "~$900" could be 870 or 930, but not 1,000
            zeros = len(a) - len(a.rstrip("0")) if a.isdigit() else 0
            half = max(half, min(0.5 * 10 ** zeros * by_a, 0.05 * low))
        low, high = low - half, high + half
    if negative:                                     # "-5% to 10%" goes up to plus ten, "-$2-3M" is all below zero
        low, high = (-low, high) if b and to else (-high, -low)
    if percent:
        unit = "%"
    elif m["times"]:
        unit = "x"
    else:
        unit = _CURRENCY.get((m["cur"] or "").strip().lower(), "")
    raw = m.group(0).strip()
    start = m.start() + len(m.group(0)) - len(m.group(0).lstrip())
    return Amount(raw, low, high, unit, hedge.startswith(("~", "≈", "c.", "about", "approx", "around", "roughly",
                                                          "nearly", "almost")), start, start + len(raw))


def _value(text: str, scale: float, scaled: bool) -> tuple[float, float]:
    """The value, and half of its last shown digit (what rounding could hide)."""
    clean = text.replace(",", "")
    value = float(clean) * scale
    decimals = len(clean.split(".")[1]) if "." in clean else 0
    if scaled or decimals:
        return value, 0.5 * 10 ** -decimals * scale
    if "," in text:                                  # "13,500" is probably rounded to hundreds
        zeros = len(clean) - len(clean.rstrip("0"))
        return value, min(0.5 * 10 ** zeros, 0.05 * value) if zeros else 0.0
    return value, 0.0


def _is_count(year: str, plus: bool, m: re.Match) -> bool:
    """Is this number that looks like a year really a count, like "2000 customers" or "2013+ customers"?"""
    unlikely_year = plus or int(year) % 50 == 0 or not 1990 <= int(year) <= 2040
    return unlikely_year and bool(_COUNTED.match(m.string, m.end())) and not _DATED.search(m.string, 0, m.start("a"))


def _is_year(text: str) -> bool:
    return len(text) == 4 and text.isdigit() and 1950 <= int(text) <= 2100


def show(value: float, unit: str) -> str:
    """Format a calculated number: 15066000 USD -> "$15.1M"."""
    if value < 0:
        return f"-{show(-value, unit)}"
    sign = {"USD": "$", "EUR": "€", "GBP": "£", "INR": "₹"}.get(unit, "")
    tail = unit if unit in ("%", "x") else ""
    size = value
    for limit, letter in ((1e9, "B"), (1e6, "M"), (1e4, "K")):
        if size >= limit and not tail:
            step = {"B": 1e9, "M": 1e6, "K": 1e3}[letter]
            return f"{sign}{value / step:.3g}{letter}"
    if tail:
        return f"{value:,.3g}{tail}"
    return f"{sign}{value:,.4g}" if size < 1000 else f"{sign}{value:,.0f}"
