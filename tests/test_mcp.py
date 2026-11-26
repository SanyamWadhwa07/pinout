from pathlib import Path
from typing import ClassVar

import pytest
from mcp.server.mcpserver.exceptions import ToolError

from pinout.mcp import build_server
from pinout.schema import PageHit


class FakeLibrary:
    texts: ClassVar = {("esp32", 52): "IOH 40 mA"}

    def search(self, query: str) -> list[PageHit]:
        return [PageHit(doc="esp32", page=52, score=0.03, snippet=f"{query}: IOH 40 mA")]


async def test_search_and_read_page(tmp_path: Path) -> None:
    (tmp_path / "esp32" / "pages").mkdir(parents=True)
    (tmp_path / "esp32" / "pages" / "0052.png").write_bytes(b"\x89PNG")
    server = build_server(FakeLibrary, tmp_path)  # type: ignore[arg-type]

    found = await server.call_tool("search_pages", {"query": "GPIO current"})
    page = await server.call_tool("read_page", {"doc": "esp32", "page": 52})

    assert "IOH 40 mA" in found.model_dump_json()
    assert [c.type for c in page.content] == ["image"]
    with pytest.raises(ToolError, match="no page 9"):
        await server.call_tool("read_page", {"doc": "esp32", "page": 9})
