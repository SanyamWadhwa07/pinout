"""Turn each PDF page into a PNG plus its text layer."""

import json
from pathlib import Path

import pypdfium2 as pdfium

# 2x the PDF's 72 dpi keeps table digits legible for the vision model.
RENDER_SCALE = 2.0


def ingest(pdf: Path, out: Path) -> int:
    """Write out/pages/NNNN.png and out/text.json; return the page count."""
    pages_dir = out / "pages"
    pages_dir.mkdir(parents=True, exist_ok=True)
    doc = pdfium.PdfDocument(pdf)
    texts = []
    for i, page in enumerate(doc, start=1):
        page.render(scale=RENDER_SCALE).to_pil().save(pages_dir / f"{i:04d}.png")
        texts.append(page.get_textpage().get_text_range())
    (out / "text.json").write_text(json.dumps(texts, ensure_ascii=False), encoding="utf-8")
    return len(texts)


def page_image(doc_dir: Path, page: int) -> Path:
    return doc_dir / "pages" / f"{page:04d}.png"


def page_texts(doc_dir: Path) -> list[str]:
    texts: list[str] = json.loads((doc_dir / "text.json").read_text(encoding="utf-8"))
    return texts
