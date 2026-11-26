"""`pinout mcp`: an MCP server that lets a coding agent such as Claude Code search datasheets.

The calling agent reads the page images itself, so the server needs no API key and makes no
model calls.
"""

from __future__ import annotations

from collections.abc import Callable
from pathlib import Path
from typing import TYPE_CHECKING

from mcp.server.mcpserver import Image, MCPServer
from mcp.server.mcpserver.exceptions import ToolError

from pinout.crop import cited_crop
from pinout.ingest import page_image
from pinout.schema import PageHit

if TYPE_CHECKING:
    from pinout.search import Library

INSTRUCTIONS = """\
Electronics datasheets, searchable by page. Call search_pages, then read_page on the best hit
to see the page as an image. Quote each value exactly as printed, with its doc and page, and
call cite to show the user the rows it is printed in.
"""


def build_server(library: Callable[[], Library], index_dir: Path) -> MCPServer:
    """`library` is called on the first tool call: loading the models takes long enough to
    trip a client's startup timeout."""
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

    return server
