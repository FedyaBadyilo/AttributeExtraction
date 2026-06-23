"""Tests for hit-anchored merge logic in context_merge."""

from __future__ import annotations

from unittest.mock import patch

from research.steps.retrieval.domain.merge.context_merge import (
    _build_structure_hit_block,
    _build_table_hit_block,
    _take_table_head,
)

TABLE_PLACEHOLDER_TEMPLATE = "<table {}>"

_PATCH_SPLITS = "research.steps.retrieval.domain.merge.context_merge._get_table_splits_sorted"
_PATCH_STRUCTURE = "research.steps.retrieval.domain.merge.context_merge._get_structure_by_table_uid"


def _stub_qdrant():
    from unittest.mock import MagicMock
    return MagicMock()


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


def test_take_table_head_empty() -> None:
    ids, content = _take_table_head([], max_chars=100)
    assert ids == []
    assert content == ""


def test_take_table_head_exact_boundary() -> None:
    splits = [("p1", "a" * 10), ("p2", "b" * 10)]
    # cost of p1 = 10, cost of p2 = 10 + 1 (newline) = 11; total = 21
    ids, content = _take_table_head(splits, max_chars=20)
    assert ids == ["p1"]


# --- _build_structure_hit_block ---


def test_structure_hit_block_replaces_placeholders() -> None:
    uid = "uid-A"
    splits = [("p1", "row1"), ("p2", "row2")]
    structure = f"header\n{TABLE_PLACEHOLDER_TEMPLATE.format(uid)}\nfooter"

    with patch(_PATCH_SPLITS, return_value=splits):
        text, source_ids = _build_structure_hit_block(
            structure, "pt-S", [uid], _stub_qdrant(), "col",
            max_table_chars=1000,
            max_merged_chars=5000,
        )

    assert "row1" in text
    assert "row2" in text
    assert TABLE_PLACEHOLDER_TEMPLATE.format(uid) not in text
    assert "pt-S" in source_ids
    assert "p1" in source_ids


def test_structure_hit_block_budget_stops_fetching() -> None:
    uid_a, uid_b = "uid-A", "uid-B"
    # Use a tight budget: structure text has placeholders, after replacing uid_a's
    # placeholder the merged text will be exactly at the limit for uid_b not to fit.
    table_a = "x" * 100
    table_b = "y" * 100
    structure = "header"  # no placeholders for simplicity — just check budget_exhausted flag

    # Build a structure that already has table_a in it (pre-replaced) so budget is tight
    # Use a structure with only one table but verify uid_b gets dropped via budget_exhausted
    structure_with_two = (
        f"{TABLE_PLACEHOLDER_TEMPLATE.format(uid_a)}"
        f"{TABLE_PLACEHOLDER_TEMPLATE.format(uid_b)}"
    )
    # budget just big enough for structure + table_a, but not table_b
    budget = len(structure_with_two) + len(table_a)

    def _fake_splits(qdrant, col, uid):
        return [("p-a", table_a)] if uid == uid_a else [("p-b", table_b)]

    with patch(_PATCH_SPLITS, side_effect=_fake_splits):
        text, source_ids = _build_structure_hit_block(
            structure_with_two, "pt-S", [uid_a, uid_b], _stub_qdrant(), "col",
            max_table_chars=200,
            max_merged_chars=budget,
        )

    assert table_a in text
    assert table_b not in text
    assert "p-a" in source_ids
    assert "p-b" not in source_ids


def test_structure_hit_block_section_id_is_structure_point() -> None:
    structure = "header"
    with patch(_PATCH_SPLITS, return_value=[]):
        _, source_ids = _build_structure_hit_block(
            structure, "pt-S", [], _stub_qdrant(), "col",
            max_table_chars=1000,
            max_merged_chars=5000,
        )
    assert source_ids == ["pt-S"]


# --- _build_table_hit_block ---


