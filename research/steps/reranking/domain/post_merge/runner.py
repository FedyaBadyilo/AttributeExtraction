from __future__ import annotations

from collections import defaultdict

from qdrant_client import QdrantClient

from research.steps.common.downstream_text import remove_attachment_placeholders
from research.steps.retrieval.domain.merge.context_merge import build_merged_section, compute_merged_chunk_id
from research.steps.reranking.domain.models import GroupedChunks, GroupedContextResult, RerankChunk


def rebuild_grouped_chunks(
    grouped_result: GroupedContextResult,
    qdrant: QdrantClient,
    collection_name: str,
) -> GroupedContextResult:
    """Rebuild merged chunks after Jaccard grouping without budget limits."""
    updated_groups: list[GroupedChunks] = []

    for group in grouped_result.groups:
        section_table_ids: dict[int, set[int]] = defaultdict(set)
        section_order: list[int] = []
        original_by_section: dict[int, RerankChunk] = {}

        for chunk in group.grouped_chunks:
            if chunk.section_id not in original_by_section:
                section_order.append(chunk.section_id)
                original_by_section[chunk.section_id] = chunk
            table_pids = [pid for pid in chunk.source_point_ids if pid != chunk.section_id]
            section_table_ids[chunk.section_id].update(table_pids)

        rebuilt_chunks: list[RerankChunk] = []
        for section_id in section_order:
            table_ids = sorted(section_table_ids[section_id])
            new_row = build_merged_section(
                section_id,
                table_ids,
                qdrant,
                collection_name,
                max_table_chars=0,
                max_merged_chars=None,
            )
            original = original_by_section[section_id]
            rebuilt_chunks.append(
                RerankChunk(
                    merged_chunk_id=compute_merged_chunk_id(new_row.source_point_ids),
                    source_point_ids=new_row.source_point_ids,
                    display_point_id=new_row.display_point_id,
                    content=remove_attachment_placeholders(new_row.merged_text),
                    header_path=original.header_path or new_row.header_path,
                    section_id=section_id,
                    rerank_score=original.rerank_score,
                )
            )

        updated_groups.append(
            GroupedChunks(
                attribute_ids=list(group.attribute_ids),
                grouped_chunks=rebuilt_chunks,
            )
        )

    return GroupedContextResult(
        groups=updated_groups,
        rerank_result=grouped_result.rerank_result,
    )
