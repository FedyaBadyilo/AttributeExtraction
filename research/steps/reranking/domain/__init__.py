from __future__ import annotations

from typing import Any

from qdrant_client import QdrantClient

from research.steps.attribute_grouping.domain.models import AttributeGroups, ClassAttributeSet
from research.steps.retrieval.domain.models import RetrievalResult
from research.steps.reranking.domain.grouping.runner import build_grouped_context_result
from research.steps.reranking.domain.models import GroupedContextResult
from research.steps.reranking.domain.post_merge.runner import rebuild_grouped_chunks
from research.steps.reranking.domain.rerank.runner import rerank_merged_contexts


def run_reranking(
    retrieval_results: list[RetrievalResult],
    attr_set: ClassAttributeSet,
    config: dict[str, Any],
    attr_groups: AttributeGroups,
    *,
    qdrant: QdrantClient,
    collection_name: str,
    priority_by_point_id: dict[str, int],
    execution_variant: str | None = None,
) -> GroupedContextResult:
    rerank_attrs = rerank_merged_contexts(
        retrieval_results,
        attr_set,
        config,
        priority_by_point_id=priority_by_point_id,
        execution_variant=execution_variant,
    )
    grouped = build_grouped_context_result(rerank_attrs, attr_set, config, attr_groups)
    return rebuild_grouped_chunks(grouped, qdrant, collection_name)
