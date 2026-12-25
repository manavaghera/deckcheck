"""The web server: takes a PDF, streams progress, serves the report, the slides and the page itself."""
from __future__ import annotations

import json
import logging
import threading
from pathlib import Path
from urllib.parse import urlsplit

from fastapi import FastAPI, HTTPException, Request, UploadFile
from fastapi.middleware.gzip import GZipMiddleware
from fastapi.responses import FileResponse, JSONResponse, PlainTextResponse, StreamingResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

from . import library
from .ask import MAX_QUESTION, ask
from .config import HOSTS, MAX_PDF_MB, SAMPLES, WEB, api_key
from .lists import to_csv
from .llm import AiError, Gemini
from .markdown import to_markdown
from .pipeline import analyse
from .reader import DeckError, deck_name, read_deck, render_pages

log = logging.getLogger("deckcheck")
app = FastAPI(title="Deckcheck", docs_url=None, redoc_url=None)
app.add_middleware(GZipMiddleware, minimum_size=1200)

SIZES = {"small": 480, "large": 1440}
NO_KEY = "No Gemini key yet. Add one to the .env file, then try again."


class Job:
    """One analysis. Keeps its events so a page that connects late, or reconnects, misses nothing."""

    def __init__(self) -> None:
        self.events: list[dict] = []
        self.changed = threading.Condition()

    @property
    def finished(self) -> bool:
        return bool(self.events) and self.events[-1]["type"] in ("done", "error")

    def add(self, event: dict) -> None:
        with self.changed:
            self.events.append(event)
            self.changed.notify_all()


jobs: dict[str, Job] = {}
jobs_lock = threading.Lock()


def _from_our_page(request: Request) -> bool:
    """False if another website is behind this request: it came in under a strange name, or it wants to change
    something and was sent by a page that isn't ours."""
    host, sender = request.headers.get("host", ""), request.headers.get("origin")
    try:
        if urlsplit(f"//{host}").hostname not in HOSTS:
            return False
        return request.method in ("GET", "HEAD") or sender is None or urlsplit(sender).netloc == host
    except ValueError:                       # not an address at all
        return False


@app.middleware("http")
async def guard(request: Request, call_next):
    if not _from_our_page(request):
        return JSONResponse({"detail": "This request came from another website, so it was refused."}, 403)
    response = await call_next(request)
    response.headers["X-Content-Type-Options"] = "nosniff"
    response.headers["Cross-Origin-Resource-Policy"] = "same-origin"
    response.headers["Content-Security-Policy"] = (
        "default-src 'self'; img-src 'self' data: blob:; style-src 'self' 'unsafe-inline'; "
        "object-src 'none'; base-uri 'none'; frame-ancestors 'self'")
    if request.url.path.startswith("/fonts/"):
        response.headers["Cache-Control"] = "public, max-age=31536000, immutable"
    elif not request.url.path.startswith("/api/"):
        response.headers["Cache-Control"] = "no-cache"
    return response


@app.exception_handler(Exception)
async def broke(request: Request, error: Exception) -> JSONResponse:
    """The page expects JSON, also when something goes wrong here. The error itself still goes to the log."""
    return JSONResponse({"detail": "Something broke on the server. Its log has the details."}, 500)


@app.get("/api/status")
def status() -> dict:
    return {"key": bool(api_key()), "sample": (SAMPLES / "report.json").exists(),
            "decks": len(decks()), "max_mb": MAX_PDF_MB}


@app.post("/api/decks")
def upload(file: UploadFile) -> dict:
    if not api_key():
        raise HTTPException(503, NO_KEY)
    data = file.file.read(MAX_PDF_MB * 1024 * 1024 + 1)
    name = deck_name(file.filename or "")
    try:
        deck = read_deck(data, name)
    except DeckError as error:
        raise HTTPException(400, str(error)) from error
    library.save_pdf(deck)
    with jobs_lock:
        job = jobs.get(deck.sha)
        if not job or job.finished:
            jobs[deck.sha] = job = Job()
            threading.Thread(target=_run, args=(deck, job), daemon=True).start()
    return {"id": deck.sha, "name": name,
            "pages": [{"page": p.number, "ratio": round(p.width / p.height, 4)} for p in deck.pages]}


def _run(deck, job: Job) -> None:
    try:
        library.save_report(deck, analyse(deck, job.add))
        job.add({"type": "done"})
    except (DeckError, AiError) as error:
        job.add({"type": "error", "message": str(error)})
    except Exception:
        log.exception("Analysis failed")
        job.add({"type": "error", "message": "Something broke while checking this deck. The server log has details."})


