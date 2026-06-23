"""Build merged context blocks from hybrid retrieval hits."""

from __future__ import annotations

import re
from typing import Any

from infra.qdrant import get_qdrant_client
from qdrant_client import QdrantClient

from research.steps.retrieval.domain.merge.context_merge import (
    compute_merged_chunk_id,
    get_structure_only_merged_chunks,
)
from research.steps.retrieval.domain.models import AttributeSearchResult, MergedChunk

_RE_ATTACH_PLACEHOLDER = re.compile(r"<attachment [^>]+>")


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

    global_blocks: dict[str, MergedChunk] = {}
    out: list[list[MergedChunk]] = []

    for row in search_rows:
        if not row.chunks:
            out.append([])
            continue

        rows = get_structure_only_merged_chunks(
            row.chunks,
            qdrant,
            collection_name,
            max_table_chars=max_table_chars,
            max_merged_chars_structure=max_merged_chars_structure,
            max_merged_chars_table=max_merged_chars_table,
        )
        ordered_ids: list[str] = []
        seen_ids: set[str] = set()

        for merged_row in rows:
            merged_id = compute_merged_chunk_id(merged_row.source_point_ids)
            incoming = MergedChunk(
                merged_chunk_id=merged_id,
                source_point_ids=merged_row.source_point_ids,
                display_point_id=merged_row.display_point_id,
                content=_RE_ATTACH_PLACEHOLDER.sub("", merged_row.merged_text),
                header_path=merged_row.header_path,
                section_id=merged_row.section_id,
            )
            if merged_id not in global_blocks:
                global_blocks[merged_id] = incoming

            if merged_id not in seen_ids:
                seen_ids.add(merged_id)
                ordered_ids.append(merged_id)

        out.append([global_blocks[merged_id] for merged_id in ordered_ids])

    return out
