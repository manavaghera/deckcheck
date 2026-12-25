"""The whole pipeline and the server, with a scripted stand-in for Gemini."""
import json
import re

import pytest
from fastapi.testclient import TestClient

from conftest import make_pdf
from deckcheck import server
from deckcheck.claims import Claims, Verdicts
from deckcheck.compare import Labels
from deckcheck.figures import FigureAnswers
from deckcheck.markdown import to_markdown
from deckcheck.maths import Sums
from deckcheck.pictures import SlideTexts
from deckcheck.pipeline import analyse
from deckcheck.reader import read_deck

METRICS = {"83%+": "gross margin", "~82%": "gross margin", "10K+": "subscribers", "~13,500": "subscribers",
           "~$93": "revenue per subscriber", "~$10.8 million": "revenue run rate"}


class ScriptedAi:
    def __init__(self, deck_id=""):
        self.used = ["scripted"]
        self.prompts = []

    def ask(self, prompt, shape, images=None, easy=False):
        self.prompts.append(prompt)
        return shape.model_validate(getattr(self, shape.__name__)(prompt, images))

    def SlideTexts(self, prompt, images):
        assert images
        return {"slides": [{"page": 1, "lines": ["We have 9 offices"]}]}

    def FigureAnswers(self, prompt, images):
        def one(value, label, quote, page, kind="actual"):
            return {"value": value, "label": label, "period": "", "kind": kind, "quote": quote, "page": page}
        return {
            "revenue": {"figures": [one("~$10.8 million", "Run rate", "Revenue run rate: ~$10.8 million", 3)], "note": ""},
            "users": {"figures": [one("99,000", "Users", "We have 99,000 users", 3),            # made up
                                  one("~13,500", "Paying subscribers", "Paying subscribers: ~13,500", 3)], "note": ""},
            "ask": {"figures": [one("$20-25 million", "New round", "We are raising $20-25 million", 5, "target")],
                    "note": ""}}

    def Labels(self, prompt, images):
        rows = re.findall(r"\[\[(n\d+)\]\](.+?)(?=\n|$| in )", prompt.split("<deck>")[-1])
        return {"numbers": [{"id": i, "metric": METRICS[raw], "period": "", "kind": "actual", "quote": raw}
                            for i, raw in rows if raw in METRICS]}

    def Sums(self, prompt, images):
        ids = {raw: i for i, raw in re.findall(r"(n\d+): [^=]+ = (\S+(?: million)?) \|", prompt) for i, raw in [(i, raw)]}
        return {"sums": [{"title": "Subscribers times price", "formula": f"{ids['~13,500']} * {ids['~$93']} * 12",
                          "should_match": ids["~$10.8 million"]}], "pairs": []}

    def Claims(self, prompt, images):
        return {"claims": [{"quote": "We are the world leader in swim software", "page": 2, "short": "World leader",
                            "proof_search": "market share ranking"}]}

    def Verdicts(self, prompt, images):
        return {"verdicts": [{"claim": 1, "verdict": "backed up", "reason": "It says so.",
                              "proof": [{"quote": "Ranked first by Gartner", "page": 4}], "ask_for": "A source"}]}

    def Checklist(self, prompt, images):
        def row(id, status, quote="", page=0):
            return {"id": id, "status": status, "quote": quote, "page": page,
                    "still_unknown": "" if status == "covered" else f"Nothing about {id}.",
                    "question": "" if status == "covered" else f"What about {id}?"}
        return {"topics": [row("costs", "covered", "Gross margins: ~82%", 4),
                           row("team", "covered", "Our CEO ran three swim schools", 1),          # made up
                           row("growth", "covered", "We are the world leader in swim software", 2),    # no number
                           row("staying", "missing")]}

    def Answer(self, prompt, images):
        if "CEO" in prompt:
            return {"found": True, "answer": "The CEO is Ann Lee.", "proof": [{"quote": "Ann Lee, CEO", "page": 1}]}
        return {"found": True, "answer": "They have ~13,500 paying subscribers, or 14,900 with trials.",
                "proof": [{"quote": "Paying subscribers: ~13,500", "page": 3}]}


@pytest.fixture
def report(deck, embedder):
    events = []
    result = analyse(deck, events.append, ScriptedAi(), embedder)
    result["events"] = events
    return result


