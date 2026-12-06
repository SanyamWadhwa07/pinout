"""Free-tier model chains, each behind the SQLite call cache."""

from pathlib import Path

from pydantic_ai.exceptions import ModelAPIError
from pydantic_ai.messages import ModelMessage, ModelResponse, TextPart, ToolCallPart
from pydantic_ai.models import Model, ModelRequestParameters
from pydantic_ai.models.fallback import FallbackModel
from pydantic_ai.models.google import GoogleModel
from pydantic_ai.models.groq import GroqModel
from pydantic_ai.models.wrapper import WrapperModel
from pydantic_ai.providers.google import GoogleProvider
from pydantic_ai.providers.groq import GroqProvider
from pydantic_ai.settings import ModelSettings

from pinout.cache import CachedModel

# Checked against both providers' model lists on 2026-11-26. qwen3.8-27b is the one Groq model
# that takes images; Gemini 2.5 models are closed to new keys.
PLANNER = ("groq:openai/gpt-oss-120b", "groq:qwen/qwen3.8-27b", "google:gemini-3.5-flash-lite")
VISION = ("groq:qwen/qwen3.8-27b", "google:gemini-3.8-flash", "google:gemini-3.5-flash")
# Groq's free tier allows 8000 tokens a minute and a page image costs about 1850, so a 429 is
# routine; its SDK waits out the retry-after header instead of failing over to the next model.
GROQ_RETRIES = 6
# qwen3.8-27b is also capped at 1000 output tokens a minute, and Groq refuses a request whose
# max_tokens could exceed that. Reading a value off a page needs no reasoning, so it is off.
QWEN_SETTINGS: ModelSettings = {"max_tokens": 800, "thinking": False}


def _model(spec: str, keys: dict[str, str]) -> Model:
    provider, name = spec.split(":", 1)
    key = keys[provider]
    if provider == "groq":
        settings: ModelSettings = {"max_retries": GROQ_RETRIES}
        if name.startswith("qwen/"):
            settings |= QWEN_SETTINGS
        return GroqModel(name, provider=GroqProvider(api_key=key), settings=settings)
    return GoogleModel(name, provider=GoogleProvider(api_key=key))


def is_empty(response: ModelResponse) -> bool:
    """gpt-oss on Groq sometimes ends a turn with reasoning only: no text and no tool call."""
    return not any(isinstance(part, TextPart | ToolCallPart) for part in response.parts)


class RetryEmpty(WrapperModel):
    """Send the same request once more after an empty turn before falling back.

    An empty turn is a sampling accident, so a second try usually answers; without it a chain
    of one model, as `pinout eval run C` uses, fails the question outright.
    """

    async def request(
        self,
        messages: list[ModelMessage],
        model_settings: ModelSettings | None,
        model_request_parameters: ModelRequestParameters,
    ) -> ModelResponse:
        response = await super().request(messages, model_settings, model_request_parameters)
        if is_empty(response):
            response = await super().request(messages, model_settings, model_request_parameters)
        return response


def chain(specs: tuple[str, ...], cache: Path, keys: dict[str, str]) -> Model:
    """Try each model in order on API errors (rate limits included) or an empty turn.

    `keys` maps "google" and "groq" to API keys; models of a provider without a key are left
    out. The cache sits outside the chain, so a rerun replays whichever model answered.
    """
    usable = [s for s in specs if keys.get(s.split(":", 1)[0])]
    if not usable:
        raise ValueError(f"No API key for any of {', '.join(specs)}")
    models = [RetryEmpty(_model(s, keys)) for s in usable]
    return CachedModel(FallbackModel(*models, fallback_on=[ModelAPIError, is_empty]), cache)
