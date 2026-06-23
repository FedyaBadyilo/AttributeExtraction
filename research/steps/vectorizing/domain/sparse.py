"""Client-side BM25 sparse vectors (Qdrant server has no InferenceService)."""

from __future__ import annotations

from functools import lru_cache

from qdrant_client.http.models import SparseVector

BM25_MODEL = "Qdrant/bm25"
BM25_BATCH_SIZE = 32


@lru_cache(maxsize=1)
def _bm25_model():
    from fastembed import SparseTextEmbedding

    return SparseTextEmbedding(model_name=BM25_MODEL)


def embed_bm25(texts: list[str]) -> list[SparseVector]:
    """Encode texts into BM25 sparse vectors locally via fastembed."""
    model = _bm25_model()
    return [
        SparseVector(
            indices=embedding.indices.tolist(),
            values=embedding.values.tolist(),
        )
        for embedding in model.embed(texts, batch_size=BM25_BATCH_SIZE)
    ]
