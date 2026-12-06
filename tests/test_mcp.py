import base64
import io
import json
from pathlib import Path
from typing import ClassVar

import pytest
from mcp.server.mcpserver.exceptions import ToolError
from PIL import Image

from pinout.mcp import build_server
from pinout.schema import PageHit


class FakeLibrary:
    texts: ClassVar = {("esp32", 52): "IOH 40 mA"}

    def search(self, query: str) -> list[PageHit]:
        return [PageHit(doc="esp32", page=52, score=0.03, rows=f"{query}: IOH 40[typ] mA")]


async def test_search_and_read_page(tmp_path: Path) -> None:
    (tmp_path / "esp32" / "pages").mkdir(parents=True)
    (tmp_path / "esp32" / "pages" / "0052.png").write_bytes(b"\x89PNG")
    server = build_server(FakeLibrary, tmp_path)  # type: ignore[arg-type]

    found = await server.call_tool("search_pages", {"query": "GPIO current"})
    page = await server.call_tool("read_page", {"doc": "esp32", "page": 52})

    assert "IOH 40[typ] mA" in found.model_dump_json()
    assert [c.type for c in page.content] == ["image"]
    with pytest.raises(ToolError, match="no page 9"):
        await server.call_tool("read_page", {"doc": "esp32", "page": 9})


async def test_cite_returns_the_rows_that_print_the_value(tmp_path: Path) -> None:
    (tmp_path / "esp32" / "pages").mkdir(parents=True)
    Image.new("RGB", (600, 800), "white").save(tmp_path / "esp32" / "pages" / "0052.png")
    words = [[]] * 51 + [[["IOH", 20, 200, 60, 220], ["40", 400, 200, 420, 220]]]
    (tmp_path / "esp32" / "words.json").write_text(json.dumps(words))
    server = build_server(FakeLibrary, tmp_path)  # type: ignore[arg-type]

    cited = await server.call_tool("cite", {"doc": "esp32", "page": 52, "value": 40})

    [image] = cited.content
    assert image.type == "image"
    assert Image.open(io.BytesIO(base64.b64decode(image.data))).height < 800
    with pytest.raises(ToolError, match="no page 9"):
        await server.call_tool("cite", {"doc": "esp32", "page": 9, "value": 40})
