from pathlib import Path

import pytest
from pydantic_ai.messages import (
    ModelMessage,
    ModelResponse,
    RetryPromptPart,
    ToolCallPart,
    ToolReturnPart,
)
from pydantic_ai.models.function import AgentInfo, FunctionModel
from pydantic_ai.models.test import TestModel

from pinout.agent import Deps, build_agent, build_reader, first_message, run_events
from pinout.schema import Answer, Claim, PageHit

TEXTS = {("esp32", 5): "IOH High-level source current VDD = 3.3 V 40 mA"}
CLAIM = Claim(value=40, unit="mA", doc="esp32", page=5, quote="IOH ... 40 mA")
FINAL = Answer(answer="No.", claims=[CLAIM]).model_dump()


class FakeLibrary:
    texts = TEXTS

    def search(self, query: str) -> list[object]:
        return []


@pytest.fixture
def deps(tmp_path: Path) -> Deps:
    pages = tmp_path / "esp32" / "pages"
    pages.mkdir(parents=True)
    (pages / "0005.png").write_bytes(b"\x89PNG")
    reader = build_reader(TestModel(custom_output_args={"found": True, "value": 40, "unit": "mA"}))
    return Deps(library=FakeLibrary(), index_dir=tmp_path, reader=reader)  # type: ignore[arg-type]


async def test_agent_is_sent_back_to_read_the_page_it_cited(deps: Deps) -> None:
    retries: list[str] = []

    def model(messages: list[ModelMessage], info: AgentInfo) -> ModelResponse:
        output_tool = info.output_tools[0].name
        feedback = [
            p
            for p in messages[-1].parts
            if isinstance(p, RetryPromptPart | ToolReturnPart) and p.tool_name == output_tool
        ]
        if feedback:
            retries.append(str(feedback[0].content))
            return ModelResponse(
                parts=[ToolCallPart("read_page", {"doc": "esp32", "page": 5, "question": "IOH"})]
            )
        return ModelResponse(parts=[ToolCallPart(output_tool, FINAL)])

    result = await build_agent(FunctionModel(model)).run("Can a pin drive 1.2 A?", deps=deps)

    assert len(retries) == 1 and "esp32 page 5 was not read" in retries[0]
    assert deps.read == {("esp32", 5): {40.0}}
    assert result.output.claims[0].value == 40


async def test_agent_gives_up_after_the_output_retry_budget(deps: Deps) -> None:
    def model(messages: list[ModelMessage], info: AgentInfo) -> ModelResponse:
        return ModelResponse(parts=[ToolCallPart(info.output_tools[0].name, FINAL)])

    with pytest.raises(Exception, match="retries"):
        await build_agent(FunctionModel(model)).run("Can a pin drive 1.2 A?", deps=deps)


async def test_run_events_reports_each_step_and_each_rejection_in_order(deps: Deps) -> None:
    def model(messages: list[ModelMessage], info: AgentInfo) -> ModelResponse:
        output_tool = info.output_tools[0].name
        calls = [p for m in messages if isinstance(m, ModelResponse) for p in m.parts]
        if len(calls) == 1:  # the first answer was sent back: read the page, then answer again
            return ModelResponse(
                parts=[ToolCallPart("read_page", {"doc": "esp32", "page": 5, "question": "IOH"})]
            )
        return ModelResponse(parts=[ToolCallPart(output_tool, FINAL)])

    agent = build_agent(FunctionModel(model))
    events = [e async for e in run_events(agent, "Can a pin drive 1.2 A?", deps, max_requests=10)]

    assert [e["type"] for e in events] == ["rejected", "step", "answer"]
    assert "esp32 page 5 was not read" in events[0]["text"]
    assert events[1]["text"].startswith("read_page(")
    assert events[2]["answer"].claims[0].value == 40
    assert deps.rejected == [events[0]["text"]]


async def test_reading_the_same_page_for_the_same_question_again_costs_no_request(
    deps: Deps,
) -> None:
    reader_calls: list[int] = []

    def reader(messages: list[ModelMessage], info: AgentInfo) -> ModelResponse:
        reader_calls.append(1)
        args = {"found": True, "value": 40, "unit": "mA"}
        return ModelResponse(parts=[ToolCallPart(info.output_tools[0].name, args)])

    def planner(messages: list[ModelMessage], info: AgentInfo) -> ModelResponse:
        calls = [p for m in messages if isinstance(m, ModelResponse) for p in m.parts]
        if len(calls) < 2:
            return ModelResponse(
                parts=[ToolCallPart("read_page", {"doc": "esp32", "page": 5, "question": "IOH"})]
            )
        return ModelResponse(parts=[ToolCallPart(info.output_tools[0].name, FINAL)])

    deps.reader = build_reader(FunctionModel(reader))
    result = await build_agent(FunctionModel(planner)).run("Can a pin drive 1.2 A?", deps=deps)

    assert result.output.claims[0].value == 40
    assert len(reader_calls) == 1


def test_search_results_mark_pages_with_rows_as_read_and_go_in_the_first_message(
    deps: Deps,
) -> None:
    class Hits(FakeLibrary):
        def search(self, query: str) -> list[PageHit]:
            return [
                PageHit(doc="esp32", page=5, score=0.03, rows="IOH source current 40[typ] mA"),
                PageHit(doc="irlz44n", page=1, score=0.02, rows=""),
            ]

    deps.library = Hits()  # type: ignore[assignment]
    message = first_message("How much current can a GPIO source?", deps)

    assert message.startswith("How much current can a GPIO source?")
    assert "[esp32 page 5]\nIOH source current 40[typ] mA" in message
    assert "[irlz44n page 1] no text layer" in message
    assert deps.read == {("esp32", 5): set()}


async def test_an_answer_given_to_a_tool_named_result_is_taken(deps: Deps) -> None:
    def model(messages: list[ModelMessage], info: AgentInfo) -> ModelResponse:
        assert {t.name for t in info.output_tools} == {"final_result", "result"}
        calls = [p for m in messages if isinstance(m, ModelResponse) for p in m.parts]
        if not calls:
            return ModelResponse(
                parts=[ToolCallPart("read_page", {"doc": "esp32", "page": 5, "question": "IOH"})]
            )
        return ModelResponse(parts=[ToolCallPart("result", FINAL)])

    result = await build_agent(FunctionModel(model)).run("Can a pin drive 1.2 A?", deps=deps)
    assert result.output.claims[0].value == 40