@app.get("/api/decks/{deck_id}/events")
def events(deck_id: str) -> StreamingResponse:
    job = jobs.get(deck_id)
    if not job:
        raise HTTPException(404, "This deck isn't being checked right now.")

    def stream():
        sent = 0
        while True:
            with job.changed:
                if sent >= len(job.events):
                    job.changed.wait(timeout=15)
                fresh = job.events[sent:]
            if not fresh:
                yield ": still working\n\n"
            for event in fresh:
                yield _line(event)
                if event["type"] in ("done", "error"):
                    return
            sent += len(fresh)

    return _live(stream())


def _line(event: dict) -> str:
    return f"data: {json.dumps(event, ensure_ascii=False)}\n\n"


def _live(lines) -> StreamingResponse:
    return StreamingResponse(lines, media_type="text/event-stream",
                             headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"})


def _folder(deck_id: str) -> Path:
    place = SAMPLES if deck_id == "sample" else library.folder(deck_id)
    if not place:
        raise HTTPException(404, "No such deck.")
    return place


def _report(deck_id: str) -> dict:
    place = _folder(deck_id)
    file = place / "report.json"
    if not file.exists():
        raise HTTPException(404, "There is no report for this deck. Upload the PDF to make one.")
    report = json.loads(file.read_text("utf-8"))
    if "gaps" not in report:
        raise HTTPException(404, "This deck was checked by an older version. Upload the PDF again.")
    report["has_slides"] = (library.folder(report["deck"]["id"]) / "deck.pdf").exists()
    report["asked"] = library.questions(place) or report["asked"]
    return report


@app.get("/api/decks")
def decks() -> list[dict]:
    busy = {deck_id for deck_id, job in list(jobs.items()) if not job.finished}
    return [d for d in library.listing() if not (d["unfinished"] and d["id"] in busy)]


@app.delete("/api/decks/{deck_id}")
def forget(deck_id: str) -> JSONResponse:
    job = jobs.get(deck_id)
    if job and not job.finished:
        raise HTTPException(409, "This deck is still being checked. Wait until it is done, then remove it.")
    if not library.remove(deck_id):
        raise HTTPException(404, "This deck is already gone.")
    jobs.pop(deck_id, None)
    # The browser keeps copies of the slides as well. This tells it to drop them.
    return JSONResponse({"removed": deck_id}, headers={"Clear-Site-Data": '"cache"'})


class Question(BaseModel):
    question: str = Field(min_length=3, max_length=MAX_QUESTION)


@app.post("/api/decks/{deck_id}/ask")
def ask_deck(deck_id: str, body: Question) -> StreamingResponse:
    if not api_key():
        raise HTTPException(503, NO_KEY)
    opened = library.open_deck(deck_id)
    if not opened:
        raise HTTPException(404, "Upload this deck's PDF first, then ask.")

    def stream():
        try:
            for event in ask(body.question, *opened, Gemini(deck_id)):
                if event["type"] == "answer":
                    library.save_question(library.folder(deck_id), {k: v for k, v in event.items() if k != "type"})
                yield _line(event)
        except AiError as error:
            yield _line({"type": "error", "message": str(error)})
        except Exception:
            log.exception("Question failed")
            yield _line({"type": "error", "message": "Something broke while answering. The server log has details."})

    return _live(stream())


@app.get("/api/decks/{deck_id}/report")
def report(deck_id: str) -> JSONResponse:
    return JSONResponse(_report(deck_id))


@app.get("/api/decks/{deck_id}/report.md")
def report_markdown(deck_id: str) -> PlainTextResponse:
    return PlainTextResponse(to_markdown(_report(deck_id)), media_type="text/markdown; charset=utf-8", headers={
        "Content-Disposition": 'attachment; filename="deck-report.md"'})


@app.get("/api/decks/{deck_id}/numbers.csv")
def numbers_csv(deck_id: str) -> PlainTextResponse:
    # The mark at the start tells Excel that the file is UTF-8.
    return PlainTextResponse("\ufeff" + to_csv(_report(deck_id)["numbers"]), media_type="text/csv; charset=utf-8",
                             headers={"Content-Disposition": 'attachment; filename="deck-numbers.csv"'})


@app.get("/api/decks/{deck_id}/pages/{page}/{size}.webp")
def slide(deck_id: str, page: int, size: str) -> FileResponse:
    folder = library.folder(deck_id)
    if size not in SIZES or not folder:
        raise HTTPException(404, "No such slide.")
    file = folder / f"{page}-{size}.webp"
    if not file.exists():
        source = folder / "deck.pdf"
        if not source.exists():
            raise HTTPException(404, "No such slide.")
        try:
            image = render_pages(source.read_bytes(), [page], SIZES[size])[page]
        except LookupError as error:
            raise HTTPException(404, "No such slide.") from error
        file.write_bytes(image)
    return FileResponse(file, media_type="image/webp", headers={"Cache-Control": "public, max-age=86400"})


app.mount("/", StaticFiles(directory=WEB, html=True), name="web")
