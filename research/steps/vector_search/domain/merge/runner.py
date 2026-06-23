"""Build merged context blocks from hybrid retrieval hits."""

from __future__ import annotations

import re
from typing import Any

from infra.qdrant import get_qdrant_client
from qdrant_client import QdrantClient

from research.steps.vector_search.domain.merge.context_merge import (
    compute_merged_chunk_id,
    get_structure_only_merged_chunks,
)
from research.steps.vector_search.domain.models import AttributeRetrievalResult, MergedChunk

_RE_ATTACH_PLACEHOLDER = re.compile(r"<attachment [^>]+>")


def merge_context_chunks(
    retrieval_rows: list[AttributeRetrievalResult],
    collection_name: str,
    config: dict[str, Any],
    *,
    qdrant: QdrantClient | None = None,
) -> list[list[MergedChunk]]:
    """Return one merged-chunk list per retrieval row (same order)."""
    qdrant = qdrant or get_qdrant_client(config)
    global_blocks: dict[str, MergedChunk] = {}
    out: list[list[MergedChunk]] = []

    for row in retrieval_rows:
        if not row.chunks:
            out.append([])
            continue

        rows = get_structure_only_merged_chunks(row.chunks, qdrant, collection_name)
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
            )
            if merged_id not in global_blocks:
                global_blocks[merged_id] = incoming

            if merged_id not in seen_ids:
                seen_ids.add(merged_id)
                ordered_ids.append(merged_id)

        out.append([global_blocks[merged_id] for merged_id in ordered_ids])

    return out
