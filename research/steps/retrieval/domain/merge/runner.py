"""Build merged context blocks from hybrid retrieval hits."""

from __future__ import annotations

from typing import Any

from infra.qdrant import get_qdrant_client
from qdrant_client import QdrantClient

from research.steps.common.downstream_text import remove_attachment_placeholders
from research.steps.retrieval.domain.merge.context_merge import (
    compute_merged_chunk_id,
    get_merged_chunks_for_attribute,
)
from research.steps.retrieval.domain.models import AttributeSearchResult, MergedChunk


def merge_context_chunks(
    search_rows: list[AttributeSearchResult],
    collection_name: str,
    config: dict[str, Any],
    *,
    qdrant: QdrantClient | None = None,
) -> list[list[MergedChunk]]:
    """Return one merged-chunk list per search row (same order)."""
    qdrant = qdrant or get_qdrant_client(config)
    retrieval_cfg = config.get("RETRIEVAL", {})
    max_table_chars = int(retrieval_cfg.get("max_table_chars", 2000))
    max_merged_chars_structure = int(retrieval_cfg.get("max_merged_chars_structure", 3000))
    max_merged_chars_table = int(retrieval_cfg.get("max_merged_chars_table", 8000))

    out: list[list[MergedChunk]] = []

    for row in search_rows:
        if not row.chunks:
            out.append([])
            continue

        rows = get_merged_chunks_for_attribute(
            row.chunks,
            qdrant,
            collection_name,
            max_table_chars=max_table_chars,
            max_merged_chars_structure=max_merged_chars_structure,
            max_merged_chars_table=max_merged_chars_table,
        )
        merged_chunks: list[MergedChunk] = []
        for merged_row in rows:
            merged_id = compute_merged_chunk_id(merged_row.source_point_ids)
            merged_chunks.append(
                MergedChunk(
                    merged_chunk_id=merged_id,
                    source_point_ids=merged_row.source_point_ids,
                    display_point_id=merged_row.display_point_id,
                    content=remove_attachment_placeholders(merged_row.merged_text),
                    header_path=merged_row.header_path,
                    section_id=merged_row.section_id,
                )
            )

        out.append(merged_chunks)

    return out
