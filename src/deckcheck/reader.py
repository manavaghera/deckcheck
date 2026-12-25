"""Step 1. Turn a PDF into pages: exact text, where each character sits, and an image."""
from __future__ import annotations

import ctypes
import hashlib
import io
import re
import threading
from dataclasses import dataclass, field

import pypdfium2 as pdfium
import pypdfium2.raw as raw

from .amounts import find_amounts
from .config import MAX_PAGES, MAX_PDF_MB
from .repair import UNKNOWN, fill_gaps, find_shifts, group_by_font, move_letter
from .words import fold

_pdfium = threading.RLock()      # PDFium can only do one thing at a time
_TALLEST = 12_000                # pixels. A WebP picture stops at 16,383, and a page can be made to fill all memory

Box = tuple[float, float, float, float]  # left, top, width, height as 0-1 of the page


class DeckError(ValueError):
    """A problem with the uploaded file that the user can fix."""


@dataclass
class Page:
    number: int
    width: float
    height: float
    text: str = ""                       # the PDF's own text layer
    boxes: list[Box | None] = field(default_factory=list, repr=False)  # one per character of text
    picture_share: float = 0.0           # how much of the slide is covered by pictures
    picture_text: str = ""               # words Gemini read off the picture
    unknown: int = 0                     # letters the PDF stores wrongly and code could not repair

    @property
    def full_text(self) -> str:
        """Everything on the slide, once. The picture reading comes first because it keeps each label
        next to its value. Lines it missed are added from the PDF's own text."""
        seen = fold(self.picture_text)[0]
        missed = [line for line in self.text.splitlines() if line.strip() and fold(line)[0] not in seen
                  and not line.count(UNKNOWN) > (0 if seen else 0.2 * len(line))]
        return "\n".join([*self.picture_text.splitlines(), *missed])

    def add_picture_text(self, text: str) -> None:
        self.picture_text = text
        if self.unknown:
            self.text, self.boxes = fill_gaps(self.text, self.boxes, text)

    @property
    def needs_picture_reading(self) -> bool:
        return (self.picture_share > 0.06 or self.unknown > 0 or len(self.text.strip()) < 40
                or self._lone_numbers() > 1)

    def _lone_numbers(self) -> int:
        """Numbers on a line of their own. The PDF doesn't say which label they belong to, the picture does."""
        lines = [line.strip() for line in self.text.splitlines()]
        return sum(line != str(self.number) and [a.raw for a in find_amounts(line)] == [line] for line in lines)


@dataclass
class Deck:
    sha: str
    name: str
    data: bytes = field(repr=False)
    pages: list[Page] = field(default_factory=list)

    def page(self, number: int) -> Page | None:
        return self.pages[number - 1] if 1 <= number <= len(self.pages) else None


def deck_name(filename: str) -> str:
    """ "acme-pitch_deck-110828185736-phpapp02.pdf" (SlideShare's style) -> "Acme pitch deck" """
    stem = re.sub(r"-\d{12}-\w*app\d*$", "", re.split(r"[\\/]", filename)[-1].removesuffix(".pdf").removesuffix(".PDF"))
    words = " ".join(re.sub(r"[-_]+", " ", stem).split())[:80].strip()
    return words[:1].upper() + words[1:] if words else "Deck"


def read_deck(data: bytes, name: str) -> Deck:
    if not data.lstrip()[:5].startswith(b"%PDF"):
        raise DeckError("That file isn't a PDF. Export the deck as a PDF and try again.")
    if len(data) > MAX_PDF_MB * 1024 * 1024:
        raise DeckError(f"That PDF is over {MAX_PDF_MB} MB. Export a smaller version and try again.")
    with _pdfium:
        try:
            pdf = pdfium.PdfDocument(data)
        except pdfium.PdfiumError as error:
            raise DeckError("That PDF is locked or damaged. Remove the password or export it again.") from error
        try:
            if len(pdf) > MAX_PAGES:
                raise DeckError(f"That PDF has {len(pdf)} pages. The limit is {MAX_PAGES}.")
            deck = Deck(hashlib.sha256(data).hexdigest()[:16], name, data)
            deck.pages = _read_pages(pdf)
            return deck
        finally:
            pdf.close()


