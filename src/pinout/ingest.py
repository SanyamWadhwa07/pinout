"""Turn each PDF page into a PNG plus its text layer and the box of every word on it."""

import json
from pathlib import Path

import pypdfium2 as pdfium

# 2x the PDF's 72 dpi keeps table digits legible for the vision model.
RENDER_SCALE = 2.0

# A word and its box on the rendered page, in pixels: text, left, top, right, bottom.
Word = tuple[str, float, float, float, float]


def ingest(pdf: Path, out: Path, render: bool = True) -> int:
    """Write out/pages/NNNN.png, out/text.json and out/words.json; return the page count.

    With `render` false only the two JSON files are written, for an index built before
    words.json existed.
    """
    pages_dir = out / "pages"
    pages_dir.mkdir(parents=True, exist_ok=True)
    doc = pdfium.PdfDocument(pdf)
    texts, words = [], []
    for i, page in enumerate(doc, start=1):
        if render:
            page.render(scale=RENDER_SCALE).to_pil().save(pages_dir / f"{i:04d}.png")
        textpage = page.get_textpage()
        texts.append(textpage.get_text_range())
        words.append(_words(page, textpage))
    (out / "text.json").write_text(json.dumps(texts, ensure_ascii=False), encoding="utf-8")
    (out / "words.json").write_text(json.dumps(words, ensure_ascii=False), encoding="utf-8")
    return len(texts)


def _words(page: pdfium.PdfPage, textpage: pdfium.PdfTextPage) -> list[Word]:
    """Whitespace-separated words with the union of their character boxes.

    A rotated page is left without boxes: the boxes are in unrotated page space, and a crop
    there falls back to the whole page.
    """
    if page.get_rotation():
        return []
    height = page.get_height()
    text = textpage.get_text_range()  # one character per pdfium char index
    words: list[Word] = []
    chars: list[str] = []
    boxes: list[tuple[float, float, float, float]] = []
    for i, char in enumerate([*text, " "]):
        if not char.isspace():
            chars.append(char)
            boxes.append(textpage.get_charbox(i))
            continue
        if chars:
            left, right = min(b[0] for b in boxes), max(b[2] for b in boxes)
            top, bottom = height - max(b[3] for b in boxes), height - min(b[1] for b in boxes)
            left, top, right, bottom = (
                round(v * RENDER_SCALE, 1) for v in (left, top, right, bottom)
            )
            words.append(("".join(chars), left, top, right, bottom))
            chars, boxes = [], []
    return words


def page_image(doc_dir: Path, page: int) -> Path:
    return doc_dir / "pages" / f"{page:04d}.png"


def page_texts(doc_dir: Path) -> list[str]:
    texts: list[str] = json.loads((doc_dir / "text.json").read_text(encoding="utf-8"))
    return texts


def page_words(doc_dir: Path, page: int) -> list[Word]:
    """The words on `page` with their boxes; empty when the index predates words.json."""
    path = doc_dir / "words.json"
    if not path.exists():
        return []
    pages = json.loads(path.read_text(encoding="utf-8"))
    return [(w[0], w[1], w[2], w[3], w[4]) for w in pages[page - 1]]
