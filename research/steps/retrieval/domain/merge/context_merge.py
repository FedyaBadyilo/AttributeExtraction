"""Merge structure and table chunks by substituting table markdown into placeholders."""

from __future__ import annotations

import hashlib
import logging
from typing import Any

from pydantic import BaseModel
from qdrant_client import QdrantClient
from qdrant_client.http import models as qdrant_models

from research.steps.chunking.domain.models import ChunkMetadataBase
from research.steps.markdown_formatting.domain.structure.annotations.processors.table.processor import (
    TABLE_PLACEHOLDER_TEMPLATE,
)
from research.steps.retrieval.domain.models import ChunkHit, ChunkPayload

logger = logging.getLogger(__name__)

SCROLL_PAGE_SIZE = 100


def _point_id_str(point: Any) -> str:
    if point.id is None:
        raise ValueError("Qdrant point is missing id")
    return str(point.id)


def compute_merged_chunk_id(source_point_ids: list[str]) -> str:
    """Stable id from sorted Qdrant point ids."""
    payload = ",".join(sorted(set(source_point_ids)))
    return hashlib.sha256(payload.encode()).hexdigest()


def _get_table_splits_sorted(
    qdrant: QdrantClient,
    collection_name: str,
    table_uid: str,
) -> list[tuple[str, str]]:
    """Return (point_id, content) for all splits of a table, sorted by point_id (= document order)."""
    scroll_filter = qdrant_models.Filter(
        must=[
            qdrant_models.FieldCondition(
                key="metadata.chunk_type",
                match=qdrant_models.MatchValue(value=ChunkMetadataBase.CHUNK_TYPE_TABLE),
            ),
            qdrant_models.FieldCondition(
                key="metadata.table_uid",
                match=qdrant_models.MatchValue(value=table_uid),
            ),
        ]
    )
    all_points: list[Any] = []
    offset: Any = None
    while True:
        points, next_offset = qdrant.scroll(
            collection_name=collection_name,
            scroll_filter=scroll_filter,
            limit=SCROLL_PAGE_SIZE,
            offset=offset,
            with_payload=True,
        )
        all_points.extend(points)
        if next_offset is None:
            break
        offset = next_offset
    if not all_points:
        logger.warning("Table chunk not found for table_uid=%s", table_uid)
        return []
    sorted_points = sorted(all_points, key=lambda point: _point_id_str(point))
    return [
        (_point_id_str(p), ChunkPayload.model_validate(p.payload).content)
        for p in sorted_points
    ]


def _take_table_head(
    splits: list[tuple[str, str]],
    max_chars: int,
) -> tuple[list[str], str]:
    """Take splits from the start of a table up to max_chars.
    Returns (included_point_ids, combined_content).
    """
    included_ids: list[str] = []
    included_parts: list[str] = []
    total = 0
    for point_id, content in splits:
        cost = len(content) + (1 if included_parts else 0)
        if total + cost > max_chars:
            break
        included_ids.append(point_id)
        included_parts.append(content)
        total += cost
    return included_ids, "\n".join(included_parts)


def _get_structure_by_table_uid(
    qdrant: QdrantClient,
    collection_name: str,
    table_uid: str,
) -> tuple[str, str, list[str], list[str]]:
    """Find structure chunk referencing table_uid."""
    scroll_filter = qdrant_models.Filter(
        must=[
            qdrant_models.FieldCondition(
                key="metadata.chunk_type",
                match=qdrant_models.MatchValue(value=ChunkMetadataBase.CHUNK_TYPE_STRUCTURE),
            ),
            qdrant_models.FieldCondition(
                key="metadata.table_uids",
                match=qdrant_models.MatchAny(any=[table_uid]),
            ),
        ]
    )
    points, _ = qdrant.scroll(
        collection_name=collection_name,
        scroll_filter=scroll_filter,
        limit=1,
        with_payload=True,
    )
    if not points:
        logger.warning("Structure chunk not found for table_uid=%s", table_uid)
        return ("", "", [], [])
    point = points[0]
    structure_point_id = _point_id_str(point)
    typed_payload = ChunkPayload.model_validate(point.payload)
    return (
        structure_point_id,
        typed_payload.content,
        list(typed_payload.metadata.table_uids),
        list(typed_payload.metadata.header_path),
    )


