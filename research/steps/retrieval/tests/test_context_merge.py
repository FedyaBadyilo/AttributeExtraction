"""Tests for section-based merge logic in context_merge."""

from __future__ import annotations

from unittest.mock import MagicMock, patch

import pytest

from research.steps.chunking.domain.models import TableChunkMetadata
from research.steps.retrieval.domain.merge.context_merge import (
    TABLE_GAP_MARKER,
    _get_structure_by_table_uid,
    _join_splits_with_header_dedup,
    _strip_table_header,
    _take_table_head,
    build_merged_section,
    get_merged_chunks_for_attribute,
)
from research.steps.retrieval.domain.models import ChunkHit, ChunkPayload

TABLE_PLACEHOLDER_TEMPLATE = "<table {}>"

_PATCH_STRUCTURE = "research.steps.retrieval.domain.merge.context_merge._get_structure_chunk"
_PATCH_SPLITS = "research.steps.retrieval.domain.merge.context_merge._get_table_splits_sorted"
_PATCH_MANDATORY = "research.steps.retrieval.domain.merge.context_merge._fetch_mandatory_table_chunks"
_PATCH_BY_UID = "research.steps.retrieval.domain.merge.context_merge._get_structure_by_table_uid"


def _stub_qdrant() -> MagicMock:
    return MagicMock()


def _table_split(index: int, point_id: int, header: str, rows: str) -> tuple[int, int, str]:
    content = f"{header}\n| --- | --- |\n{rows}"
    return (index, point_id, content)


# --- _strip_table_header ---


def test_strip_table_header_removes_header_block() -> None:
    content = "| col1 | col2 |\n| --- | --- |\n| 1 | 2 |"
    assert _strip_table_header(content) == "| 1 | 2 |"


def test_strip_table_header_no_separator_returns_as_is() -> None:
    content = "plain text"
    assert _strip_table_header(content) == content


# --- _join_splits_with_header_dedup ---


def test_join_splits_adjacent_cluster_keeps_one_header() -> None:
    splits = [
        _table_split(0, 0, "| h1 | h2 |", "| 1 | 2 |"),
        _table_split(1, 1, "| h1 | h2 |", "| 3 | 4 |"),
    ]
    text, ids = _join_splits_with_header_dedup(splits)
    assert text.count("| --- | --- |") == 1
    assert "| 1 | 2 |" in text
    assert "| 3 | 4 |" in text
    assert TABLE_GAP_MARKER not in text
    assert ids == [0, 1]


def test_join_splits_non_adjacent_clusters_insert_gap_marker() -> None:
    splits = [
        _table_split(0, 0, "| h1 | h2 |", "| 1 | 2 |"),
        _table_split(2, 2, "| h1 | h2 |", "| 5 | 6 |"),
    ]
    text, ids = _join_splits_with_header_dedup(splits)
    assert TABLE_GAP_MARKER in text
    assert text.index("| 1 | 2 |") < text.index(TABLE_GAP_MARKER) < text.index("| 5 | 6 |")
    assert ids == [0, 2]


def test_join_splits_three_clusters_two_gaps() -> None:
    splits = [
        _table_split(0, 0, "| h |", "| a |"),
        _table_split(2, 2, "| h |", "| b |"),
        _table_split(5, 5, "| h |", "| c |"),
    ]
    text, _ = _join_splits_with_header_dedup(splits)
    assert text.count(TABLE_GAP_MARKER) == 2


# --- _take_table_head ---


def test_take_table_head_all_fit() -> None:
    splits = [(1, "aaa"), (2, "bbb"), (3, "ccc")]
    ids, content = _take_table_head(splits, max_chars=100)
    assert ids == [1, 2, 3]
    assert content == "aaa\nbbb\nccc"


def test_take_table_head_partial() -> None:
    splits = [(1, "a" * 50), (2, "b" * 50), (3, "c" * 50)]
    ids, content = _take_table_head(splits, max_chars=60)
    assert ids == [1]
    assert content == "a" * 50


# --- build_merged_section ---


def test_build_merged_section_mandatory_table_replaces_placeholder() -> None:
    uid = "uid-A"
    structure = f"intro\n{TABLE_PLACEHOLDER_TEMPLATE.format(uid)}\noutro"
    splits = [
        _table_split(0, 0, "| h |", "| 1 |"),
        _table_split(1, 1, "| h |", "| 2 |"),
    ]

    with (
        patch(_PATCH_STRUCTURE, return_value=(structure, [uid], ["Section"])),
        patch(_PATCH_MANDATORY, return_value=[(uid, 1, 1, splits[1][2])]),
        patch(_PATCH_SPLITS, return_value=splits),
    ):
        row = build_merged_section(
            10, [1], _stub_qdrant(), "col",
            max_table_chars=5000,
            max_merged_chars=10000,
        )

    assert TABLE_PLACEHOLDER_TEMPLATE.format(uid) not in row.merged_text
    assert "| 2 |" in row.merged_text
    assert 10 in row.source_point_ids
    assert 1 in row.source_point_ids


