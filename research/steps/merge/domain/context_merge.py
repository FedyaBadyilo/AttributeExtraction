"""Merge structure and table chunks by substituting table HTML into placeholders."""

from __future__ import annotations

import logging
import re
from collections import defaultdict
from typing import Any

from pydantic import BaseModel
from qdrant_client import QdrantClient
from qdrant_client.http import models as qdrant_models

from research.steps.chunking.domain.models import ChunkMetadataBase, TableChunkMetadata
from research.steps.markdown_formatting.domain.structure.annotations.processors.table.processor import (
    TABLE_PLACEHOLDER_TEMPLATE,
)
from research.steps.retrieval.domain.models import ChunkHit, ChunkPayload

logger = logging.getLogger(__name__)

SCROLL_PAGE_SIZE = 100
TABLE_GAP_MARKER = "<!-- ... -->"

_TR_PATTERN = re.compile(r"<tr\b[^>]*>.*?</tr>", re.IGNORECASE | re.DOTALL)

IndexedSplit = tuple[int, int, str]


def _strip_table_header(content: str) -> str:
    """Return table HTML without the repeated header ``<tr>``."""
    match = _TR_PATTERN.search(content)
    if match is None:
        return content
    return content[: match.start()] + content[match.end() :]


def _point_id(point: Any) -> int:
    if point.id is None:
        raise ValueError("Qdrant point is missing id")
    return int(point.id)


def _join_splits_with_header_dedup(indexed_splits: list[IndexedSplit]) -> tuple[str, list[int]]:
    """Join table splits with header-row dedup and gap markers between non-adjacent clusters."""
    if not indexed_splits:
        return "", []

    clusters: list[list[IndexedSplit]] = [[indexed_splits[0]]]
    for split in indexed_splits[1:]:
        prev_idx = clusters[-1][-1][0]
        if split[0] == prev_idx + 1:
            clusters[-1].append(split)
        else:
            clusters.append([split])

    parts: list[str] = []
    point_ids: list[int] = []
    for cluster_i, cluster in enumerate(clusters):
        if cluster_i > 0:
            parts.append(TABLE_GAP_MARKER)
        for split_i, (table_chunk_index, point_id, content) in enumerate(cluster):
            if cluster_i == 0 and split_i == 0:
                parts.append(content)
            else:
                parts.append(_strip_table_header(content))
            point_ids.append(point_id)

    return "\n".join(parts), point_ids


def _get_table_splits_sorted(
    qdrant: QdrantClient,
    collection_name: str,
    table_uid: str,
) -> list[IndexedSplit]:
    """Return indexed splits for a table, sorted by table_chunk_index."""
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
    sorted_points = sorted(
        all_points,
        key=lambda point: ChunkPayload.model_validate(point.payload).metadata.table_chunk_index,
    )
    return [
        (
            ChunkPayload.model_validate(p.payload).metadata.table_chunk_index,
            _point_id(p),
            ChunkPayload.model_validate(p.payload).content,
        )
        for p in sorted_points
    ]


def _fetch_selected_table_chunks(
    qdrant: QdrantClient,
    collection_name: str,
    point_ids: list[int],
) -> list[tuple[str, int, int, str]]:
    """Fetch table chunks by point ids. Returns (table_uid, table_chunk_index, point_id, content)."""
    if not point_ids:
        return []
    points = qdrant.retrieve(
        collection_name=collection_name,
        ids=point_ids,
        with_payload=True,
    )
    result: list[tuple[str, int, int, str]] = []
    for point in points:
        payload = ChunkPayload.model_validate(point.payload)
        metadata = payload.metadata
        if metadata.chunk_type != ChunkMetadataBase.CHUNK_TYPE_TABLE:
            continue
        table_metadata = TableChunkMetadata.model_validate(metadata.model_dump())
        result.append(
            (
                table_metadata.table_uid,
                table_metadata.table_chunk_index,
                _point_id(point),
                payload.content,
            )
        )
    return result


