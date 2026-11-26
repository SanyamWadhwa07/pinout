"""The citation gate: an answer may only cite values printed on pages read in this run."""

import re

from pinout.schema import Answer

# Signs are dropped: datasheets print minus as a hyphen, a minus sign or an en dash, and the
# text layer mixes them.
_NUMBER = re.compile(r"(?<![\d.])\d+(?:\.\d+)?")


def numbers_on(text: str) -> set[float]:
    return {float(token) for token in _NUMBER.findall(text)}


def problems(
    answer: Answer, read: set[tuple[str, int]], texts: dict[tuple[str, int], str]
) -> list[str]:
    """Return one line per claim that fails the gate; an empty list means it passes."""
    if not answer.claims:
        return ["The answer cites no values. Read the pages that state them and cite each one."]
    issues = []
    for claim in answer.claims:
        where = f"{claim.doc} page {claim.page}"
        if (claim.doc, claim.page) not in read:
            issues.append(f"{where} was not read in this run; call read_page on it first.")
        elif abs(claim.value) not in numbers_on(texts.get((claim.doc, claim.page), "")):
            issues.append(
                f"{claim.value:g} {claim.unit} is not printed on {where}; "
                "cite the page it is printed on, with the number as printed."
            )
    return issues
