"""Step 2b. Search the pieces by meaning and by exact words, then combine both rankings.

Meaning search (embeddings) finds "ARR" when asked about revenue. Word search finds exact
numbers and names, which embeddings are bad at. The two rankings are merged with
reciprocal rank fusion.
"""
from __future__ import annotations

import math
import re
from collections import Counter
from dataclasses import dataclass
from functools import lru_cache
from typing import Protocol

import numpy as np

from .chunks import Chunk
from .config import DATA, EMBED_MODEL

_WORD = re.compile(r"[a-z]+|\d+(?:[.,]\d+)*%?")
_COMMON = frozenset("a an and any are as at be been by can could did do does for from had has have how i in is it its many "
                    "me much my of on or our s so such t than that the their them there these they this those to us was "
                    "we were what when where which who whom whose why will with would you your company deck make".split())


class Embedder(Protocol):
    def passages(self, texts: list[str]) -> np.ndarray: ...
    def queries(self, texts: list[str]) -> np.ndarray: ...


class LocalEmbedder:
    """A small open model that runs on the CPU. No key, no cost, nothing leaves the computer."""

    def __init__(self) -> None:
        from fastembed import TextEmbedding
        self._model = TextEmbedding(EMBED_MODEL, cache_dir=str(DATA / "models"))

    def passages(self, texts: list[str]) -> np.ndarray:
        return np.array(list(self._model.embed(texts)), dtype=np.float32)

    def queries(self, texts: list[str]) -> np.ndarray:
        return np.array(list(self._model.query_embed(texts)), dtype=np.float32)


@lru_cache(maxsize=1)
def local_embedder() -> LocalEmbedder:
    return LocalEmbedder()


@dataclass
class Hit:
    chunk: Chunk
    meaning: float      # cosine similarity, 0-1
    words: float        # keyword score (BM25)
    score: float        # merged rank score, best possible = 1

    def as_dict(self) -> dict:
        return {"id": self.chunk.id, "page": self.chunk.page, "text": self.chunk.text,
                "meaning": round(self.meaning, 3), "words": round(self.words, 2),
                "score": round(self.score, 3)}


class DeckIndex:
    def __init__(self, chunks: list[Chunk], embedder: Embedder | None = None):
        self.chunks = chunks
        self.embedder = embedder or local_embedder()
        self.vectors = _unit(self.embedder.passages([c.for_embedding for c in chunks]))
        self._terms = [Counter(_words(c.for_embedding)) for c in chunks]
        self._lengths = np.array([sum(t.values()) for t in self._terms], dtype=np.float32)
        self._df = Counter(word for terms in self._terms for word in terms)

    def search(self, queries: list[str], top: int = 6, skip: set[str] = frozenset()) -> list[Hit]:
        """Search with several phrasings of one question and merge the results."""
        meaning = np.max(_unit(self.embedder.queries(queries)) @ self.vectors.T, axis=0)
        words = np.max([self._bm25(q) for q in queries], axis=0)
        score = (_rank_score(meaning) + _rank_score(words) * (words > 0)) / 2
        order = [i for i in np.argsort(-score, kind="stable") if self.chunks[i].id not in skip]
        return [Hit(self.chunks[i], float(meaning[i]), float(words[i]), float(score[i])) for i in order[:top]]

    def search_each(self, queries: list[str], each: int) -> list[Hit]:
        """Search for different things: the best few pieces for each query, without repeats."""
        best: dict[str, Hit] = {}
        for query in queries:
            for hit in self.search([query], each):
                if hit.chunk.id not in best or hit.score > best[hit.chunk.id].score:
                    best[hit.chunk.id] = hit
        return sorted(best.values(), key=lambda h: -h.score)

    def closeness(self, query: str, texts: list[str]) -> list[float]:
        """How close in meaning a query is to each text, 0-1."""
        return (_unit(self.embedder.queries([query])) @ _unit(self.embedder.passages(texts)).T)[0].tolist()

    def likeness(self, texts: list[str]) -> np.ndarray:
        """How close in meaning every text is to every other text, 0-1."""
        vectors = _unit(self.embedder.passages(texts))
        return vectors @ vectors.T

    def _bm25(self, query: str, k: float = 1.4, b: float = 0.6) -> np.ndarray:
        scores = np.zeros(len(self.chunks), dtype=np.float32)
        average = float(self._lengths.mean()) or 1.0
        for word in set(_words(query)):
            if not self._df[word]:
                continue
            idf = math.log(1 + (len(self.chunks) - self._df[word] + 0.5) / (self._df[word] + 0.5))
            tf = np.array([t[word] for t in self._terms], dtype=np.float32)
            scores += idf * tf * (k + 1) / (tf + k * (1 - b + b * self._lengths / average))
        return scores


def _words(text: str) -> list[str]:
    return [w[:-1] if len(w) > 3 and w.endswith("s") and w.isalpha() else w
            for w in _WORD.findall(text.lower()) if w not in _COMMON]


def _unit(vectors: np.ndarray) -> np.ndarray:
    return vectors / np.maximum(np.linalg.norm(vectors, axis=1, keepdims=True), 1e-9)


def _rank_score(values: np.ndarray, k: int = 10) -> np.ndarray:
    ranks = np.empty(len(values), dtype=np.float32)
    ranks[np.argsort(-values, kind="stable")] = np.arange(len(values))
    return (k / (k + ranks)).astype(np.float32)
