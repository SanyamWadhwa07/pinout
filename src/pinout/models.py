"""Free-tier model chains, each behind the SQLite call cache."""

import json
from dataclasses import replace
from pathlib import Path

from pydantic_ai.exceptions import ModelAPIError, ModelHTTPError
from pydantic_ai.messages import (
    ModelMessage,
    ModelRequest,
    ModelResponse,
    TextPart,
    ToolCallPart,
    UserPromptPart,
)
from pydantic_ai.models import Model, ModelRequestParameters
from pydantic_ai.models.fallback import FallbackModel
from pydantic_ai.models.google import GoogleModel
from pydantic_ai.models.groq import GroqModel
from pydantic_ai.models.wrapper import WrapperModel
from pydantic_ai.output import OutputObjectDefinition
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
# gpt-oss-20b fails a turn often enough that two failures in a row are routine.
TRIES = 3
# Sent with every try after the first: gpt-oss-20b keeps answering some requests in prose or not
# at all, which Groq rejects because a tool call is required.
REMINDER = "Your last reply was rejected: it was not a tool call. Reply only by calling a tool."
# Sent with gpt-oss's last try, which leaves the tools out and asks for the answer as JSON.
LAST_TRY = "Your last replies were rejected. Give your final answer now, as JSON."


def _model(spec: str, keys: dict[str, str]) -> Model:
    provider, name = spec.split(":", 1)
    key = keys[provider]
    if provider == "groq":
        settings: ModelSettings = {"max_retries": GROQ_RETRIES}
        if name.startswith("qwen/"):
            settings |= QWEN_SETTINGS
        return GroqModel(name, provider=GroqProvider(api_key=key), settings=settings)
    return GoogleModel(name, provider=GoogleProvider(api_key=key))


def is_failed(response: ModelResponse) -> bool:
    """gpt-oss on Groq sometimes ends a turn with reasoning only, or writes a tool call Groq
    cannot parse as text and marks the turn finish_reason="error". Every later request whose
    history holds such a turn comes back empty, so it must not enter the history or the cache."""
    if response.finish_reason == "error":
        return True
    return not any(isinstance(part, TextPart | ToolCallPart) for part in response.parts)


def recovered(response: ModelResponse, params: ModelRequestParameters) -> ModelResponse:
    """The answer in a turn Groq rejected only for its wrapping, as a normal output call.

    gpt-oss often writes a complete answer but calls a tool we never declared, such as `json`,
    or sends it as bare JSON. The agent still validates the answer and the gate still checks it.
    Any other turn comes back unchanged.
    """
    if response.finish_reason != "error" or len(response.parts) != 1 or not params.output_tools:
        return response
    part, output = response.parts[0], params.output_tools[0]
    if isinstance(part, ToolCallPart) and part.tool_name not in params.tool_defs:
        args = part.args_as_dict()
    elif isinstance(part, TextPart):
        try:
            args = json.loads(part.content)
        except ValueError:
            return response
    else:
        return response
    if not isinstance(args, dict) or not args.keys() >= {
        *output.parameters_json_schema["required"]
    }:
        return response
    return replace(response, parts=[ToolCallPart(output.name, args)], finish_reason="tool_call")


def _unparsed(exc: ModelHTTPError) -> bool:
    """Groq's 400 for a reply it could not parse, which is the model's slip, not the request's."""
    error = exc.body.get("error") if isinstance(exc.body, dict) else None
    return isinstance(error, dict) and error.get("code") == "output_parse_failed"


def _as_json(params: ModelRequestParameters) -> ModelRequestParameters:
    """The same request with no tools, the answer wanted as strict JSON instead. Groq does not
    take the two together."""
    return replace(
        params,
        function_tools=[],
        output_tools=[],
        output_mode="native",
        output_object=OutputObjectDefinition(
            json_schema=params.output_tools[0].parameters_json_schema, name="answer", strict=True
        ),
        allow_text_output=True,
    )


class RetryFailed(WrapperModel):
    """Ask again after a failed turn, up to TRIES in all, before falling back.

    A request with tools gets REMINDER on each new try, except that gpt-oss's last try is
    LAST_TRY. Without the retries a chain of one model, as `pinout eval run` uses, fails the
    question outright. What they add never enters the agent's history or the cache key.
    """

    async def request(
        self,
        messages: list[ModelMessage],
        model_settings: ModelSettings | None,
        model_request_parameters: ModelRequestParameters,
    ) -> ModelResponse:
        asked, params = messages, model_request_parameters
        for left in reversed(range(TRIES)):
            try:
                response = await super().request(asked, model_settings, params)
            except ModelHTTPError as exc:
                if not (left and _unparsed(exc)):
                    raise
            else:
                if params is not model_request_parameters:
                    text = [part for part in response.parts if isinstance(part, TextPart)]
                    response = replace(response, parts=text, finish_reason="error")
                response = recovered(response, model_request_parameters)
                if not is_failed(response):
                    break
            last = messages[-1]
            if isinstance(last, ModelRequest) and model_request_parameters.output_tools:
                note = REMINDER
                if left == 1 and self.model_name.startswith("openai/gpt-oss"):
                    note, params = LAST_TRY, _as_json(model_request_parameters)
                # Added to the last request, not after it, so its instructions still apply.
                parts = [*last.parts, UserPromptPart(note)]
                asked = [*messages[:-1], replace(last, parts=parts)]
        return response


def chain(specs: tuple[str, ...], cache: Path, keys: dict[str, str]) -> Model:
    """Try each model in order on API errors (rate limits included) or a failed turn.

    `keys` maps "google" and "groq" to API keys; models of a provider without a key are left
    out. The cache sits outside the chain, so a rerun replays whichever model answered.
    """
    usable = [s for s in specs if keys.get(s.split(":", 1)[0])]
    if not usable:
        raise ValueError(f"No API key for any of {', '.join(specs)}")
    models = [RetryFailed(_model(s, keys)) for s in usable]
    return CachedModel(FallbackModel(*models, fallback_on=[ModelAPIError, is_failed]), cache)
