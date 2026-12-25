"""Step 2a. Cut the deck into small pieces. A piece never crosses a slide, so its page is certain."""
from __future__ import annotations

from collections import Counter
from dataclasses import dataclass

from .reader import Deck
from .words import fold

MAX_WORDS = 70
OVERLAP_LINES = 1
TITLE_SLIDE_WORDS = 8


@dataclass(frozen=True)
class Chunk:
    id: str
    page: int
    title: str      # the slide's first line: gives a lone "82%" its context
    text: str
    section: str = ""    # the title slide just before this one, like "Planned investment round"

    @property
    def for_embedding(self) -> str:
        text = self.text if self.text.startswith(self.title) else f"{self.title}\n{self.text}"
        return f"{self.section}\n{text}" if self.section else text


def slide_lines(deck: Deck) -> dict[int, list[str]]:
    """The lines of every slide, without slide numbers and without logos and footers.

    A line that is on many slides says nothing about any one of them. Neither does a part of such a line:
    the same footer can come back in one piece on one slide and in four pieces on the next.
    """
    slides = {p.number: [l.strip() for l in p.full_text.splitlines() if l.strip()] for p in deck.pages}
    seen = Counter(words for lines in slides.values() for words in {fold(l)[0] for l in lines})
    many = max(4, len(slides) // 5)
    repeated = [words for words, times in seen.items() if times >= many]

    def says_something(line: str, slide: int) -> bool:
        words = fold(line)[0]
        return line != str(slide) and words not in repeated and not (
            len(words) > 5 and any(words in longer for longer in repeated))

    return {n: [l for l in lines if says_something(l, n)] for n, lines in slides.items()}


def make_chunks(deck: Deck) -> list[Chunk]:
    chunks: list[Chunk] = []
    slides = slide_lines(deck)
    before = ""
    for page in deck.pages:
        lines = slides[page.number]
        if not lines:
            continue
        title = next((l for l in lines if sum(c.isalpha() for c in l) > 3), lines[0])[:120]
        for n, text in enumerate(_split(lines), 1):
            chunks.append(Chunk(f"p{page.number}-{n}", page.number, title, text, before))
        words = " ".join(lines)
        before = words if len(words.split()) <= TITLE_SLIDE_WORDS else ""
    return chunks


def _split(lines: list[str]) -> list[str]:
    pieces: list[list[str]] = [[]]
    for line in (part for whole in lines for part in _wrap(whole)):
        size = sum(len(l.split()) for l in pieces[-1])
        if pieces[-1] and size + len(line.split()) > MAX_WORDS:
            pieces.append(pieces[-1][-OVERLAP_LINES:] if size > OVERLAP_LINES else [])
        pieces[-1].append(line)
    return ["\n".join(p) for p in pieces if p]


def _wrap(line: str) -> list[str]:
    words = line.split()
    step = MAX_WORDS // 2
    return [" ".join(words[i:i + step]) for i in range(0, len(words), step)] or [line]
