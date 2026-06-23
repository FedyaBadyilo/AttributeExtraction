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
from research.steps.vector_search.domain.models import ChunkHit, ChunkPayload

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


def _table_point_ids_for_uid(
    qdrant: QdrantClient,
    collection_name: str,
    table_uid: str,
) -> list[str]:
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
    return [_point_id_str(point) for point in all_points]


def collect_source_point_ids_for_structure_block(
    qdrant: QdrantClient,
    collection_name: str,
    structure_point_id: str,
    table_uids: list[str],
) -> list[str]:
    """All Qdrant ids contributing to merged structure+tables."""
    ids: set[str] = {structure_point_id}
    for uid in dict.fromkeys(table_uids):
        ids.update(_table_point_ids_for_uid(qdrant, collection_name, uid))
    return sorted(ids)


def _get_table_content_by_uid(
    qdrant: QdrantClient,
    collection_name: str,
    table_uid: str,
) -> str:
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
        return ""
    sorted_points = sorted(all_points, key=lambda point: _point_id_str(point))
    contents = [
        ChunkPayload.model_validate(point.payload).content
        for point in sorted_points
    ]
    return "\n".join(contents)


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


def get_merged_content_for_chunk(
    chunk_payload: ChunkPayload,
    qdrant: QdrantClient,
    collection_name: str,
) -> str:
    content = chunk_payload.content
    metadata = chunk_payload.metadata
    chunk_type = metadata.chunk_type

    if chunk_type == ChunkMetadataBase.CHUNK_TYPE_STRUCTURE:
        for uid in metadata.table_uids:
            table_content = _get_table_content_by_uid(qdrant, collection_name, uid)
            placeholder = TABLE_PLACEHOLDER_TEMPLATE.format(uid)
            content = content.replace(placeholder, table_content)
        return content

    if chunk_type == ChunkMetadataBase.CHUNK_TYPE_TABLE:
        table_uid = metadata.table_uid
        _, structure_content, _, _ = _get_structure_by_table_uid(
            qdrant, collection_name, table_uid
        )
        placeholder = TABLE_PLACEHOLDER_TEMPLATE.format(table_uid)
        return structure_content.replace(placeholder, content)

    return content


class MergedChunkRow(BaseModel):
    """One deduped merged row from retrieval hits."""

    display_point_id: str
    merged_text: str
    header_path: list[str]
    source_point_ids: list[str]


def get_structure_only_merged_chunks(
    chunks: list[ChunkHit],
    qdrant: QdrantClient,
    collection_name: str,
) -> list[MergedChunkRow]:
    """Build merged context so each structure+tables block appears once."""
    seen_point_ids: set[str] = set()
    result: list[MergedChunkRow] = []
    id_to_chunk = {chunk.id: chunk for chunk in chunks}

    for chunk in chunks:
        payload = chunk.payload
        metadata = payload.metadata
        chunk_type = metadata.chunk_type

        if chunk_type == ChunkMetadataBase.CHUNK_TYPE_STRUCTURE:
            structure_point_id = chunk.id
            if structure_point_id in seen_point_ids:
                continue
            merged = get_merged_content_for_chunk(payload, qdrant, collection_name)
            seen_point_ids.add(structure_point_id)
            source_ids = collect_source_point_ids_for_structure_block(
                qdrant,
                collection_name,
                structure_point_id,
                list(metadata.table_uids),
            )
            result.append(
                MergedChunkRow(
                    display_point_id=structure_point_id,
                    merged_text=merged,
                    header_path=list(metadata.header_path),
                    source_point_ids=source_ids,
                )
            )

        elif chunk_type == ChunkMetadataBase.CHUNK_TYPE_TABLE:
            table_uid = metadata.table_uid
            structure_point_id, structure_content, structure_table_uids, structure_header_path = (
                _get_structure_by_table_uid(qdrant, collection_name, table_uid)
            )
            if not structure_point_id or structure_point_id in seen_point_ids:
                continue
            structure_hit = id_to_chunk.get(structure_point_id)
            if not structure_table_uids:
                if structure_hit is not None:
                    structure_table_uids = list(structure_hit.payload.metadata.table_uids)
                else:
                    structure_table_uids = [table_uid]

            merged = structure_content
            for uid in dict.fromkeys(structure_table_uids):
                placeholder = TABLE_PLACEHOLDER_TEMPLATE.format(uid)
                full_table_content = _get_table_content_by_uid(qdrant, collection_name, uid)
                merged = merged.replace(placeholder, full_table_content)

            seen_point_ids.add(structure_point_id)
            display_point_id = chunk.id if structure_hit is None else structure_point_id
            source_ids = collect_source_point_ids_for_structure_block(
                qdrant,
                collection_name,
                structure_point_id,
                structure_table_uids,
            )
            result.append(
                MergedChunkRow(
                    display_point_id=display_point_id,
                    merged_text=merged,
                    header_path=structure_header_path,
                    source_point_ids=source_ids,
                )
            )

    return result
