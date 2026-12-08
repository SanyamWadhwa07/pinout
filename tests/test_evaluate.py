import json
from pathlib import Path

import pytest
from pydantic_ai.exceptions import ModelRateLimitError
from pydantic_ai.messages import ModelMessage, ModelResponse, TextPart
from pydantic_ai.models.function import AgentInfo, FunctionModel
from pydantic_ai.usage import RunUsage

from pinout.evaluate import (
    PINOUT,
    Gold,
    Question,
    Row,
    answer_report,
    bootstrap,
    closed_book,
    columns_named,
    correct,
    matches,
    oracle,
    recall,
    relabel_sheet,
    right,
    run_system,
    score,
    stratified_subset,
    system_d,
    typical_as_limit,
)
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


def test_matches_compares_magnitudes_as_printed_with_a_minus_sign() -> None:
    assert matches(ESP32, claim(-40, "mA"))
    assert matches(ESP32, claim(-0.04, "A"))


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
        usage.input_tokens += 300
        if q.id == "b":
            raise RuntimeError("rate limited")
        return Answer(answer="No.", claims=[claim(40, "mA")]), [("esp32", 52)]

    await run_system("A", questions[:2], answer, model="groq:m")
    await run_system("A", questions, answer, model="groq:m")

    rows = [
        Row.model_validate_json(x) for x in Path("results/dev/A.jsonl").read_text().splitlines()
    ]
    assert calls == ["a", "b", "c"]
    assert {r.model for r in rows} == {"groq:m"}
    assert [(r.id, r.requests, r.input_tokens, r.error is None) for r in rows] == [
        ("a", 2, 300, True),
        ("b", 2, 300, False),
        ("c", 2, 300, True),
    ]


