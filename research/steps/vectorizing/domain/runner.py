"""Embed chunks and upsert into Qdrant (one collection per eos_id)."""

from __future__ import annotations

import logging
import os
import uuid
from typing import Any

from infra.llm.embeddings import get_openai_embeddings
from infra.qdrant import get_qdrant_client
from qdrant_client import QdrantClient
from qdrant_client.http.models import (
    Distance,
    Modifier,
    PointStruct,
    SparseVectorParams,
    VectorParams,
)
from research.steps.chunking.domain.models import Chunk
from research.steps.vectorizing.domain.payload import build_point_payload
from research.steps.vectorizing.domain.prepare import prepare_content_for_indexing
from research.steps.vectorizing.domain.sparse import embed_bm25

logger = logging.getLogger(__name__)

EMBED_CHUNK_SIZE = 64
UPLOAD_PARALLEL = 2
UPLOAD_MAX_RETRIES = 3


def _embed_dense_texts(texts: list[str], config: dict[str, Any]) -> list[list[float]]:
    embedder_key: str = config["VECTORIZING"]["embedder_model_key"]
    embedder = get_openai_embeddings(embedder_key, config)
    return embedder.embed_documents(texts, chunk_size=EMBED_CHUNK_SIZE)


def _ensure_collection(client: QdrantClient, collection_name: str, vector_size: int) -> None:
    if client.collection_exists(collection_name):
        client.delete_collection(collection_name)
    client.create_collection(
        collection_name=collection_name,
        vectors_config={"dense": VectorParams(size=vector_size, distance=Distance.COSINE)},
        sparse_vectors_config={"bm25": SparseVectorParams(modifier=Modifier.IDF)},
    )


def index_chunks(
    items: list[Chunk],
    config: dict[str, Any],
    collection_name: str,
    *,
    qdrant: QdrantClient | None = None,
) -> int:
    """Embed chunks, recreate collection, upsert points. Returns number of points upserted."""
    if not items:
        return 0

    enriched = [
        prepare_content_for_indexing(chunk.content, chunk.metadata.header_path)
        for chunk in items
    ]

    vectors = _embed_dense_texts(enriched, config)
    vector_size = len(vectors[0])
    logger.info("Embedded %d texts, vector size %d", len(vectors), vector_size)

    qdrant = qdrant or get_qdrant_client(config)
    _ensure_collection(qdrant, collection_name, vector_size)

    sparse_vectors = embed_bm25(enriched)

    points = [
        PointStruct(
            id=str(uuid.uuid4()),
            vector={
                "dense": vec,
                "bm25": sparse_vec,
            },
            payload=build_point_payload(chunk),
        )
        for chunk, vec, sparse_vec in zip(items, vectors, sparse_vectors)
    ]

    cpu_count = os.cpu_count() or 4
    n = len(points)
    batch_size = min(256, max(32, n // max(cpu_count * 2, 1)))
    qdrant.upload_points(
        collection_name=collection_name,
        points=points,
        batch_size=batch_size,
        wait=True,
        parallel=UPLOAD_PARALLEL,
        max_retries=UPLOAD_MAX_RETRIES,
    )
    logger.info("Upserted %d points to collection %s", len(points), collection_name)
    return len(points)
