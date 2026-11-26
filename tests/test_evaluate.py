import json
from pathlib import Path

import pytest
from pydantic_ai.usage import RunUsage

from pinout.evaluate import Gold, Question, Row, correct, matches, recall, run_system, score
from pinout.gate import Page
from pinout.schema import Answer, Claim

ESP32 = Gold(value=40, unit="mA", doc="esp32", pages=[52])
DRV = Gold(value=1.5, unit="A", doc="drv8833", pages=[1, 5])
PIN = Gold(value=23, unit="", doc="esp32", pages=[12])


def claim(value: float, unit: str, doc: str = "esp32", page: int = 52) -> Claim:
    return Claim(value=value, unit=unit, doc=doc, page=page, quote="")


def test_matches_converts_units() -> None:
    assert matches(ESP32, claim(40, "mA"))
    assert matches(ESP32, claim(0.04, "A"))
    assert matches(DRV, claim(1500, "mA"))
    assert not matches(ESP32, claim(40, "A"))
    assert not matches(ESP32, claim(40, "V"))
    assert not matches(ESP32, claim(40, "not a unit"))


def test_a_pin_number_compares_the_value_only() -> None:
    assert matches(PIN, claim(23, "pin"))
    assert not matches(PIN, claim(22, ""))


def test_a_two_datasheet_question_needs_both_values() -> None:
    q = Question(id="m01", type="table", question="?", answers=[ESP32, DRV])
    both = Answer(answer="No.", claims=[claim(40, "mA"), claim(1.5, "A", "drv8833", 5)])
    assert correct(q, both)
    assert not correct(q, Answer(answer="No.", claims=[claim(40, "mA")]))
    assert not correct(q, None)


def test_recall_counts_each_gold_answer() -> None:
    q = Question(id="m01", type="table", question="?", answers=[ESP32, DRV])
    assert recall(q, [("esp32", 52), ("drv8833", 5)]) == 1
    assert recall(q, [("esp32", 52), ("esp32", 5)]) == 0.5


async def test_run_system_resumes_and_records_failures(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.chdir(tmp_path)
    questions = [Question(id=i, type="text", question="?", answers=[ESP32]) for i in "abc"]
    calls: list[str] = []

    async def answer(q: Question, usage: RunUsage) -> tuple[Answer, list[Page]]:
        calls.append(q.id)
        usage.requests += 2
        if q.id == "b":
            raise RuntimeError("rate limited")
        return Answer(answer="No.", claims=[claim(40, "mA")]), [("esp32", 52)]

    await run_system("A", questions[:2], answer)
    await run_system("A", questions, answer)

    rows = [Row.model_validate_json(x) for x in Path("results/A.jsonl").read_text().splitlines()]
    assert calls == ["a", "b", "c"]
    assert [(r.id, r.requests, r.error is None) for r in rows] == [
        ("a", 2, True),
        ("b", 2, False),
        ("c", 2, True),
    ]


def test_score_rebuilds_the_tables_from_results(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.chdir(tmp_path)
    Path("eval").mkdir()
    Path("results").mkdir()
    (tmp_path / "index" / "esp32").mkdir(parents=True)
    (tmp_path / "index" / "esp32" / "text.json").write_text(json.dumps(["p1", "IOH 40 mA"]))
    q = Question(
        id="b01", type="table", question="?", answers=[ESP32.model_copy(update={"pages": [2]})]
    )
    Path("eval/datasheetqa.jsonl").write_text(q.model_dump_json() + "\n")
    answer = Answer(answer="No.", claims=[claim(40, "mA", page=2), claim(12, "mA", page=2)])
    row = Row(id="b01", answer=answer, requests=5, pages=[("esp32", 2)])
    Path("results/C.jsonl").write_text(row.model_dump_json() + "\n")
    rankings = {"hybrid": [["esp32", 1], ["esp32", 2]]}
    Path("results/retrieval.jsonl").write_text(json.dumps({"id": "b01", "rankings": rankings}))

    report = score(tmp_path / "index")

    assert "| C | - | 1/1 | - | - | - | 1/1 | 1/2 | 5.0 |" in report
    assert "| Retriever | Text (0) | Table (1) |" in report
    assert "| hybrid | - | 1.00 | - | - | - | 1.00 |" in report
