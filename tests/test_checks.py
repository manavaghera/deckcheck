from dataclasses import replace

import numpy as np
import pytest

from conftest import make_pdf
from deckcheck.amounts import parse_amount
from deckcheck.claims import Checked, Claim, Proof, Verdict, Verdicts, drop_repeats, judge, make_findings
from deckcheck.compare import Fact, Label, compare, look_alikes, make_facts, mark_numbers, unnamed
from deckcheck.maths import Sum, check_sums, shown_sums, standard_sums, suggest_sums
from deckcheck.quotes import Evidence, QuoteChecker
from deckcheck.reader import read_deck
from deckcheck.words import calm


def facts_for(deck, *labels):
    """labels: (slide, number as written, metric, period, kind)"""
    _, found = mark_numbers(deck)
    out = []
    for page, raw, metric, period, kind in labels:
        key = next(k for k, c in found.items() if c.page == page and c.amount.raw == raw)
        out.append(Label(id=key, metric=metric, period=period, kind=kind, quote=raw))
    return make_facts(out, found, QuoteChecker(deck)), {l.metric: l.id for l in out}


def test_every_number_gets_a_mark(deck):
    slides, found = mark_numbers(deck)
    assert "]]~82%" in "".join(slides)
    assert {c.amount.raw for c in found.values()} >= {"83%+", "~82%", "~13,500", "$20-25 million"}


def test_same_number_with_two_values_is_flagged(deck):
    facts, _ = facts_for(deck, (2, "83%+", "gross margin", "", "actual"), (4, "~82%", "Gross  Margin", "", "actual"))
    conflicts, explained = compare(facts)
    assert not explained
    (conflict,) = conflicts
    assert [e["page"] for e in conflict["evidence"]] == [2, 4]
    assert "83%+" in conflict["explanation"] and "~82%" in conflict["explanation"]
    assert conflict["severity"] == "low"


def test_values_that_fit_together_are_not_flagged(deck):
    facts, _ = facts_for(deck, (2, "10K+", "subscribers", "2024-04", "actual"),
                         (3, "~13,500", "subscribers", "2024-06", "actual"))
    assert compare(facts) == ([], [])


@pytest.mark.parametrize("first, second, reason", [
    (("2023", "actual"), ("2024", "actual"), "Different dates"),
])
def test_differences_with_a_reason_are_explained(deck, first, second, reason):
    facts, _ = facts_for(deck, (2, "83%+", "gross margin", *first), (4, "~82%", "gross margin", *second))
    conflicts, explained = compare(facts)
    assert not conflicts and reason in explained[0]["reason"]


def test_a_plan_is_only_a_plan_if_the_slide_says_so():
    today = fact("~82%", 21, "Gross Margins ~82%")
    plan = replace(fact("90%", 30, "Margins will reach 90%"), kind="forecast")
    assert "plan for the future" in compare([today, plan])[1][0]["reason"]
    mislabelled = replace(fact("83%+", 3, "we maintain margins of 83%+"), kind="forecast")    # SEOmoz, slide 3
    assert len(compare([today, mislabelled])[0]) == 1


def test_sum_that_does_not_add_up(deck):
    facts, ids = facts_for(deck, (3, "~13,500", "subscribers", "", "actual"),
                           (3, "~$93", "monthly revenue per subscriber", "", "actual"),
                           (3, "~$10.8 million", "run rate", "", "actual"))
    formula = f"{ids['subscribers']} * {ids['monthly revenue per subscriber']} * 12"
    wrong, right = check_sums([Sum(title="t", formula=formula, should_match=ids["run rate"])], facts)
    assert not right
    assert wrong[0]["calc"] == "13,500 × $93 × 12 = $15.1M"
    assert wrong[0]["severity"] == "high"


@pytest.mark.parametrize("formula", ["__import__('os')", "n1 ** 99", "n1 * 7777", "n999 * 2", "n1(", ""])
def test_unsafe_or_broken_sums_are_ignored(deck, formula):
    facts, ids = facts_for(deck, (3, "~13,500", "subscribers", "", "actual"),
                           (3, "~$10.8 million", "run rate", "", "actual"))
    formula = formula.replace("n1", ids["subscribers"])
    assert check_sums([Sum(title="t", formula=formula, should_match=ids["run rate"])], facts) == ([], [])


