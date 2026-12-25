import math

import pytest

from deckcheck.amounts import find_amounts, parse_amount, show


@pytest.mark.parametrize("text, low, high, unit", [
    ("$20-25 million", 20e6, 25e6, "USD"),
    ("$12\u201313M", 12e6, 13e6, "USD"),
    ("$6 to $7 million", 6e6, 7e6, "USD"),
    ("83%+", 83, math.inf, "%"),
    ("~82%", 81.5, 82.5, "%"),
    ("10K+", 10_000, math.inf, ""),
    ("1.2+ million", 1.2e6, math.inf, ""),
    ("over 300,000", 300_000, math.inf, ""),
    ("13,500", 13_450, 13_550, ""),
    ("40", 40, 40, ""),
    ("\u20b92.5 crore", 2.45e7, 2.55e7, "INR"),
    ("2X+", 2, math.inf, "x"),
    ("-$2M", -2.5e6, -1.5e6, "USD"),
    ("$-2M", -2.5e6, -1.5e6, "USD"),
    ("\u221212%", -12.5, -11.5, "%"),
    ("-$2-3M", -3e6, -2e6, "USD"),
    ("-5% to 10%", -5, 10, "%"),
    ("over -5%", -math.inf, -5, "%"),
])
def test_reads_numbers_like_a_person(text, low, high, unit):
    amount = parse_amount(text)
    assert (amount.low, amount.high, amount.unit) == (pytest.approx(low), pytest.approx(high), unit)


@pytest.mark.parametrize("text", ["our first 8 figure year", "In 2011 we grew", "from 2009-2011", "Q3 plan", "B2B sales", "the 3D view",
                                  "2013+", "2010 customers", "In 2000 customers left", "June 2000 users"])
def test_ignores_things_that_are_not_amounts(text):
    assert find_amounts(text) == []


def test_finds_every_number_and_where_it_is():
    line = "$99 / $499 a month, ~82% margin"
    found = find_amounts(line)
    assert [a.raw for a in found] == ["$99", "$499", "~82%"]
    assert all(line[a.start:a.end] == a.raw for a in found)


@pytest.mark.parametrize("a, b, agree", [
    ("10K+", "13,500", True),
    ("1.2+ million", "~1.25 million", True),
    ("$12-13 million", "$12.5M", True),
    ("83%+", "~82%", False),
    ("$10.8 million", "$12-13 million", False),
])
def test_agreement(a, b, agree):
    assert parse_amount(a).agrees_with(parse_amount(b)) is agree


def test_show():
    assert show(15_066_000, "USD") == "$15.1M"
    assert show(82.4, "%") == "82.4%"
    assert show(9.7, "") == "9.7"
    assert show(-2_100_000, "USD") == "-$2.1M" and show(-12.34, "%") == "-12.3%"


@pytest.mark.parametrize("text, raw", [
    ("2000 customers", "2000"), ("Trusted by 2000 companies", "2000"), ("1950 paying users", "1950"),
    ("2013+ customers", "2013+"), ("2010 Customers 4,500", "4,500"),
])
def test_a_count_that_looks_like_a_year(text, raw):
    assert [a.raw for a in find_amounts(text)] == [raw]


@pytest.mark.parametrize("text, raw", [("Revenue - $2M", "$2M"), ("Q1-$3M", "$3M"), ("$20-25 million", "$20-25 million"),
                                       ("(10%)-5%", "5%")])
def test_a_dash_is_not_a_minus(text, raw):
    assert find_amounts(text)[-1].raw == raw and find_amounts(text)[-1].middle > 0


def test_a_minus_can_be_taken_away():
    line = "Net loss -$1.2M"
    (loss,) = find_amounts(line)
    plain = loss.without_sign()
    assert (loss.raw, plain.raw) == ("-$1.2M", "$1.2M") and plain.agrees_with(parse_amount("$1.2M"))
    assert line[plain.start:plain.end] == plain.raw


def test_profit_and_loss_do_not_agree():
    profit, loss = parse_amount("$2M"), parse_amount("-$2M")
    assert not profit.agrees_with(loss) and profit.gap(loss) == 2 and profit.times_apart(loss) == 1
