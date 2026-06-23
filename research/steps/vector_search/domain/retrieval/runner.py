"""Hybrid Qdrant retrieval: dense + client-side BM25 via RRF."""

from __future__ import annotations

import logging
from typing import Any

from infra.llm.embeddings import get_openai_embeddings
from infra.qdrant import get_qdrant_client
from qdrant_client import QdrantClient
from qdrant_client.http import models as qdrant_models

from research.steps.attribute_grouping.domain.models import ClassAttribute
from research.steps.vector_search.domain.models import (
    AttributeRetrievalResult,
    ChunkHit,
    ChunkPayload,
)
from research.steps.vector_search.domain.query import build_attribute_retrieval_query
from research.steps.vectorizing.domain.points import DENSE_VECTOR_NAME, SPARSE_VECTOR_NAME
from research.steps.vectorizing.domain.sparse_embed import embed_sparse_queries

logger = logging.getLogger(__name__)


def _vector_search_cfg(config: dict[str, Any]) -> dict[str, Any]:
    return config["VECTOR_SEARCH"]


def _embed_dense_query(text: str, config: dict[str, Any]) -> list[float]:
    embedder_key: str = _vector_search_cfg(config)["embedder_model_key"]
    embedder = get_openai_embeddings(embedder_key, config)
    return embedder.embed_query(text)


def _hybrid_search(
    qdrant: QdrantClient,
    collection_name: str,
    query: str,
    *,
    limit: int,
    prefetch_limit_dense: int,
    prefetch_limit_bm25: int,
    dense_vector: list[float],
    sparse_vector: qdrant_models.SparseVector,
) -> list[ChunkHit]:
    requests = [
        qdrant_models.QueryRequest(
            prefetch=[
                qdrant_models.Prefetch(
                    query=dense_vector,
                    using=DENSE_VECTOR_NAME,
                    limit=prefetch_limit_dense,
                ),
                qdrant_models.Prefetch(
                    query=sparse_vector,
                    using=SPARSE_VECTOR_NAME,
                    limit=prefetch_limit_bm25,
                ),
            ],
            query=qdrant_models.FusionQuery(fusion=qdrant_models.Fusion.RRF),
            limit=limit,
            with_payload=True,
        ),
    ]
    responses = qdrant.query_batch_points(
        collection_name=collection_name,
        requests=requests,
    )

    hits: list[ChunkHit] = []
    for resp in responses:
        for point in resp.points:
            payload = ChunkPayload.model_validate(point.payload)
            hits.append(
                ChunkHit(
                    id=str(point.id),
                    score=point.score,
                    payload=payload,
                )
            )
    hits.sort(key=lambda hit: -hit.score)
    return hits[:limit]


def retrieve(
    attrs_by_id: dict[str, ClassAttribute],
    collection_name: str,
    config: dict[str, Any],
    *,
    limit: int | None = None,
    prefetch_limit_dense: int | None = None,
    prefetch_limit_bm25: int | None = None,
    qdrant: QdrantClient | None = None,
) -> list[AttributeRetrievalResult]:
    """Hybrid vector search per attribute (dense + BM25 via Qdrant RRF)."""
    step_cfg = _vector_search_cfg(config)
    result_limit = limit if limit is not None else int(step_cfg["limit"])
    pf_dense = (
        prefetch_limit_dense
        if prefetch_limit_dense is not None
        else int(step_cfg["prefetch_limit_dense"])
    )
    pf_bm25 = (
        prefetch_limit_bm25
        if prefetch_limit_bm25 is not None
        else int(step_cfg["prefetch_limit_bm25"])
    )

    qdrant = qdrant or get_qdrant_client(config)
    results: list[AttributeRetrievalResult] = []

    for attribute_id, attr in attrs_by_id.items():
        query_text = build_attribute_retrieval_query(attr)
        if not query_text:
            results.append(AttributeRetrievalResult(attribute_id=attribute_id, chunks=[]))
            continue

        dense_vector = _embed_dense_query(query_text, config)
        sparse_vector = embed_sparse_queries([query_text])[0]
        chunk_hits = _hybrid_search(
            qdrant,
            collection_name,
            query_text,
            limit=result_limit,
            prefetch_limit_dense=pf_dense,
            prefetch_limit_bm25=pf_bm25,
            dense_vector=dense_vector,
            sparse_vector=sparse_vector,
        )
        results.append(AttributeRetrievalResult(attribute_id=attribute_id, chunks=chunk_hits))
        logger.info("Attribute %s: %d chunks", attribute_id, len(chunk_hits))

    return results