def fact(raw, page, line, metric="share"):
    return Fact("n1", metric, "", "actual", parse_amount(raw), Evidence(page, line, "text"), line)


def test_a_list_on_one_slide_is_not_a_conflict():
    """From the real SEOmoz deck: "Many (75%+)", "Most (~50%)", "Some (~10%)" are three columns."""
    columns = [fact("75%+", 13, "Many (75%+)"), fact("~50%", 13, "Most (~50%)"), fact("~10%", 13, "Some (~10%)")]
    assert compare(columns) == ([], [])
    assert compare([fact("40", 5, "from 40 to 100"), fact("100", 5, "from 40 to 100")]) == ([], [])
    assert len(compare([fact("40%", 5, "Margin 40%"), fact("60%", 5, "Our margin is 60%")])[0]) == 1


def test_growth_claim_is_checked_year_by_year():
    facts = [replace(fact(raw, 3, raw), id=i) for i, raw in
             [("n1", "$1,100,000"), ("n2", "$3,100,000"), ("n3", "$5,700,000"), ("n4", "2X+")]]
    wrong, right = check_sums([Sum(title="Growth", formula=f, should_match="n4") for f in ("n2 / n1", "n3 / n2")], facts)
    assert [w["calc"] for w in wrong] == ["$5,700,000 ÷ $3,100,000 = 1.84x"] and len(right) == 1


def test_a_claim_already_shown_as_a_conflict_is_not_repeated():
    margin, other = {"page": 3, "quote": "margins of 83%+"}, {"page": 21, "quote": "Gross Margins ~82%"}
    conflict = {"evidence": [margin, other]}
    claim = {"evidence": [{"page": 3, "quote": "we maintain margins of 83%+"}], "proof": [other], "ask_for": "Accounts"}
    assert drop_repeats([claim], [conflict]) == [] and conflict["ask_for"] == "Accounts"
    assert drop_repeats([{**claim, "proof": []}], [conflict])
    assert drop_repeats([{**claim, "proof": []}], [{"kind": "maths", "evidence": [other, margin]}]) == []


def test_an_old_number_is_not_compared_with_an_undated_one():
    """From the real SEOmoz deck: 250,000 visits in 2007, 1,250,000 in 2011 and "~1.25 million" with no date."""
    old, new, undated = fact("250,000", 3, "2007"), fact("1,250,000", 3, "2011"), fact("~1.25 million", 21, "Visits")
    conflicts, explained = compare([replace(old, period="2007"), replace(new, period="2011"), undated])
    assert not conflicts and "Different dates" in explained[0]["reason"]
    conflicts, explained = compare([replace(old, period="2007"), undated])
    assert len(conflicts) == 1                      # nothing newer in the deck, so the two do clash


def test_about_leaves_room_for_rounding():
    assert parse_amount("~$900").agrees_with(parse_amount("$870"))
    assert not parse_amount("~$900").agrees_with(parse_amount("$1,000"))
    assert not parse_amount("~82%").agrees_with(parse_amount("83%+"))


def test_a_claim_in_a_conflict_is_never_called_fine():
    margin = {"page": 3, "quote": "margins of 83%+"}
    claim = {"evidence": [margin], "proof": [], "ask_for": ""}
    assert drop_repeats([claim], [{"evidence": [margin]}], same_problem=False) == []


def test_round_numbers_can_still_clash():
    assert not parse_amount("10,000").agrees_with(parse_amount("12,000"))
    assert parse_amount("10,000").agrees_with(parse_amount("10.2K"))


def test_mixed_up_sums_are_ignored():
    """From the real SEOmoz deck: the AI compared monthly costs with yearly revenue."""
    facts = [replace(fact(raw, 21, raw), id=i) for i, raw in
             [("n1", "~$650K"), ("n2", "~$180K"), ("n3", "~$10.8 million")]]
    assert check_sums([Sum(title="t", formula="n1 + n2", should_match="n3")], facts) == ([], [])


