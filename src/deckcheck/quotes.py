"""Step 4. Check that a quote is really on the page it names. Plain code, no AI."""
from __future__ import annotations

from dataclasses import dataclass, field

from .chunks import slide_lines
from .reader import Box, Deck, Page
from .words import fold, tidy


@dataclass
class Evidence:
    page: int
    quote: str                     # copied from the page, never from the AI
    source: str                    # "text" (the PDF's own words) or "picture" (read off an image)
    boxes: list[Box] = field(default_factory=list)
    moved: bool = False            # the AI named the wrong page and we corrected it

    def as_dict(self) -> dict:
        return {"page": self.page, "quote": self.quote, "source": self.source, "moved": self.moved,
                "boxes": [[round(v, 4) for v in box] for box in self.boxes]}


class QuoteChecker:
    def __init__(self, deck: Deck):
        self.deck = deck
        self.kept = 0
        self.moved = 0
        self.rejected: list[dict] = []
        self._folded = {p.number: (fold(p.text), fold(p.picture_text)) for p in deck.pages}
        self._shown = {number: "\n".join(lines) for number, lines in slide_lines(deck).items()}   # what the AI saw

    def check(self, quote: str, page: int, asked_for: str = "") -> Evidence | None:
        """Return the evidence copied from the deck, or None if the quote isn't in it."""
        found = self.locate(quote, page)
        if found:
            self.kept += 1
            self.moved += found.moved
        else:
            self.reject(quote, page, asked_for)
        return found

    def reject(self, quote: str, page: int, asked_for: str) -> None:
        self.rejected.append({"quote": quote, "page": page, "for": asked_for})

    def locate(self, quote: str, page: int) -> Evidence | None:
        """Find a quote without counting it."""
        needle, _ = fold(quote.strip().strip('"\u201c\u201d'))
        if len(needle) < 2:
            return None
        order = [page] + sorted((p.number for p in self.deck.pages if p.number != page),
                                key=lambda n: abs(n - page))
        # A very short quote ("82%") could match anywhere, so it must be on the page it names.
        for number in order if len(needle) >= 12 else order[:1]:
            found = self._find(needle, number)
            if found:
                found.moved = number != page
                return found
        return None

    def _find(self, needle: str, number: int) -> Evidence | None:
        page = self.deck.page(number)
        if not page:
            return None
        (text, text_map), (picture, picture_map) = self._folded[number]
        at = _find_whole(text, text_map, needle)
        if at >= 0:
            start, end = _with_label(page.text, text_map[at], text_map[at + len(needle) - 1] + 1)
            return Evidence(number, tidy(page.text[start:end]), "text", line_boxes(page, start, end))
        at = _find_whole(picture, picture_map, needle)
        if at >= 0:
            start, end = _with_label(page.picture_text, picture_map[at], picture_map[at + len(needle) - 1] + 1)
            quote = tidy(page.picture_text[start:end])
            parts = _by_parts(page, text, text_map, quote)
            return Evidence(number, parts[0], "text", parts[1]) if parts else Evidence(number, quote, "picture")
        return self._over_a_footer(needle, number)

    def _over_a_footer(self, needle: str, number: int) -> Evidence | None:
        """The AI never sees logos and footers, so a long quote can run straight over one. Check it against the
        words the AI saw. They are all on the slide, in the same order."""
        shown = self._shown[number]
        folded, where = fold(shown)
        at = _find_whole(folded, where, needle)
        if at < 0:
            return None
        quote = shown[where[at]:where[at + len(needle) - 1] + 1]
        pieces = [self._find(fold(line)[0], number) for line in quote.splitlines() if len(fold(line)[0]) > 1]
        return Evidence(number, tidy(quote), "text" if all(p and p.source == "text" for p in pieces) else "picture",
                        [box for p in pieces if p for box in p.boxes])

    def longest_part(self, quote: str, page: int) -> Evidence | None:
        """The longest run of words in a quote that is really on the slide, if it is long enough to mean something."""
        words = quote.split()[:60]
        for size in range(len(words) - 1, 2, -1):
            for start in range(len(words) - size + 1):
                part = " ".join(words[start:start + size]).strip(" ,;:.")
                if len(part) >= 16 and (found := self.locate(part, page)):
                    self.kept += 1
                    return found
        return None

    def summary(self) -> dict:
        return {"kept": self.kept, "moved": self.moved, "rejected": self.rejected}


