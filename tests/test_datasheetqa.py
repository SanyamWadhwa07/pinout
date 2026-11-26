import json
from pathlib import Path

import pypdfium2 as pdfium
import pytest

from pinout.cli import _home
from pinout.gate import numbers_on, readable

QUESTIONS = [
    json.loads(line)
    for line in Path("eval/datasheetqa.jsonl").read_text(encoding="utf-8").splitlines()
]
HAVE_PDFS = all((_home() / f"{a['doc']}.pdf").exists() for q in QUESTIONS for a in q["answers"])


def test_questions_are_well_formed() -> None:
    assert len({q["id"] for q in QUESTIONS}) == len(QUESTIONS)
    for q in QUESTIONS:
        assert q["type"] in {"text", "table", "diagram"}
        for a in q["answers"]:
            assert set(a) == {"value", "unit", "doc", "pages"}
            assert a["pages"]


@pytest.mark.skipif(not HAVE_PDFS, reason="run `pinout fetch` first")
def test_every_answer_is_printed_on_every_page_it_cites() -> None:
    """Pages without a readable text layer were checked by eye on the page image instead."""
    for q in QUESTIONS:
        for a in q["answers"]:
            pdf = pdfium.PdfDocument(_home() / f"{a['doc']}.pdf")
            for page in a["pages"]:
                text = pdf[page - 1].get_textpage().get_text_range()
                if readable(text):
                    assert abs(a["value"]) in numbers_on(text), (q["id"], a["doc"], page)
