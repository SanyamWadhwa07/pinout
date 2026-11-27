import json
from pathlib import Path

import torch

from pinout.search import Library, best_window, hybrid, rrf


def test_rrf_rewards_items_both_rankings_agree_on() -> None:
    fused = rrf([[1, 2, 3], [3, 1, 4]])
    assert sorted(fused, key=lambda i: -fused[i]) == [1, 3, 2, 4]


def test_rrf_score_is_reciprocal_rank() -> None:
    assert rrf([[7]], k=60) == {7: 1 / 61}


def test_best_window_shows_the_part_of_the_page_that_matches() -> None:
    text = "Contents " * 50 + "IOH High-level source current 40 mA " + "Revision history " * 50
    assert "source current 40 mA" in best_window(text, "GPIO source current", size=8)


def test_hybrid_lets_bm25_abstain_on_a_page_it_cannot_read() -> None:
    visual, text = [9, 1, 2], [1, 2, 9]
    assert sorted(rrf([visual, text]), key=lambda i: -rrf([visual, text])[i])[0] == 1
    fused = hybrid(visual, text, unreadable={9})
    assert max(fused, key=lambda i: fused[i]) == 9
    assert fused[1] == rrf([visual, text])[1]


class FakeVisual:
    def embed_query(self, query: str) -> torch.Tensor:
        return torch.ones(1, 2)


def library(tmp_path: Path, pages: dict[str, list[str]]) -> Library:
    """Every page gets the same visual score, so only BM25 and routing order the hits."""
    for doc, texts in pages.items():
        (tmp_path / doc).mkdir()
        (tmp_path / doc / "text.json").write_text(json.dumps(texts))
        torch.save([torch.ones(1, 2) for _ in texts], tmp_path / doc / "visual.pt")
    return Library(tmp_path, list(pages), FakeVisual())  # type: ignore[arg-type]


def test_bm25_matches_a_part_number_inside_a_longer_one(tmp_path: Path) -> None:
    lib = library(tmp_path, {"a": ["general notes"], "b": ["SN74HC595 shift register"]})
    assert lib.rank_text("74HC595") == [1]