def test_parts_and_total_must_be_from_the_same_year():
    parts = [replace(fact(raw, 3, raw), id=i, period=year) for i, raw, year in
             [("n1", "$400,000", "2007"), ("n2", "$375,000", "2007"), ("n3", "$1,100,000", "2008")]]
    assert check_sums([Sum(title="t", formula="n1 + n2", should_match="n3")], parts) == ([], [])


def test_a_bare_number_is_shown_with_its_label():
    deck = read_deck(make_pdf([["Gross Margins", "Churn", "~82%", "~25%"]]), "columns")
    deck.page(1).picture_text = "Gross Margins ~82%\nChurn ~25%"
    facts, _ = facts_for(deck, (1, "~82%", "gross margin", "", "actual"))
    assert facts[0].evidence.quote == "Gross Margins ~82%" and len(facts[0].evidence.boxes) == 2


def test_a_claim_cannot_prove_itself(deck):
    checker = QuoteChecker(deck)
    quote = "We are the world leader in swim software"
    claim = Claim(quote=quote, page=2, short="world leader", proof_search="ranking")
    verdict = Verdict(claim=1, verdict="backed up", reason="", proof=[Proof(quote=quote, page=2)], ask_for="")
    problems, backed = make_findings([Checked(claim, checker.locate(quote, 2), [], [])], [verdict], checker)
    assert not backed and problems[0]["verdict"] == "no proof" and problems[0]["title"] == "World leader"
    assert "gives no source" in problems[0]["explanation"], "the reason must fit the verdict"


def test_a_source_on_the_same_slide_counts():
    deck = read_deck(make_pdf([["Market size", "2 billion trips are booked every year", "Source: World Tourism Organization"]]), "source")
    checker = QuoteChecker(deck)
    claim = Claim(quote="2 billion trips are booked every year", page=1, short="2 billion trips", proof_search="source")
    verdict = Verdict(claim=1, verdict="backed up", reason="The provided pieces name a source.", ask_for="",
                      proof=[Proof(quote="Source: World Tourism Organization", page=1)])
    problems, backed = make_findings([Checked(claim, checker.locate(claim.quote, 1), [], [])], [verdict], checker)
    assert not problems and backed[0]["explanation"] == "The slides name a source."


def test_two_names_for_one_thing_can_clash():
    """Airbnb, slide 7: "$80/night @ 3 nights" above "source: $70 is avg room price"."""
    night = replace(fact("$80", 7, "$80/night @ 3 nights", "average price per night"), id="n1")
    room = replace(fact("$70", 7, "source: $70 is avg room price on AB&B", "average room price"), id="n2")
    assert compare([night, room]) == ([], []), "code alone can't know that they are the same"
    (conflict,), _ = compare([night, room], [("n1", "n2", "Price per night")])
    assert conflict["title"] == "Two values for price per night" and "both $80 and $70" in conflict["explanation"]
    assert compare([night, room], [("n1", "n9", "no such number")]) == ([], [])
    trips = replace(fact("80,000", 14, "80,000 trips", "trips"), id="n3")
    assert compare([night, trips], [("n1", "n3", "trips")]) == ([], []), "dollars and trips are never the same thing"


def test_footers_are_not_numbers_but_unnamed_numbers_are_listed():
    slides = [[f"Slide {i}", "Call (888) 461 8180", f"We sold {i},500 boats"] for i in range(1, 7)]
    deck = read_deck(make_pdf(slides), "boats")
    marked, found = mark_numbers(deck)
    assert "461" not in "".join(marked)
    others = unnamed(found, [], QuoteChecker(deck))
    assert [f.amount.raw for f in others] == [f"{i},500" for i in range(1, 7)]


