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

from pinout.agent import Deps, build_agent, build_reader
from pinout.schema import Answer, Claim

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
