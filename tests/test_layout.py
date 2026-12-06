from pinout.ingest import Word
from pinout.layout import columns_of, lines, matching_rows


def row(y: float, *cells: tuple[str, float]) -> list[Word]:
    """Words on one line at height `y`, each (text, left edge), 20 px wide and 10 px tall."""
    return [(text, x, y, x + 20, y + 10) for text, x in cells]


# A spec table: the Typ column sits at x = 300, Max at 400.
TABLE = [
    *row(0, ("Table", 0), ("5-3", 40)),
    *row(20, ("Parameter", 0), ("Min", 200), ("Typ", 300), ("Max", 400), ("Unit", 500)),
    *row(40, ("IOH", 0), ("source", 40), ("current", 100), ("40", 302), ("mA", 500)),
    *row(60, ("IOL", 0), ("sink", 40), ("current", 100), ("28", 401), ("mA", 500)),
    *row(80, ("Pin", 0), ("capacitance", 40), ("2", 300), ("pF", 500)),
]


def test_lines_groups_words_by_height_and_orders_them_left_to_right() -> None:
    words = [("b", 50, 0, 60, 10), ("a", 0, 1, 10, 11), ("c", 0, 30, 10, 40)]
    assert [[w[0] for w in line] for line in lines(words)] == [["a", "b"], ["c"]]


def test_columns_of_finds_the_heading_above_a_value() -> None:
    assert columns_of(TABLE, 40) == {"typ"}
    assert columns_of(TABLE, 28) == {"max"}


def test_a_number_outside_a_min_typ_max_table_has_no_column() -> None:
    words = row(0, ("Deep-sleep", 0), ("10", 100), ("µA", 130))
    assert columns_of(words, 10) == {""}


def test_matching_rows_tags_numbers_with_their_column() -> None:
    rows = matching_rows(TABLE, "GPIO source current", n=1)
    assert "IOH source current 40[typ] mA" in rows
    assert "Typ" in rows  # the heading line is within the context kept around the match
