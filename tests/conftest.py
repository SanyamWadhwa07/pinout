import ctypes
from collections.abc import Callable
from pathlib import Path

import pypdfium2 as pdfium
import pypdfium2.raw as pdfium_c
import pytest

WritePdf = Callable[[Path, list[str]], None]


def _write_pdf(path: Path, pages: list[str]) -> None:
    """200 x 100 pt pages, each printing its text in 10 pt Helvetica with the baseline at
    (20, 70)."""
    pdf = pdfium.PdfDocument.new()
    for text in pages:
        page = pdf.new_page(200, 100)
        obj = pdfium_c.FPDFPageObj_NewTextObj(pdf, b"Helvetica", ctypes.c_float(10))
        encoded = (text + "\x00").encode("utf-16-le")
        pdfium_c.FPDFText_SetText(obj, ctypes.cast(encoded, ctypes.POINTER(ctypes.c_ushort)))
        pdfium_c.FPDFPageObj_Transform(obj, 1, 0, 0, 1, 20, 70)
        pdfium_c.FPDFPage_InsertObject(page, obj)
        page.gen_content()
    pdf.save(path)


@pytest.fixture
def write_pdf() -> WritePdf:
    return _write_pdf
