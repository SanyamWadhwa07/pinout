import itertools
import json
from pathlib import Path

from conftest import WritePdf

from pinout.ingest import RENDER_SCALE, ingest, page_words


def test_ingest_keeps_each_words_box_on_the_rendered_page(
    tmp_path: Path, write_pdf: WritePdf
) -> None:
    write_pdf(tmp_path / "part.pdf", ["IOH 40 mA"])

    assert ingest(tmp_path / "part.pdf", tmp_path / "part") == 1

    words = page_words(tmp_path / "part", 1)
    assert [w[0] for w in words] == ["IOH", "40", "mA"]
    assert json.loads((tmp_path / "part" / "text.json").read_text()) == ["IOH 40 mA"]
    _, left, top, _, bottom = words[0]
    # Baseline 70 pt up a 100 pt page: the glyphs sit just above 30 pt from the top.
    assert abs(left - 20 * RENDER_SCALE) < 2
    assert 20 * RENDER_SCALE < top < bottom <= 30 * RENDER_SCALE + 1
    assert all(a[3] < b[1] for a, b in itertools.pairwise(words))


def test_page_words_is_empty_for_an_index_without_boxes(tmp_path: Path) -> None:
    assert page_words(tmp_path, 1) == []
