from pinout.gate import numbers_on, problems
from pinout.schema import Answer, Claim

PAGE_TEXT = "IOH source current VDD = 3.3 V 40 mA"
TEXTS = {("esp32", 5): PAGE_TEXT, ("esp32", 6): "Pin layout", ("esp32", 7): "Topr \u201340 to 125"}


def answer(value: float, page: int = 5, unit: str = "mA") -> Answer:
    claim = Claim(value=value, unit=unit, doc="esp32", page=page, quote="IOH ... 40 mA")
    return Answer(answer="No.", claims=[claim])


def test_passes_when_page_was_read_and_value_is_on_it() -> None:
    assert problems(answer(40), {("esp32", 5)}, TEXTS) == []


def test_rejects_a_page_not_read_in_this_run() -> None:
    [issue] = problems(answer(40), {("esp32", 6)}, TEXTS)
    assert "esp32 page 5 was not read" in issue


def test_rejects_a_value_not_printed_on_the_cited_page() -> None:
    [issue] = problems(answer(40, page=6), {("esp32", 5), ("esp32", 6)}, TEXTS)
    assert "40 mA is not printed on esp32 page 6" in issue


def test_rejects_a_converted_value() -> None:
    assert problems(answer(0.04, unit="A"), {("esp32", 5)}, TEXTS)


def test_rejects_an_answer_with_no_claims() -> None:
    assert problems(Answer(answer="No.", claims=[]), set(), TEXTS)


def test_accepts_negative_values_printed_with_an_en_dash() -> None:
    assert problems(answer(-40, page=7, unit="°C"), {("esp32", 7)}, TEXTS) == []


def test_numbers_on_does_not_split_digits() -> None:
    assert numbers_on("1.5 A, 140 mA, 3.3V") == {1.5, 140.0, 3.3}
    assert 40.0 not in numbers_on("140 mA")
