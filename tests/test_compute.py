import pint
import pytest

from pinout.compute import compute


def test_ratio_across_prefixes() -> None:
    assert compute("1.2 A / 40 mA") == "30"


def test_comparison_converts_units() -> None:
    assert compute("40 mA >= 1.2 A") == "False"
    assert compute("1.5 A > 1200 mA") == "True"


def test_sum_keeps_the_left_unit() -> None:
    assert compute("40 mA + 1.2 A") == "1240 mA"


def test_mismatched_dimensions_raise() -> None:
    with pytest.raises(pint.DimensionalityError):
        compute("1 A + 1 V")


def test_python_is_not_evaluated() -> None:
    with pytest.raises(Exception):  # noqa: B017 - pint raises a different type per bad token
        compute("__import__('os').getcwd()")