def test_build_merged_section_leaves_placeholder_when_no_budget() -> None:
    uid = "uid-A"
    structure = f"{TABLE_PLACEHOLDER_TEMPLATE.format(uid)}"
    splits = [("p0", "x" * 100)]

    with (
        patch(_PATCH_STRUCTURE, return_value=(structure, [uid], [])),
        patch(_PATCH_MANDATORY, return_value=[]),
        patch(_PATCH_SPLITS, return_value=[(0, 0, "x" * 100)]),
    ):
        row = build_merged_section(
            10, [], _stub_qdrant(), "col",
            max_table_chars=200,
            max_merged_chars=10,
        )

    assert TABLE_PLACEHOLDER_TEMPLATE.format(uid) in row.merged_text
    assert row.source_point_ids == [10]


def test_build_merged_section_no_budget_includes_all_splits() -> None:
    uid = "uid-A"
    structure = TABLE_PLACEHOLDER_TEMPLATE.format(uid)
    splits = [
        _table_split(0, 0, "| h |", "| 1 |"),
        _table_split(1, 1, "| h |", "| 2 |"),
    ]

    with (
        patch(_PATCH_STRUCTURE, return_value=(structure, [uid], [])),
        patch(_PATCH_MANDATORY, return_value=[(uid, 0, 0, splits[0][2])]),
        patch(_PATCH_SPLITS, return_value=splits),
    ):
        row = build_merged_section(
            10, [0], _stub_qdrant(), "col",
            max_table_chars=0,
            max_merged_chars=None,
        )

    assert "| 1 |" in row.merged_text
    assert "| 2 |" in row.merged_text
    assert set(row.source_point_ids) == {10, 0, 1}


def test_build_merged_section_raises_when_mandatory_placeholder_missing() -> None:
    uid = "uid-mandatory"
    structure = "structure text without table placeholder"

    with (
        patch(_PATCH_STRUCTURE, return_value=(structure, [uid], [])),
        patch(_PATCH_MANDATORY, return_value=[(uid, 0, 99, "| h |\n| --- |\n| 1 |")]),
        patch(_PATCH_SPLITS, return_value=[]),
    ):
        with pytest.raises(ValueError, match="Mandatory table placeholder missing"):
            build_merged_section(
                10, [99], _stub_qdrant(), "col",
                max_table_chars=5000,
                max_merged_chars=10000,
            )


def test_build_merged_section_raises_when_mandatory_point_not_in_source_ids() -> None:
    uid = "uid-A"
    structure = TABLE_PLACEHOLDER_TEMPLATE.format(uid)

    with (
        patch(_PATCH_STRUCTURE, return_value=(structure, [uid], [])),
        patch(_PATCH_MANDATORY, return_value=[]),
        patch(_PATCH_SPLITS, return_value=[]),
    ):
        with pytest.raises(ValueError, match="Mandatory table point ids not merged"):
            build_merged_section(
                10, [42], _stub_qdrant(), "col",
                max_table_chars=5000,
                max_merged_chars=10000,
            )


def test_get_structure_by_table_uid_raises_when_not_unique() -> None:
    qdrant = MagicMock()
    point_a = MagicMock(id=1, payload={"content": "", "document_chunk_index": 0, "metadata": {}})
    point_b = MagicMock(id=2, payload={"content": "", "document_chunk_index": 1, "metadata": {}})
    qdrant.scroll.return_value = ([point_a, point_b], None)

    with pytest.raises(ValueError, match="Expected exactly 1 structure chunk"):
        _get_structure_by_table_uid(qdrant, "col", "uid-x")


def test_get_structure_by_table_uid_raises_when_missing() -> None:
    qdrant = MagicMock()
    qdrant.scroll.return_value = ([], None)

    with pytest.raises(ValueError, match="Expected exactly 1 structure chunk"):
        _get_structure_by_table_uid(qdrant, "col", "uid-x")


def _table_hit(point_id: int, table_uid: str, *, score: float = 0.9) -> ChunkHit:
    return ChunkHit(
        id=point_id,
        score=score,
        payload=ChunkPayload(
            content="| h |\n| --- |\n| 1 |",
            document_chunk_index=0,
            metadata=TableChunkMetadata(
                document_chunk_index=0,
                table_uid=table_uid,
                table_chunk_index=0,
            ),
        ),
    )


def test_get_merged_chunks_for_attribute_table_only_hit_merges_mandatory_table() -> None:
    uid = "owned-table"
    section_id = 30
    mandatory_point_id = 101
    structure = f"intro\n{TABLE_PLACEHOLDER_TEMPLATE.format(uid)}\noutro"
    splits = [
        _table_split(0, mandatory_point_id, "| h |", "| 1 |"),
    ]

    with (
        patch(
            _PATCH_BY_UID,
            return_value=(section_id, structure, [uid], ["Section"]),
        ),
        patch(_PATCH_STRUCTURE, return_value=(structure, [uid], ["Section"])),
        patch(_PATCH_MANDATORY, return_value=[(uid, 0, mandatory_point_id, splits[0][2])]),
        patch(_PATCH_SPLITS, return_value=splits),
    ):
        rows = get_merged_chunks_for_attribute(
            [_table_hit(mandatory_point_id, uid)],
            _stub_qdrant(),
            "col",
            max_table_chars=5000,
            max_merged_chars_structure=3000,
            max_merged_chars_table=8000,
        )

    assert len(rows) == 1
    row = rows[0]
    assert row.section_id == section_id
    assert mandatory_point_id in row.source_point_ids
    assert TABLE_PLACEHOLDER_TEMPLATE.format(uid) not in row.merged_text
    assert "| 1 |" in row.merged_text
