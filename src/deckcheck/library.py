"""Decks checked on this computer: saved, listed, opened again for questions, and deleted."""
from __future__ import annotations

import json
import re
import shutil
import threading
from collections import OrderedDict
from datetime import datetime, timezone
from pathlib import Path

from .chunks import make_chunks
from .config import DATA
from .reader import Deck, read_deck
from .search import DeckIndex

DECKS = DATA / "decks"
ANSWERS = DATA / "cache"         # what the AI said, one folder for each deck. See llm.py
_ID = re.compile(r"[0-9a-f]{16}")
_KEEP_OPEN = 4
_open: OrderedDict[str, tuple[Deck, DeckIndex]] = OrderedDict()     # decks ready for questions
_lock = threading.Lock()


def folder(deck_id: str) -> Path | None:
    """The deck's folder, or None if the id is not one of ours. Ids come from the address bar."""
    return DECKS / deck_id if _ID.fullmatch(deck_id) else None


def save_pdf(deck: Deck) -> None:
    place = folder(deck.sha)
    place.mkdir(parents=True, exist_ok=True)
    (place / "deck.pdf").write_bytes(deck.data)
    _write(place / "upload.json", {"name": deck.name, "pages": len(deck.pages), "at": _now(),
                                   "ratio": round(deck.pages[0].width / deck.pages[0].height, 4) if deck.pages else 1.78})


def save_report(deck: Deck, report: dict) -> None:
    place = folder(deck.sha)
    _write(place / "pictures.json", {p.number: p.picture_text for p in deck.pages if p.picture_text})
    _write(place / "report.json", report)
    with _lock:
        _open.pop(deck.sha, None)


def listing() -> list[dict]:
    """Every deck kept here, newest first. Also the ones without a usable report, because a check failed or an older
    version made it: their PDF is still on this computer, so they must be shown and can be removed."""
    rows = []
    for place in DECKS.glob("*"):
        if not _ID.fullmatch(place.name) or not place.is_dir():
            continue
        report = _read(place / "report.json", {})
        try:
            rows.append({"id": place.name, "name": report["deck"]["name"], "pages": report["deck"]["pages"],
                         "at": report["made"]["at"], "ratio": report["pages"][0]["ratio"],
                         "problems": len(report["findings"]), "unfinished": False,
                         "figures": {f["id"]: (f["best"] or {}).get("value", "") for f in report["figures"]}})
        except (KeyError, IndexError, TypeError):
            rows.append({"id": place.name, "name": "A deck without a report", "pages": 0, "at": _now(), "ratio": 1.78,
                         "problems": 0, **_read(place / "upload.json", {}), "unfinished": True, "figures": {}})
    return sorted(rows, key=lambda r: r["at"], reverse=True)


def remove(deck_id: str) -> bool:
    """Everything about this deck: the PDF, the slides, the report, the questions and what the AI said."""
    place = folder(deck_id)
    if not place or not place.is_dir():
        return False
    with _lock:
        _open.pop(deck_id, None)
    if (ANSWERS / deck_id).is_dir():
        shutil.rmtree(ANSWERS / deck_id)
    shutil.rmtree(place)                 # last, so if anything fails the deck stays in the list to try again
    return True


def open_deck(deck_id: str) -> tuple[Deck, DeckIndex] | None:
    """The deck and its search index. The last few stay open, so a second question is quick."""
    place = folder(deck_id)
    if not place or not (place / "deck.pdf").exists() or not (place / "report.json").exists():
        return None
    with _lock:
        if deck_id not in _open:
            deck = read_deck((place / "deck.pdf").read_bytes(), _read(place / "report.json", {})["deck"]["name"])
            for number, text in _read(place / "pictures.json", {}).items():
                deck.page(int(number)).add_picture_text(text)
            _open[deck_id] = (deck, DeckIndex(make_chunks(deck)))
            while len(_open) > _KEEP_OPEN:
                _open.popitem(last=False)
        _open.move_to_end(deck_id)
        return _open[deck_id]


def questions(place: Path) -> list[dict]:
    """Questions asked about this deck, newest first."""
    return _read(place / "asked.json", [])


def save_question(place: Path, answer: dict, keep: int = 20) -> None:
    with _lock:
        if not place.is_dir():
            return                       # the deck was removed while the AI was answering
        others = [a for a in questions(place) if a["question"].lower() != answer["question"].lower()]
        _write(place / "asked.json", [answer, *others][:keep])


def _now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def _read(file: Path, otherwise):
    try:
        return json.loads(file.read_text("utf-8"))
    except (OSError, ValueError):
        return otherwise


def _write(file: Path, data) -> None:
    """Write next to the file first, so a crash can't leave half a report."""
    part = file.with_suffix(".part")
    part.write_text(json.dumps(data, ensure_ascii=False), "utf-8")
    part.replace(file)