def test_three_numbers_with_evidence(report):
    revenue, users, ask = report["figures"]
    assert revenue["best"]["value"] == "~$10.8 million" and revenue["best"]["evidence"]["page"] == 3
    assert ask["best"]["evidence"]["quote"] == "We are raising $20-25 million"
    assert users["best"]["value"] == "~13,500", "the made-up figure must not win"
    assert any("99,000" in r["quote"] for r in report["quotes"]["rejected"])


def test_problems_are_found(report):
    kinds = {f["kind"] for f in report["findings"]}
    assert kinds == {"conflict", "maths", "claim"}
    claim = next(f for f in report["findings"] if f["kind"] == "claim")
    assert claim["verdict"] == "no proof", "proof that isn't in the deck must not count"
    for finding in report["findings"]:
        assert all(e["quote"] and e["page"] for e in finding["evidence"])


def test_retrieved_chunks_are_reported(report):
    assert [s["question"] for s in report["searches"]] == ["Revenue", "Users", "Funding ask", "Big claims"]
    for search in report["searches"]:
        assert search["chunks"] and any(c["used"] for c in search["chunks"])


def test_ai_only_sees_retrieved_pieces(embedder):
    filler = [[f"Topic {i}", f"Unrelated words about gardening number {i * 11}"] for i in range(1, 21)]
    deck = read_deck(make_pdf(filler + [["The round", "We are raising $20-25 million"]]), "long")
    ai = ScriptedAi()
    ai.Labels = ai.Claims = lambda *a: {"numbers": [], "claims": []}
    nothing = {"figures": [], "note": ""}
    ai.FigureAnswers = lambda *a: {"revenue": nothing, "users": nothing, "ask": nothing}
    result = analyse(deck, ai=ai, embedder=embedder)
    prompt = next(p for p in ai.prompts if "asking investors for" in p)
    ask = prompt.split('<question id="ask">')[1]
    assert ask.count("<piece") == 6 and "raising $20-25 million" in ask
    assert len(ai.prompts) == 5, "free requests are scarce"       # no picture slides, and no claims to judge
    assert all(f["best"] is None for f in result["figures"])


def test_picture_slides_are_read_and_quoted(embedder):
    deck = read_deck(make_pdf(picture_on=1), "pictures")
    analyse(deck, ai=ScriptedAi(), embedder=embedder)
    assert "We have 9 offices" in deck.page(1).full_text


def test_markdown_report(report):
    text = to_markdown(report)
    for part in ("## The three numbers", "Same number, two values", "## Retrieved chunks", "## Quotes thrown out"):
        assert part in text


def test_server_from_upload_to_report(monkeypatch, pdf, embedder):
    monkeypatch.setattr(server, "api_key", lambda: "test")
    monkeypatch.setattr(server, "analyse", lambda deck, emit: analyse(deck, emit, ScriptedAi(), embedder))
    client = TestClient(server.app, base_url="http://localhost")
    made = client.post("/api/decks", files={"file": ("My deck.pdf", pdf, "application/pdf")}).json()
    assert made["name"] == "My deck" and len(made["pages"]) == 5
    stream = client.get(f"/api/decks/{made['id']}/events").text
    events = [json.loads(l[6:]) for l in stream.splitlines() if l.startswith("data: ")]
    assert events[-1] == {"type": "done"}
    assert sorted(e["page"] for e in events if e["type"] == "page") == [1, 2, 3, 4, 5]
    assert client.get(f"/api/decks/{made['id']}/report").json()["has_slides"] is True
    assert "three numbers" in client.get(f"/api/decks/{made['id']}/report.md").text
    assert client.get(f"/api/decks/{made['id']}/pages/3/small.webp").headers["content-type"] == "image/webp"
    assert client.get(f"/api/decks/{made['id']}/pages/99/small.webp").status_code == 404


def test_server_says_what_is_wrong(monkeypatch):
    client = TestClient(server.app, base_url="http://localhost")
    monkeypatch.setattr(server, "api_key", lambda: "")
    assert client.post("/api/decks", files={"file": ("a.pdf", b"x")}).status_code == 503
    monkeypatch.setattr(server, "api_key", lambda: "test")
    bad = client.post("/api/decks", files={"file": ("a.pdf", b"not a pdf")})
    assert bad.status_code == 400 and "isn't a PDF" in bad.json()["detail"]
    assert client.get("/api/decks/..%2f..%2f.env/report").status_code == 404
    assert client.get("/api/decks/0123456789abcdef/report").status_code == 404
