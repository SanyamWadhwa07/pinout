"""Free-tier model chains, each behind the SQLite call cache."""

from pathlib import Path

from pydantic_ai.exceptions import ModelAPIError
from pydantic_ai.messages import ModelResponse, TextPart, ToolCallPart
from pydantic_ai.models import Model
from pydantic_ai.models.fallback import FallbackModel
from pydantic_ai.models.google import GoogleModel
from pydantic_ai.models.groq import GroqModel
from pydantic_ai.providers.google import GoogleProvider
from pydantic_ai.providers.groq import GroqProvider

from pinout.cache import CachedModel

# Checked against both keys' model lists on 2026-11-26. Gemini 2.5 models are closed to new keys.
PLANNER = ("groq:openai/gpt-oss-120b", "groq:qwen/qwen3.8-27b", "google:gemini-3.5-flash-lite")
VISION = ("google:gemini-3.8-flash", "google:gemini-3.5-flash", "google:gemini-3.5-flash-lite")


def _model(spec: str, keys: dict[str, str] | None) -> Model:
    provider, name = spec.split(":", 1)
    key = keys[provider] if keys else None  # None: the provider reads its environment variable
    if provider == "groq":
        return GroqModel(name, provider=GroqProvider(api_key=key))
    return GoogleModel(name, provider=GoogleProvider(api_key=key))


def is_empty(response: ModelResponse) -> bool:
    """gpt-oss on Groq sometimes ends a turn with reasoning only: no text and no tool call."""
    return not any(isinstance(part, TextPart | ToolCallPart) for part in response.parts)


def chain(specs: tuple[str, ...], cache: Path, keys: dict[str, str] | None = None) -> Model:
    """Try each model in order on API errors (rate limits included) or an empty turn.

    `keys` maps "google" and "groq" to API keys, for a caller who brings their own; models of
    a provider without a key are left out. The cache sits outside the chain, so a rerun replays
    whichever model answered.
    """
    usable = [s for s in specs if keys is None or keys.get(s.split(":", 1)[0])]
    if not usable:
        raise ValueError(f"No API key for any of {', '.join(specs)}")
    models = [_model(s, keys) for s in usable]
    return CachedModel(FallbackModel(*models, fallback_on=[ModelAPIError, is_empty]), cache)
