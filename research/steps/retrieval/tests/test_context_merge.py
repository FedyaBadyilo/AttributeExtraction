"""Tests for section-based merge logic in context_merge."""

from __future__ import annotations

from unittest.mock import MagicMock, patch

from research.steps.retrieval.domain.merge.context_merge import (
    TABLE_GAP_MARKER,
    _join_splits_with_header_dedup,
    _strip_table_header,
    _take_table_head,
    build_merged_section,
)

TABLE_PLACEHOLDER_TEMPLATE = "<table {}>"

_PATCH_STRUCTURE = "research.steps.retrieval.domain.merge.context_merge._get_structure_chunk"
_PATCH_SPLITS = "research.steps.retrieval.domain.merge.context_merge._get_table_splits_sorted"
_PATCH_MANDATORY = "research.steps.retrieval.domain.merge.context_merge._fetch_mandatory_table_chunks"


def _stub_qdrant() -> MagicMock:
    return MagicMock()


def _table_split(index: int, point_id: str, header: str, rows: str) -> tuple[int, str, str]:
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
        _table_split(0, "p0", "| h1 | h2 |", "| 1 | 2 |"),
        _table_split(1, "p1", "| h1 | h2 |", "| 3 | 4 |"),
    ]
    text, ids = _join_splits_with_header_dedup(splits)
    assert text.count("| --- | --- |") == 1
    assert "| 1 | 2 |" in text
    assert "| 3 | 4 |" in text
    assert TABLE_GAP_MARKER not in text
    assert ids == ["p0", "p1"]


def test_join_splits_non_adjacent_clusters_insert_gap_marker() -> None:
    splits = [
        _table_split(0, "p0", "| h1 | h2 |", "| 1 | 2 |"),
        _table_split(2, "p2", "| h1 | h2 |", "| 5 | 6 |"),
    ]
    text, ids = _join_splits_with_header_dedup(splits)
    assert TABLE_GAP_MARKER in text
    assert text.index("| 1 | 2 |") < text.index(TABLE_GAP_MARKER) < text.index("| 5 | 6 |")
    assert ids == ["p0", "p2"]


def test_join_splits_three_clusters_two_gaps() -> None:
    splits = [
        _table_split(0, "p0", "| h |", "| a |"),
        _table_split(2, "p2", "| h |", "| b |"),
        _table_split(5, "p5", "| h |", "| c |"),
    ]
    text, _ = _join_splits_with_header_dedup(splits)
    assert text.count(TABLE_GAP_MARKER) == 2


# --- _take_table_head ---


def test_take_table_head_all_fit() -> None:
    splits = [("p1", "aaa"), ("p2", "bbb"), ("p3", "ccc")]
    ids, content = _take_table_head(splits, max_chars=100)
    assert ids == ["p1", "p2", "p3"]
    assert content == "aaa\nbbb\nccc"


def test_take_table_head_partial() -> None:
    splits = [("p1", "a" * 50), ("p2", "b" * 50), ("p3", "c" * 50)]
    ids, content = _take_table_head(splits, max_chars=60)
    assert ids == ["p1"]
    assert content == "a" * 50


# --- build_merged_section ---


def test_build_merged_section_mandatory_table_replaces_placeholder() -> None:
    uid = "uid-A"
    structure = f"intro\n{TABLE_PLACEHOLDER_TEMPLATE.format(uid)}\noutro"
    splits = [
        _table_split(0, "p0", "| h |", "| 1 |"),
        _table_split(1, "p1", "| h |", "| 2 |"),
    ]

    with (
        patch(_PATCH_STRUCTURE, return_value=(structure, [uid], ["Section"])),
        patch(_PATCH_MANDATORY, return_value=[(uid, 1, "p1", splits[1][2])]),
        patch(_PATCH_SPLITS, return_value=splits),
    ):
        row = build_merged_section(
            "pt-S", ["p1"], _stub_qdrant(), "col",
            max_table_chars=5000,
            max_merged_chars=10000,
        )

    assert TABLE_PLACEHOLDER_TEMPLATE.format(uid) not in row.merged_text
    assert "| 2 |" in row.merged_text
    assert "pt-S" in row.source_point_ids
    assert "p1" in row.source_point_ids


def test_build_merged_section_leaves_placeholder_when_no_budget() -> None:
    uid = "uid-A"
    structure = f"{TABLE_PLACEHOLDER_TEMPLATE.format(uid)}"
    splits = [("p0", "x" * 100)]

    with (
        patch(_PATCH_STRUCTURE, return_value=(structure, [uid], [])),
        patch(_PATCH_MANDATORY, return_value=[]),
        patch(_PATCH_SPLITS, return_value=[(0, "p0", "x" * 100)]),
    ):
        row = build_merged_section(
            "pt-S", [], _stub_qdrant(), "col",
            max_table_chars=200,
            max_merged_chars=10,
        )

    assert TABLE_PLACEHOLDER_TEMPLATE.format(uid) in row.merged_text
    assert row.source_point_ids == ["pt-S"]


def test_build_merged_section_no_budget_includes_all_splits() -> None:
    uid = "uid-A"
    structure = TABLE_PLACEHOLDER_TEMPLATE.format(uid)
    splits = [
        _table_split(0, "p0", "| h |", "| 1 |"),
        _table_split(1, "p1", "| h |", "| 2 |"),
    ]

    with (
        patch(_PATCH_STRUCTURE, return_value=(structure, [uid], [])),
        patch(_PATCH_MANDATORY, return_value=[(uid, 0, "p0", splits[0][2])]),
        patch(_PATCH_SPLITS, return_value=splits),
    ):
        row = build_merged_section(
            "pt-S", ["p0"], _stub_qdrant(), "col",
            max_table_chars=0,
            max_merged_chars=None,
        )

    assert "| 1 |" in row.merged_text
    assert "| 2 |" in row.merged_text
    assert set(row.source_point_ids) == {"pt-S", "p0", "p1"}
