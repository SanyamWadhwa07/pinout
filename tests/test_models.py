from pydantic_ai import Agent
from pydantic_ai.messages import ModelMessage, ModelResponse, TextPart, ThinkingPart
from pydantic_ai.models.fallback import FallbackModel
from pydantic_ai.models.function import AgentInfo, FunctionModel

from pinout.models import is_empty


def reasoning_only(messages: list[ModelMessage], info: AgentInfo) -> ModelResponse:
    return ModelResponse(parts=[ThinkingPart("Need to call compute next.")])


def answers(messages: list[ModelMessage], info: AgentInfo) -> ModelResponse:
    return ModelResponse(parts=[TextPart("No.")])


async def test_an_empty_turn_falls_back_to_the_next_model() -> None:
    model = FallbackModel(
        FunctionModel(reasoning_only), FunctionModel(answers), fallback_on=[is_empty]
    )
    assert (await Agent(model).run("Can a pin drive 1.2 A?")).output == "No."


def test_is_empty() -> None:
    assert is_empty(ModelResponse(parts=[ThinkingPart("...")]))
    assert not is_empty(ModelResponse(parts=[TextPart("No.")]))
