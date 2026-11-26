"""`pinout fetch`, `index`, `ask`, `mcp`, `web` and `eval`."""

from __future__ import annotations

import argparse
import asyncio
import functools
import hashlib
import os
import re
import time
import tomllib
import urllib.request
from pathlib import Path
from typing import TYPE_CHECKING, Any

from dotenv import load_dotenv
from pydantic_ai import Agent, AgentRunResult, UsageLimits
from pydantic_ai.messages import ToolCallPart

from pinout.ingest import ingest, page_image
from pinout.schema import Answer

if TYPE_CHECKING:
    from pinout.search import Library

DATA = Path("data")
INDEX = DATA / "index"
CACHE = DATA / "cache.sqlite"
# 512 px instead of the model's 2048: one image tile a page (75 vectors) instead of up to 17.
# Measured on an i5-13500H with 8 threads: 2.4 s/page at 512 px, 10 s at 1024.
LONGEST_EDGE = 512
# Planner and page-reader calls together; a stuck run stops here instead of burning free quota.
MAX_REQUESTS = 30
SAVE_EVERY = 10  # pages between saves of a datasheet's partial index


def _datasheets() -> list[dict[str, str]]:
    sheets: list[dict[str, str]] = tomllib.loads(Path("datasheets.toml").read_text())["datasheet"]
    return sheets


def fetch() -> None:
    DATA.mkdir(exist_ok=True)
    for sheet in _datasheets():
        pdf = DATA / f"{sheet['id']}.pdf"
        if not pdf.exists():
            request = urllib.request.Request(sheet["url"], headers={"User-Agent": "Mozilla/5.0"})
            with urllib.request.urlopen(request, timeout=60) as response:
                pdf.write_bytes(response.read())
        digest = hashlib.sha256(pdf.read_bytes()).hexdigest()
        if digest != sheet["sha256"]:
            raise SystemExit(f"{pdf}: SHA-256 {digest} does not match datasheets.toml")
        print(f"{pdf}  ok")


def index(folder: Path | None) -> None:
    """Index the datasheets in datasheets.toml, or every PDF in `folder`.

    A finished datasheet is skipped and an interrupted one resumes at its next page, so
    rerunning after a stop is safe.
    """
    import torch
    from PIL import Image

    from pinout.visual import VisualIndex

    if folder is None:
        sources = {s["id"]: DATA / f"{s['id']}.pdf" for s in _datasheets()}
    else:
        sources = {_doc_id(pdf): pdf for pdf in sorted(folder.glob("*.pdf"))}
        if not sources:
            raise SystemExit(f"No PDF files in {folder}")
    visual: VisualIndex | None = None  # loaded only if a page needs embedding
    total_pages, total_seconds = 0, 0.0
    for name, pdf in sources.items():
        doc_dir = INDEX / name
        if (doc_dir / "visual.pt").exists():
            if not (doc_dir / "words.json").exists():  # indexed before cited crops existed
                ingest(pdf, doc_dir, render=False)
            print(f"{name}: already indexed")
            continue
        pages = ingest(pdf, doc_dir)
        visual = visual or VisualIndex(LONGEST_EDGE)
        partial = doc_dir / "visual.partial.pt"
        embeddings = torch.load(partial) if partial.exists() else []
        if embeddings:
            print(f"{name}: resuming at page {len(embeddings) + 1}")
        start, done_before = time.perf_counter(), len(embeddings)
        for n in range(done_before + 1, pages + 1):
            embeddings.append(visual.embed_page(Image.open(page_image(doc_dir, n))))
            if n % SAVE_EVERY == 0:
                torch.save(embeddings, partial)
            per_page = (time.perf_counter() - start) / (n - done_before)
            left = (pages - n) * per_page
            print(
                f"\r{name}: page {n}/{pages}, {per_page:.1f} s/page, {left:.0f} s left  ",
                end="",
                flush=True,
            )
        seconds = time.perf_counter() - start
        torch.save(embeddings, doc_dir / "visual.pt")
        partial.unlink(missing_ok=True)
        embedded = pages - done_before
        if embedded:
            print(f"\r{name}: {pages} pages, {seconds / embedded:.2f} s/page" + " " * 20)
            total_pages += embedded
            total_seconds += seconds
    if total_pages:
        print(f"all new: {total_pages} pages, {total_seconds / total_pages:.2f} s/page")


def _doc_id(pdf: Path) -> str:
    """A datasheet id from its file name: `ESP32 Datasheet v4.pdf` -> `esp32-datasheet-v4`."""
    return re.sub(r"[^a-z0-9]+", "-", pdf.stem.lower()).strip("-") or "datasheet"


@functools.cache
def _library(docs: tuple[str, ...] | None = None) -> Library:
    """The given datasheets, or every one indexed: datasheets.toml's and the user's own."""
    from pinout.search import Library
    from pinout.visual import VisualIndex

    if docs is None:
        docs = tuple(sorted(d.name for d in INDEX.glob("*") if (d / "visual.pt").exists()))
    return Library(INDEX, list(docs), VisualIndex(LONGEST_EDGE))


def _keys() -> dict[str, str]:
    """API keys from the environment or .env. Either provider alone can plan and read pages."""
    keys = {
        "google": os.environ.get("GEMINI_API_KEY") or os.environ.get("GOOGLE_API_KEY") or "",
        "groq": os.environ.get("GROQ_API_KEY", ""),
    }
    if not any(keys.values()):
        raise SystemExit("Set GROQ_API_KEY or GEMINI_API_KEY in .env (both have free tiers).")
    return keys


