import pytest

from conftest import make_pdf
from deckcheck.chunks import MAX_WORDS, make_chunks
from deckcheck.quotes import QuoteChecker
from deckcheck.reader import DeckError, deck_name, read_deck, render_pages
from deckcheck.search import DeckIndex


def test_reads_text_with_page_numbers(deck):
    assert len(deck.pages) == 5
    assert "~$10.8 million" in deck.page(3).text
    assert not any(p.needs_picture_reading for p in deck.pages[1:4])


def test_picture_slides_are_spotted():
    deck = read_deck(make_pdf(picture_on=2), "demo")
    assert [p.number for p in deck.pages if p.needs_picture_reading] == [2]


@pytest.mark.parametrize("data", [b"hello", b"%PDF-1.7 broken"])
def test_bad_files_get_a_clear_message(data):
    with pytest.raises(DeckError):
        read_deck(data, "bad")


def test_renders_slides(deck):
    assert render_pages(deck.data, [1], 200)[1][8:12] == b"WEBP"


def test_quote_is_found_and_located(deck):
    found = QuoteChecker(deck).check("Gross margins: ~82%", 4)
    assert (found.page, found.quote, found.source, found.moved) == (4, "Gross margins: ~82%", "text", False)
    (left, top, width, height), = found.boxes
    assert left == pytest.approx(60 / 960, abs=0.01) and 0.25 < top < 0.4 and width > 0.2 and height < 0.1


def test_quote_from_the_wrong_page_is_moved(deck):
    checker = QuoteChecker(deck)
    assert checker.check("Paying subscribers: ~13,500", 2).page == 3
    assert checker.summary()["moved"] == 1


@pytest.mark.parametrize("quote, page", [
    ("Gross margins: ~84%", 4),                # changed number
    ("We are the leader in swim software", 2),  # changed words
    ("3,500", 3),                               # part of a longer number
    ("83%", 4),                                 # short quote on another slide
])
def test_made_up_quotes_are_thrown_out(deck, quote, page):
    checker = QuoteChecker(deck)
    assert checker.check(quote, page) is None
    assert len(checker.rejected) == 1


def test_chunks_stay_on_one_slide(deck):
    chunks = make_chunks(deck)
    assert {c.page for c in chunks} == {1, 2, 3, 4, 5}
    assert all(c.id.startswith(f"p{c.page}-") for c in chunks)


def test_long_slides_are_split_without_losing_words():
    lines = [f"Point {i} " + "word " * 12 for i in range(20)]
    deck = read_deck(make_pdf([lines]), "long")
    chunks = make_chunks(deck)
    assert len(chunks) > 3
    assert all(len(c.text.split()) <= MAX_WORDS + 14 for c in chunks)
    for i in range(20):
        assert any(f"Point {i} " in c.text for c in chunks)


def test_search_finds_the_right_slide(deck, embedder):
    index = DeckIndex(make_chunks(deck), embedder)
    assert index.search(["raising money in this round"], top=1)[0].chunk.page == 5
    assert index.search(["13,500"], top=1)[0].chunk.page == 3
    first = index.search(["gross margins"], top=2)
    assert {h.chunk.page for h in first} == {2, 4}
    assert all(0 < h.score <= 1 for h in first)


def test_label_and_value_stored_apart_are_read_together():
    """Real decks often store every label first and every value after."""
    deck = read_deck(make_pdf([["Gross Margins", "Churn", "~82%", "~25%"]]), "columns")
    page = deck.page(1)
    page.picture_text = "Gross Margins ~82%\nChurn: ~25%"
    assert page.full_text == page.picture_text            # nothing twice
    found = QuoteChecker(deck).check("Churn: ~25%", 1)
    assert found.source == "text" and len(found.boxes) == 2
    assert QuoteChecker(deck).check("Gross Margins ~25%", 1) is None     # a wrong pair is still refused


def test_lines_the_picture_reading_missed_are_kept(deck):
    deck.page(4).picture_text = "Gross margins: ~82%"
    assert "Monthly visits: 1.25 million" in deck.page(4).full_text


def test_a_number_at_the_end_of_a_line_is_whole(deck):
    """From the real SEOmoz deck: "$12,500,000" is followed by a line that starts with "2007"."""
    deck.page(4).picture_text = "2011 Revenue $12,500,000\n2007 Consulting $375,000"
    checker = QuoteChecker(deck)
    assert checker.check("2011 Revenue $12,500,000", 4)
    assert checker.check("011 Revenue $12,500,00", 4) is None


def test_logos_and_footers_are_left_out_of_pieces():
    deck = read_deck(make_pdf([["Acme", f"Slide about topic {i}"] for i in range(8)]), "logos")
    assert not any("Acme" in c.text for c in make_chunks(deck))


def test_a_title_slide_helps_find_the_slide_after_it(embedder):
    deck = read_deck(make_pdf([["Our team of forty people"], ["Planned investment round"], ["Raising: $20 million"]]), "t")
    chunks = make_chunks(deck)
    assert chunks[2].section == "Planned investment round" and "investment" not in chunks[2].text
    assert DeckIndex(chunks, embedder).search(["raising investment round"], top=1)[0].chunk.page == 3


@pytest.mark.parametrize("filename, name", [
    ("moz-story-deck-final1-110828185736-phpapp02.pdf", "Moz story deck final1"),      # from SlideShare
    ("Acme_Pitch 2024.PDF", "Acme Pitch 2024"), ("C:\\decks\\a.pdf", "A"), ("", "Deck"), (".pdf", "Deck"),
])
def test_deck_name_from_file_name(filename, name):
    assert deck_name(filename) == name


def test_common_words_do_not_steer_the_search(embedder):
    slides = [["Solution", "This is what we do for you and how we do it"], ["Business model", "10% commission, billed as money comes in"]]
    index = DeckIndex(make_chunks(read_deck(make_pdf(slides), "shop")), embedder)
    hits = index.search(["How do you make money from this?"])
    assert [h.words > 0 for h in hits if h.chunk.page == 1] == [False] and next(h for h in hits if h.chunk.page == 2).words > 0


def test_numbers_that_stand_alone_need_the_picture():
    loose = read_deck(make_pdf([["Our market this year", "Trips booked", "Budget trips", "2 Billion+", "560M"]]), "loose")
    assert loose.page(1).needs_picture_reading
    assert not read_deck(make_pdf([["Our market this year", "2 Billion+ trips booked", "560M budget trips"]]), "fine").page(1).needs_picture_reading


def test_a_quote_may_run_over_a_footer_the_ai_never_saw():
    slides = [[f"Topic number {i}", f"Words about point {i}", "Tidepool Demo Company", f"More words on point {i}"] for i in range(1, 7)]
    checker = QuoteChecker(read_deck(make_pdf(slides), "footer"))
    found = checker.check("Words about point 3 More words on point 3", 3)
    assert found and "Tidepool" not in found.quote and len(found.boxes) == 2
    assert not checker.check("More words on point 3 Words about point 3", 3), "the order still has to be right"
    assert checker.longest_part("Clearly: Words about point 3, which is great", 3).quote == "Words about point 3"


def test_parts_of_a_footer_are_dropped_too():
    slides = [[f"Topic {i}", "Tidepool Demo, 19 Main Street, (888) 461 8180"] for i in range(1, 6)] + [["Contact us today", "(888) 461 8180"]]
    chunks = make_chunks(read_deck(make_pdf(slides), "parts"))
    assert not any("8180" in c.text for c in chunks)