def test_standard_sums_do_not_need_the_ai():
    rows = [("n1", "~13,500", "paying subscribers", "", "Number of PRO Subscribers ~13,500"),
            ("n2", "~300K", "email subscribers", "", "Email Subscribers ~300K"),
            ("n3", "~$93", "average revenue per user", "", "Avg. Monthly Revenue / Subscriber ~$93"),
            ("n4", "~$10.8 million", "revenue run rate", "2011-06", "Current Revenue Run Rate (June) ~$10.8 million"),
            ("n5", "$1,100,000", "software revenue", "2008", ""), ("n6", "$3,100,000", "software revenue", "2009", ""),
            ("n7", "$5,700,000", "software revenue", "2010", ""),
            ("n9", "$375,000", "consulting revenue", "2007", ""), ("n10", "$300,000", "consulting revenue", "2008", ""),
            ("n8", "2X+", "growth rate", "", "Proven record of 2X+ growth for 4 years")]
    facts = [replace(fact(raw, 3, line, metric), id=i, period=period) for i, raw, metric, period, line in rows]
    sums = standard_sums(facts)
    assert [s.formula for s in sums] == ["n1 * n3 * 12", "n6 / n5", "n7 / n6"]
    assert {w["calc"] for w in check_sums(sums, facts)[0]} == {
        "13,500 × $93 × 12 = $15.1M", "$5,700,000 ÷ $3,100,000 = 1.84x"}
    assert standard_sums(facts[1:]) and all("n3" not in s.formula for s in standard_sums(facts[1:]))


def test_a_ten_times_gap_or_two_plans_is_not_a_clash():
    """Airbnb: $2.1B is "projected by 2011", $2M is for the first 12 months."""
    big = replace(fact("$2.1B", 7, "$2.1B", "projected revenue"), kind="forecast", period="2011", near="$2.1B REVENUE Projected by 2011")
    small = replace(fact("$2M", 14, "$2M", "projected revenue"), kind="target", near="$2M REVENUE over 12 months")
    conflicts, explained = compare([big, small])
    assert not conflicts and "Both are plans" in explained[0]["reason"]
    conflicts, explained = compare([replace(big, near="", period=""), replace(small, near="")])
    assert not conflicts and "ten times" in explained[0]["reason"]


def test_example_prices_are_not_one_number():
    listings = [replace(fact(v, 6, f"Room {v}", "listing price"), id=f"n{i}", kind="price") for i, v in enumerate(("$75", "$95", "$100"))]
    average = replace(fact("$70", 7, "$70 is avg room price", "average room price"), id="n9")
    assert compare([*listings, average], [("n0", "n9", "room price")]) == ([], [])


def test_a_number_that_agrees_with_one_of_a_list_is_no_clash():
    """SEOmoz: "5-10%" on slide 16, then "~5% as paying customers and ~15% as registered members" on 17."""
    line = "~5% of this market as paying customers and ~15% as registered members"
    guess = replace(fact("5-10%", 16, "an estimated 5-10%", "market share"), id="n1")
    paying = replace(fact("~5%", 17, line, "market share"), id="n2")
    members = replace(fact("~15%", 17, line, "market share"), id="n3")
    assert compare([guess, paying, members]) == ([], [])
    (conflict,), _ = compare([replace(guess, amount=parse_amount("40%")), paying, members])
    assert conflict["metric"] == "market share", "a number that fits none of them is still a clash"


def test_code_finds_the_pairs_and_the_ai_only_says_yes_or_no(embedder):
    night = replace(fact("$80", 7, "$80/night @ 3 nights", "room price per night"), id="n1")
    room = replace(fact("$70", 7, "source: $70 is avg room price on AB&B", "average room price"), id="n2")
    trips = replace(fact("75", 9, "75 trips", "trips"), id="n3")
    listings = [replace(fact(v, 6, f"Room {v}", "listing price"), id=f"n{i}") for i, v in enumerate(("$75", "$95", "$100"), 4)]
    def likeness(names):
        return np.ones((len(names), len(names)))
    assert [(a.id, b.id) for a, b in look_alikes([night, room, trips, *listings], likeness)] == [("n1", "n2")]
    assert look_alikes([night, room], lambda names: np.zeros((2, 2))) == [], "names that are far apart are not offered"

    class Yes:
        def ask(self, prompt, shape, *rest, **more):
            assert "1. room price per night = $80" in prompt
            return shape(sums=[], pairs=[{"pair": 1, "same": True, "name": "price per night"}, {"pair": 9, "same": True, "name": "made up"}])
    _, same = suggest_sums([night, room, trips], [(night, room)], Yes())
    assert same == [("n1", "n2", "price per night")]


