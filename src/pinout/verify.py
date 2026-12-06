"""Check a cited value's column and unit against the page it cites, from the text layer alone.

The gate runs these checks on every answer, and `pinout verify` runs them on any claim, such
as one another tool or a person made.
"""

import re
import unicodedata

from pinout.crop import locate
from pinout.ingest import Word
from pinout.layout import column, lines
from pinout.schema import Claim

UNIT_LINES_ABOVE = 2  # a unit is often printed on a wrapped line above the value's


def check(claim: Claim, words: list[Word], units: bool = True) -> list[str]:
    """One line per problem with `claim`; empty when the page bears it out or cannot say.

    `words` are the cited page's words. A page without them, such as one with no text layer,
    cannot be checked this way and passes. The gate leaves `units` off: a table can print the
    unit in a cell that spans several rows, away from the value's line, and an answer cannot
    fix that.
    """
    found = locate(words, claim.value, claim.quote)
    if not words or found is None:
        return []
    word, _ = found
    page = lines(words)
    at = next(i for i, line in enumerate(page) if word in line)
    where = f"{claim.doc} page {claim.page}"
    issues = []
    printed = column(page, at, word)
    if printed and claim.column != printed:
        said = f"not {claim.column}" if claim.column else "and the claim names no column"
        issue = f"{where} prints {claim.value:g} under {printed.title()}, {said}"
        issue += f"; set column to {printed}."
        if printed == "typ":
            issue += (
                " A typical value is no limit: if the question needs one, abstain typical_only."
            )
        issues.append(issue)
    if (
        units
        and claim.unit
        and not unit_printed(claim.unit, page[max(0, at - UNIT_LINES_ABOVE) : at + 1])
    ):
        issues.append(
            f"{where} does not print {claim.unit} with {claim.value:g}; give the unit as printed "
            "next to the value."
        )
    return issues


def printed_column(claim: Claim, words: list[Word]) -> str:
    """The column the claim's value is printed under on its page, in the row it quotes."""
    found = locate(words, claim.value, claim.quote)
    if found is None:
        return ""
    page = lines(words)
    at = next(i for i, line in enumerate(page) if found[0] in line)
    return column(page, at, found[0])


def unit_printed(unit: str, near: list[list[Word]]) -> bool:
    """True when `unit` is printed in `near`, alone or fused to a number or a suffix such as
    the dc in mAdc. Spellings of micro, ohm and degree are folded together."""
    want = _fold(unit)
    for line in near:
        for word in line:
            token = _fold(word[0]).lstrip("0123456789.,±+-\u2013\u2212")
            if token.startswith(want):
                rest = token[len(want) :]
                if not rest[:1].isalpha() or rest in ("dc", "ac"):
                    return True
    return False


def _fold(text: str) -> str:
    text = unicodedata.normalize("NFKC", text).replace("µ", "μ").replace("u", "μ")
    return re.sub(r"[°�()\[\]]", "", text).replace("Ω", "ohm").replace("ohms", "ohm")
