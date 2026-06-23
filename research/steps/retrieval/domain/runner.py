"""Retrieval pipeline: hybrid search then context merge."""

from __future__ import annotations

from typing import Any

from research.steps.attribute_grouping.domain.models import ClassAttribute
from research.steps.retrieval.domain.merge.runner import merge_context_chunks
from research.steps.retrieval.domain.models import AttributeSearchResult, RetrievalResult
from research.steps.retrieval.domain.search.runner import search_attributes


def run_retrieval(
    attrs_by_id: dict[str, ClassAttribute],
    collection_name: str,
    config: dict[str, Any],
    *,
    limit: int | None = None,
    prefetch_limit_dense: int | None = None,
    prefetch_limit_bm25: int | None = None,
    execution_variant: str | None = None,
) -> tuple[list[AttributeSearchResult], list[RetrievalResult]]:
    search_rows = search_attributes(
        attrs_by_id=attrs_by_id,
        collection_name=collection_name,
        config=config,
        limit=limit,
        prefetch_limit_dense=prefetch_limit_dense,
        prefetch_limit_bm25=prefetch_limit_bm25,
        execution_variant=execution_variant,
    )
    merged_per_attr = merge_context_chunks(search_rows, collection_name, config)
    results = [
        RetrievalResult(
            attribute_id=row.attribute_id,
            chunks=list(row.chunks),
            merged_chunks=merged,
        )
        for row, merged in zip(search_rows, merged_per_attr, strict=True)
    ]
    return search_rows, results
