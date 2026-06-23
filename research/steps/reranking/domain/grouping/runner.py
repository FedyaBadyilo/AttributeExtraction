"""Сборка `GroupedContextResult` из `list[RerankAttribute]` (выход rerank)."""

from __future__ import annotations

from typing import Any

from research.steps.attribute_grouping.domain.models import AttributeGroups, ClassAttributeSet
from research.steps.retrieval.domain.models import MergedChunk
from research.steps.reranking.domain.grouping.jaccard import compute_attribute_groups
from research.steps.reranking.domain.models import (
    GroupedChunks,
    GroupedContextResult,
    RerankAttribute,
    RerankChunk,
)


def _merged_chunk_bodies_by_id(rerank_list: list[RerankAttribute]) -> dict[str, MergedChunk]:
    """merged_chunk_id → MergedChunk (без rerank_score) для сборки групп."""
    out: dict[str, MergedChunk] = {}
    for ra in rerank_list:
        for rc in ra.rerank_chunks:
            mid = rc.merged_chunk_id
            if mid not in out:
                out[mid] = MergedChunk.model_validate(rc.model_dump(exclude={"rerank_score"}))
    return out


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
    attr_to_f = {a: frozenset(ids) for a, ids in attr_order.items()}
    group_lists = compute_attribute_groups(
        attr_to_f,
        attributes_set,
        config,
        attr_groups,
    )

    groups_out: list[GroupedChunks] = []
    for attr_ids in group_lists:
        ordered_union: list[str] = []
        seen: set[str] = set()
        for aid in attr_ids:
            for cid in attr_order.get(aid, []):
                if cid not in seen:
                    seen.add(cid)
                    ordered_union.append(cid)
        grouped_chunks: list[RerankChunk] = []
        for cid in ordered_union:
            m = merged_chunks_by_id[cid]
            sc = _max_rerank_score(cid, attr_ids, score_matrix)
            grouped_chunks.append(RerankChunk(**m.model_dump(), rerank_score=sc))
        groups_out.append(GroupedChunks(attribute_ids=sorted(attr_ids), grouped_chunks=grouped_chunks))

    return GroupedContextResult(groups=groups_out, rerank_result=list(rerank_by_attribute))
