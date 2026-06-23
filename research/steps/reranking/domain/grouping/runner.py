"""Сборка `GroupedContextResult` из `list[RerankAttribute]` (выход rerank)."""

from __future__ import annotations

from typing import Any

from research.steps.attribute_grouping.domain.models import AttributeGroups, ClassAttributeSet
from research.steps.reranking.domain.grouping.jaccard import compute_attribute_groups
from research.steps.reranking.domain.models import (
    GroupedChunks,
    GroupedContextResult,
    RerankAttribute,
    RerankChunk,
)


def _merged_chunk_bodies_by_id(rerank_list: list[RerankAttribute]) -> dict[str, RerankChunk]:
    """merged_chunk_id → RerankChunk (первое вхождение) для сборки групп."""
    out: dict[str, RerankChunk] = {}
    for ra in rerank_list:
        for rc in ra.rerank_chunks:
            if rc.merged_chunk_id not in out:
                out[rc.merged_chunk_id] = rc
    return out


def _attr_to_source_point_ids(rerank_list: list[RerankAttribute]) -> dict[str, frozenset[str]]:
    """Union of all source_point_ids across all blocks of each attribute.

    Used for Jaccard: two attributes with overlapping Qdrant point IDs look at the
    same place in the document and should be grouped together. Using union of
    source_point_ids (not merged_chunk_id sets) means partial window overlap is
    correctly captured even when the same section produces different blocks.
    """
    return {
        ra.attribute_id: frozenset().union(*(set(rc.source_point_ids) for rc in ra.rerank_chunks))
        for ra in rerank_list
    }


def _rerank_score_matrix(rerank_list: list[RerankAttribute]) -> dict[str, dict[str, float]]:
    return {
        ra.attribute_id: {rc.merged_chunk_id: float(rc.rerank_score) for rc in ra.rerank_chunks}
        for ra in rerank_list
    }


def _max_rerank_score(
    merged_chunk_id: str,
    attribute_ids: list[str],
    score_matrix: dict[str, dict[str, float]],
) -> float:
    return max(float(score_matrix.get(aid, {}).get(merged_chunk_id, 0.0)) for aid in attribute_ids)


def build_grouped_context_result(
    rerank_by_attribute: list[RerankAttribute],
    attributes_set: ClassAttributeSet,
    config: dict[str, Any],
    attr_groups: AttributeGroups,
) -> GroupedContextResult:
    score_matrix = _rerank_score_matrix(rerank_by_attribute)
    merged_chunks_by_id = _merged_chunk_bodies_by_id(rerank_by_attribute)
    attr_order = {
        ra.attribute_id: [rc.merged_chunk_id for rc in ra.rerank_chunks] for ra in rerank_by_attribute
    }
    group_lists = compute_attribute_groups(
        _attr_to_source_point_ids(rerank_by_attribute),
        attributes_set,
        config,
        attr_groups,
    )

    groups_out: list[GroupedChunks] = []
    for attr_ids in group_lists:
        seen: set[str] = set()
        deduped_ids: list[str] = []
        for aid in attr_ids:
            for cid in attr_order.get(aid, []):
                if cid not in seen:
                    seen.add(cid)
                    deduped_ids.append(cid)
        grouped_chunks: list[RerankChunk] = []
        for cid in deduped_ids:
            m = merged_chunks_by_id[cid]
            sc = _max_rerank_score(cid, attr_ids, score_matrix)
            grouped_chunks.append(m.model_copy(update={"rerank_score": sc}))
        groups_out.append(GroupedChunks(attribute_ids=sorted(attr_ids), grouped_chunks=grouped_chunks))

    return GroupedContextResult(groups=groups_out, rerank_result=list(rerank_by_attribute))
