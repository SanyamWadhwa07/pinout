"""Late-interaction page retrieval with colSmol-256M on CPU."""

import os
from typing import ClassVar

import torch
from colpali_engine.models import ColIdefics3, ColIdefics3Processor
from PIL import Image
from transformers.utils import logging as hf_logging

hf_logging.disable_progress_bar()  # type: ignore[no-untyped-call]

MODEL_ID = "vidore/colSmol-256M"

# The checkpoint was trained with these prompts. colpali-engine 0.3.11+ sends others
# (see the model card's warning), which changes the embeddings.
QUERY_SUFFIX = "<end_of_utterance>" * 10 + "\n"


class _Processor(ColIdefics3Processor):  # type: ignore[misc]
    query_prefix: ClassVar[str] = "Query: "
    visual_prompt_prefix: ClassVar[str] = (
        "<|im_start|>User: Describe the image.<image><end_of_utterance>"
    )


class VisualIndex:
    def __init__(self, longest_edge: int) -> None:
        # Half the cores, so indexing leaves the laptop usable.
        torch.set_num_threads(max(1, (os.cpu_count() or 2) // 2))
        self.model = ColIdefics3.from_pretrained(MODEL_ID, dtype=torch.float32).eval()
        self.processor = _Processor.from_pretrained(MODEL_ID)
        self.processor.image_processor.size = {"longest_edge": longest_edge}

    @torch.inference_mode()
    def embed_page(self, image: Image.Image) -> torch.Tensor:
        """One page at a time: batching gains little on CPU and costs memory."""
        emb: torch.Tensor = self.model(**self.processor.process_images([image]))[0]
        return emb.to(torch.float16)

    @torch.inference_mode()
    def embed_query(self, query: str) -> torch.Tensor:
        batch = self.processor.process_queries([query], suffix=QUERY_SUFFIX)
        emb: torch.Tensor = self.model(**batch)[0]
        return emb


def maxsim(query: torch.Tensor, pages: list[torch.Tensor]) -> list[float]:
    """Sum over query tokens of the best-matching patch on each page."""
    return [float((query @ page.float().T).max(dim=1).values.sum()) for page in pages]
