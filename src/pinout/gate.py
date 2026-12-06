"""The citation gate: an answer may only cite values printed on pages read in this run."""

import re
from collections.abc import Callable

from pinout.ingest import Word
from pinout.schema import Answer

Page = tuple[str, int]

# A number that stands on its own, not the digits of a name such as ESP32, GPIO34 or VDD3P3.
# Leading-dot decimals (.004) and thousands separators (100,000) count. Signs are dropped:
# datasheets print minus as a hyphen, a minus sign or an en dash, and the text layer mixes them.
_NUMBER = re.compile(r"(?<![\w.])(\d{1,3}(?:,\d{3})+(?!\d)|\d*\.\d+|\d+)")


def numbers_on(text: str) -> set[float]:
    return {float(token.replace(",", "")) for token in _NUMBER.findall(text)}


def readable(text: str) -> bool:
    """False for an empty text layer, or one that pypdfium2 decodes to control characters.

    The second happens on the IRLZ44N's pages, which Docling's parser does read. Across the 434
    pages in datasheets.toml, such pages score 0.81 or less and every other page 0.958 or more.
    """
    chars = [c for c in text if not c.isspace()]
    return bool(chars) and sum(c.isprintable() for c in chars) / len(chars) > 0.9


def on_quoted_row(words: list[Word], value: float, quote: str) -> bool:
    """True when a row that prints `value` shares at least two words with `quote`.

    A row takes in the two lines above it, where a table's parameter name often sits. This
    keeps a claim to the row it quotes, not a page-number footer or another row's number.
    """
    terms = _terms(quote)
    for word in words:
        if abs(value) in numbers_on(word[0]):
            height = word[4] - word[2]
            band = [w for w in words if w[2] >= word[2] - 2 * height and w[4] <= word[4] + height]
            if len(terms & _terms(" ".join(w[0] for w in band))) >= 2:
                return True
    return False


def problems(
    answer: Answer,
    read: dict[Page, set[float]],
    texts: dict[Page, str],
    words: Callable[[Page], list[Word]] = lambda page: [],
) -> list[str]:
    """Return one line per claim that fails the gate; an empty list means it passes.

    `read` maps each page read in this run to the values the vision model read off it. Those
    values only count on pages without a readable text layer, where nothing else can be checked.
    `words` gives a page's words with their positions; where it has them, the value must also
    be in a row that matches the claim's quote.
    """
    if not answer.claims and not answer.abstain:
        return [
            "The answer cites no values. Read the pages that state them and cite each one, or "
            "set abstain if the datasheets do not answer the question."
        ]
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
        elif (
            readable(text)
            and (rows := words(page))
            and not on_quoted_row(rows, claim.value, claim.quote)
        ):
            issues.append(
                f"{where} prints {claim.value:g}, but not in a row that matches your quote; "
                "quote the row or sentence the value is printed in."
            )
    return issues


def _terms(text: str) -> set[str]:
    return {t for t in re.findall(r"[a-z]+", text.lower()) if len(t) > 1}