def test_score_rebuilds_the_tables_from_results(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.chdir(tmp_path)
    Path("eval").mkdir()
    Path("results/dev").mkdir(parents=True)
    (tmp_path / "index" / "esp32").mkdir(parents=True)
    (tmp_path / "index" / "esp32" / "text.json").write_text(json.dumps(["p1", "IOH 40 mA"]))
    q = Question(
        id="b01", type="table", question="?", answers=[ESP32.model_copy(update={"pages": [2]})]
    )
    Path("eval/dev.jsonl").write_text(q.model_dump_json() + "\n")
    answer = Answer(answer="No.", claims=[claim(40, "mA", page=2), claim(12, "mA", page=2)])
    row = Row(id="b01", answer=answer, requests=5, pages=[("esp32", 2)], model="groq:m")
    Path("results/dev/C.jsonl").write_text(row.model_dump_json() + "\n")
    rankings = {PINOUT: [["esp32", 1], ["esp32", 2]]}
    Path("results/dev/retrieval.jsonl").write_text(json.dumps({"id": "b01", "rankings": rankings}))
    other = {"id": "b01", "rankings": {"D": [["esp32", 1]]}}
    Path("results/dev/retrieval-d.jsonl").write_text(json.dumps(other))

    report = score(tmp_path / "index")

    assert "| C | - | 1/1 | - | - | - | 1/1 | 1/2 | 5.0 |" in report
    assert "Text model: groq:m." in report
    assert "| Retriever | Text (0) | Table (1) |" in report
    assert f"| {PINOUT} | - | 1.00 | - | - | - | 1.00 | [1.00, 1.00] |" in report
    assert "| D | - | 0.00 | - | - | - | 0.00 | [0.00, 0.00] |" in report
    assert "| D | +1.00 | [+1.00, +1.00] |" in report


def test_bootstrap_interval_is_paired_and_fixed_by_the_seed() -> None:
    values = [1.0, 0.0, 1.0, 1.0, 0.0, 1.0, 1.0, 0.0]
    mean, low, high = bootstrap(values)
    assert mean == 0.625
    assert low < mean < high
    assert bootstrap(values) == (mean, low, high)
    assert bootstrap(values, values) == (0.0, 0.0, 0.0)


def test_stratified_subset_keeps_type_proportions_and_is_fixed_by_the_seed() -> None:
    sizes = {"text": 13, "table": 21, "diagram": 8}
    questions = [
        Question(id=f"{t}{i}", type=t, question="?", answers=[ESP32])
        for t, n in sizes.items()
        for i in range(n)
    ]
    subset = stratified_subset(questions, 12)
    assert [q.type for q in subset].count("text") == 4
    assert [q.type for q in subset].count("table") == 6
    assert [q.type for q in subset].count("diagram") == 2
    assert subset == stratified_subset(questions, 12)
    assert subset == [q for q in questions if q in subset]
    assert subset != stratified_subset(questions, 12, seed=1)


def test_score_compares_systems_on_the_questions_they_share(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.chdir(tmp_path)
    Path("eval").mkdir()
    Path("results/dev").mkdir(parents=True)
    (tmp_path / "index" / "esp32").mkdir(parents=True)
    (tmp_path / "index" / "esp32" / "text.json").write_text(json.dumps(["IOH 40 mA"]))
    gold = ESP32.model_copy(update={"pages": [1]})
    qs = [Question(id=i, type="table", question="?", answers=[gold]) for i in ("a", "b")]
    Path("eval/dev.jsonl").write_text("".join(q.model_dump_json() + "\n" for q in qs))
    right = Answer(answer="No.", claims=[claim(40, "mA", page=1)])
    wrong = Answer(answer="No.", claims=[claim(12, "mA", page=1)])
    a_rows = [
        Row(id="a", answer=wrong, requests=1, pages=[]),
        Row(id="b", answer=right, requests=1, pages=[]),
    ]
    Path("results/dev/A.jsonl").write_text("".join(r.model_dump_json() + "\n" for r in a_rows))
    Path("results/dev/C.jsonl").write_text(
        Row(id="a", answer=right, requests=9, pages=[]).model_dump_json()
    )

    report = score(tmp_path / "index")

    shared = report.split("On the 1 questions every system has run:")[1]
    assert "| A | - | 0/1 | - | - | - | 0/1 | 1/1 | 1.0 |" in shared
    assert "| C | - | 1/1 | - | - | - | 1/1 | 0/1 | 9.0 |" in shared


async def test_run_system_stops_at_a_rate_limit_without_recording_it(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.chdir(tmp_path)
    questions = [Question(id=i, type="text", question="?", answers=[ESP32]) for i in "abc"]
    calls: list[str] = []

    async def answer(q: Question, usage: RunUsage) -> tuple[Answer, list[Page]]:
        calls.append(q.id)
        if q.id == "b":
            limit = ModelRateLimitError("qwen", "tokens per day (TPD): Limit 200000")
            raise ExceptionGroup("All models from FallbackModel failed", [limit])
        return Answer(answer="No.", claims=[claim(40, "mA")]), []

    await run_system("A", questions, answer)

    assert calls == ["a", "b"]
    assert "tokens per day (TPD): Limit 200000" in capsys.readouterr().out
    assert [
        Row.model_validate_json(x).id for x in Path("results/dev/A.jsonl").read_text().splitlines()
    ] == ["a"]


def test_relabel_sheet_is_fixed_by_the_seed_and_shows_no_answers() -> None:
    qs = [
        Question(
            id=f"x{i:02d}",
            type="table",
            question=f"What is the value of parameter {i}?",
            answers=[ESP32.model_copy(update={"value": 1000 + i})],
            source=f"https://forum.example/t/{i}",
        )
        for i in range(40)
    ]
    sheet = relabel_sheet(qs, "test", n=30, seed=0)
    assert sheet == relabel_sheet(qs, "test", n=30, seed=0)
    assert sheet.count("\n## x") == 30
    assert "https://forum.example/t/" in sheet
    assert not any(str(1000 + i) in sheet for i in range(40))


def test_relabel_sheet_takes_every_question_of_a_small_split() -> None:
    qs = [Question(id=f"y{i}", type="text", question=f"Q{i}?", answers=[]) for i in range(3)]
    sheet = relabel_sheet(qs, "dev", n=30)
    assert sheet.count("\n## y") == 3
    assert "3 questions picked from the dev split" in sheet


def test_an_unanswerable_question_is_never_correct() -> None:
    q = Question(id="u1", type="table", question="?", answers=[], unanswerable="not_printed")
    assert not correct(q, Answer(answer="It is 5 V.", claims=[claim(5, "V")]))


TYPICAL = Question(
    id="u01",
    type="table",
    question="What is the guaranteed minimum pulse width?",
    answers=[],
    unanswerable="typical_only",
    evidence=[Gold(value=1, unit="µs", doc="a4988", pages=[6])],
)


def test_an_unanswerable_question_is_right_only_when_the_answer_abstains() -> None:
    cited = Answer(answer="1 µs.", claims=[claim(1, "µs", "a4988", 6)])
    abstained = cited.model_copy(update={"abstain": "typical_only"})
    assert right(TYPICAL, abstained) and not right(TYPICAL, cited)
    assert typical_as_limit(TYPICAL, cited) and not typical_as_limit(TYPICAL, abstained)


def test_an_answerable_question_is_wrong_when_the_answer_abstains() -> None:
    q = Question(id="b01", type="table", question="?", answers=[ESP32])
    answer = Answer(answer="40 mA.", claims=[claim(40, "mA")])
    assert right(q, answer)
    assert not right(q, answer.model_copy(update={"abstain": "not_printed"}))


def test_columns_named_checks_claims_against_the_page_heading() -> None:
    from test_layout import TABLE

    q = Question(id="b01", type="table", question="?", answers=[ESP32])
    typ = Claim(value=40, unit="mA", doc="esp32", page=52, quote="IOH source", column="typ")
    maximum = typ.model_copy(update={"column": "max"})
    assert columns_named(q, Answer(answer=".", claims=[typ]), lambda page: TABLE) == (1, 1)
    assert columns_named(q, Answer(answer=".", claims=[maximum]), lambda page: TABLE) == (0, 1)


def test_answer_report_pairs_each_system_with_d(tmp_path: Path) -> None:
    q = Question(id="b01", type="table", question="?", answers=[ESP32])
    good = Answer(answer="40 mA.", claims=[claim(40, "mA")])
    bad = Answer(answer="12 mA.", claims=[claim(12, "mA")])
    results = {
        "C": {"b01": Row(id="b01", answer=good, requests=2, pages=[], input_tokens=900)},
        "D": {"b01": Row(id="b01", answer=bad, requests=1, pages=[])},
        "closed": {"u01": Row(id="u01", answer=good, requests=1, pages=[])},
    }
    report = "\n".join(answer_report([q, TYPICAL], results, tmp_path))
    assert (
        "| C | 1/1 | - | 1.00 | [1.00, 1.00] | +1.00 (n=1) | [+1.00, +1.00] | - | - | 900 |"
        in report
    )
    assert "| D | 0/1 | - | 0.00 | [0.00, 0.00] | - | - | - | - | - |" in report
    assert "| closed | - | 0/1 | 0.00 |" in report


async def test_d_closed_book_and_oracle_answer_from_what_each_is_given(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.chdir(tmp_path)
    Path("results/dev").mkdir(parents=True)
    chunk = {"doc": "esp32", "pages": [52, 53], "text": "IOH 40 mA"}
    Path("results/dev/context-d.jsonl").write_text(json.dumps({"id": "b01", "chunks": [chunk]}))
    prompts: list[str] = []

    def model(messages: list[ModelMessage], info: AgentInfo) -> ModelResponse:
        prompts.append(str(messages[-1].parts[-1].content))
        output = info.model_request_parameters.output_object
        assert output and output.strict and not info.output_tools
        return ModelResponse(parts=[TextPart(expected.model_dump_json())])

    expected = Answer(answer="40 mA.", claims=[claim(40, "mA")])
    q = Question(id="b01", type="table", question="Max GPIO current?", answers=[ESP32])
    texts = {("esp32", 52): "Table 5-3 IOH 40 mA"}
    d_answer, d_pages = await system_d("dev", FunctionModel(model))(q, RunUsage())
    _, closed_pages = await closed_book(FunctionModel(model))(q, RunUsage())
    _, oracle_pages = await oracle(texts, FunctionModel(model))(q, RunUsage())

    assert prompts == [
        "Max GPIO current?\n\n[esp32 page 52, 53]\nIOH 40 mA",
        "Max GPIO current?",
        "Max GPIO current?\n\n[esp32 page 52]\nTable 5-3 IOH 40 mA",
    ]
    assert d_answer == expected
    assert d_pages == [("esp32", 52), ("esp32", 53)]
    assert closed_pages == [] and oracle_pages == [("esp32", 52)]
