from test_layout import TABLE, row

from pinout.ingest import Word
from pinout.schema import Claim, Column
from pinout.verify import check, unit_printed


def claim(value: float, column: Column = "", unit: str = "mA") -> Claim:
    return Claim(
        value=value, unit=unit, doc="esp32", page=52, quote="IOH source current", column=column
    )


def test_a_claim_in_the_column_it_names_passes() -> None:
    assert check(claim(40, "typ"), TABLE) == []


def test_a_typical_value_cited_as_a_maximum_is_caught_and_pointed_at_abstaining() -> None:
    [issue] = check(claim(40, "max"), TABLE)
    assert "prints 40 under Typ, not max" in issue
    assert "abstain typical_only" in issue


def test_a_claim_that_names_no_column_is_told_which_one() -> None:
    [issue] = check(claim(28, ""), TABLE)
    assert "under Max" in issue and "set column to max" in issue


def test_a_unit_not_printed_with_the_value_is_caught_unless_units_are_off() -> None:
    [issue] = check(claim(40, "typ", unit="A"), TABLE)
    assert "does not print A with 40" in issue
    assert check(claim(40, "typ", unit="A"), TABLE, units=False) == []


def test_a_page_without_words_cannot_be_checked_and_passes() -> None:
    assert check(claim(40, "max"), []) == []


def test_unit_printed_folds_spellings_and_suffixes() -> None:
    def near(text: str) -> list[list[Word]]:
        return [row(0, *((t, 30.0 * i) for i, t in enumerate(text.split())))]

    assert unit_printed("µA", near("Deep-sleep 10 uA"))
    assert unit_printed("mA", near("Collector Current 600 mAdc"))
    assert unit_printed("mA", near("500mA-rated collector current"))
    assert unit_printed("Ω", near("RSENSE = 0.2 Ω."))
    assert not unit_printed("A", near("40 mA"))
