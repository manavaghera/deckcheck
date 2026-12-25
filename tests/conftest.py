import io
import os
import re
import sys
import tempfile
from pathlib import Path

os.environ["DECKCHECK_DATA"] = tempfile.mkdtemp(prefix="deckcheck-test-")   # never touch real data
sys.path.insert(0, str(Path(__file__).parents[1] / "src"))

import numpy as np
import pytest
from reportlab.lib.utils import ImageReader
from reportlab.pdfgen import canvas

from deckcheck.reader import read_deck

SLIDES = [
    ["Tidepool Demo", "Scheduling software for swim schools"],
    ["Why we win", "Gross margins of 83%+", "10K+ subscribers in April 2024", "We are the world leader in swim software"],
    ["Metrics, June 2024", "Revenue run rate: ~$10.8 million", "Paying subscribers: ~13,500",
     "Average monthly revenue per subscriber: ~$93"],
    ["More metrics", "Gross margins: ~82%", "Monthly visits: 1.25 million"],
    ["The round", "We are raising $20-25 million from new investors"],
]


def make_pdf(slides=SLIDES, picture_on: int | None = None) -> bytes:
    buffer = io.BytesIO()
    pdf = canvas.Canvas(buffer, pagesize=(960, 540))
    for n, lines in enumerate(slides, 1):
        if n == picture_on:
            from PIL import Image
            pdf.drawImage(ImageReader(Image.new("RGB", (96, 54), "#cde")), 0, 0, 960, 540)
        for i, line in enumerate(lines):
            pdf.setFont("Helvetica", 44 if i == 0 else 28)
            pdf.drawString(60, 440 - i * 70, line)
        pdf.showPage()
    pdf.save()
    return buffer.getvalue()


@pytest.fixture
def pdf() -> bytes:
    return make_pdf()


@pytest.fixture
def deck(pdf):
    return read_deck(pdf, "demo")


class WordEmbedder:
    """A stand-in for the real model: hashes words into a vector. Fast and repeatable."""

    def _vectors(self, texts):
        out = np.zeros((len(texts), 256), dtype=np.float32)
        for row, text in enumerate(texts):
            for word in re.findall(r"[a-z]+", text.lower()):
                out[row, sum(map(ord, word)) % 256] += 1
        return out

    passages = queries = _vectors


@pytest.fixture
def embedder():
    return WordEmbedder()
