"""Other websites are kept out, nothing stays behind after "Remove", and odd PDFs get a clear answer."""
import io
import json

import pytest
from fastapi.testclient import TestClient
from reportlab.pdfgen import canvas

from conftest import make_pdf
from deckcheck import config, library, llm, server
from deckcheck.reader import DeckError
from test_features import client  # noqa: F401  (a fixture)


def send(client, data, name="My deck.pdf", **kwargs):  # noqa: F811
    return client.post("/api/decks", files={"file": (name, data, "application/pdf")}, **kwargs)


@pytest.mark.parametrize("host", ["evil.example", "evil.example:8000", "localhost.evil.example", "[", ""])
def test_the_app_only_answers_under_its_own_name(client, host):  # noqa: F811
    for path in ("/api/decks", "/"):
        assert client.get(path, headers={"Host": host}).status_code == 403


@pytest.mark.parametrize("host", ["localhost", "localhost:8000", "127.0.0.1:8137", "[::1]:8000", "LOCALHOST"])
def test_every_local_name_works(client, host):  # noqa: F811
    assert client.get("/api/status", headers={"Host": host}).status_code == 200


@pytest.mark.parametrize("origin", ["https://evil.example", "null", "http://localhost:9999", "http://["])
def test_another_website_cannot_change_anything(client, pdf, origin):  # noqa: F811
    deck_id = send(client, pdf).json()["id"]
    client.get(f"/api/decks/{deck_id}/events")
    headers = {"Origin": origin}
    assert send(client, pdf, headers=headers).status_code == 403
    assert client.post(f"/api/decks/{deck_id}/ask", json={"question": "Who runs it?"}, headers=headers).status_code == 403
    assert client.delete(f"/api/decks/{deck_id}", headers=headers).status_code == 403
    assert len(client.get("/api/decks").json()) == 1, "the deck is still there"
    assert client.delete(f"/api/decks/{deck_id}", headers={"Origin": "http://localhost"}).status_code == 200


def test_remove_leaves_nothing_behind(client, pdf):  # noqa: F811
    deck_id = send(client, pdf).json()["id"]
    client.get(f"/api/decks/{deck_id}/events")
    client.get(f"/api/decks/{deck_id}/pages/1/small.webp")
    other = library.ANSWERS / "0123456789abcdef"
    for place in (library.ANSWERS / deck_id, other):
        place.mkdir(parents=True)
        (place / "answer.json").write_text("{}")
    assert client.delete(f"/api/decks/{deck_id}").status_code == 200
    assert not (library.DECKS / deck_id).exists() and not (library.ANSWERS / deck_id).exists()
    assert other.exists(), "another deck's answers must stay"


def test_answers_are_kept_where_remove_looks_for_them(monkeypatch, tmp_path):
    monkeypatch.setenv("GEMINI_API_KEY", "not-a-real-key")
    monkeypatch.setattr(config, "DATA", tmp_path)
    assert llm.Gemini("0123456789abcdef")._cache == tmp_path / "cache" / "0123456789abcdef"
    assert library.ANSWERS == library.DATA / "cache"


def test_a_failed_check_is_listed_and_can_be_removed(client, monkeypatch, pdf):  # noqa: F811
    def fail(deck, emit):
        raise DeckError("No luck")
    monkeypatch.setattr(server, "analyse", fail)
    deck_id = send(client, pdf).json()["id"]
    assert "No luck" in client.get(f"/api/decks/{deck_id}/events").text
    (row,) = client.get("/api/decks").json()
    assert (row["id"], row["name"], row["pages"], row["unfinished"]) == (deck_id, "My deck", 5, True)
    assert client.delete(f"/api/decks/{deck_id}").status_code == 200 and client.get("/api/decks").json() == []


def test_a_deck_being_checked_is_not_called_unfinished(client, pdf):  # noqa: F811
    deck_id = send(client, pdf).json()["id"]
    client.get(f"/api/decks/{deck_id}/events")
    (library.DECKS / deck_id / "report.json").unlink()
    assert len(client.get("/api/decks").json()) == 1
    server.jobs[deck_id] = server.Job()                 # a second check has just started
    assert client.get("/api/decks").json() == [] and client.get("/api/status").json()["decks"] == 0
    del server.jobs[deck_id]


def test_a_pdf_with_one_broken_page_says_which(client):  # noqa: F811
    good = make_pdf()
    second = [i for i in range(len(good)) if good.startswith(b"/Type /Page\n", i) or good.startswith(b"/Type /Page ", i)][1]
    answer = send(client, good[:second] + b"/Type /Pxge" + good[second + 11:])
    assert answer.status_code == 400 and "is damaged" in answer.json()["detail"]


def test_the_page_always_gets_json_even_if_something_breaks(client, monkeypatch, pdf):  # noqa: F811
    def broken(*_):
        raise RuntimeError("secret detail")
    monkeypatch.setattr(server, "read_deck", broken)
    quiet = TestClient(server.app, base_url="http://localhost", raise_server_exceptions=False)
    answer = send(quiet, pdf)
    assert answer.status_code == 500 and "Something broke" in answer.json()["detail"]
    assert "secret" not in answer.text


def test_a_very_long_page_can_be_shown(client):  # noqa: F811
    from PIL import Image
    buffer = io.BytesIO()
    page = canvas.Canvas(buffer, pagesize=(100, 1300))
    page.drawString(5, 650, "One long page saved from a website, with some words")
    page.save()
    made = send(client, buffer.getvalue()).json()
    client.get(f"/api/decks/{made['id']}/events")
    picture = client.get(f"/api/decks/{made['id']}/pages/1/large.webp")
    assert picture.status_code == 200
    width, height = Image.open(io.BytesIO(picture.content)).size
    assert height <= 12_001 and abs(height / width - 13) < 0.1, "narrower, but the same shape"


def test_an_old_report_without_the_new_parts_can_still_be_removed(client, pdf):  # noqa: F811
    deck_id = send(client, pdf).json()["id"]
    client.get(f"/api/decks/{deck_id}/events")
    place = library.DECKS / deck_id
    (place / "report.json").write_text(json.dumps({"deck": {"name": "Old"}}), "utf-8")
    (place / "upload.json").unlink()                    # versions before this one didn't write it
    (row,) = client.get("/api/decks").json()
    assert row["unfinished"] and row["name"] == "A deck without a report"
    assert client.delete(f"/api/decks/{deck_id}").status_code == 200
