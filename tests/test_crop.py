import io
import json
from pathlib import Path

from PIL import Image

from pinout.crop import cited_crop, locate
from pinout.ingest import Word

# Two table rows that both print 40, as on ESP32 datasheet page 52.
WORDS: list[Word] = [
    ("Low-level", 20, 100, 100, 120),
    ("sink", 110, 100, 150, 120),
    ("current", 160, 100, 230, 120),
    ("28", 400, 100, 420, 120),
    ("mA", 500, 100, 530, 120),
    ("High-level", 20, 200, 100, 220),
    ("source", 110, 200, 170, 220),
    ("current", 180, 200, 250, 220),
    ("40", 400, 200, 420, 220),
    ("mA", 500, 200, 530, 220),
    ("Storage", 20, 300, 90, 320),
    ("temperature", 100, 300, 200, 320),
    ("-40", 400, 300, 425, 320),
]


def page(tmp_path: Path, words: list[Word]) -> Path:
    (tmp_path / "pages").mkdir()
    Image.new("RGB", (600, 800), "white").save(tmp_path / "pages" / "0001.png")
    (tmp_path / "words.json").write_text(json.dumps([words]), encoding="utf-8")
    return tmp_path


def size(png: bytes) -> tuple[int, int]:
    return Image.open(io.BytesIO(png)).size


def test_locate_picks_the_row_the_quote_describes() -> None:
    found = locate(WORDS, 40, "Storage temperature -40 to 150")
    assert found is not None
    assert found[0][0] == "-40"
    found = locate(WORDS, 40, "High-level source current 40 mA")
    assert found is not None
    word, row = found
    assert word[0] == "40"
    assert [w[0] for w in row] == ["High-level", "source", "current", "40", "mA"]


def test_locate_without_the_value_on_the_page() -> None:
    assert locate(WORDS, 1200, "Cumulative IO output current") is None


def test_crop_is_the_rows_around_the_value(tmp_path: Path) -> None:
    width, height = size(cited_crop(page(tmp_path, WORDS), 1, 40, "source current"))
    assert width < 600
    assert height < 800
    assert height > 20 * 4  # the row and a few lines above it


def test_crop_edges_do_not_cut_through_a_line_of_text(tmp_path: Path) -> None:
    # The band reaches 4 lines (80 px) and 16 px of padding above the 40 row, to y = 104,
    # inside the Low-level row (100 to 120): the crop takes that whole row, from y = 92.
    png = cited_crop(page(tmp_path, WORDS), 1, 40, "High-level source current")
    assert size(png) == (546 - 4, 276 - 92)


def test_a_page_without_word_boxes_is_returned_whole(tmp_path: Path) -> None:
    assert size(cited_crop(page(tmp_path, []), 1, 40, "source current")) == (600, 800)
