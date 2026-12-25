"""Step 1b. Slides are often pictures. Gemini reads the words and chart values off them."""
from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor, as_completed
from typing import Callable

from pydantic import BaseModel, Field

from .config import PICTURE_BATCH
from .llm import Ai
from .reader import Deck, render_pages


class SlideText(BaseModel):
    page: int
    lines: list[str] = Field(description="Every line of text on the slide, copied exactly, top to bottom")


class SlideTexts(BaseModel):
    slides: list[SlideText]


PROMPT = """The images are slides {pages}, in that order. Write down all the text you can see on each one.
- Copy words and numbers exactly. Put a label and its value on one line with a space between them, like \
"Gross margin 82%". Add no colons or other marks that are not on the slide.
- For tables, and for charts with numbers printed on them, write one line for each number and start it with its \
column and row names. A row "Revenue" with $3M under 2009 and $5M under 2010 becomes two lines: "2009 Revenue $3M" \
and "2010 Revenue $5M". Never put a whole row on one line.
- Many charts have no numbers printed on their bars, lines or slices. Then write only the names. Never work out \
a value from a height or a colour. The numbers along an axis are a scale, not values: leave them out.
- Skip decoration, logos and anything you cannot read clearly.
- If a slide has no text, return an empty list for it."""


def read_pictures(deck: Deck, ai: Ai, on_page: Callable[[int], None] = lambda n: None) -> int:
    """Fill in picture_text. Returns how many slides had to be read this way."""
    todo = [p.number for p in deck.pages if p.needs_picture_reading]
    if not todo:
        return 0

    def read(batch: list[int]) -> tuple[list[int], SlideTexts]:
        images = render_pages(deck.data, batch, 1280)
        return batch, ai.ask(PROMPT.format(pages=", ".join(map(str, batch))), SlideTexts, [images[n] for n in batch],
                             easy=True)

    batches = [todo[i:i + PICTURE_BATCH] for i in range(0, len(todo), PICTURE_BATCH)]
    with ThreadPoolExecutor(len(batches)) as pool:
        for done in as_completed([pool.submit(read, batch) for batch in batches]):
            batch, answer = done.result()
            for slide in answer.slides:
                if slide.page in batch:
                    deck.page(slide.page).add_picture_text("\n".join(l.strip() for l in slide.lines if l.strip()))
            for number in batch:
                on_page(number)
    return len(todo)
