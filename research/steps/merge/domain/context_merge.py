"""Merge structure and table chunks by substituting table HTML into placeholders."""

from __future__ import annotations

import logging
import re
from collections import defaultdict
from typing import Any, NamedTuple

from pydantic import BaseModel
from qdrant_client import QdrantClient
from qdrant_client.http import models as qdrant_models

from research.steps.chunking.domain.models import ChunkMetadataBase, TableChunkMetadata, TableSeam
from research.steps.markdown_formatting.domain.structure.annotations.processors.table.processor import (
    TABLE_PLACEHOLDER_TEMPLATE,
)
from research.steps.retrieval.domain.models import ChunkHit, ChunkPayload

logger = logging.getLogger(__name__)

SCROLL_PAGE_SIZE = 100
TABLE_GAP_MARKER = "<!-- ... -->"

_TR_PATTERN = re.compile(r"<tr\b[^>]*>.*?</tr>", re.IGNORECASE | re.DOTALL)
_CELL_FULL_PATTERN = re.compile(
    r"(<t[dh]\b[^>]*>)(.*?)(</t[dh]>)",
    re.IGNORECASE | re.DOTALL,
)


class IndexedSplit(NamedTuple):
    """One table split loaded from Qdrant for merge stitching."""

    table_chunk_index: int
    point_id: int
    content: str
    seam_to_next: TableSeam | None = None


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


def _parse_table_rows(content: str) -> list[str]:
    return _TR_PATTERN.findall(content)


def _replace_cell_inner(row_html: str, cell_col: int, new_inner: str) -> str:
    matches = list(_CELL_FULL_PATTERN.finditer(row_html))
    if cell_col < 0 or cell_col >= len(matches):
        raise ValueError(f"cell_col={cell_col} out of range for row with {len(matches)} cells")
    match = matches[cell_col]
    return row_html[: match.start(2)] + new_inner + row_html[match.end(2) :]


def _cell_inner(row_html: str, cell_col: int) -> str:
    matches = list(_CELL_FULL_PATTERN.finditer(row_html))
    if cell_col < 0 or cell_col >= len(matches):
        raise ValueError(f"cell_col={cell_col} out of range for row with {len(matches)} cells")
    return matches[cell_col].group(2)


def _wrap_table(header_row: str, data_rows: list[str]) -> str:
    return "<table>" + header_row + "".join(data_rows) + "</table>"


def _stitch_adjacent_cluster(cluster: list[IndexedSplit]) -> str:
    """Stitch one adjacency cluster into a single ``<table>`` using seams."""
    first = cluster[0]
    rows = _parse_table_rows(first.content)
    if not rows:
        return first.content
    header_row = rows[0]
    data_rows = list(rows[1:])

    for i in range(len(cluster) - 1):
        seam = cluster[i].seam_to_next
        nxt = cluster[i + 1]
        next_rows = _parse_table_rows(nxt.content)
        next_data = next_rows[1:] if len(next_rows) > 1 else next_rows

        if seam is not None and seam.kind == "cell":
            if not data_rows or not next_data:
                raise ValueError("cell seam requires a data row on both sides")
            cell_col = seam.cell_col
            assert cell_col is not None
            merged_inner = _cell_inner(data_rows[-1], cell_col) + _cell_inner(next_data[0], cell_col)
            data_rows[-1] = _replace_cell_inner(data_rows[-1], cell_col, merged_inner)
            data_rows.extend(next_data[1:])
        else:
            data_rows.extend(next_data)

    return _wrap_table(header_row, data_rows)


def _join_splits_with_header_dedup(indexed_splits: list[IndexedSplit]) -> tuple[str, list[int]]:
    """Join table splits with seam-aware stitch and gap markers between non-adjacent clusters."""
    if not indexed_splits:
        return "", []

    clusters: list[list[IndexedSplit]] = [[indexed_splits[0]]]
    for split in indexed_splits[1:]:
        prev_idx = clusters[-1][-1].table_chunk_index
        if split.table_chunk_index == prev_idx + 1:
            clusters[-1].append(split)
        else:
            clusters.append([split])

    parts: list[str] = []
    point_ids: list[int] = []
    for cluster_i, cluster in enumerate(clusters):
        if cluster_i > 0:
            parts.append(TABLE_GAP_MARKER)
        parts.append(_stitch_adjacent_cluster(cluster))
        point_ids.extend(split.point_id for split in cluster)

    return "\n".join(parts), point_ids


def _indexed_split_from_payload(point: Any) -> IndexedSplit:
    payload = ChunkPayload.model_validate(point.payload)
    table_metadata = TableChunkMetadata.model_validate(payload.metadata.model_dump())
    return IndexedSplit(
        table_chunk_index=table_metadata.table_chunk_index,
        point_id=_point_id(point),
        content=payload.content,
        seam_to_next=table_metadata.seam_to_next,
    )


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
    splits = [_indexed_split_from_payload(p) for p in all_points]
    return sorted(splits, key=lambda s: s.table_chunk_index)


def _fetch_selected_table_chunks(
    qdrant: QdrantClient,
    collection_name: str,
    point_ids: list[int],
) -> list[tuple[str, IndexedSplit]]:
    """Fetch table chunks by point ids. Returns (table_uid, IndexedSplit)."""
    if not point_ids:
        return []
    points = qdrant.retrieve(
        collection_name=collection_name,
        ids=point_ids,
        with_payload=True,
    )
    result: list[tuple[str, IndexedSplit]] = []
    for point in points:
        payload = ChunkPayload.model_validate(point.payload)
        metadata = payload.metadata
        if metadata.chunk_type != ChunkMetadataBase.CHUNK_TYPE_TABLE:
            continue
        table_metadata = TableChunkMetadata.model_validate(metadata.model_dump())
        result.append(
            (
                table_metadata.table_uid,
                IndexedSplit(
                    table_chunk_index=table_metadata.table_chunk_index,
                    point_id=_point_id(point),
                    content=payload.content,
                    seam_to_next=table_metadata.seam_to_next,
                ),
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
    index_to_split = {s.table_chunk_index: s for s in all_splits_indexed}
    selected_indices = {s.table_chunk_index for s in selected}
    included_indices = set(selected_indices)

    def _fits(indices: set[int]) -> bool:
        splits = sorted([index_to_split[i] for i in indices], key=lambda x: x.table_chunk_index)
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

    return sorted(
        [index_to_split[i] for i in included_indices],
        key=lambda x: x.table_chunk_index,
    )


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
    for table_uid, split in selected_rows:
        selected_by_uid[table_uid].append(split)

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

        selected_splits = sorted(selected_by_uid[uid], key=lambda x: x.table_chunk_index)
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
