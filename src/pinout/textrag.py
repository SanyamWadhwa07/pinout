"""bge-small over the PDF text layer on CPU: Pinout's text vectors, and system A, the text RAG
baseline."""

from dataclasses import dataclass
from pathlib import Path

import torch
from transformers import AutoModel, AutoTokenizer

from pinout.gate import Page
from pinout.ingest import page_texts

MODEL_ID = "BAAI/bge-small-en-v1.5"
CHUNK_TOKENS = 510  # 512 with [CLS] and [SEP]
QUERY_PREFIX = "Represent this sentence for searching relevant passages: "  # from the model card


@dataclass
class Chunk:
    doc: str
    page: int
    text: str


class TextEmbedder:
    """Text cut into 512-token chunks, one unit vector per chunk."""

    def __init__(self) -> None:
        self.tokenizer = AutoTokenizer.from_pretrained(MODEL_ID)
        self.model = AutoModel.from_pretrained(MODEL_ID).eval()

    def embed_page(self, text: str) -> torch.Tensor:
        """One row per chunk; a page without text has none."""
        chunks = self._split(text)
        return self._embed(chunks) if chunks else torch.empty(0, self.model.config.hidden_size)

    def embed_query(self, query: str) -> torch.Tensor:
        return self._embed([QUERY_PREFIX + query])[0]

    def _split(self, text: str) -> list[str]:
        offsets = self.tokenizer(text, add_special_tokens=False, return_offsets_mapping=True)[
            "offset_mapping"
        ]
        return [
            text[offsets[i][0] : offsets[min(i + CHUNK_TOKENS, len(offsets)) - 1][1]]
            for i in range(0, len(offsets), CHUNK_TOKENS)
        ]

    @torch.inference_mode()
    def _embed(self, texts: list[str]) -> torch.Tensor:
        batch = self.tokenizer(
            texts, padding=True, truncation=True, max_length=512, return_tensors="pt"
        )
        cls = self.model(**batch).last_hidden_state[:, 0]
        return torch.nn.functional.normalize(cls, dim=-1)


def text_vectors(doc_dir: Path, embedder: TextEmbedder) -> list[torch.Tensor]:
    """Each page's chunk vectors, from doc_dir/text.pt, which is written on first use."""
    path = doc_dir / "text.pt"
    if not path.exists():
        torch.save([embedder.embed_page(text) for text in page_texts(doc_dir)], path)
    vectors: list[torch.Tensor] = torch.load(path)
    return vectors


class TextIndex(TextEmbedder):
    """Each page's text layer cut into 512-token chunks; a chunk never spans two pages."""

    def __init__(self, texts: dict[Page, str]) -> None:
        super().__init__()
        self.chunks = [
            Chunk(doc, page, text)
            for (doc, page), page_text in texts.items()
            for text in self._split(page_text)
        ]
        self.embeddings = torch.cat(
            [
                self._embed([c.text for c in self.chunks[i : i + 16]])
                for i in range(0, len(self.chunks), 16)
            ]
        )

    def search(self, query: str, k: int = 5) -> list[Chunk]:
        scores = self.embeddings @ self.embed_query(query)
        return [self.chunks[int(i)] for i in scores.topk(min(k, len(self.chunks))).indices]
