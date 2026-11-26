import json
from pathlib import Path

import torch

from pinout.search import Library, best_window, hybrid, part_numbers, rrf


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


def test_part_numbers_mix_letters_and_digits() -> None:
    assert part_numbers("Is the SN74HC595 5 V tolerant, like the BC337-25?") == {
        "sn74hc595",
        "bc337",
    }
    assert part_numbers("transistor-CentralSemiconductorCorp_CMLT3820GTR") == {"cmlt3820gtr"}


def test_a_query_naming_a_part_searches_only_its_datasheet(tmp_path: Path) -> None:
    lib = library(
        tmp_path,
        {
            "sn74hc595": ["Absolute maximum ratings: supply voltage 7 V"],
            "uln2003a": ["Absolute maximum ratings: supply voltage 50 V", "Pinout"],
        },
    )
    assert lib.named("What is the 74HC595's maximum supply voltage?") == {"sn74hc595"}
    hits = lib.search("What is the 74HC595's maximum supply voltage?", k=3)
    assert [(h.doc, h.page) for h in hits] == [("sn74hc595", 1)]
    unrouted = lib.search("What is the 74HC595's maximum supply voltage?", k=3, route=False)
    assert len(unrouted) == 3


def test_bm25_matches_a_part_number_inside_a_longer_one(tmp_path: Path) -> None:
    lib = library(tmp_path, {"a": ["general notes"], "b": ["SN74HC595 shift register"]})
    assert lib.rank_text("74HC595") == [1]
