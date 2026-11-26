"""Cited crops: the rows of a page around a claim's value, with that value boxed.

Deterministic and free: it finds the number in the page's text layer, so it needs no model
call. A page without a text layer, or one that does not print the value, is returned whole.
"""

import io
import re
from pathlib import Path

from PIL import Image, ImageDraw

from pinout.gate import numbers_on
from pinout.ingest import Word, page_image, page_words

LINES_ABOVE = 4  # in line heights; enough to take in a table's column headings
LINES_BELOW = 2
PAD = 16  # pixels around the crop
VALUE_BOX = (11, 107, 71)  # the accent green of the web app
ROW_FILL = (255, 214, 10, 70)


def locate(words: list[Word], value: float, quote: str) -> tuple[Word, list[Word]] | None:
    """The word that prints `value` and the words on its row.

    Of several words that print it, the one whose row and the lines just above it share the
    most terms with `quote` wins, then the first on the page.
    """
    candidates = [w for w in words if abs(value) in numbers_on(w[0])]
    if not candidates:
        return None
    terms = _terms(quote)

    def near(word: Word) -> set[str]:
        height = word[4] - word[2]
        band = [w for w in words if word[2] - 2 * height <= w[2] and w[4] <= word[4] + height]
        return _terms(" ".join(w[0] for w in band))

    best = max(candidates, key=lambda w: (len(terms & near(w)), -words.index(w)))
    return best, [w for w in words if _same_row(w, best)]


def cited_crop(doc_dir: Path, page: int, value: float, quote: str) -> bytes:
    """PNG of the rows around `value` on `page`, the value boxed; the whole page as a fallback."""
    image = Image.open(page_image(doc_dir, page)).convert("RGB")
    words = page_words(doc_dir, page)
    found = locate(words, value, quote)
    if found:
        word, row = found
        line = word[4] - word[2]
        left = min(w[1] for w in row) - PAD
        right = max(w[3] for w in row) + PAD
        across = [w for w in words if w[1] < right and w[3] > left]
        top = _clear(across, min(w[2] for w in row) - LINES_ABOVE * line - PAD, -1)
        bottom = _clear(across, max(w[4] for w in row) + LINES_BELOW * line + PAD, 1)
        box = (max(0, left), max(0, top), min(image.width, right), min(image.height, bottom))
        overlay = Image.new("RGBA", image.size)
        draw = ImageDraw.Draw(overlay)
        row_box = (min(w[1] for w in row), min(w[2] for w in row))
        draw.rectangle((*row_box, max(w[3] for w in row), max(w[4] for w in row)), ROW_FILL)
        draw.rectangle((word[1] - 4, word[2] - 4, word[3] + 4, word[4] + 4), None, VALUE_BOX, 3)
        image = Image.alpha_composite(image.convert("RGBA"), overlay).crop(box)
    out = io.BytesIO()
    image.save(out, format="PNG")
    return out.getvalue()


def _clear(words: list[Word], edge: float, direction: int) -> float:
    """Move a crop edge up (-1) or down (1) until it cuts through no word.

    Table cells set lines at different heights, so clearing one word can land the edge
    inside another; repeat until it is clear.
    """
    while cut := [w for w in words if w[2] < edge < w[4]]:
        if direction < 0:
            edge = min(w[2] for w in cut) - PAD / 2
        else:
            edge = max(w[4] for w in cut) + PAD / 2
    return edge


def _same_row(a: Word, b: Word) -> bool:
    """True when the two words overlap vertically by more than half the shorter one."""
    overlap = min(a[4], b[4]) - max(a[2], b[2])
    return overlap > 0.5 * min(a[4] - a[2], b[4] - b[2])


def _terms(text: str) -> set[str]:
    return {t for t in re.findall(r"[a-z]+", text.lower()) if len(t) > 1}
