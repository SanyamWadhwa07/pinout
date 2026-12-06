"""Lines and min/typ/max columns from a page's word boxes, with no model call."""

import re

from bm25s.stopwords import STOPWORDS_EN

from pinout.gate import numbers_on
from pinout.ingest import Word

Line = list[Word]

# Table headings for the three columns datasheets print limits in.
_HEADINGS = {
    "min": "min",
    "minimum": "min",
    "typ": "typ",
    "typical": "typ",
    "nom": "typ",
    "max": "max",
    "maximum": "max",
}
CONTEXT = 2  # lines kept above and below each matching line


def lines(words: list[Word]) -> list[Line]:
    """The page's words grouped into lines, top to bottom, each line left to right."""
    out: list[Line] = []
    for word in sorted(words, key=lambda w: ((w[2] + w[4]) / 2, w[1])):
        if out and abs(_middle(out[-1][-1]) - _middle(word)) < (word[4] - word[2]) / 2:
            out[-1].append(word)
        else:
            out.append([word])
    return [sorted(line, key=lambda w: w[1]) for line in out]


def column(page: list[Line], line: int, word: Word) -> str:
    """ "min", "typ" or "max" if `word` sits under that heading of the nearest table heading
    line above it, else ""."""
    for above in reversed(page[:line]):
        headings = [w for w in above if _heading(w[0])]
        if len(headings) >= 2:
            nearest = min(above, key=lambda w: abs(_centre(w) - _centre(word)))
            return _heading(nearest[0])
    return ""


def columns_of(words: list[Word], value: float) -> set[str]:
    """The columns `value` is printed under on a page, "" for a place that is in none."""
    page = lines(words)
    return {
        column(page, i, word)
        for i, line in enumerate(page)
        for word in line
        if abs(value) in numbers_on(word[0])
    }


def matching_rows(words: list[Word], question: str, n: int = 4) -> str:
    """The `n` lines that share the most terms with `question`, each with the lines around
    it, as text; a number under a min, typ or max heading is tagged, e.g. `40[typ]`."""
    page = lines(words)
    terms = _terms(question)
    scores = [len(terms & _terms(" ".join(w[0] for w in line))) for line in page]
    best = sorted(range(len(page)), key=lambda i: -scores[i])[:n]
    near = {j for i in best if scores[i] for j in range(i - CONTEXT, i + CONTEXT + 1)}
    keep = sorted(near & set(range(len(page))))
    out: list[str] = []
    last = -2
    for i in keep:
        if i > last + 1 and out:
            out.append("...")
        out.append(" ".join(_tagged(page, i, w) for w in page[i]))
        last = i
    return "\n".join(out)


def _tagged(page: list[Line], line: int, word: Word) -> str:
    tag = column(page, line, word) if numbers_on(word[0]) else ""
    return f"{word[0]}[{tag}]" if tag else word[0]


def _heading(text: str) -> str:
    return _HEADINGS.get(text.lower().strip(".:()"), "")


def _middle(word: Word) -> float:
    return (word[2] + word[4]) / 2


def _centre(word: Word) -> float:
    return (word[1] + word[3]) / 2


def _terms(text: str) -> set[str]:
    return {
        t for t in re.findall(r"[a-z0-9]+", text.lower()) if len(t) > 1 and t not in STOPWORDS_EN
    }
