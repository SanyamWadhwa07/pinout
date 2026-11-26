"""Free-tier model chains, each behind the SQLite call cache."""

from pathlib import Path

from pydantic_ai.exceptions import ModelAPIError
from pydantic_ai.messages import ModelResponse, TextPart, ToolCallPart
from pydantic_ai.models import Model
from pydantic_ai.models.fallback import FallbackModel
from pydantic_ai.models.google import GoogleModel
from pydantic_ai.models.groq import GroqModel

from pinout.cache import CachedModel

# Checked against both keys' model lists on 2026-11-26. Gemini 2.5 models are closed to new keys.
PLANNER = ("groq:openai/gpt-oss-120b", "groq:qwen/qwen3.8-27b", "google:gemini-3.5-flash-lite")
VISION = ("google:gemini-3.8-flash", "google:gemini-3.5-flash", "google:gemini-3.5-flash-lite")


def _model(spec: str) -> Model:
    provider, name = spec.split(":", 1)
    return GroqModel(name) if provider == "groq" else GoogleModel(name)


def is_empty(response: ModelResponse) -> bool:
    """gpt-oss on Groq sometimes ends a turn with reasoning only: no text and no tool call."""
    return not any(isinstance(part, TextPart | ToolCallPart) for part in response.parts)


def chain(specs: tuple[str, ...], cache: Path) -> Model:
    """Try each model in order on API errors (rate limits included) or an empty turn.

    The cache sits outside the chain, so a rerun replays whichever model answered.
    """
    models = [_model(s) for s in specs]
    return CachedModel(FallbackModel(*models, fallback_on=[ModelAPIError, is_empty]), cache)
