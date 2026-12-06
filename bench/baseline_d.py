"""Baseline D: the datasheet-rag pipeline (github.com/vaidehisingh12/datasheet-rag, commit
6d3bd0687edd), the strongest open datasheet retriever we know of, run on DatasheetQA.

Ported from that repo, with its settings: Docling with table structure and no OCR, its
section- and table-aware chunker (vendored unchanged in bench/datasheet_rag/), BM25Okapi over
the document id, section, caption and text with its letter/digit tokenizer, bge-small-en-v1.5
over the same chunks with the document name in front, and reciprocal rank fusion (k = 60) of
the top 50 from each. Only its Qdrant store is replaced, by exact cosine search in memory,
which returns the same ranking.

    uv run --group bench python bench/baseline_d.py [dev|test]

Docling's parse of each datasheet is cached under $PINOUT_HOME/bench/docling, so only the
first run is slow. Writes results/<split>/retrieval-d.jsonl: per question, the pages of D's top 5
chunks in rank order. A chunk can span pages, so that list can be longer than 5; this is
the hit@5 rule of datasheet-rag's own evaluation. Also writes results/<split>/context-d.jsonl,
the text of those 5 chunks for every question, unanswerable ones included, which
`pinout eval run D` answers from.
"""

import json
import os
import re
import sys
import time
import tomllib
from pathlib import Path

import numpy as np
from docling.datamodel.base_models import InputFormat
from docling.datamodel.pipeline_options import PdfPipelineOptions
from docling.document_converter import DocumentConverter, PdfFormatOption
from docling_core.types.doc import DoclingDocument
from rank_bm25 import BM25Okapi
from sentence_transformers import SentenceTransformer

sys.path.insert(0, str(Path(__file__).parent))
from datasheet_rag.chunk import Chunk, chunk_document

HOME = Path(os.environ.get("PINOUT_HOME") or Path.home() / ".pinout")
DATASHEETS = Path("src/pinout/datasheets.toml")
SPLIT = sys.argv[1] if len(sys.argv) > 1 else "dev"
QUESTIONS = Path(f"eval/{SPLIT}.jsonl")
OUT = Path(f"results/{SPLIT}/retrieval-d.jsonl")
CONTEXT = Path(f"results/{SPLIT}/context-d.jsonl")
EMBED_MODEL = "BAAI/bge-small-en-v1.5"
QUERY_PREFIX = "Represent this sentence for searching relevant passages: "
RRF_K, CANDIDATES, K = 60, 50, 5
NAME = "D: datasheet-rag (Docling chunks, BM25 + bge, RRF)"


def parse(pdf: Path, doc_id: str, converter: DocumentConverter) -> DoclingDocument:
    cached = HOME / "bench" / "docling" / f"{doc_id}.json"
    if cached.exists():
        return DoclingDocument.load_from_json(cached)
    start = time.perf_counter()
    doc = converter.convert(pdf).document
    cached.parent.mkdir(parents=True, exist_ok=True)
    doc.save_as_json(cached)
    print(f"{doc_id}: parsed in {time.perf_counter() - start:.0f} s", flush=True)
    return doc


def tokenize(text: str) -> list[str]:
    """datasheet-rag's BM25 tokenizer: each word, plus its letter and digit runs."""
    tokens = []
    for word in re.findall(r"[a-z0-9]+", text.lower()):
        tokens.append(word)
        pieces = re.findall(r"[a-z]+|[0-9]+", word)
        if len(pieces) > 1:
            tokens.extend(pieces)
    return tokens


def fuse(*rankings: list[int]) -> list[int]:
    scores: dict[int, float] = {}
    for ranking in rankings:
        for rank, i in enumerate(ranking, 1):
            scores[i] = scores.get(i, 0.0) + 1.0 / (RRF_K + rank)
    return sorted(scores, key=lambda i: -scores[i])


def main() -> None:
    options = PdfPipelineOptions()
    options.do_ocr = False
    options.do_table_structure = True
    converter = DocumentConverter(
        format_options={InputFormat.PDF: PdfFormatOption(pipeline_options=options)}
    )
    model = SentenceTransformer(EMBED_MODEL, device="cpu")

    def count(text: str) -> int:
        return len(model.tokenizer.encode(text, add_special_tokens=False))

    chunks: list[Chunk] = []
    for sheet in tomllib.loads(DATASHEETS.read_text(encoding="utf-8"))["datasheet"]:
        doc = parse(HOME / f"{sheet['id']}.pdf", sheet["id"], converter)
        chunks += chunk_document(doc, sheet["id"], "datasheet", count=count)
    print(f"{len(chunks)} chunks", flush=True)

    bm25 = BM25Okapi([tokenize(f"{c.doc_id} {c.section} {c.caption} {c.text}") for c in chunks])
    vectors = model.encode(
        [c.embed_text() for c in chunks], batch_size=64, normalize_embeddings=True
    )
    rows, contexts, covered = [], [], []
    for line in QUESTIONS.read_text(encoding="utf-8").splitlines():
        q = json.loads(line)
        query = model.encode(QUERY_PREFIX + q["question"], normalize_embeddings=True)
        dense = list(np.argsort(-(vectors @ query), kind="stable")[:CANDIDATES])
        sparse = list(
            np.argsort(-bm25.get_scores(tokenize(q["question"])), kind="stable")[:CANDIDATES]
        )
        top = [chunks[i] for i in fuse(dense, sparse)[:K]]
        texts = [{"doc": c.doc_id, "pages": c.pages, "text": c.embed_text()} for c in top]
        contexts.append({"id": q["id"], "chunks": texts})
        if q.get("unanswerable"):
            continue
        pages: list[tuple[str, int]] = []
        for c in top:
            for page in c.pages:
                if (c.doc_id, page) not in pages:
                    pages.append((c.doc_id, page))
        covered.append(len(pages))
        rows.append({"id": q["id"], "rankings": {NAME: pages}})
    OUT.write_text("".join(json.dumps(r) + "\n" for r in rows), encoding="utf-8")
    CONTEXT.write_text(
        "".join(json.dumps(c, ensure_ascii=False) + "\n" for c in contexts), encoding="utf-8"
    )
    print(f"{OUT}: {len(rows)} questions, top 5 chunks cover {np.mean(covered):.1f} pages")


if __name__ == "__main__":
    main()
