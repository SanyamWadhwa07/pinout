"""Hybrid page search: colSmol late interaction and BM25, fused by reciprocal rank."""

import logging
import re
from collections.abc import Sequence
from pathlib import Path

import bm25s
import torch

from pinout.gate import readable
from pinout.ingest import page_texts
from pinout.schema import PageHit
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


def hybrid(visual: list[int], text: list[int], unreadable: set[int]) -> dict[int, float]:
    """RRF of the visual and BM25 rankings, where BM25 abstains on pages it cannot read.

    A page without a readable text layer gets no BM25 vote, so plain RRF ranks it below every
    page both retrievers can see. On such a page the visual vote counts for both.
    """
    fused = rrf([visual, [i for i in text if i not in unreadable]])
    for rank, i in enumerate(visual, start=1):
        if i in unreadable:
            fused[i] = 2.0 / (RRF_K + rank)
    return fused


def best_window(text: str, query: str, size: int = 40) -> str:
    """The run of `size` words, starting just before a query term, with the most distinct terms.

    Starting near a term rather than anywhere keeps the words after it, where values are printed.
    """
    words = text.split()
    terms = set(_tokens([query])[0])
    lowered = [w.lower().strip(".,:;()") for w in words]
    starts = [max(0, i - 3) for i, w in enumerate(lowered) if w in terms] or [0]
    start = max(starts, key=lambda i: len(terms.intersection(lowered[i : i + size])))
    return " ".join(words[start : start + size])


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


def part_numbers(text: str) -> set[str]:
    """Words that look like part numbers: letters and digits mixed, at least 4 long."""
    words = re.findall(r"[a-z0-9]+", text.lower())
    return {w for w in words if len(w) >= 4 and re.search(r"\d", w) and re.search(r"[a-z]", w)}


class Library:
    """Every indexed page of the given datasheets, searchable as one corpus."""

    def __init__(self, index_dir: Path, docs: list[str], visual: VisualIndex) -> None:
        self.visual = visual
        self.pages: list[tuple[str, int]] = []
        self.texts: dict[tuple[str, int], str] = {}
        self.embeddings: list[torch.Tensor] = []
        for doc in docs:
            doc_dir = index_dir / doc
            self.embeddings += torch.load(doc_dir / "visual.pt")
            for page, text in enumerate(page_texts(doc_dir), start=1):
                self.pages.append((doc, page))
                self.texts[(doc, page)] = text
        self.unreadable = {i for i, p in enumerate(self.pages) if not readable(self.texts[p])}
        self.parts = {doc: part_numbers(doc) for doc in docs}
        # A spec table rarely names its own part; the datasheet id in front of every page does.
        self.bm25 = bm25s.BM25()
        self.bm25.index(
            _tokens([f"{d} {self.texts[(d, p)]}" for d, p in self.pages]), show_progress=False
        )

    def named(self, query: str) -> set[str]:
        """The datasheets whose part number the query names, e.g. `BC337` or `CMLT3820G`."""
        asked = part_numbers(query)
        return {
            doc
            for doc, parts in self.parts.items()
            if any(a in p or p in a for a in asked for p in parts)
        }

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

    def search(self, query: str, k: int = 5, depth: int = 20, route: bool = True) -> list[PageHit]:
        """The best `k` pages. A query that names a part searches only that part's datasheets."""
        visual, text = self.rank_visual(query, len(self.pages)), self.rank_text(query, depth * 5)
        named = self.named(query) if route else set()
        if named:
            visual = [i for i in visual if self.pages[i][0] in named]
            text = [i for i in text if self.pages[i][0] in named]
        fused = hybrid(visual[:depth], text[:depth], self.unreadable)
        hits = []
        for i in sorted(fused, key=lambda i: -fused[i])[:k]:
            doc, page = self.pages[i]
            snippet = best_window(self.texts[(doc, page)], query)
            hits.append(PageHit(doc=doc, page=page, score=round(fused[i], 4), snippet=snippet))
        return hits
