"""The citation gate: an answer may only cite values printed on pages read in this run."""

import re

from pinout.schema import Answer

Page = tuple[str, int]

# Signs are dropped: datasheets print minus as a hyphen, a minus sign or an en dash, and the
# text layer mixes them.
_NUMBER = re.compile(r"(?<![\d.])\d+(?:\.\d+)?")


def numbers_on(text: str) -> set[float]:
    return {float(token) for token in _NUMBER.findall(text)}


def readable(text: str) -> bool:
    """False for an empty text layer, or one that decodes to control characters.

    The second happens when a PDF font has no Unicode map. Across the 434 pages in
    datasheets.toml, such pages score 0.81 or less and every other page 0.96 or more.
    """
    chars = [c for c in text if not c.isspace()]
    return bool(chars) and sum(c.isprintable() for c in chars) / len(chars) > 0.9


def problems(answer: Answer, read: dict[Page, set[float]], texts: dict[Page, str]) -> list[str]:
    """Return one line per claim that fails the gate; an empty list means it passes.

    `read` maps each page read in this run to the values the vision model read off it. Those
    values only count on pages without a readable text layer, where nothing else can be checked.
    """
    if not answer.claims:
        return ["The answer cites no values. Read the pages that state them and cite each one."]
    issues = []
    for claim in answer.claims:
        page = (claim.doc, claim.page)
        where = f"{claim.doc} page {claim.page}"
        text = texts.get(page, "")
        printed = numbers_on(text) if readable(text) else read.get(page, set())
        if page not in read:
            issues.append(f"{where} was not read in this run; call read_page on it first.")
        elif abs(claim.value) not in printed:
            issues.append(
                f"{claim.value:g} {claim.unit} is not printed on {where}; "
                "cite the page it is printed on, with the number as printed."
            )
    return issues
