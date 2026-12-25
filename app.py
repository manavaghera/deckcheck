"""Start the web app:   python app.py
Check one deck:      python app.py deck.pdf --out samples
"""
import argparse
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent / "src"))


def check(pdf: Path, out: Path, name: str | None, questions: list[str]) -> None:
    from deckcheck.ask import ask
    from deckcheck.chunks import make_chunks
    from deckcheck.llm import AiError, Gemini
    from deckcheck.markdown import to_markdown
    from deckcheck.pipeline import analyse
    from deckcheck.reader import DeckError, read_deck
    from deckcheck.search import DeckIndex

    def say(event: dict) -> None:
        if event["type"] != "page":
            print(event.get("detail") or event.get("message"), flush=True)

    try:
        deck = read_deck(pdf.read_bytes(), name or pdf.stem)
        report = analyse(deck, say)
        index = DeckIndex(make_chunks(deck)) if questions else None
        for question in questions:
            *_, answer = ask(question, deck, index, Gemini(deck.sha))
            report["asked"].append({k: v for k, v in answer.items() if k != "type"})
            print(f"{question} {answer['answer']}", flush=True)
    except (DeckError, AiError, OSError) as error:
        sys.exit(f"Stopped: {error}")
    out.mkdir(parents=True, exist_ok=True)
    (out / "report.json").write_text(json.dumps(report, ensure_ascii=False, indent=1), "utf-8")
    (out / "report.md").write_text(to_markdown(report), "utf-8")
    print(f"Saved {out / 'report.md'} and {out / 'report.json'}")


def main() -> None:
    parser = argparse.ArgumentParser(description="Check what a pitch deck claims.")
    parser.add_argument("pdf", nargs="?", type=Path, help="check this PDF without opening the web page")
    parser.add_argument("--out", type=Path, default=Path("data/out"), help="where to save the report")
    parser.add_argument("--name", help="name to show for the deck")
    parser.add_argument("--ask", action="append", default=[], metavar="QUESTION",
                        help="ask the deck something as well (can be used more than once)")
    parser.add_argument("--port", type=int, default=8000)
    args = parser.parse_args()
    if args.pdf:
        check(args.pdf, args.out, args.name, args.ask)
        return
    import uvicorn
    print(f"Open http://localhost:{args.port}")
    uvicorn.run("deckcheck.server:app", host="127.0.0.1", port=args.port, log_level="warning")


if __name__ == "__main__":
    main()
