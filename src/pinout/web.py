"""`pinout web`: a one-page app where each visitor brings their own free API key."""

from __future__ import annotations

from collections.abc import Awaitable, Callable
from pathlib import Path
from typing import TYPE_CHECKING, Any

from pydantic import BaseModel, ValidationError
from starlette.applications import Starlette
from starlette.requests import Request
from starlette.responses import FileResponse, HTMLResponse, JSONResponse, Response
from starlette.routing import Route

from pinout.ingest import page_image

if TYPE_CHECKING:
    from pinout.search import Library

INDEX_HTML = Path(__file__).with_name("index.html")


class AskRequest(BaseModel):
    question: str = ""
    gemini_key: str = ""
    groq_key: str = ""


Ask = Callable[[AskRequest], Awaitable[dict[str, Any]]]


def build_app(library: Callable[[], Library], index_dir: Path, ask: Ask) -> Starlette:
    async def home(request: Request) -> Response:
        return HTMLResponse(INDEX_HTML.read_text(encoding="utf-8"))

    async def api_ask(request: Request) -> Response:
        try:
            body = AskRequest.model_validate_json(await request.body())
        except ValidationError:
            return JSONResponse({"error": "Send JSON with a question and an API key."}, 400)
        if not body.question.strip() or not (body.gemini_key.strip() or body.groq_key.strip()):
            return JSONResponse({"error": "A question and a Groq or Gemini key are needed."}, 400)
        try:
            return JSONResponse(await ask(body))
        except Exception as exc:  # the visitor sees why their run failed, e.g. a rejected key
            while isinstance(exc, ExceptionGroup):  # FallbackModel wraps each model's error
                exc = exc.exceptions[-1]
            return JSONResponse({"error": f"{type(exc).__name__}: {exc}"}, status_code=502)

    async def page(request: Request) -> Response:
        doc, number = request.path_params["doc"], request.path_params["page"]
        if (doc, number) not in library().texts:
            return Response(status_code=404)
        return FileResponse(page_image(index_dir / doc, number), media_type="image/png")

    return Starlette(
        routes=[
            Route("/", home),
            Route("/api/ask", api_ask, methods=["POST"]),
            Route("/page/{doc}/{page:int}.png", page),
        ]
    )
