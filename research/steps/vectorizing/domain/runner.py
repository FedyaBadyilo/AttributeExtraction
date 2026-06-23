"""Embed chunks and upsert into Qdrant (one collection per eos_id)."""

from __future__ import annotations

import logging
import os
import uuid
from typing import Any

from openai import OpenAI
from qdrant_client import QdrantClient
from qdrant_client.http.models import (
    Distance,
    Modifier,
    PointStruct,
    SparseVectorParams,
    VectorParams,
)

from infra.qdrant import get_qdrant_client
from research.steps.chunking.domain.models import Chunk
from research.steps.vectorizing.domain.payload import build_point_payload
from research.steps.vectorizing.domain.prepare import prepare_content_for_indexing
from research.steps.vectorizing.domain.sparse import embed_bm25

logger = logging.getLogger(__name__)

EMBED_BATCH_SIZE = 10
UPLOAD_PARALLEL = 2
UPLOAD_MAX_RETRIES = 3


def _get_embedder_client(config: dict[str, Any]) -> tuple[OpenAI, str]:
    vectorizing_cfg = config["VECTORIZING"]
    embedder_key: str = vectorizing_cfg["embedder_model_key"]
    embedder_cfg = config["EMBEDDINGS"][embedder_key]
    client = OpenAI(
        base_url=embedder_cfg["openai_api_base"],
        api_key=embedder_cfg.get("openai_api_key"),
        timeout=float(embedder_cfg.get("timeout", 120)),
        max_retries=int(embedder_cfg.get("max_retries", 3)),
    )
    return client, embedder_cfg["model"]


def _embed_texts(client: OpenAI, model: str, texts: list[str]) -> list[list[float]]:
    all_vectors: list[list[float]] = []
    for i in range(0, len(texts), EMBED_BATCH_SIZE):
        batch = texts[i : i + EMBED_BATCH_SIZE]
        resp = client.embeddings.create(model=model, input=batch)
        order = sorted(resp.data, key=lambda d: d.index)
        all_vectors.extend([d.embedding for d in order])
    return all_vectors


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

    embed_client, model = _get_embedder_client(config)
    vectors = _embed_texts(embed_client, model, enriched)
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
