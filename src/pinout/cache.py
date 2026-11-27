"""A SQLite cache in front of every model call, so reruns and evals cost no requests."""

import hashlib
import json
import sqlite3
from contextlib import closing
from pathlib import Path
from typing import Any

from pydantic import TypeAdapter
from pydantic_ai.messages import ModelMessage, ModelMessagesTypeAdapter, ModelResponse
from pydantic_ai.models import Model, ModelRequestParameters
from pydantic_ai.models.wrapper import WrapperModel
from pydantic_ai.settings import ModelSettings

# Fields that change from run to run without changing what the model is asked.
_VOLATILE = {
    "timestamp",
    "run_id",
    "conversation_id",
    "tool_call_id",
    "usage",
    "provider_response_id",
    "provider_details",
}
_PARAMS = TypeAdapter(ModelRequestParameters)
_RESPONSE = TypeAdapter(ModelResponse)


def _strip(value: Any) -> Any:
    if isinstance(value, dict):
        return {k: _strip(v) for k, v in value.items() if k not in _VOLATILE}
    if isinstance(value, list):
        return [_strip(v) for v in value]
    return value


def cache_key(
    model: str,
    messages: list[ModelMessage],
    settings: ModelSettings | None,
    params: ModelRequestParameters,
) -> str:
    payload = {
        "model": model,
        "messages": _strip(ModelMessagesTypeAdapter.dump_python(messages, mode="json")),
        "settings": settings,
        "params": _strip(_PARAMS.dump_python(params, mode="json")),
    }
    return hashlib.sha256(json.dumps(payload, sort_keys=True).encode()).hexdigest()


class CachedModel(WrapperModel):
    def __init__(self, wrapped: Model, db: Path) -> None:
        super().__init__(wrapped)
        db.parent.mkdir(parents=True, exist_ok=True)
        self._db = db
        with closing(sqlite3.connect(db)) as conn, conn:
            conn.execute("CREATE TABLE IF NOT EXISTS calls (key TEXT PRIMARY KEY, response TEXT)")

    async def request(
        self,
        messages: list[ModelMessage],
        model_settings: ModelSettings | None,
        model_request_parameters: ModelRequestParameters,
    ) -> ModelResponse:
        name = f"{self.wrapped.system}:{self.wrapped.model_name}"
        key = cache_key(name, messages, model_settings, model_request_parameters)
        with closing(sqlite3.connect(self._db)) as conn:
            row = conn.execute("SELECT response FROM calls WHERE key = ?", (key,)).fetchone()
        if row:
            return _RESPONSE.validate_json(row[0])
        response = await super().request(messages, model_settings, model_request_parameters)
        with closing(sqlite3.connect(self._db)) as conn, conn:
            conn.execute(
                "INSERT OR REPLACE INTO calls VALUES (?, ?)",
                (key, _RESPONSE.dump_json(response).decode()),
            )
        return response