def _get_structure_chunk(
    qdrant: QdrantClient,
    collection_name: str,
    section_id: int,
) -> tuple[str, list[str], list[str]]:
    """Fetch structure chunk by section_id (structure point id)."""
    points = qdrant.retrieve(
        collection_name=collection_name,
        ids=[section_id],
        with_payload=True,
    )
    if not points:
        logger.warning("Structure chunk not found for section_id=%s", section_id)
        return ("", [], [])
    payload = ChunkPayload.model_validate(points[0].payload)
    metadata = payload.metadata
    return (
        payload.content,
        list(metadata.table_uids),
        list(metadata.header_path),
    )


def _get_structure_by_table_uid(
    qdrant: QdrantClient,
    collection_name: str,
    table_uid: str,
) -> tuple[int, str, list[str], list[str]]:
    """Find the single structure chunk that owns table_uid."""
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
    if len(all_points) != 1:
        raise ValueError(
            f"Expected exactly 1 structure chunk for table_uid={table_uid}, found {len(all_points)}"
        )
    point = all_points[0]
    structure_point_id = _point_id(point)
    typed_payload = ChunkPayload.model_validate(point.payload)
    return (
        structure_point_id,
        typed_payload.content,
        list(typed_payload.metadata.table_uids),
        list(typed_payload.metadata.header_path),
    )


def _merged_len_after_table_replace(merged: str, placeholder: str, table_content: str) -> int:
    return len(merged) - len(placeholder) + len(table_content)


def _select_expanded_table_splits(
    all_splits_indexed: list[IndexedSplit],
    selected: list[IndexedSplit],
    *,
    expansion_char_budget: int,
    merged: str,
    placeholder: str,
) -> list[IndexedSplit]:
    """Expand outward from each selected split while the merged chunk fits."""
    index_to_split = {idx: (idx, pid, content) for idx, pid, content in all_splits_indexed}
    selected_indices = {idx for idx, _, _ in selected}
    included_indices = set(selected_indices)

    def _fits(indices: set[int]) -> bool:
        splits = sorted([index_to_split[i] for i in indices], key=lambda x: x[0])
        table_content, _ = _join_splits_with_header_dedup(splits)
        return _merged_len_after_table_replace(merged, placeholder, table_content) <= expansion_char_budget

    min_idx = min(index_to_split)
    max_idx = max(index_to_split)

    for seed_idx in sorted(selected_indices):
        left = seed_idx - 1
        right = seed_idx + 1
        while left >= min_idx or right <= max_idx:
            added = False
            if left >= min_idx:
                if left in index_to_split and left not in included_indices:
                    trial = included_indices | {left}
                    if _fits(trial):
                        included_indices = trial
                        added = True
                left -= 1
            if right <= max_idx:
                if right in index_to_split and right not in included_indices:
                    trial = included_indices | {right}
                    if _fits(trial):
                        included_indices = trial
                        added = True
                right += 1
            if not added:
                break

    return sorted([index_to_split[i] for i in included_indices], key=lambda x: x[0])


def _select_optional_table_splits(
    all_splits_indexed: list[IndexedSplit],
    *,
    expansion_char_budget: int,
    merged: str,
    placeholder: str,
) -> list[IndexedSplit]:
    """Take optional table splits in table order while the merged chunk fits."""
    included: list[IndexedSplit] = []
    for split in all_splits_indexed:
        trial = [*included, split]
        table_content, _ = _join_splits_with_header_dedup(trial)
        if _merged_len_after_table_replace(merged, placeholder, table_content) > expansion_char_budget:
            break
        included = trial
    return included


class MergedChunkRow(BaseModel):
    """One merged row from retrieval search hits."""

    display_point_id: int
    merged_text: str
    header_path: list[str]
    source_point_ids: list[int]
    section_id: int


