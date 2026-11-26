from pathlib import Path

from pydantic_ai import Agent
from pydantic_ai.messages import ModelMessage, ModelResponse, TextPart
from pydantic_ai.models.function import AgentInfo, FunctionModel

from pinout.cache import CachedModel


async def test_second_identical_run_is_served_from_the_cache(tmp_path: Path) -> None:
    calls = 0

    def model(messages: list[ModelMessage], info: AgentInfo) -> ModelResponse:
        nonlocal calls
        calls += 1
        return ModelResponse(parts=[TextPart(f"answer {calls}")])

    db = tmp_path / "cache.sqlite"
    first = await Agent(CachedModel(FunctionModel(model), db)).run("hello")
    second = await Agent(CachedModel(FunctionModel(model), db)).run("hello")
    other = await Agent(CachedModel(FunctionModel(model), db)).run("something else")

    assert first.output == second.output == "answer 1"
    assert other.output == "answer 2"
    assert calls == 2
