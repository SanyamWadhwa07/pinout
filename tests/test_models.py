from pathlib import Path

import pytest
from pydantic_ai import Agent
from pydantic_ai.exceptions import ModelHTTPError
from pydantic_ai.messages import (
    ModelMessage,
    ModelResponse,
    TextPart,
    ThinkingPart,
    ToolCallPart,
)
from pydantic_ai.models.fallback import FallbackModel
from pydantic_ai.models.function import AgentInfo, FunctionModel

from pinout.cache import CachedModel
from pinout.models import (
    GROQ_RETRIES,
    PLANNER,
    QWEN_SETTINGS,
    REMINDER,
    VISION,
    RetryFailed,
    chain,
    is_failed,
)
from pinout.schema import ANSWER_OUTPUT, Answer


def reasoning_only(messages: list[ModelMessage], info: AgentInfo) -> ModelResponse:
    return ModelResponse(parts=[ThinkingPart("Need to call compute next.")])


def answers(messages: list[ModelMessage], info: AgentInfo) -> ModelResponse:
    return ModelResponse(parts=[TextPart("No.")])


async def test_an_empty_turn_falls_back_to_the_next_model() -> None:
    model = FallbackModel(
        FunctionModel(reasoning_only), FunctionModel(answers), fallback_on=[is_failed]
    )
    assert (await Agent(model).run("Can a pin drive 1.2 A?")).output == "No."


def test_is_failed() -> None:
    assert is_failed(ModelResponse(parts=[ThinkingPart("...")]))
    assert not is_failed(ModelResponse(parts=[TextPart("No.")]))
    malformed = TextPart('{"name": "1", "arguments": The pin sinks 600 mA.')
    assert is_failed(ModelResponse(parts=[malformed], finish_reason="error"))


def test_chain_leaves_out_providers_without_a_key(tmp_path: Path) -> None:
    model = chain(PLANNER, tmp_path / "cache.sqlite", {"google": "g-key", "groq": ""})
    assert model.model_name == "fallback:gemini-3.5-flash-lite"
    with pytest.raises(ValueError, match="No API key"):
        chain(PLANNER, tmp_path / "cache.sqlite", {"google": "", "groq": ""})


def test_a_groq_key_alone_reads_pages_with_qwen_and_retries_rate_limits(tmp_path: Path) -> None:
    model = chain(VISION, tmp_path / "cache.sqlite", {"google": "", "groq": "q-key"})
    assert model.model_name == "fallback:qwen/qwen3.8-27b"
    assert isinstance(model, CachedModel) and isinstance(model.wrapped, FallbackModel)
    qwen = model.wrapped.models[0]
    assert isinstance(qwen, RetryFailed)
    assert qwen.wrapped.settings == {"max_retries": GROQ_RETRIES} | QWEN_SETTINGS


async def test_a_failed_turn_is_tried_again_on_the_same_model() -> None:
    turns = iter([reasoning_only, reasoning_only, answers])

    def model(messages: list[ModelMessage], info: AgentInfo) -> ModelResponse:
        return next(turns)(messages, info)

    assert (
        await Agent(RetryFailed(FunctionModel(model))).run("Can a pin drive 1.2 A?")
    ).output == "No."


ANSWER = Answer(answer="600 mA.", claims=[])


@pytest.mark.parametrize(
    "part", [ToolCallPart("json", ANSWER.model_dump()), TextPart(ANSWER.model_dump_json())]
)
async def test_an_answer_groq_rejected_for_its_wrapping_is_kept(
    part: ToolCallPart | TextPart,
) -> None:
    def model(messages: list[ModelMessage], info: AgentInfo) -> ModelResponse:
        return ModelResponse(parts=[part], finish_reason="error")

    agent: Agent[None, Answer] = Agent(RetryFailed(FunctionModel(model)), output_type=ANSWER_OUTPUT)
    assert (await agent.run("What can a P2N2222A sink?")).output == ANSWER


@pytest.mark.parametrize(
    "part", [ToolCallPart("json", {"query": "P2N2222A"}), TextPart("**Answer:** 600 mA.")]
)
async def test_a_rejected_turn_without_a_whole_answer_is_tried_again(
    part: ToolCallPart | TextPart,
) -> None:
    turns = iter(
        [
            ModelResponse(parts=[part], finish_reason="error"),
            ModelResponse(parts=[ToolCallPart("final_result", ANSWER.model_dump())]),
        ]
    )

    def model(messages: list[ModelMessage], info: AgentInfo) -> ModelResponse:
        return next(turns)

    agent: Agent[None, Answer] = Agent(RetryFailed(FunctionModel(model)), output_type=ANSWER_OUTPUT)
    assert (await agent.run("What can a P2N2222A sink?")).output == ANSWER
    assert next(turns, None) is None


@pytest.mark.parametrize(("code", "calls"), [("output_parse_failed", 3), ("invalid_model", 1)])
async def test_only_a_reply_groq_could_not_parse_is_tried_again(code: str, calls: int) -> None:
    made = []

    def model(messages: list[ModelMessage], info: AgentInfo) -> ModelResponse:
        made.append(1)
        raise ModelHTTPError(400, "gpt-oss-20b", {"error": {"code": code}})

    with pytest.raises(ModelHTTPError):
        await Agent(RetryFailed(FunctionModel(model))).run("Can a pin drive 1.2 A?")
    assert len(made) == calls


async def test_another_try_asks_for_a_tool_call_and_leaves_the_history_alone() -> None:
    prompts = []

    def model(messages: list[ModelMessage], info: AgentInfo) -> ModelResponse:
        prompts.append(([part.content for part in messages[-1].parts], info.instructions))
        return (reasoning_only if len(prompts) < 3 else answers)(messages, info)

    agent = Agent(RetryFailed(FunctionModel(model)), instructions="Cite the page.")
    result = await agent.run("Can a pin drive 1.2 A?")
    asked = ["Can a pin drive 1.2 A?"]
    reminded = [*asked, REMINDER]
    cite = "Cite the page."
    assert prompts == [(asked, cite), (reminded, cite), (reminded, cite)]
    assert REMINDER not in str(result.all_messages())
