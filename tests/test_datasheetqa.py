import hashlib
from pathlib import Path

import pypdfium2 as pdfium
import pytest

from pinout.cli import _home
from pinout.evaluate import SPLITS, load_questions
from pinout.gate import numbers_on, readable

QUESTIONS = {split: load_questions(split) for split in SPLITS}
HAVE_PDFS = all(
    (_home() / f"{a.doc}.pdf").exists()
    for qs in QUESTIONS.values()
    for q in qs
    for a in [*q.answers, *q.evidence]
)
REASONS = {"not_printed", "typical_only", "not_in_corpus"}


@pytest.mark.parametrize("split", SPLITS)
def test_questions_are_well_formed(split: str) -> None:
    qs = QUESTIONS[split]
    assert len({q.id for q in qs}) == len(qs)
    for q in qs:
        assert q.type in {"text", "table", "diagram"}
        if q.unanswerable:
            assert q.unanswerable in REASONS and not q.answers, q.id
            assert bool(q.evidence) == (q.unanswerable == "typical_only"), q.id
        else:
            assert q.answers and all(a.pages for a in q.answers), q.id
        assert q.source or split.startswith("dev"), q.id


@pytest.mark.parametrize("split", ["test", "test2"])
def test_held_out_splits_are_frozen(split: str) -> None:
    """Each was fixed, and its hash committed, before any system was scored on it."""
    expected = Path(f"eval/{split}.sha256").read_text(encoding="utf-8").split()[0]
    assert hashlib.sha256(Path(f"eval/{split}.jsonl").read_bytes()).hexdigest() == expected


def test_dev_casual_rewords_dev() -> None:
    dev, casual = QUESTIONS["dev"], QUESTIONS["dev-casual"]
    assert [(q.id, q.type, q.answers) for q in dev] == [(q.id, q.type, q.answers) for q in casual]


@pytest.mark.skipif(not HAVE_PDFS, reason="run `pinout fetch` first")
@pytest.mark.parametrize("split", SPLITS)
def test_every_answer_is_printed_on_every_page_it_cites(split: str) -> None:
    """Pages without a readable text layer were checked by eye on the page image instead."""
    for q in QUESTIONS[split]:
        for a in [*q.answers, *q.evidence]:
            pdf = pdfium.PdfDocument(_home() / f"{a.doc}.pdf")
            for page in a.pages:
                text = pdf[page - 1].get_textpage().get_text_range()
                if readable(text):
                    assert abs(a.value) in numbers_on(text), (q.id, a.doc, page)


@pytest.mark.parametrize(("one", "other"), [("dev", "test"), ("dev", "test2"), ("test", "test2")])
def test_splits_share_no_question_or_gold_value(one: str, other: str) -> None:
    dev, test = QUESTIONS[one], QUESTIONS[other]
    assert not {q.question for q in dev} & {q.question for q in test}
    facts = [(a.doc, a.value, a.unit, a.pages) for q in dev for a in q.answers]
    shared = [q.id for q in test for a in q.answers if (a.doc, a.value, a.unit, a.pages) in facts]
    assert not shared