def test_table_hit_block_hit_always_included() -> None:
    """Hit chunk must appear in result even when budget is tiny."""
    uid = "uid-A"
    splits = [("p1", "a" * 200), ("p2", "b" * 200), ("p3", "c" * 200)]
    structure = f"S\n{TABLE_PLACEHOLDER_TEMPLATE.format(uid)}"

    with patch(_PATCH_SPLITS, return_value=splits):
        text, source_ids = _build_table_hit_block(
            "p2", "b" * 200, uid,
            structure, "pt-S", [uid],
            _stub_qdrant(), "col",
            max_table_chars=500,
            max_merged_chars=300,  # tiny budget
        )

    assert "b" * 200 in text
    assert "p2" in source_ids


def test_table_hit_block_expands_neighbors() -> None:
    uid = "uid-A"
    splits = [("p1", "AAA"), ("p2", "BBB"), ("p3", "CCC"), ("p4", "DDD"), ("p5", "EEE")]
    structure = f"S\n{TABLE_PLACEHOLDER_TEMPLATE.format(uid)}"

    with patch(_PATCH_SPLITS, return_value=splits):
        text, source_ids = _build_table_hit_block(
            "p3", "CCC", uid,
            structure, "pt-S", [uid],
            _stub_qdrant(), "col",
            max_table_chars=5000,
            max_merged_chars=5000,
        )

    # All neighbors should fit in a generous budget
    for content in ["AAA", "BBB", "CCC", "DDD", "EEE"]:
        assert content in text
    assert set(["p1", "p2", "p3", "p4", "p5"]).issubset(set(source_ids))


def test_table_hit_block_document_order_preserved() -> None:
    """Splits in the window must appear in document order (sorted by point_id)."""
    uid = "uid-A"
    # p1 < p3 < p5 by string sort
    splits = [("p1", "first"), ("p3", "hit"), ("p5", "last")]
    structure = f"{TABLE_PLACEHOLDER_TEMPLATE.format(uid)}"

    with patch(_PATCH_SPLITS, return_value=splits):
        text, _ = _build_table_hit_block(
            "p3", "hit", uid,
            structure, "pt-S", [uid],
            _stub_qdrant(), "col",
            max_table_chars=5000,
            max_merged_chars=5000,
        )

    assert text.index("first") < text.index("hit") < text.index("last")


def test_table_hit_block_adds_other_tables_if_budget() -> None:
    uid_hit = "uid-A"
    uid_other = "uid-B"
    structure = (
        f"{TABLE_PLACEHOLDER_TEMPLATE.format(uid_hit)}\n"
        f"{TABLE_PLACEHOLDER_TEMPLATE.format(uid_other)}"
    )

    def _fake_splits(qdrant, col, uid):
        if uid == uid_hit:
            return [("pa", "HIT")]
        return [("pb", "OTHER")]

    with patch(_PATCH_SPLITS, side_effect=_fake_splits):
        text, source_ids = _build_table_hit_block(
            "pa", "HIT", uid_hit,
            structure, "pt-S", [uid_hit, uid_other],
            _stub_qdrant(), "col",
            max_table_chars=5000,
            max_merged_chars=5000,
        )

    assert "HIT" in text
    assert "OTHER" in text
    assert "pb" in source_ids


def test_table_hit_block_fallback_when_hit_not_in_scroll() -> None:
    """If hit point id is not found in the scroll results, the hit itself is still included."""
    uid = "uid-A"
    splits = [("p99", "other")]  # hit not in this list
    structure = f"{TABLE_PLACEHOLDER_TEMPLATE.format(uid)}"

    with patch(_PATCH_SPLITS, return_value=splits):
        text, source_ids = _build_table_hit_block(
            "p-missing", "FALLBACK", uid,
            structure, "pt-S", [uid],
            _stub_qdrant(), "col",
            max_table_chars=5000,
            max_merged_chars=5000,
        )

    assert "FALLBACK" in text
    assert "p-missing" in source_ids
