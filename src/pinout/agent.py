"""The Pinout agent: search pages, read them as images, compute, and answer with citations."""

from __future__ import annotations

from collections.abc import AsyncIterator
from dataclasses import dataclass, field
from pathlib import Path
from typing import TYPE_CHECKING, Any

from pydantic_ai import Agent, BinaryContent, ModelRetry, RunContext, UsageLimits
from pydantic_ai.messages import ToolCallPart
from pydantic_ai.models import Model

from pinout.compute import compute as unit_compute
from pinout.gate import Page, problems
from pinout.ingest import Word, page_image, page_words
from pinout.schema import Answer, PageHit, Reading

if TYPE_CHECKING:
    from pinout.search import Library

INSTRUCTIONS = """\
You answer questions about electronic parts using only their datasheets.
1. Call search_pages to find the pages that state each value you need.
2. Call read_page on the search hit whose snippet best matches, before you cite it. If the
   reading is not found, try the next hit or a new search.
3. Use compute for any arithmetic or comparison between quantities; never do it in your head.
4. If the answer is no and another loaded datasheet describes a part that would work, say so,
   and read and cite the rating that shows it fits.
5. Answer directly. Cite every datasheet value you rely on as a claim, with the number exactly
   as printed on that page (e.g. 40 with unit mA, not 0.04 A). Numbers given in the question are
   not claims.
"""

READER_INSTRUCTIONS = """\
You read one datasheet page image and report the single value that answers the question,
exactly as printed, with its unit, its test conditions and the table or figure it is in.
If the page does not state it, set found to false.
"""

TOOLS = {"search_pages", "read_page", "compute"}


@dataclass
class Deps:
    library: Library
    index_dir: Path
    reader: Agent[None, Reading]
    read: dict[Page, set[float]] = field(default_factory=dict)
    rejected: list[str] = field(default_factory=list)  # the gate's reason for each retry
    # Each (doc, page, question) read so far: asking again costs no model request.
    readings: dict[tuple[str, int, str], Reading] = field(default_factory=dict)


def build_reader(model: Model) -> Agent[None, Reading]:
    return Agent(model, output_type=Reading, instructions=READER_INSTRUCTIONS)


def build_agent(model: Model) -> Agent[Deps, Answer]:
    agent = Agent(
        model,
        deps_type=Deps,
        output_type=Answer,
        instructions=INSTRUCTIONS,
        retries={"tools": 2, "output": 3},
    )

    @agent.tool
    def search_pages(ctx: RunContext[Deps], query: str) -> list[PageHit]:
        """Find the datasheet pages most likely to answer `query`, best first."""
        return ctx.deps.library.search(query)

    @agent.tool
    async def read_page(ctx: RunContext[Deps], doc: str, page: int, question: str) -> Reading:
        """Read one page image and return the value that answers `question`."""
        if (doc, page) not in ctx.deps.library.texts:
            raise ModelRetry(f"There is no page {page} in {doc!r}; use ids from search_pages.")
        if (doc, page, question) in ctx.deps.readings:
            return ctx.deps.readings[(doc, page, question)]
        image = page_image(ctx.deps.index_dir / doc, page).read_bytes()
        result = await ctx.deps.reader.run(
            [question, BinaryContent(data=image, media_type="image/png")], usage=ctx.usage
        )
        reading = ctx.deps.readings[(doc, page, question)] = result.output
        values = ctx.deps.read.setdefault((doc, page), set())
        if reading.found and reading.value is not None:
            values.add(abs(reading.value))
        return reading

    @agent.tool_plain
    def compute(expr: str) -> str:
        """Evaluate unit-aware arithmetic or a comparison: `1.2 A / 40 mA`, `40 mA > 1.2 A`."""
        try:
            return unit_compute(expr)
        except Exception as exc:  # pint raises a different type per kind of malformed input
            raise ModelRetry(f"compute could not evaluate {expr!r}: {exc}") from exc

    @agent.output_validator
    def gate(ctx: RunContext[Deps], answer: Answer) -> Answer:
        def words(page: Page) -> list[Word]:
            return page_words(ctx.deps.index_dir / page[0], page[1])

        issues = problems(answer, ctx.deps.read, ctx.deps.library.texts, words)
        if issues:
            ctx.deps.rejected.append("\n".join(issues))
            raise ModelRetry("\n".join(issues))
        return answer

    return agent


async def run_events(
    agent: Agent[Deps, Answer], question: str, deps: Deps, max_requests: int
) -> AsyncIterator[dict[str, Any]]:
    """Run the agent and yield what it does as it does it.

    `{"type": "step", "text": ...}` for each tool call, `{"type": "rejected", "text": ...}`
    each time the gate sends the answer back, and last `{"type": "answer", "answer": Answer,
    "requests": int}`.
    """
    limits = UsageLimits(request_limit=max_requests)
    reported = 0
    async with agent.iter(question, deps=deps, usage_limits=limits) as run:
        async for node in run:
            for reason in deps.rejected[reported:]:
                yield {"type": "rejected", "text": reason}
            reported = len(deps.rejected)
            if Agent.is_call_tools_node(node):
                for part in node.model_response.parts:
                    if isinstance(part, ToolCallPart) and part.tool_name in TOOLS:
                        step = f"{part.tool_name}({part.args_as_json_str()})"
                        yield {"type": "step", "text": step}
    if run.result is None:
        raise RuntimeError("the agent run ended without a result")
    yield {"type": "answer", "answer": run.result.output, "requests": run.result.usage.requests}
