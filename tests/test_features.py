"""The checklist, the number table, the founder questions, asking the deck, and the saved decks."""
import csv
import io
import json

import pytest
from fastapi.testclient import TestClient

from deckcheck import library, server
from deckcheck.ask import ask
from deckcheck.chunks import make_chunks
from deckcheck.lists import MAX_QUESTIONS, founder_questions, to_csv
from deckcheck.markdown import to_markdown
from deckcheck.pipeline import analyse
from deckcheck.search import DeckIndex
from test_pipeline import ScriptedAi, report  # noqa: F401  (report is a fixture)


def test_a_topic_only_counts_if_its_quote_is_in_the_deck(report):
    status = {g["id"]: g["status"] for g in report["gaps"]}
    assert status == {"team": "missing", "growth": "partly", "staying": "missing", "costs": "covered"}
    costs = next(g for g in report["gaps"] if g["id"] == "costs")
    assert costs["evidence"]["page"] == 4 and any(c["used"] for c in costs["search"]["chunks"])


def test_every_number_is_listed_and_problems_come_first(report):
    rows = report["numbers"]
    assert {r["value"] for r in rows} == {"83%+", "~82%", "10K+", "~13,500", "~$93", "~$10.8 million", "1.25 million",
                                         "$20-25 million"}
    assert rows[-1]["metric"] == "Other numbers", "the ones the AI didn't name come last"
    assert [r["metric"] for r in rows].count("Gross margin") == 2
    flagged = [bool(r["finding"]) for r in rows]
    assert flagged[0] and all(r["quote"] and r["page"] for r in rows)


def test_csv_opens_safely_in_a_spreadsheet():
    row = {"metric": "=HYPERLINK(1)", "value": "-5%", "period": "", "kind": "actual", "page": 2, "quote": "@SUM, a", "finding": "f1"}
    header, cells = csv.reader(io.StringIO(to_csv([row])))
    assert cells == ["'=HYPERLINK(1)", "-5%", "", "actual", "2", "'@SUM, a", "yes"]
    for value, written in (("-$2M", "-$2M"), ("-1.5 million", "-1.5 million"), ("-2+3", "'-2+3"), ("-A1", "'-A1")):
        assert list(csv.reader(io.StringIO(to_csv([{**row, "value": value}]))))[1][1] == written


def test_founder_questions_put_clashing_numbers_first(report):
    texts = [q["text"] for q in report["questions"]]
    assert "83%+" in texts[0] + texts[1] and "$15.1M" in texts[0] + texts[1]
    assert texts.index("What about staying?") < next(i for i, t in enumerate(texts) if "world leader" in t)
    assert any(t.endswith("How do you know? We'd like to see a source.") for t in texts)
    many = [{"question": f"Q{i}?", "status": "missing", "title": "T", "evidence": None} for i in range(30)]
    assert len(founder_questions([], many)) == MAX_QUESTIONS


def test_asking_shows_the_search_first_then_a_checked_answer(deck, embedder):
    index = DeckIndex(make_chunks(deck), embedder)
    found, answer = ask("How many paying subscribers?", deck, index, ScriptedAi())
    assert found["type"] == "found" and found["search"]["chunks"] and not any(c["used"] for c in found["search"]["chunks"])
    assert answer["found"] and answer["evidence"][0]["page"] == 3
    assert answer["unchecked"] == ["14,900"], "a number that isn't in the quotes gets a warning"


def test_an_answer_without_a_real_quote_is_thrown_out(deck, embedder):
    *_, answer = ask("Who is the CEO?", deck, DeckIndex(make_chunks(deck), embedder), ScriptedAi())
    assert not answer["found"] and "Ann Lee" not in answer["answer"]


def test_new_parts_are_in_the_markdown(report):
    text = to_markdown(report)
    for part in ("## What the deck leaves out", "## Questions for the founder", "## Every number in the deck"):
        assert part in text


@pytest.fixture
def client(monkeypatch, tmp_path, embedder):
    monkeypatch.setattr(library, "DECKS", tmp_path / "decks")
    monkeypatch.setattr(library, "ANSWERS", tmp_path / "cache")
    monkeypatch.setattr(library, "DeckIndex", lambda chunks: DeckIndex(chunks, embedder))
    monkeypatch.setattr(server, "api_key", lambda: "test")
    monkeypatch.setattr(server, "Gemini", ScriptedAi)
    monkeypatch.setattr(server, "analyse", lambda deck, emit: analyse(deck, emit, ScriptedAi(), embedder))
    return TestClient(server.app, base_url="http://localhost")


def test_saved_decks_can_be_asked_listed_and_removed(client, pdf):
    assert client.get("/api/decks").json() == []
    deck_id = client.post("/api/decks", files={"file": ("My deck.pdf", pdf, "application/pdf")}).json()["id"]
    client.get(f"/api/decks/{deck_id}/events")
    (row,) = client.get("/api/decks").json()
    assert (row["name"], row["pages"], row["figures"]["users"]) == ("My deck", 5, "~13,500") and row["problems"] == 3

    stream = client.post(f"/api/decks/{deck_id}/ask", json={"question": "How many paying subscribers?"}).text
    events = [json.loads(l[6:]) for l in stream.splitlines() if l.startswith("data: ")]
    assert [e["type"] for e in events] == ["found", "answer"]
    assert client.get(f"/api/decks/{deck_id}/report").json()["asked"][0]["question"] == "How many paying subscribers?"
    assert "Gross margin" in client.get(f"/api/decks/{deck_id}/numbers.csv").text

    assert client.delete(f"/api/decks/{deck_id}").status_code == 200
    assert client.get("/api/decks").json() == [] and client.delete(f"/api/decks/{deck_id}").status_code == 404


def test_bad_questions_and_ids_are_refused(client):
    assert client.post("/api/decks/0123456789abcdef/ask", json={"question": "Who runs it?"}).status_code == 404
    assert client.post("/api/decks/0123456789abcdef/ask", json={"question": "x" * 400}).status_code == 422
    assert client.delete("/api/decks/sample").status_code == 404
    assert client.delete("/api/decks/..%2f..").status_code in (404, 405)
