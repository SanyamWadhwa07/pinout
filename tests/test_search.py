import json
from pathlib import Path

import torch

from pinout.search import Library, rrf


def test_rrf_rewards_items_both_rankings_agree_on() -> None:
    fused = rrf([[1, 2, 3], [3, 1, 4]])
    assert sorted(fused, key=lambda i: -fused[i]) == [1, 3, 2, 4]


def test_rrf_score_is_reciprocal_rank() -> None:
    assert rrf([[7]], k=60) == {7: 1 / 61}


class FakeVisual:
    def embed_query(self, query: str) -> torch.Tensor:
        return torch.ones(1, 2)


class FakeEmbedder:
    def embed_query(self, query: str) -> torch.Tensor:
        return torch.tensor([1.0, 0.0])

    def embed_page(self, text: str) -> torch.Tensor:
        """Only a page about current means what the query asks."""
        return torch.tensor([[1.0, 0.0] if "current" in text else [0.0, 1.0]])


def library(tmp_path: Path, pages: dict[str, list[str]]) -> Library:
    """Every page gets the same visual score."""
    for doc, texts in pages.items():
        (tmp_path / doc).mkdir()
        (tmp_path / doc / "text.json").write_text(json.dumps(texts))
        torch.save([torch.ones(1, 2) for _ in texts], tmp_path / doc / "visual.pt")
    return Library(tmp_path, list(pages), FakeVisual(), FakeEmbedder())  # type: ignore[arg-type]


def test_bm25_matches_a_part_number_inside_a_longer_one(tmp_path: Path) -> None:
    lib = library(tmp_path, {"a": ["general notes"], "b": ["SN74HC595 shift register"]})
    assert lib.rank_text("74HC595") == [1]


def test_a_page_that_shares_no_word_is_found_by_meaning(tmp_path: Path) -> None:
    lib = library(tmp_path, {"a": ["general notes", "output current rating"]})
    assert lib.rank_text("how many amps") == []
    assert lib.search("how many amps")[0].page == 2


def test_colsmol_votes_only_where_the_text_cannot_be_read(tmp_path: Path) -> None:
    lib = library(tmp_path, {"a": ["general notes", "output current rating", ""]})
    lib.rank_visual = lambda query, depth=20: [0, 2, 1]  # type: ignore[method-assign]
    scores = {hit.page: hit.score for hit in lib.search("how many amps")}
    assert scores == {2: round(1 / 61, 4), 1: round(1 / 62, 4), 3: round(1 / 62, 4)}


def test_text_vectors_are_saved_with_the_index(tmp_path: Path) -> None:
    library(tmp_path, {"a": ["output current rating"]})
    assert torch.load(tmp_path / "a" / "text.pt")[0].tolist() == [[1.0, 0.0]]
