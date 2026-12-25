"""Gemini is often overloaded. These check that one bad model doesn't stop the work."""
import threading
import time

import httpx
import httpx2
import pytest
from google.genai import errors
from pydantic import BaseModel

from deckcheck import config, llm


class Answer(BaseModel):
    word: str


@pytest.fixture
def gemini(monkeypatch, tmp_path):
    monkeypatch.setenv("GEMINI_API_KEY", "not-a-real-key")
    monkeypatch.setattr(config, "DATA", tmp_path)
    monkeypatch.setattr(config, "MODELS", ["big", "small"])
    monkeypatch.setattr(config, "EASY_MODELS", ["small", "big"])
    monkeypatch.setattr(config, "MIN_SECONDS_BETWEEN_CALLS", 0)
    return llm.Gemini("0123456789abcdef")


def error(code, message="busy"):
    return errors.APIError(code, {"error": {"code": code, "message": message, "status": "X"}})


def script(gemini, monkeypatch, broken):
    asked = []

    def call(model, *rest):
        asked.append(model)
        if model in broken:
            raise broken[model]
        return '{"word": "ok"}'
    monkeypatch.setattr(gemini, "_call", call)
    return asked


@pytest.mark.parametrize("problem", [error(503), error(504), error(429), error(404), httpx.ReadTimeout("slow"),
                                     httpx2.ReadTimeout("slow"), TimeoutError("slow")])
def test_a_broken_model_is_skipped(gemini, monkeypatch, problem):
    asked = script(gemini, monkeypatch, {"big": problem})
    assert gemini.ask("one", Answer).word == "ok"
    assert gemini.ask("two", Answer).word == "ok"
    assert asked == ["big", "small", "small"]             # it doesn't go back to the broken one straight away
    assert gemini.used == ["small"]


def test_easy_work_goes_to_the_fast_model_first(gemini, monkeypatch):
    asked = script(gemini, monkeypatch, {})
    gemini.ask("read this", Answer, [b"picture"], easy=True)
    assert asked == ["small"]


def test_answers_are_remembered(gemini, monkeypatch):
    asked = script(gemini, monkeypatch, {})
    gemini.ask("same", Answer), gemini.ask("same", Answer)
    assert len(asked) == 1 and gemini.saved == 1


def test_a_bad_key_stops_at_once(gemini, monkeypatch):
    asked = script(gemini, monkeypatch, {"big": error(400, "API key not valid")})
    with pytest.raises(llm.AiError, match="did not accept the key"):
        gemini.ask("one", Answer)
    assert asked == ["big"]


def test_a_slow_model_does_not_hold_things_up(gemini, monkeypatch):
    monkeypatch.setattr(config, "PATIENCE_SECONDS", 0.1)
    never = threading.Event()

    def call(model, *rest):
        if model == "big":
            never.wait(5)
        return '{"word": "%s"}' % model
    monkeypatch.setattr(gemini, "_call", call)
    started = time.time()
    assert gemini.ask("one", Answer).word == "small"
    assert time.time() - started < 2
    never.set()


def test_gives_up_with_a_clear_message(gemini, monkeypatch):
    monkeypatch.setattr(config, "MAX_TRIES", 3)
    monkeypatch.setattr(gemini, "_rest", lambda model: None)
    script(gemini, monkeypatch, {"big": error(503), "small": error(503)})
    with pytest.raises(llm.AiError, match="overloaded"):
        gemini.ask("one", Answer)


@pytest.mark.parametrize("damage", ["", '{"model": "small", "ans', "[]", '{"model": "small", "answer": {"word": 5}}', "\x00"])
def test_a_half_saved_answer_is_asked_again(gemini, monkeypatch, damage):
    asked = script(gemini, monkeypatch, {})
    gemini.ask("same", Answer)
    (file,) = gemini._cache.iterdir()
    file.write_text(damage, "utf-8")
    assert gemini.ask("same", Answer).word == "ok" and len(asked) == 2
    assert gemini.ask("same", Answer).word == "ok" and len(asked) == 2, "and this time it was saved well"
    assert [f.suffix for f in gemini._cache.iterdir()] == [".json"], "no half files stay behind"


def test_an_answer_that_cannot_be_saved_is_still_used(gemini, monkeypatch):
    script(gemini, monkeypatch, {})
    gemini._cache.rmdir()                                  # the deck was removed while the AI was thinking
    assert gemini.ask("one", Answer).word == "ok"
