"""`pinout web`: a one-page app where each visitor brings their own free API key."""

from __future__ import annotations

import json
from collections.abc import AsyncIterator, Callable
from contextlib import asynccontextmanager
from pathlib import Path
from typing import TYPE_CHECKING, Any

import anyio
from pydantic import BaseModel, ValidationError
from pydantic_core import to_jsonable_python
from starlette.applications import Starlette
from starlette.middleware import Middleware
from starlette.middleware.trustedhost import TrustedHostMiddleware
from starlette.requests import Request
from starlette.responses import (
    FileResponse,
    HTMLResponse,
    JSONResponse,
    Response,
    StreamingResponse,
)
from starlette.routing import Route

from pinout.crop import cited_crop
from pinout.ingest import page_image

if TYPE_CHECKING:
    from pinout.search import Library

INDEX_HTML = Path(__file__).with_name("index.html")
# Only this machine's own names, so a web page elsewhere can't reach the app through DNS
# rebinding and spend a visitor's key.
HOSTS = ["127.0.0.1", "localhost"]


class AskRequest(BaseModel):
    question: str = ""
    gemini_key: str = ""
    groq_key: str = ""


# The agent's events for one question, as `pinout.agent.run_events` yields them.
Ask = Callable[[AskRequest], AsyncIterator[dict[str, Any]]]


def build_app(library: Callable[[], Library], index_dir: Path, ask: Ask) -> Starlette:
    async def home(request: Request) -> Response:
        return HTMLResponse(INDEX_HTML.read_text(encoding="utf-8"))

    async def api_ask(request: Request) -> Response:
        """Stream the run as newline-delimited JSON, one event a line, as it happens."""
        if not request.headers.get("content-type", "").startswith("application/json"):
            return JSONResponse({"error": "Send the question as application/json."}, 415)
        try:
            body = AskRequest.model_validate_json(await request.body())
        except ValidationError:
            return JSONResponse({"error": "Send JSON with a question and an API key."}, 400)
        if not body.question.strip() or not (body.gemini_key.strip() or body.groq_key.strip()):
            return JSONResponse({"error": "A question and a Groq or Gemini key are needed."}, 400)
        return StreamingResponse(_lines(ask(body)), media_type="application/x-ndjson")

    async def page(request: Request) -> Response:
        doc, number = request.path_params["doc"], request.path_params["page"]
        if (doc, number) not in library().texts:
            return Response(status_code=404)
        return FileResponse(page_image(index_dir / doc, number), media_type="image/png")

    async def crop(request: Request) -> Response:
        """`/crop/esp32/52.png?value=40&quote=...`: the rows that print the value, boxed."""
        doc, number = request.path_params["doc"], request.path_params["page"]
        if (doc, number) not in library().texts:
            return Response(status_code=404)
        try:
            value = float(request.query_params["value"])
        except (KeyError, ValueError):
            return Response("Give the value to find, e.g. ?value=40", status_code=400)
        quote = request.query_params.get("quote", "")
        png = cited_crop(index_dir / doc, number, value, quote)
        return Response(png, media_type="image/png")

    @asynccontextmanager
    async def lifespan(app: Starlette) -> AsyncIterator[None]:
        await anyio.to_thread.run_sync(library)  # load the index before the first visitor
        yield

    return Starlette(
        lifespan=lifespan,
        middleware=[Middleware(TrustedHostMiddleware, allowed_hosts=HOSTS)],
        routes=[
            Route("/", home),
            Route("/api/ask", api_ask, methods=["POST"]),
            Route("/page/{doc}/{page:int}.png", page),
            Route("/crop/{doc}/{page:int}.png", crop),
        ],
    )


async def _lines(events: AsyncIterator[dict[str, Any]]) -> AsyncIterator[str]:
    try:
        async for event in events:
            yield json.dumps(to_jsonable_python(event)) + "\n"
    except Exception as exc:  # the visitor sees why their run failed, e.g. a rejected key
        while isinstance(exc, ExceptionGroup):  # FallbackModel wraps each model's error
            exc = exc.exceptions[-1]
        yield json.dumps({"type": "error", "text": f"{type(exc).__name__}: {exc}"}) + "\n"
