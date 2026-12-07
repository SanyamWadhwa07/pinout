"""Hybrid page search: BM25 and bge text vectors, with colSmol for pages whose text cannot be
read, fused by reciprocal rank."""

import logging
import re
from collections.abc import Sequence
from pathlib import Path

import bm25s
import torch

from pinout.gate import readable
from pinout.ingest import Word, page_texts, page_words
from pinout.layout import matching_rows
from pinout.schema import PageHit
from pinout.textrag import TextEmbedder, text_vectors
from pinout.visual import VisualIndex, maxsim

logging.getLogger("bm25s").setLevel(logging.WARNING)  # bm25s sets its own logger to DEBUG

RRF_K = 60  # The constant from Cormack et al. (2009); it damps the weight of top ranks.


def rrf(rankings: Sequence[Sequence[int]], k: int = RRF_K) -> dict[int, float]:
    """Fuse ranked lists of item ids: each list adds 1 / (k + rank) to every item in it."""
    fused: dict[int, float] = {}
    for ranking in rankings:
        for rank, item in enumerate(ranking, start=1):
            fused[item] = fused.get(item, 0.0) + 1.0 / (k + rank)
    return fused


def _tokens(texts: list[str]) -> list[list[str]]:
    """BM25 tokens, plus the letter and digit runs of each mixed token, so `74HC595` matches
    `SN74HC595` and `BC337` stays apart from `BC338`."""
    tokens: list[list[str]] = bm25s.tokenize(
        texts, stopwords="en", return_ids=False, show_progress=False
    )
    return [[*words, *(p for w in words for p in _runs(w))] for words in tokens]


def _runs(word: str) -> list[str]:
    runs = re.findall(r"[a-z]+|[0-9]+", word)
    return runs if len(runs) > 1 else []


class Library:
    """Every indexed page of the given datasheets, searchable as one corpus."""

    def __init__(
        self, index_dir: Path, docs: list[str], visual: VisualIndex, embedder: TextEmbedder
    ) -> None:
        self.visual = visual
        self.embedder = embedder
        self.index_dir = index_dir
        self._words: dict[tuple[str, int], list[Word]] = {}
        self.pages: list[tuple[str, int]] = []
        self.texts: dict[tuple[str, int], str] = {}
        self.embeddings: list[torch.Tensor] = []
        self.vectors: list[torch.Tensor] = []
        for doc in docs:
            doc_dir = index_dir / doc
            self.embeddings += torch.load(doc_dir / "visual.pt")
            self.vectors += text_vectors(doc_dir, embedder)
            for page, text in enumerate(page_texts(doc_dir), start=1):
                self.pages.append((doc, page))
                self.texts[(doc, page)] = text
        self.unreadable = {i for i, p in enumerate(self.pages) if not readable(self.texts[p])}
        # A spec table rarely names its own part; the datasheet id in front of every page does.
        self.bm25 = bm25s.BM25()
        self.bm25.index(
            _tokens([f"{d} {self.texts[(d, p)]}" for d, p in self.pages]), show_progress=False
        )

    def rank_visual(self, query: str, depth: int = 20) -> list[int]:
        """Indexes into `pages`, best colSmol MaxSim score first."""
        scores = maxsim(self.visual.embed_query(query), self.embeddings)
        return sorted(range(len(self.pages)), key=lambda i: -scores[i])[:depth]

    def rank_text(self, query: str, depth: int = 20) -> list[int]:
        """Indexes into `pages`, best BM25 score first; pages sharing no term are left out."""
        ids, scores = self.bm25.retrieve(
            _tokens([query]), k=min(depth, len(self.pages)), show_progress=False
        )
        return [int(i) for i, s in zip(ids[0], scores[0], strict=True) if s > 0]

    def rank_meaning(self, query: str, depth: int = 20) -> list[int]:
        """Indexes into `pages`, best bge chunk first; pages with no readable text are left out."""
        vector = self.embedder.embed_query(query)
        scores = {
            i: float((chunks @ vector).max())
            for i, chunks in enumerate(self.vectors)
            if i not in self.unreadable
        }
        return sorted(scores, key=lambda i: -scores[i])[:depth]

    def search(self, query: str, k: int = 5, depth: int = 20) -> list[PageHit]:
        """Every page can get two votes: BM25's, and bge's or, where its text cannot be read,
        colSmol's. On readable pages colSmol's vote pulled the right table down the ranking."""
        fused = rrf([self.rank_text(query, depth), self.rank_meaning(query, depth)])
        visual = self.rank_visual(query, depth) if self.unreadable else []
        for rank, i in enumerate(visual, start=1):
            if i in self.unreadable:
                fused[i] = fused.get(i, 0.0) + 1.0 / (RRF_K + rank)
        hits = []
        for i in sorted(fused, key=lambda i: -fused[i])[:k]:
            doc, page = self.pages[i]
            rows = "" if i in self.unreadable else matching_rows(self.words(doc, page), query)
            hits.append(PageHit(doc=doc, page=page, score=round(fused[i], 4), rows=rows))
        return hits

    def words(self, doc: str, page: int) -> list[Word]:
        if (doc, page) not in self._words:
            self._words[(doc, page)] = page_words(self.index_dir / doc, page)
        return self._words[(doc, page)]
