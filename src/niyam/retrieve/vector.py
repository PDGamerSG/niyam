"""Exact cosine search over one FastEmbed vector per passage."""

from __future__ import annotations

import hashlib
import time
from pathlib import Path
from tempfile import NamedTemporaryFile

import numpy as np
from fastembed import TextEmbedding

from niyam.config import get_settings
from niyam.types import Passage, Retrieval, RetrievedPassage

BGE_QUERY = "Represent this sentence for searching relevant passages: "


def _normalize(vectors: np.ndarray) -> np.ndarray:
    lengths = np.linalg.norm(vectors, axis=-1, keepdims=True)
    return vectors / np.maximum(lengths, 1e-12)


def _matrix(passages: list[Passage], encoder: TextEmbedding, model: str, cache: Path) -> np.ndarray:
    digest = hashlib.sha256(model.encode())
    for passage in passages:
        digest.update(b"\n")
        digest.update(passage.model_dump_json().encode())
    path = cache / f"passages-{digest.hexdigest()}.npy"
    if path.exists():
        return np.load(path, mmap_mode="r", allow_pickle=False)

    # Group similar lengths to reduce padding. FastEmbed truncates long passages
    # at the model limit (512 tokens for BGE). Restore corpus order before saving.
    order = sorted(range(len(passages)), key=lambda i: len(passages[i].text))
    texts = [passages[i].text for i in order]
    vectors = np.stack(list(encoder.passage_embed(texts, batch_size=32))).astype(np.float32)
    matrix = np.empty_like(vectors)
    matrix[order] = _normalize(vectors)
    cache.mkdir(parents=True, exist_ok=True)
    with NamedTemporaryFile(dir=cache, delete=False) as tmp:
        np.save(tmp, matrix, allow_pickle=False)
    Path(tmp.name).replace(path)
    return matrix


class VectorRetriever:
    name = "vector"

    def __init__(self, passages: list[Passage]):
        if not passages:
            raise ValueError("Cannot build a vector index without passages")
        settings = get_settings()
        model = settings.embed_model
        self._prefix = BGE_QUERY if model.lower().startswith("baai/bge-") and "-en" in model else ""
        self._encoder = TextEmbedding(
            model_name=model, cache_dir=str(settings.cache_dir / "fastembed"), threads=6
        )
        self._passages = passages
        self._matrix = _matrix(passages, self._encoder, model, settings.cache_dir)

    def retrieve(self, question: str, k: int = 10) -> Retrieval:
        start = time.perf_counter()
        vector = next(iter(self._encoder.query_embed(self._prefix + question)))
        scores = self._matrix @ _normalize(vector)
        indices = np.argsort(-scores, kind="stable")[: max(k, 0)]
        hits = [
            RetrievedPassage(passage=self._passages[i], score=float(scores[i]), rank=rank)
            for rank, i in enumerate(indices, 1)
        ]
        return Retrieval(
            question=question,
            retriever=self.name,
            passages=hits,
            latency_ms=(time.perf_counter() - start) * 1000,
        )


def build_vector_retriever(passages: list[Passage]) -> VectorRetriever:
    return VectorRetriever(passages)