def _build_structure_hit_block(
    structure_content: str,
    structure_point_id: str,
    table_uids: list[str],
    qdrant: QdrantClient,
    collection_name: str,
    *,
    max_table_chars: int,
    max_merged_chars: int,
) -> tuple[str, list[str]]:
    """Build a block for a structure hit: add table heads in section order within budget.

    Only the beginning of each table (up to max_table_chars) is included.
    Stops adding tables once total block size would exceed max_merged_chars.
    Returns (merged_text, source_point_ids).
    """
    merged = structure_content
    source_ids: list[str] = [structure_point_id]
    budget_exhausted = False

    for uid in dict.fromkeys(table_uids):
        placeholder = TABLE_PLACEHOLDER_TEMPLATE.format(uid)
        if budget_exhausted:
            merged = merged.replace(placeholder, "")
            continue
        splits = _get_table_splits_sorted(qdrant, collection_name, uid)
        if not splits:
            merged = merged.replace(placeholder, "")
            continue
        included_ids, table_content = _take_table_head(splits, max_table_chars)
        if len(merged) + len(table_content) > max_merged_chars:
            merged = merged.replace(placeholder, "")
            budget_exhausted = True
        else:
            merged = merged.replace(placeholder, table_content)
            source_ids.extend(included_ids)

    return merged, sorted(set(source_ids))


def _build_table_hit_block(
    hit_point_id: str,
    hit_content: str,
    hit_table_uid: str,
    structure_content: str,
    structure_point_id: str,
    section_table_uids: list[str],
    qdrant: QdrantClient,
    collection_name: str,
    *,
    max_table_chars: int,
    max_merged_chars: int,
) -> tuple[str, list[str]]:
    """Build a block for a table hit: expand neighbors outward from the hit, then other tables.

    The hit chunk is always included regardless of budget. Neighbors are added
    alternating left/right until the window budget is exhausted. If budget remains,
    heads of other section tables are appended in document order.
    Returns (merged_text, source_point_ids).
    """
    all_splits = _get_table_splits_sorted(qdrant, collection_name, hit_table_uid)
    all_ids = [pid for pid, _ in all_splits]

    if hit_point_id in all_ids:
        hit_idx = all_ids.index(hit_point_id)
    else:
        all_splits = [(hit_point_id, hit_content)]
        hit_idx = 0

    # Always include the hit; expand outward while window_budget allows.
    # window_budget is the budget for table content only (structure text is separate).
    included: dict[str, str] = {hit_point_id: all_splits[hit_idx][1]}
    window_budget = max(len(all_splits[hit_idx][1]), max_merged_chars - len(structure_content))
    window_chars = len(all_splits[hit_idx][1])

    left = hit_idx - 1
    right = hit_idx + 1
    while left >= 0 or right < len(all_splits):
        added = False
        if left >= 0:
            pid, content = all_splits[left]
            if window_chars + len(content) <= window_budget:
                included[pid] = content
                window_chars += len(content)
                added = True
            left -= 1
        if right < len(all_splits):
            pid, content = all_splits[right]
            if window_chars + len(content) <= window_budget:
                included[pid] = content
                window_chars += len(content)
                added = True
            right += 1
        if not added:
            break

    # Assemble window in document order
    window_ids_ordered = [pid for pid, _ in all_splits if pid in included]
    window_content = "\n".join(included[pid] for pid in window_ids_ordered)

    merged = structure_content
    hit_placeholder = TABLE_PLACEHOLDER_TEMPLATE.format(hit_table_uid)
    merged = merged.replace(hit_placeholder, window_content)
    source_ids: list[str] = [structure_point_id] + window_ids_ordered

    # Fill remaining budget with heads of other section tables
    for uid in dict.fromkeys(section_table_uids):
        if uid == hit_table_uid:
            continue
        placeholder = TABLE_PLACEHOLDER_TEMPLATE.format(uid)
        remaining = max_merged_chars - len(merged)
        if remaining <= 0:
            merged = merged.replace(placeholder, "")
            continue
        splits = _get_table_splits_sorted(qdrant, collection_name, uid)
        other_ids, other_content = _take_table_head(splits, min(max_table_chars, remaining))
        if other_content and len(merged) + len(other_content) <= max_merged_chars:
            merged = merged.replace(placeholder, other_content)
            source_ids.extend(other_ids)
        else:
            merged = merged.replace(placeholder, "")

    return merged, sorted(set(source_ids))


