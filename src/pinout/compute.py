"""Unit-safe arithmetic, so comparisons are not left to the model."""

import re

import pint

_ureg = pint.UnitRegistry()

# pint reads `1.2 A / 40 mA` as `(1.2 A / 40) mA`, so each number and its unit are grouped first.
_QUANTITY = re.compile(r"(\d+(?:\.\d+)?(?:e-?\d+)?)\s*([A-Za-zµΩ°]+)")
_COMPARISONS = (">=", "<=", ">", "<")


def _parse(expr: str) -> pint.Quantity:
    quantity = _ureg.parse_expression(_QUANTITY.sub(r"(\1 \2)", expr))
    return quantity if isinstance(quantity, pint.Quantity) else _ureg.Quantity(quantity)


def compute(expr: str) -> str:
    """Evaluate an expression such as `1.2 A / 40 mA` or `40 mA >= 1.2 A`.

    pint parses the expression with its own tokenizer, never Python's eval, so model
    input cannot run code. Mismatched dimensions raise instead of giving a number.
    """
    for op in _COMPARISONS:
        if op in expr:
            left, right = (_parse(side) for side in expr.split(op, 1))
            holds = {">=": left >= right, "<=": left <= right, ">": left > right, "<": left < right}
            return str(bool(holds[op]))
    quantity = _parse(expr)
    if quantity.dimensionless:
        return f"{quantity.to('dimensionless').magnitude:g}"
    return f"{quantity:~g}"