def build_merged_section(
    section_id: int,
    selected_table_point_ids: list[int],
    qdrant: QdrantClient,
    collection_name: str,
    *,
    expansion_char_budget: int | None,
) -> MergedChunkRow:
    """Build one merged section block from structure and table splits."""
    structure_content, table_uids, header_path = _get_structure_chunk(
        qdrant, collection_name, section_id
    )
    selected_rows = _fetch_selected_table_chunks(qdrant, collection_name, selected_table_point_ids)
    selected_by_uid: dict[str, list[IndexedSplit]] = defaultdict(list)
    for table_uid, table_chunk_index, point_id, content in selected_rows:
        selected_by_uid[table_uid].append((table_chunk_index, point_id, content))

    merged = structure_content
    source_ids: list[int] = [section_id]

    for uid in table_uids:
        placeholder = TABLE_PLACEHOLDER_TEMPLATE.format(uid)
        if placeholder not in merged:
            if uid in selected_by_uid:
                raise ValueError(
                    f"Selected table placeholder missing in structure section_id={section_id} "
                    f"for table_uid={uid}"
                )
            continue

        if uid not in selected_by_uid:
            if expansion_char_budget is not None:
                splits_indexed = _get_table_splits_sorted(qdrant, collection_name, uid)
                included_splits = _select_optional_table_splits(
                    splits_indexed,
                    expansion_char_budget=expansion_char_budget,
                    merged=merged,
                    placeholder=placeholder,
                )
                table_content, included_ids = _join_splits_with_header_dedup(included_splits)
                source_ids.extend(included_ids)
                merged = merged.replace(placeholder, table_content)
            else:
                merged = merged.replace(placeholder, "")
            continue

        selected_splits = sorted(selected_by_uid[uid], key=lambda x: x[0])
        if expansion_char_budget is None:
            included_splits = selected_splits
        else:
            all_splits_indexed = _get_table_splits_sorted(qdrant, collection_name, uid)
            included_splits = _select_expanded_table_splits(
                all_splits_indexed,
                selected_splits,
                expansion_char_budget=expansion_char_budget,
                merged=merged,
                placeholder=placeholder,
            )
        table_content, included_ids = _join_splits_with_header_dedup(included_splits)
        merged = merged.replace(placeholder, table_content)
        source_ids.extend(included_ids)

    missing_selected = set(selected_table_point_ids) - set(source_ids)
    if missing_selected:
        raise ValueError(
            f"Selected table point ids not merged for section_id={section_id}: "
            f"{sorted(missing_selected)}"
        )

    return MergedChunkRow(
        display_point_id=section_id,
        merged_text=merged,
        header_path=header_path,
        source_point_ids=sorted(set(source_ids)),
        section_id=section_id,
    )


def get_merged_chunks_for_attribute(
    chunks: list[ChunkHit],
    qdrant: QdrantClient,
    collection_name: str,
    *,
    expansion_char_budget_structure: int,
    expansion_char_budget_table: int,
) -> list[MergedChunkRow]:
    """Build one merged block per section from search hits."""
    sections: dict[int, list[ChunkHit]] = defaultdict(list)
    for chunk in chunks:
        metadata = chunk.payload.metadata
        if metadata.chunk_type == ChunkMetadataBase.CHUNK_TYPE_STRUCTURE:
            section_id = chunk.id
        elif metadata.chunk_type == ChunkMetadataBase.CHUNK_TYPE_TABLE:
            section_id, _, _, _ = _get_structure_by_table_uid(
                qdrant, collection_name, metadata.table_uid
            )
        else:
            continue
        sections[section_id].append(chunk)

    result: list[MergedChunkRow] = []
    for section_id, section_chunks in sections.items():
        has_structure = any(
            c.payload.metadata.chunk_type == ChunkMetadataBase.CHUNK_TYPE_STRUCTURE
            for c in section_chunks
        )
        has_table = any(
            c.payload.metadata.chunk_type == ChunkMetadataBase.CHUNK_TYPE_TABLE
            for c in section_chunks
        )
        expansion_char_budget = (
            expansion_char_budget_table
            if has_table
            else expansion_char_budget_structure
        )
        selected_table_ids = [
            c.id
            for c in section_chunks
            if c.payload.metadata.chunk_type == ChunkMetadataBase.CHUNK_TYPE_TABLE
        ]
        result.append(
            build_merged_section(
                section_id,
                selected_table_ids,
                qdrant,
                collection_name,
                expansion_char_budget=expansion_char_budget,
            )
        )

    return result