class MergedChunkRow(BaseModel):
    """One merged row from retrieval hits."""

    display_point_id: str
    merged_text: str
    header_path: list[str]
    source_point_ids: list[str]
    section_id: str


def get_structure_only_merged_chunks(
    chunks: list[ChunkHit],
    qdrant: QdrantClient,
    collection_name: str,
    *,
    max_table_chars: int,
    max_merged_chars_structure: int,
    max_merged_chars_table: int,
) -> list[MergedChunkRow]:
    """Build merged context blocks from search hits.

    Structure hits: head of tables in section order, small budget.
    Table hits: window around hit expanding outward, larger budget.
    Each table hit produces its own block; dedup by merged_chunk_id happens in runner.
    """
    seen_structure_ids: set[str] = set()
    result: list[MergedChunkRow] = []
    id_to_chunk = {chunk.id: chunk for chunk in chunks}

    for chunk in chunks:
        payload = chunk.payload
        metadata = payload.metadata
        chunk_type = metadata.chunk_type

        if chunk_type == ChunkMetadataBase.CHUNK_TYPE_STRUCTURE:
            structure_point_id = chunk.id
            if structure_point_id in seen_structure_ids:
                continue
            seen_structure_ids.add(structure_point_id)

            merged_text, source_ids = _build_structure_hit_block(
                payload.content,
                structure_point_id,
                list(metadata.table_uids),
                qdrant,
                collection_name,
                max_table_chars=max_table_chars,
                max_merged_chars=max_merged_chars_structure,
            )
            result.append(
                MergedChunkRow(
                    display_point_id=structure_point_id,
                    merged_text=merged_text,
                    header_path=list(metadata.header_path),
                    source_point_ids=source_ids,
                    section_id=structure_point_id,
                )
            )

        elif chunk_type == ChunkMetadataBase.CHUNK_TYPE_TABLE:
            table_uid = metadata.table_uid
            structure_point_id, structure_content, section_table_uids, structure_header_path = (
                _get_structure_by_table_uid(qdrant, collection_name, table_uid)
            )
            if not structure_point_id:
                continue
            if not section_table_uids:
                structure_hit = id_to_chunk.get(structure_point_id)
                if structure_hit is not None:
                    section_table_uids = list(structure_hit.payload.metadata.table_uids)
                else:
                    section_table_uids = [table_uid]

            merged_text, source_ids = _build_table_hit_block(
                chunk.id,
                payload.content,
                table_uid,
                structure_content,
                structure_point_id,
                section_table_uids,
                qdrant,
                collection_name,
                max_table_chars=max_table_chars,
                max_merged_chars=max_merged_chars_table,
            )
            result.append(
                MergedChunkRow(
                    display_point_id=chunk.id,
                    merged_text=merged_text,
                    header_path=structure_header_path,
                    source_point_ids=source_ids,
                    section_id=structure_point_id,
                )
            )

    return result
