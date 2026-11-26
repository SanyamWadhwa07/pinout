"""System A, the baseline: text RAG over the PDF text layer with bge-small on CPU."""

from dataclasses import dataclass

import torch
from transformers import AutoModel, AutoTokenizer

from pinout.gate import Page

MODEL_ID = "BAAI/bge-small-en-v1.5"
CHUNK_TOKENS = 510  # 512 with [CLS] and [SEP]
QUERY_PREFIX = "Represent this sentence for searching relevant passages: "  # from the model card


@dataclass
class Chunk:
    doc: str
    page: int
    text: str


class TextIndex:
    """Each page's text layer cut into 512-token chunks; a chunk never spans two pages."""

    def __init__(self, texts: dict[Page, str]) -> None:
        self.tokenizer = AutoTokenizer.from_pretrained(MODEL_ID)
        self.model = AutoModel.from_pretrained(MODEL_ID).eval()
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

    def search(self, query: str, k: int = 5) -> list[Chunk]:
        scores = self.embeddings @ self._embed([QUERY_PREFIX + query])[0]
        return [self.chunks[int(i)] for i in scores.topk(min(k, len(self.chunks))).indices]
