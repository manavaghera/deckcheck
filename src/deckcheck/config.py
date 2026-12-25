"""Settings. Everything can be overridden from the environment or .env."""
import os
from pathlib import Path

from dotenv import dotenv_values, load_dotenv

ROOT = Path(__file__).resolve().parents[2]
load_dotenv(ROOT / ".env")

DATA = Path(os.getenv("DECKCHECK_DATA", ROOT / "data"))
WEB = ROOT / "web"
SAMPLES = ROOT / "samples"

# Tried in order: if one is out of free quota or overloaded, the next one is used. The free plan allows about
# 20 requests a day for each big model, so a deck uses them only to judge claims and suggest sums (3 requests).
MODELS = [m.strip() for m in os.getenv(
    "GEMINI_MODELS", "gemini-3.8-flash,gemini-3.7-flash,gemini-3.6-flash,gemini-3.5-flash-lite,gemini-3.1-flash-lite"
).split(",") if m.strip()]
# Copying words off a slide and naming numbers is easy work, so the small fast models go first.
EASY_MODELS = [m.strip() for m in os.getenv(
    "GEMINI_EASY_MODELS", "gemini-3.5-flash-lite,gemini-3.1-flash-lite,gemini-3.6-flash"
).split(",") if m.strip()]
THINKING = os.getenv("GEMINI_THINKING", "LOW")     # LOW, MEDIUM or HIGH. Code does the maths, so LOW is enough
EMBED_MODEL = os.getenv("EMBED_MODEL", "BAAI/bge-small-en-v1.5")

# The names this server may be opened under. Another website can point its own name at your computer, and would then
# be able to read your decks. Requests under any other name are refused, unless it is added here.
HOSTS = {"localhost", "127.0.0.1", "::1"} | {h.strip().lower() for h in os.getenv("DECKCHECK_HOSTS", "").split(",") if h.strip()}

MAX_PDF_MB = 40
MAX_PAGES = 80
PICTURE_BATCH = 9        # slides per vision request
PATIENCE_SECONDS = 25     # no answer yet? ask the next model as well
ANSWER_SECONDS = 60       # give up on a stuck request
MAX_TRIES = 10            # for one question, over all models
MIN_SECONDS_BETWEEN_CALLS = float(os.getenv("GEMINI_MIN_GAP", "4"))


def api_key() -> str:
    """Read each time, so a key added to .env works without a restart."""
    return (os.getenv("GEMINI_API_KEY") or os.getenv("GOOGLE_API_KEY")
            or dotenv_values(ROOT / ".env").get("GEMINI_API_KEY") or "").strip()