def _by_parts(page: Page, text: str, text_map: list[int], quote: str) -> tuple[str, list[Box]] | None:
    """Where a label and its value sit on the slide, when the PDF stores them far apart.

    The picture shows "Gross Margins ~82%" on one row, but the PDF's text can list all labels
    first and all values after. Returns the PDF's own words, or None unless nearly all of them are there.
    """
    words, parts, covered, i = quote.split(), [], 0, 0
    while i < len(words):
        for j in range(len(words), i, -1):
            phrase = " ".join(words[i:j])
            for needle in dict.fromkeys(fold(p)[0] for p in (phrase, phrase.rstrip(":"))):
                places = _find_all(text, text_map, needle) if len(needle) > 1 else []
                if places:
                    break
            if places:
                spans = [(text_map[at], text_map[at + len(needle) - 1] + 1) for at in places]
                parts.append([(tidy(page.text[a:b]), line_boxes(page, a, b)) for a, b in spans])
                covered += len(needle)
                i = j
                break
        else:
            i += 1
    if not parts or len(parts) > 4 or covered < 0.9 * len(fold(quote)[0].replace(":", "")):
        return None
    # If the same words appear twice, take the ones on the same row as the rest.
    row = next((boxes[0][1] for p in sorted(parts, key=len) for _, boxes in p[:1] if boxes), 0.0)
    chosen = [min(p, key=lambda place: abs(place[1][0][1] - row) if place[1] else 1.0) for p in parts]
    return " ".join(words for words, _ in chosen), [box for _, boxes in chosen for box in boxes]


def _with_label(text: str, start: int, end: int) -> tuple[int, int]:
    """A bare "83%+" proves little on its own, so widen it to the line it sits on."""
    if sum(ch.isalpha() for ch in text[start:end]) > 8:
        return start, end
    first = text.rfind("\n", 0, start) + 1
    last = text.find("\n", end)
    last = len(text) if last < 0 else last
    if last - first > 140:
        return start, end
    while first < start and text[first].isspace():
        first += 1
    while last > end and text[last - 1].isspace():
        last -= 1
    return first, last


def _find_whole(haystack: str, where: list[int], needle: str) -> int:
    return next(iter(_find_all(haystack, where, needle)), -1)


def _find_all(haystack: str, where: list[int], needle: str) -> list[int]:
    """Find needle, but never inside a longer number: "3,500" must not match "13,500".

    Folding removed the spaces, so `where` tells if two characters really touch on the slide.
    "$12,500,000" at the end of one line and "2007" at the start of the next do not.
    """
    places = []
    at = haystack.find(needle)
    while at >= 0:
        end = at + len(needle)
        before = haystack[at - 1] if at and where[at - 1] + 1 == where[at] else ""
        after = haystack[end:end + 2] if end < len(where) and where[end - 1] + 1 == where[end] else ""
        cuts_left = needle[0].isdigit() and (before.isdigit() or before in {".", ","})
        cuts_right = needle[-1].isdigit() and (after[:1].isdigit() or
                                               (after[:1] in {".", ","} and after[1:2].isdigit()))
        if not cuts_left and not cuts_right:
            places.append(at)
        at = haystack.find(needle, at + 1)
    return places


def line_boxes(page: Page, start: int, end: int) -> list[Box]:
    """Merge character boxes into one box per line, so the page can highlight the quote."""
    lines: list[list[float]] = []
    for box in page.boxes[start:end]:
        if not box:
            continue
        left, top, width, height = box
        right, bottom = left + width, top + height
        if lines:
            last = lines[-1]
            overlap = min(bottom, last[3]) - max(top, last[1])
            if overlap > 0.5 * min(height, last[3] - last[1]) and left >= last[0] - 0.01:
                last[1], last[2], last[3] = min(last[1], top), max(last[2], right), max(last[3], bottom)
                continue
        lines.append([left, top, right, bottom])
    return [(l, t, r - l, b - t) for l, t, r, b in lines]
