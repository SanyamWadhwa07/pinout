from pinout.gate import Page, numbers_on, problems, readable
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
