"""PDFs that look fine but store the wrong letters."""
import io
import time

from reportlab.pdfgen import canvas

from conftest import make_pdf
from deckcheck.quotes import QuoteChecker
from deckcheck.reader import read_deck
from deckcheck.repair import UNKNOWN, _missing_letters, fill_gaps, find_shifts, likeness, move

TEXT = ("We are looking for 12 months financing to reach 80,000 transactions on our site. "
        "Hotels leave you disconnected from the city and its culture.")
SCRAMBLED = move(TEXT, -9).replace(UNKNOWN, "\x17")


def test_scrambled_text_is_told_apart_from_real_text():
    assert likeness(TEXT) > 0.5 > 0.2 > likeness(SCRAMBLED)


def test_the_shift_is_found_and_undone():
    assert find_shifts({"A": SCRAMBLED}, {"A"}) == {"A": 9}
    assert move(SCRAMBLED, 9) == TEXT


def test_a_font_used_for_one_number_borrows_the_shift_of_the_others():
    assert find_shifts({"A": SCRAMBLED, "B": move("$500K", -9)}, {"A", "B"}) == {"A": 9, "B": 9}


def test_normal_fonts_are_never_touched():
    fonts = {"text": TEXT, "number": "~$93", "marks": "~ | ^ > <", "digits": "2009 2010 2011", "code": "a_b\\c {x}"}
    assert find_shifts(fonts, set()) == {}
    assert find_shifts({"text": TEXT}, {"text"}) == {}, "no letter table, but the letters are right"


def test_letters_that_cannot_be_worked_out_are_marked():
    assert find_shifts({"A": "\x01\x02\x03\x04" * 20}, {"A"}) == {"A": None}


def test_gaps_are_filled_from_the_picture():
    text = f"www.couchsur{UNKNOWN}ng.com {UNKNOWN} Octoberfest"
    filled, boxes = fill_gaps(text, list(range(len(text))), "www.couchsurfing.com Octoberfest")
    assert filled == "www.couchsurfing.com \u2022 Octoberfest"
    assert len(boxes) == len(filled) and boxes[12] == boxes[13] == 12, "both letters sit where the one shape was"


def test_a_gap_with_two_possible_words_stays_a_gap():
    text = f"pro{UNKNOWN}t"
    assert fill_gaps(text, [None] * len(text), "profit prompt")[0] == text


def _pdf_with_shifted_font() -> bytes:
    """A real PDF whose text is stored 9 places off, the way a badly saved font does it."""
    buffer = io.BytesIO()
    pdf = canvas.Canvas(buffer, pagesize=(960, 540))
    pdf.setFont("Helvetica", 40)
    pdf.drawString(60, 440, "Financial plan for the next year")
    pdf.setFont("Courier", 16)
    for i, line in enumerate((TEXT[:81], TEXT[81:])):
        at = 60.0
        for word in line.split():
            pdf.drawString(at, 300 - i * 40, move(word, -9))
            at += pdf.stringWidth(word + " ", "Courier", 16)
    pdf.save()
    return buffer.getvalue()


def test_a_whole_pdf_is_repaired_and_can_be_quoted():
    deck = read_deck(_pdf_with_shifted_font(), "scrambled")
    assert "Financial plan" in deck.page(1).text
    found = QuoteChecker(deck).check("80,000 transactions", 1)
    assert found and found.quote == "80,000 transactions" and found.boxes


def test_a_normal_pdf_reads_as_before():
    deck = read_deck(make_pdf(), "demo")
    assert not any(p.unknown for p in deck.pages) and "~$10.8 million" in deck.page(3).text


def test_a_trick_word_cannot_freeze_the_app():
    """With a pattern search, 18 unknown letters took 4 seconds and every 2 more took about 4 times as long."""
    word = "abc" + UNKNOWN * 400 + "z"
    started = time.perf_counter()
    assert _missing_letters(word, "abc" + "x" * 900 + "y") is None
    assert _missing_letters(word, "abc" + "x" * 900 + "z") is not None
    assert time.perf_counter() - started < 1


def test_unknown_letters_are_read_as_short_as_possible():
    u = UNKNOWN
    assert _missing_letters(f"couchsur{u}ng", "couchsurfing") == ("fi",)
    assert _missing_letters(f"{u}a{u}", "banan") == ("b", "nan")
    assert _missing_letters(f"O{u}ce", "OFFICE") == ("FFI",)
    assert _missing_letters(f"o{u}ce", "place") is None and _missing_letters(f"a{u}", "a") is None