def ask(question: str) -> None:
    from pinout.agent import TOOLS, Deps, build_agent, build_reader
    from pinout.models import PLANNER, VISION, chain

    keys = _keys()
    reader = build_reader(chain(VISION, CACHE, keys))
    agent = build_agent(chain(PLANNER, CACHE, keys))
    deps = Deps(library=_library(), index_dir=INDEX, reader=reader)

    async def run() -> AgentRunResult[Answer]:
        limits = UsageLimits(request_limit=MAX_REQUESTS)
        async with agent.iter(question, deps=deps, usage_limits=limits) as steps:
            async for node in steps:
                if Agent.is_call_tools_node(node):
                    for part in node.model_response.parts:
                        if isinstance(part, ToolCallPart) and part.tool_name in TOOLS:
                            print(f"  > {part.tool_name}({part.args_as_json_str()})", flush=True)
        if steps.result is None:
            raise RuntimeError("the agent run ended without a result")
        return steps.result

    result = asyncio.run(run())
    answer = result.output
    print(f"\n{answer.answer}\n")
    for claim in answer.claims:
        print(f'  {claim.value:g} {claim.unit}  ({claim.doc} p.{claim.page})  "{claim.quote}"')
    print(f"\n{result.usage.requests} model requests, pages read: {sorted(deps.read)}")


def evaluate(step: str, system: str | None, limit: int | None, subset: int | None) -> None:
    from pinout import evaluate as ev

    if step == "score":
        report = ev.score(INDEX)
        (ev.RESULTS / "summary.md").write_text(report, encoding="utf-8")
        print(report)
        return

    from pinout.models import PLANNER, VISION, chain
    from pinout.textrag import TextIndex

    keys = _keys() if step == "run" else {}
    questions = ev.load_questions()[:limit]
    if subset:
        questions = ev.stratified_subset(questions, subset)
    library = _library(tuple(s["id"] for s in _datasheets()))
    if step == "retrieval":
        ev.retrieval(questions, library, TextIndex(library.texts))
    elif system == "A":
        answer = ev.system_a(TextIndex(library.texts), chain(VISION, CACHE, keys))
        asyncio.run(ev.run_system("A", questions, answer))
    elif system == "B":
        asyncio.run(
            ev.run_system("B", questions, ev.system_b(library, INDEX, chain(VISION, CACHE, keys)))
        )
    else:
        # Only the first planner: a fallback would switch C to another model mid-run when the
        # first hits its daily cap. Hitting the cap stops the run instead.
        planner = chain(PLANNER[:1], CACHE, keys)
        answer = ev.system_c(library, INDEX, planner, chain(VISION, CACHE, keys), MAX_REQUESTS)
        asyncio.run(ev.run_system("C", questions, answer))


def mcp() -> None:
    from pinout.mcp import build_server

    build_server(_library, INDEX).run()


def web(port: int) -> None:
    import uvicorn
    from pydantic_ai.messages import ModelResponse

    from pinout.agent import TOOLS, Deps, build_agent, build_reader
    from pinout.models import PLANNER, VISION, chain
    from pinout.web import AskRequest, build_app

    async def answer(body: AskRequest) -> dict[str, Any]:
        keys = {"google": body.gemini_key, "groq": body.groq_key}
        reader = build_reader(chain(VISION, CACHE, keys))
        deps = Deps(library=_library(), index_dir=INDEX, reader=reader)
        result = await build_agent(chain(PLANNER, CACHE, keys)).run(
            body.question, deps=deps, usage_limits=UsageLimits(request_limit=MAX_REQUESTS)
        )
        steps = [
            f"{part.tool_name}({part.args_as_json_str()})"
            for message in result.all_messages()
            if isinstance(message, ModelResponse)
            for part in message.parts
            if isinstance(part, ToolCallPart) and part.tool_name in TOOLS
        ]
        return {
            "answer": result.output.model_dump(),
            "steps": steps,
            "requests": result.usage.requests,
        }

    print(f"Pinout on http://127.0.0.1:{port}")
    uvicorn.run(build_app(_library, INDEX, answer), host="127.0.0.1", port=port)


def main() -> None:
    load_dotenv(".env")
    parser = argparse.ArgumentParser(prog="pinout", description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser("fetch", help="download the datasheets and check their hashes")
    index_parser = commands.add_parser("index", help="render pages and build the visual index")
    index_parser.add_argument(
        "folder", nargs="?", type=Path, help="a folder of your own PDFs (default: datasheets.toml)"
    )
    ask_parser = commands.add_parser("ask", help="answer a question with cited pages")
    ask_parser.add_argument("question")
    commands.add_parser("mcp", help="serve search_pages and read_page over MCP (stdio)")
    web_parser = commands.add_parser("web", help="a local web app; visitors bring their own key")
    web_parser.add_argument("--port", type=int, default=8000)
    eval_parser = commands.add_parser("eval", help="DatasheetQA: retrieval, run a system, score")
    eval_parser.add_argument("step", choices=["retrieval", "run", "score"])
    eval_parser.add_argument("system", nargs="?", choices=["A", "B", "C"])
    eval_parser.add_argument("--limit", type=int, help="only the first N questions")
    eval_parser.add_argument(
        "--subset", type=int, help="N questions stratified by type, fixed seed (C runs on 12)"
    )
    args = parser.parse_args()
    if args.command == "fetch":
        fetch()
    elif args.command == "index":
        index(args.folder)
    elif args.command == "mcp":
        mcp()
    elif args.command == "web":
        web(args.port)
    elif args.command == "eval":
        if args.step == "run" and not args.system:
            parser.error("eval run needs a system: A, B or C")
        evaluate(args.step, args.system, args.limit, args.subset)
    else:
        ask(args.question)
