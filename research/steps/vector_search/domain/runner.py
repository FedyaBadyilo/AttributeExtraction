"""Vector search pipeline: retrieval then merge."""

from __future__ import annotations

from typing import Any

from research.steps.attribute_grouping.domain.models import ClassAttribute
from research.steps.vector_search.domain.merge.runner import merge_context_chunks
from research.steps.vector_search.domain.models import AttributeRetrievalResult, VectorSearchResult
from research.steps.vector_search.domain.retrieval.runner import retrieve


def run_search_and_merge(
    attrs_by_id: dict[str, ClassAttribute],
    collection_name: str,
    config: dict[str, Any],
    *,
    limit: int | None = None,
    prefetch_limit_dense: int | None = None,
    prefetch_limit_bm25: int | None = None,
) -> tuple[list[AttributeRetrievalResult], list[VectorSearchResult]]:
    retrieval_rows = retrieve(
        attrs_by_id=attrs_by_id,
        collection_name=collection_name,
        config=config,
        limit=limit,
        prefetch_limit_dense=prefetch_limit_dense,
        prefetch_limit_bm25=prefetch_limit_bm25,
    )
    merged_per_attr = merge_context_chunks(retrieval_rows, collection_name, config)
    vector_results = [
        VectorSearchResult(
            attribute_id=row.attribute_id,
            chunks=list(row.chunks),
            merged_chunks=merged,
        )
        for row, merged in zip(retrieval_rows, merged_per_attr, strict=True)
    ]
    return retrieval_rows, vector_results
