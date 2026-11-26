from pinout.search import best_window, rrf


def test_rrf_rewards_items_both_rankings_agree_on() -> None:
    fused = rrf([[1, 2, 3], [3, 1, 4]])
    assert sorted(fused, key=lambda i: -fused[i]) == [1, 3, 2, 4]


def test_rrf_score_is_reciprocal_rank() -> None:
    assert rrf([[7]], k=60) == {7: 1 / 61}


def test_best_window_shows_the_part_of_the_page_that_matches() -> None:
    text = "Contents " * 50 + "IOH High-level source current 40 mA " + "Revision history " * 50
    assert "source current 40 mA" in best_window(text, "GPIO source current", size=8)
