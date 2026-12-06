from pinout.gate import Page, numbers_on, problems, readable
from pinout.ingest import Word
from pinout.schema import Answer, Claim

EN_DASH = chr(0x2013)
GARBLED = "\x01\x04\x05\x01\x06\x07\x08 \x06 \x0e\x04\x05 47"
TEXTS = {
    ("esp32", 5): "IOH source current VDD = 3.3 V 40 mA",
    ("esp32", 6): "Pin layout",
    ("esp32", 7): f"Topr {EN_DASH}40 to 125",
    ("irlz44n", 1): GARBLED,
}


def answer(value: float, page: int = 5, unit: str = "mA", doc: str = "esp32") -> Answer:
    claim = Claim(value=value, unit=unit, doc=doc, page=page, quote="IOH ... 40 mA")
    return Answer(answer="No.", claims=[claim])


def read(*pages: Page, values: set[float] | None = None) -> dict[Page, set[float]]:
    return {page: set(values or ()) for page in pages}


def test_passes_when_page_was_read_and_value_is_on_it() -> None:
    assert problems(answer(40), read(("esp32", 5)), TEXTS) == []


def test_rejects_a_page_not_read_in_this_run() -> None:
    [issue] = problems(answer(40), read(("esp32", 6)), TEXTS)
    assert "esp32 page 5 was not read" in issue


def test_rejects_a_value_not_printed_on_the_cited_page() -> None:
    [issue] = problems(answer(40, page=6), read(("esp32", 5), ("esp32", 6)), TEXTS)
    assert "40 mA is not printed on esp32 page 6" in issue


def test_rejects_a_converted_value() -> None:
    assert problems(answer(0.04, unit="A"), read(("esp32", 5)), TEXTS)


def test_rejects_an_answer_with_no_claims() -> None:
    assert problems(Answer(answer="No.", claims=[]), {}, TEXTS)


def test_accepts_negative_values_printed_with_an_en_dash() -> None:
    assert problems(answer(-40, page=7, unit="°C"), read(("esp32", 7)), TEXTS) == []


def test_a_readable_page_ignores_what_the_vision_model_read() -> None:
    assert problems(answer(41, page=6), read(("esp32", 6), values={41}), TEXTS)


def test_an_unreadable_page_accepts_only_a_value_read_off_it_in_this_run() -> None:
    claim = answer(47, page=1, unit="A", doc="irlz44n")
    assert problems(claim, read(("irlz44n", 1), values={47}), TEXTS) == []
    assert problems(claim, read(("irlz44n", 1), values={33}), TEXTS)


def test_readable() -> None:
    assert readable(TEXTS[("esp32", 5)])
    assert not readable(GARBLED)
    assert not readable("  \n ")


def test_numbers_on_does_not_split_digits() -> None:
    assert numbers_on("1.5 A, 140 mA, 3.3V") == {1.5, 140.0, 3.3}
    assert 40.0 not in numbers_on("140 mA")


def test_numbers_on_skips_digits_inside_names() -> None:
    assert numbers_on("ESP32 GPIO34 VDD3P3_CPU ADC2_CH8") == set()


def test_numbers_on_reads_leading_dots_and_thousands_separators() -> None:
    assert numbers_on("R = .004 Ω, 100,000 cycles, pins 10,11") == {0.004, 100000.0, 10.0, 11.0}


def test_rejects_a_number_that_is_only_part_of_a_name() -> None:
    texts = {("esp32", 5): "ESP32 Series Datasheet. IOH source current 40 mA"}
    assert problems(answer(32), read(("esp32", 5)), texts)


# A table row and a page-number footer, as word boxes: text, left, top, right, bottom.
ROWS: list[Word] = [
    ("High-level", 20, 100, 90, 112),
    ("source", 95, 100, 140, 112),
    ("current", 145, 100, 200, 112),
    ("40", 400, 100, 415, 112),
    ("mA", 430, 100, 450, 112),
    ("Espressif", 20, 900, 90, 912),
    ("Systems", 95, 900, 150, 912),
    ("52", 500, 900, 515, 912),
]
ROW_TEXT = {("esp32", 5): " ".join(w[0] for w in ROWS)}


def claim(value: float, quote: str) -> Answer:
    return Answer(
        answer="No.",
        claims=[Claim(value=value, unit="mA", doc="esp32", page=5, quote=quote)],
    )


def test_a_value_must_be_in_a_row_that_matches_its_quote() -> None:
    def words(page: Page) -> list[Word]:
        return ROWS

    quoted = claim(40, "High-level source current 40 mA")
    assert problems(quoted, read(("esp32", 5)), ROW_TEXT, words) == []
    [issue] = problems(claim(52, "IOH source current 52 mA"), read(("esp32", 5)), ROW_TEXT, words)
    assert "not in a row that matches your quote" in issue


def test_accepts_an_abstention_without_claims() -> None:
    abstained = Answer(answer="The datasheet does not say.", claims=[], abstain="not_printed")
    assert problems(abstained, {}, TEXTS) == []