@dataclass
class _Letter:
    ch: str
    font: str
    flagged: bool           # the PDF has no letter table for this shape
    box: Box | None


def _read_pages(pdf: pdfium.PdfDocument) -> list[Page]:
    pages, letters = [], []
    for i in range(len(pdf)):
        try:
            width, height = pdf[i].get_size()
            letters.append(_read_letters(pdf[i].get_textpage(), width, height))
            pages.append(Page(i + 1, width, height, picture_share=_picture_share(pdf[i], width, height)))
        except pdfium.PdfiumError as error:
            raise DeckError(f"Slide {i + 1} in that PDF is damaged. Export the deck again and try once more.") from error
    everything = [letter for page in letters for letter in page if letter.font]
    shifts = find_shifts(group_by_font([(l.font, l.ch) for l in everything]), {l.font for l in everything if l.flagged})
    for page, found in zip(pages, letters):
        kept = []
        for letter in found:
            if letter.font in shifts:
                shift = shifts[letter.font]
                letter.ch = UNKNOWN if shift is None else move_letter(letter.ch, shift)
            elif ord(letter.ch) in _IGNORED:
                continue
            kept.append(letter)
        page.text = "".join(l.ch for l in kept)
        page.boxes = [l.box for l in kept]
        page.unknown = page.text.count(UNKNOWN)
    return pages


_IGNORED = {0, 2, 13, 0xFFFE, 0xFFFF, 0xAD}         # carriage returns and soft hyphens


def _read_letters(textpage: pdfium.PdfTextPage, width: float, height: float) -> list[_Letter]:
    letters = []
    name, flags = ctypes.create_string_buffer(128), ctypes.c_int()
    for i in range(textpage.count_chars()):
        code = raw.FPDFText_GetUnicode(textpage, i)
        made_up = raw.FPDFText_IsGenerated(textpage, i) == 1       # a space or line break PDFium added
        font = ""
        if not made_up and raw.FPDFText_GetFontInfo(textpage, i, name, 128, ctypes.byref(flags)):
            font = name.value.decode("latin-1")
        left, bottom, right, top = textpage.get_charbox(i, loose=True)
        inside = right > left and top > bottom
        letters.append(_Letter(
            chr(code), font, bool(font) and raw.FPDFText_HasUnicodeMapError(textpage, i) == 1,
            (left / width, 1 - top / height, (right - left) / width, (top - bottom) / height) if inside else None))
    return letters


def _picture_share(page: pdfium.PdfPage, width: float, height: float) -> float:
    covered = 0.0
    for obj in page.get_objects(filter=[raw.FPDF_PAGEOBJ_IMAGE], max_depth=4):
        left, bottom, right, top = obj.get_bounds()
        w = min(right, width) - max(left, 0)
        h = min(top, height) - max(bottom, 0)
        if w > 0 and h > 0:
            covered += w * h
    return min(1.0, covered / (width * height))


def render_pages(data: bytes, numbers: list[int], target_width: int, quality: int = 82) -> dict[int, bytes]:
    """Render slides to WebP, narrower if a slide is very tall. Raises LookupError for a slide that doesn't exist."""
    images = {}
    with _pdfium:
        pdf = pdfium.PdfDocument(data)
        try:
            for number in numbers:
                if not 1 <= number <= len(pdf):
                    raise LookupError(f"No slide {number}")
                page = pdf[number - 1]
                scale = min(target_width / page.get_width(), _TALLEST / page.get_height())
                picture = page.render(scale=scale).to_pil().convert("RGB")
                buffer = io.BytesIO()
                picture.save(buffer, "WEBP", quality=quality, method=4)
                images[number] = buffer.getvalue()
            return images
        finally:
            pdf.close()
