import ctypes
import itertools
import json
from pathlib import Path

import pypdfium2 as pdfium
import pypdfium2.raw as pdfium_c

from pinout.ingest import RENDER_SCALE, ingest, page_words


def write_pdf(path: Path, text: str, x: float, y: float) -> None:
    """A 200 x 100 pt page printing `text` in 10 pt Helvetica with its baseline at (x, y)."""
    pdf = pdfium.PdfDocument.new()
    page = pdf.new_page(200, 100)
    obj = pdfium_c.FPDFPageObj_NewTextObj(pdf, b"Helvetica", ctypes.c_float(10))
    encoded = (text + "\x00").encode("utf-16-le")
    pdfium_c.FPDFText_SetText(obj, ctypes.cast(encoded, ctypes.POINTER(ctypes.c_ushort)))
    pdfium_c.FPDFPageObj_Transform(obj, 1, 0, 0, 1, x, y)
    pdfium_c.FPDFPage_InsertObject(page, obj)
    page.gen_content()
    pdf.save(path)


def test_ingest_keeps_each_words_box_on_the_rendered_page(tmp_path: Path) -> None:
    write_pdf(tmp_path / "part.pdf", "IOH 40 mA", x=20, y=70)

    assert ingest(tmp_path / "part.pdf", tmp_path / "part") == 1

    words = page_words(tmp_path / "part", 1)
    assert [w[0] for w in words] == ["IOH", "40", "mA"]
    assert json.loads((tmp_path / "part" / "text.json").read_text()) == ["IOH 40 mA"]
    _, left, top, _, bottom = words[0]
    # Baseline 70 pt up a 100 pt page: the glyphs sit just above 30 pt from the top.
    assert abs(left - 20 * RENDER_SCALE) < 2
    assert 20 * RENDER_SCALE < top < bottom <= 30 * RENDER_SCALE + 1
    assert all(a[3] < b[1] for a, b in itertools.pairwise(words))


def test_page_words_is_empty_for_an_index_without_boxes(tmp_path: Path) -> None:
    assert page_words(tmp_path, 1) == []