def test_growth_is_tested_even_if_the_ai_did_not_name_the_claim():
    years = [replace(fact(v, 3, f"{y} Software Revenue {v}", "software revenue"), id=f"n{y}", period=str(y))
             for y, v in ((2009, "$3,100,000"), (2010, "$5,700,000"))]
    claim = replace(fact("2X+", 35, "We have 2X+ growth for 4 years", "other numbers"), id="n9", kind="other")
    (wrong,), _ = check_sums(standard_sums([*years, claim]), [*years, claim])
    assert wrong["calc"].endswith("1.84x")


def airbnb_slide(total="$2.1B"):
    rows = [("n1", "$84M", "trips with AB&B"), ("n2", "$25", "average fee"), ("n3", total, "revenue"), ("n4", "10%", "commission")]
    return [replace(fact(raw, 7, f"{raw} {metric}", metric), id=i) for i, raw, metric in rows]


def test_a_total_whose_sum_is_on_the_slide_counts_as_explained():
    """From the real Airbnb deck: $84M trips, $25 fee, $2.1B revenue."""
    facts = airbnb_slide()
    wrong, (right,) = check_sums(shown_sums(facts), facts)
    assert not wrong and right["calc"] == "$84M × $25 = $2.1B" and right["title"] == "Trips with AB&B times average fee"
    assert shown_sums(airbnb_slide("$3B")) == [], "three numbers that don't fit may not belong together"


def test_the_ai_is_told_when_a_slide_shows_how_it_got_a_number():
    class Ai:
        def ask(self, prompt, shape, **_):
            self.prompt = prompt
            return Verdicts(verdicts=[])

    facts, ai = airbnb_slide(), Ai()
    shown = check_sums(shown_sums(facts), facts)[1]
    claims = [Checked(Claim(quote=q, page=7, short=q, proof_search=""), Evidence(7, q, "text"), [], [])
              for q in ("$2.1B revenue projected by 2011", "first to market")]
    judge(claims, ai, shown)
    assert ai.prompt.count("$84M × $25 = $2.1B") == 1


@pytest.mark.parametrize("shouted, plain", [("ANGEL ROUND", "Angel round"), ("ARR", "ARR"), ("ARR IN Q2", "ARR in Q2"),
                                            ("PRO subscribers", "PRO subscribers"), ("", "")])
def test_labels_do_not_shout(shouted, plain):
    assert calm(shouted) == plain


def test_a_minus_counts_only_where_it_can_be_real():
    deck = read_deck(make_pdf([["Results", "Net profit -$2M", "Revenue -$5M"], ["Summary", "Net profit $2M", "Revenue $5M"]]), "x")
    facts, _ = facts_for(deck, (1, "-$2M", "net profit", "", "actual"), (2, "$2M", "net profit", "", "actual"),
                         (1, "-$5M", "revenue", "", "actual"), (2, "$5M", "revenue", "", "actual"))
    (conflict,), _ = compare(facts)
    assert conflict["metric"] == "net profit" and conflict["severity"] == "high", "revenue can't be below zero: a dash"
    assert "-$2M" in conflict["explanation"]


def test_dashes_that_start_lines_are_not_minus_signs():
    deck = read_deck(make_pdf([["Plan", "-Growth in schools", "-12% churn"]]), "x")
    assert [c.amount.raw for c in mark_numbers(deck)[1].values()] == ["12%"]


def test_2000_customers_against_1500_is_flagged():
    deck = read_deck(make_pdf([["Today", "2000 customers"], ["Traction", "1500 customers"]]), "x")
    facts, _ = facts_for(deck, (1, "2000", "customers", "", "actual"), (2, "1500", "customers", "", "actual"))
    assert len(compare(facts)[0]) == 1
