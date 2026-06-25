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

ChunkKey = tuple[int, ...]


def _merged_chunk_bodies_by_source_ids(rerank_list: list[RerankAttribute]) -> dict[ChunkKey, RerankChunk]:
    """source_point_ids → RerankChunk (первое вхождение) для сборки групп."""
    out: dict[ChunkKey, RerankChunk] = {}
    for ra in rerank_list:
        for rc in ra.rerank_chunks:
            if rc.source_point_ids not in out:
                out[rc.source_point_ids] = rc
    return out


def _as_merged_chunk(chunk: RerankChunk) -> MergedChunk:
    return MergedChunk.model_validate(chunk.model_dump(exclude={"rerank_score"}))


def _attr_to_source_point_ids(rerank_list: list[RerankAttribute]) -> dict[str, frozenset[int]]:
    """Union of all source_point_ids across all blocks of each attribute.

    Used for Jaccard: two attributes with overlapping Qdrant point IDs look at the
    same place in the document and should be grouped together. Using union of
    source_point_ids means partial window overlap is correctly captured even
    when the same section produces different blocks.
    """
    return {
        ra.attribute_id: frozenset().union(*(set(rc.source_point_ids) for rc in ra.rerank_chunks))
        for ra in rerank_list
    }


def build_grouped_context_result(
    rerank_by_attribute: list[RerankAttribute],
    attributes_set: ClassAttributeSet,
    config: dict[str, Any],
    attr_groups: AttributeGroups,
) -> GroupedContextResult:
    merged_chunks_by_source_ids = _merged_chunk_bodies_by_source_ids(rerank_by_attribute)
    attr_order = {
        ra.attribute_id: [rc.source_point_ids for rc in ra.rerank_chunks] for ra in rerank_by_attribute
    }
    group_lists = compute_attribute_groups(
        _attr_to_source_point_ids(rerank_by_attribute),
        attributes_set,
        config,
        attr_groups,
    )

    groups_out: list[GroupedChunks] = []
    for attr_ids in group_lists:
        seen: set[ChunkKey] = set()
        deduped_keys: list[ChunkKey] = []
        for aid in attr_ids:
            for chunk_key in attr_order.get(aid, []):
                if chunk_key not in seen:
                    seen.add(chunk_key)
                    deduped_keys.append(chunk_key)
        grouped_chunks: list[MergedChunk] = []
        for chunk_key in deduped_keys:
            m = merged_chunks_by_source_ids[chunk_key]
            grouped_chunks.append(_as_merged_chunk(m))
        groups_out.append(GroupedChunks(attribute_ids=sorted(attr_ids), grouped_chunks=grouped_chunks))

    return GroupedContextResult(groups=groups_out, rerank_result=list(rerank_by_attribute))
