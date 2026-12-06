"""`pinout mcp`: an MCP server that lets a coding agent such as Claude Code search datasheets.

search_pages, read_page, cite and verify need no API key and make no model calls: the calling
agent reads the page images itself. answer runs Pinout's own agent, gate included, and needs
a Groq or Gemini key in the server's environment.
"""

from __future__ import annotations

from collections.abc import Awaitable, Callable
from pathlib import Path
from typing import TYPE_CHECKING

from mcp.server.mcpserver import Image, MCPServer
from mcp.server.mcpserver.exceptions import ToolError

from pinout.crop import cited_crop
from pinout.ingest import page_image, page_words
from pinout.schema import Answer, Claim, Column, PageHit
from pinout.verify import check

if TYPE_CHECKING:
    from pinout.search import Library

INSTRUCTIONS = """\
Electronics datasheets, searchable by page. Call search_pages, then read_page on the best hit
to see the page as an image. Quote each value exactly as printed, with its doc and page, call
verify to check its column and unit against the page, and cite to show the user the rows it is
printed in. answer asks Pinout's own agent and returns a gated, cited answer.
"""


def build_server(
    library: Callable[[], Library],
    index_dir: Path,
    ask: Callable[[str], Awaitable[Answer]] | None = None,
) -> MCPServer:
    """`library` is called on the first tool call: loading the models takes long enough to
    trip a client's startup timeout. `ask` runs Pinout's agent; None when there is no key."""
    server = MCPServer("pinout", instructions=INSTRUCTIONS)

    @server.tool()
    def search_pages(query: str) -> list[PageHit]:
        """Find the datasheet pages most likely to answer `query`, best first."""
        return library().search(query)

    @server.tool()
    def read_page(doc: str, page: int) -> Image:
        """Return one datasheet page as a PNG image."""
        if (doc, page) not in library().texts:
            raise ToolError(f"There is no page {page} in {doc!r}; use ids from search_pages.")
        return Image(path=page_image(index_dir / doc, page))

    @server.tool()
    def cite(doc: str, page: int, value: float, quote: str = "") -> Image:
        """Return the rows of a page that print `value`, with the value boxed, to show the
        user where a number comes from. `quote` is the row as read, to pick between repeats.
        The whole page comes back if the page has no text layer or does not print the value."""
        if (doc, page) not in library().texts:
            raise ToolError(f"There is no page {page} in {doc!r}; use ids from search_pages.")
        return Image(data=cited_crop(index_dir / doc, page, value, quote), format="png")

    @server.tool()
    def verify(
        doc: str, page: int, value: float, unit: str = "", column: Column = "", quote: str = ""
    ) -> list[str]:
        """Check a value read off a page: is it printed under `column` (min, typ or max) and
        with `unit`? Returns one line per problem; an empty list means the page bears it out
        or, without a text layer, cannot say."""
        if (doc, page) not in library().texts:
            raise ToolError(f"There is no page {page} in {doc!r}; use ids from search_pages.")
        claim = Claim(value=value, unit=unit, doc=doc, page=page, quote=quote, column=column)
        return check(claim, page_words(index_dir / doc, page))

    @server.tool()
    async def answer(question: str) -> Answer:
        """Ask Pinout's agent: every value in the answer is cited to a page it read and checked
        against that page; `abstain` says why when the datasheets do not answer."""
        if ask is None:
            raise ToolError(
                "answer needs GROQ_API_KEY or GEMINI_API_KEY in the MCP server's environment; "
                "search_pages, read_page, verify and cite need no key."
            )
        return await ask(question)

    return server
