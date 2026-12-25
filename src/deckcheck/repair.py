"""Step 1a. Some PDFs look fine but store the wrong letters.

A font can be saved without the table that says which letter each shape is. The slide shows "Book" and
the text underneath says "9ffb". Usually every letter is off by the same number of places, so code can
try each shift and keep the one that turns the text into words. Letters it can't work out are marked as
unknown, and that slide is also read from its picture.
"""
from __future__ import annotations

import re
from collections import Counter, defaultdict

UNKNOWN = "\ufffd"
_PAIRS = set("th he in er an re on at en nd ti es or te of ed is it al ar st to nt ng se ha as ou io le ve co me de hi "
             "ri ro ic ne ea ra ce li ch ll be ma si om ur tr ec ou ns us el ac wi we ho il ot av ge ta la di".split())
_ODD = re.compile(r"[\\`^\[\]{}<>|~\x00-\x08\x0e-\x1f\x7f-\x9f\ue000-\uf8ff\ufffd]")
_ENOUGH = 20           # letter pairs needed before a shift can be trusted
_SHIFTS = [s for s in range(-64, 65) if s]


def likeness(text: str) -> float:
    """How much this looks like words: the share of letter pairs that are common. Real text is about 0.6."""
    pairs = re.findall(r"(?=([a-z]{2}))", text.lower())
    odd = len(_ODD.findall(text)) / max(1, len(text))
    return sum(p in _PAIRS for p in pairs) / max(12, len(pairs)) * (1 - min(1.0, 4 * odd))


def find_shifts(fonts: dict[str, str], flagged: set[str]) -> dict[str, int | None]:
    """For each font with wrong letters: how far they are off, or None if that can't be worked out.

    `fonts` holds all text in each font. `flagged` are the fonts the PDF library has no letter table for.
    """
    shifts: dict[str, int | None] = {}
    for font, text in fonts.items():
        now, odd = likeness(text), len(_ODD.findall(text)) / max(1, len(text))
        if font not in flagged and (now > 0.3 or odd < 0.06):
            continue
        shift = max(_SHIFTS, key=lambda s: likeness(move(text, s)))
        moved = move(text, shift)
        sure = len(re.findall(r"(?=[A-Za-z]{2})", moved)) >= _ENOUGH and likeness(moved) > max(0.4, 1.5 * now)
        if sure:
            shifts[font] = shift
        elif font in flagged and now <= 0.45 or odd > 0.25 and len(text) > 40:
            shifts[font] = None                      # certainly wrong, and no shift fixes it
    # A font used for one number, like "$2M", is too short to judge. Fonts in one file share their shift.
    known = Counter(s for s in shifts.values() if s is not None)
    if known:
        usual, votes = known.most_common(1)[0]
        if votes == known.total():
            shifts = {font: usual if s is None and _fits(fonts[font], usual) else s for font, s in shifts.items()}
    return shifts


def move(text: str, shift: int) -> str:
    return "".join(move_letter(ch, shift) for ch in text)


def move_letter(ch: str, shift: int) -> str:
    code = ord(ch) + shift
    return chr(code) if ord(ch) < 127 and 32 <= code < 127 else UNKNOWN


def fill_gaps(text: str, boxes: list, seen: str) -> tuple[str, list]:
    """Fill in letters that are still unknown, using the words read off the slide's picture.

    "couchsur?ng.com" becomes "couchsurfing.com" if the picture shows exactly one word that fits.
    `boxes` has one place per letter and stays in step with the text.
    """
    words, out, places = set(seen.split()), [], []
    for match in re.finditer(r"\S+|\s+", text):
        word, spots = match[0], boxes[match.start():match.end()]
        if UNKNOWN in word:
            if not word.strip(UNKNOWN):
                word = "\u2022" * len(word)           # on its own it is a bullet or a dash
            elif len(word.replace(UNKNOWN, "")) >= 3:
                fits = {found for w in words if (found := _missing_letters(word, w)) is not None}
                if len(fits) == 1:
                    missing = iter(fits.pop())
                    letters = [(next(missing) if ch == UNKNOWN else ch, spot) for ch, spot in zip(word, spots)]
                    word = "".join(part for part, _ in letters)
                    spots = [spot for part, spot in letters for _ in part]
        out.append(word)
        places += spots
    return "".join(out), places


def _missing_letters(word: str, seen: str) -> tuple[str, ...] | None:
    """What each unknown letter in `word` stands for if the whole word is `seen`: one to three letters each, as few
    as possible. None if it can't be that word.

    A pattern search could need hours for a word with many unknown letters, and a deck can be made to have one.
    This keeps every possible place in one number, bit by bit from the back, so it never tries the same thing twice.
    """
    if not len(word) <= len(seen) <= len(word) + 2 * word.count(UNKNOWN):
        return None
    places: dict[str, int] = defaultdict(int)
    for at, ch in enumerate(seen):
        places[ch.lower()] |= 1 << at
    fits = [1 << len(seen)]                      # fits[-1]: where in `seen` the rest of the word can start
    for ch in reversed(word):
        after = fits[-1]
        fits.append(after >> 1 | after >> 2 | after >> 3 if ch == UNKNOWN else after >> 1 & places.get(ch.lower(), 0))
        if not fits[-1]:
            return None
    if not fits.pop() & 1:
        return None
    at, missing = 0, []
    for ch in word:
        after = fits.pop()
        size = 1 if ch != UNKNOWN else next(n for n in (1, 2, 3) if after >> at + n & 1)
        if ch == UNKNOWN:
            missing.append(seen[at:at + size])
        at += size
    return tuple(missing)


def _fits(text: str, shift: int) -> bool:
    moved = move(text, shift)
    return len(_ODD.findall(moved)) <= 0.2 * len(moved)


def group_by_font(letters: list[tuple[str, str]]) -> dict[str, str]:
    fonts: dict[str, list[str]] = defaultdict(list)
    for font, ch in letters:
        fonts[font].append(ch)
    return {font: "".join(chars) for font, chars in fonts.items()}
