from pathlib import Path

import pytest
from pydantic_ai import Agent
from pydantic_ai.messages import ModelMessage, ModelResponse, TextPart, ThinkingPart
from pydantic_ai.models.fallback import FallbackModel
from pydantic_ai.models.function import AgentInfo, FunctionModel

from pinout.cache import CachedModel
from pinout.models import (
    GROQ_RETRIES,
    PLANNER,
    QWEN_SETTINGS,
    VISION,
    RetryEmpty,
    chain,
    is_empty,
)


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
    assert isinstance(qwen, RetryEmpty)
    assert qwen.wrapped.settings == {"max_retries": GROQ_RETRIES} | QWEN_SETTINGS


async def test_an_empty_turn_is_tried_once_more_on_the_same_model() -> None:
    turns = iter([reasoning_only, answers])

    def model(messages: list[ModelMessage], info: AgentInfo) -> ModelResponse:
        return next(turns)(messages, info)

    assert (
        await Agent(RetryEmpty(FunctionModel(model))).run("Can a pin drive 1.2 A?")
    ).output == "No."
