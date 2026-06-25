"""Tests for build_grouped_context_result in grouping/runner.py."""

from __future__ import annotations

from unittest.mock import MagicMock

from research.steps.attribute_grouping.domain.models import AttributeGroup, AttributeGroups, ClassAttributeSet  # noqa: E501
from research.steps.retrieval.domain.models import MergedChunk
from research.steps.reranking.domain.grouping.runner import (
    _attr_to_source_point_ids,
    build_grouped_context_result,
)
from research.steps.reranking.domain.models import RerankAttribute, RerankChunk


def _chunk(chunk_id: str, source_ids: list[int] | None = None, *, point_id: int = 0) -> MergedChunk:
    pid = point_id if source_ids is None else source_ids[0]
    return MergedChunk(
        source_point_ids=source_ids or [pid],
        display_point_id=pid,
        content=f"content-{chunk_id}",
        header_path=[],
        section_id=pid,
    )


def _rerank_chunk(
    chunk_id: str,
    score: float,
    source_ids: list[int] | None = None,
    *,
    section_id: int | None = None,
    point_id: int = 0,
) -> RerankChunk:
    pid = section_id if section_id is not None else point_id
    return RerankChunk(
        source_point_ids=source_ids or [pid],
        display_point_id=pid,
        content=f"content-{chunk_id}",
        header_path=[],
        rerank_score=score,
        section_id=pid,
    )


def _attr_set(attr_ids: list[str]) -> ClassAttributeSet:
    mock = MagicMock(spec=ClassAttributeSet)
    mock.attributes = {aid: MagicMock(attr_name=aid) for aid in attr_ids}
    return mock


def _attr_groups(groups: list[list[str]]) -> AttributeGroups:
    return AttributeGroups(groups=[AttributeGroup(attr_ids=g) for g in groups])


def _config(jaccard_min: float = 0.0, max_group_size: int = 10) -> dict:
    return {"RERANKING": {"grouping": {"merge_chunk_jaccard_min": jaccard_min, "max_group_size": max_group_size}}}


# --- _attr_to_source_point_ids ---


def test_attr_to_source_point_ids_union_across_blocks() -> None:
    rerank = [
        RerankAttribute(
            attribute_id="a1",
            rerank_chunks=[
                _rerank_chunk("c1", 0.9, source_ids=[10, 100, 101]),
                _rerank_chunk("c2", 0.5, source_ids=[11, 110]),
            ],
        )
    ]
    result = _attr_to_source_point_ids(rerank)
    assert result["a1"] == frozenset({10, 100, 101, 11, 110})


def test_attr_to_source_point_ids_two_attrs_overlapping() -> None:
    rerank = [
        RerankAttribute(
            attribute_id="a1",
            rerank_chunks=[_rerank_chunk("c1", 0.9, source_ids=[10, 100, 101])],
        ),
        RerankAttribute(
            attribute_id="a2",
            rerank_chunks=[_rerank_chunk("c2", 0.7, source_ids=[10, 101, 102])],
        ),
    ]
    result = _attr_to_source_point_ids(rerank)
    overlap = result["a1"] & result["a2"]
    assert 10 in overlap
    assert 101 in overlap


# --- build_grouped_context_result ---


def test_grouped_chunks_dedup_by_source_point_ids() -> None:
    """Same block appearing in two attrs appears once in grouped_chunks."""
    shared_source = [10, 100]
    rerank = [
        RerankAttribute(
            attribute_id="a1",
            rerank_chunks=[_rerank_chunk("c-shared", 0.9, source_ids=shared_source)],
        ),
        RerankAttribute(
            attribute_id="a2",
            rerank_chunks=[_rerank_chunk("c-shared", 0.6, source_ids=shared_source)],
        ),
    ]
    result = build_grouped_context_result(
        rerank,
        _attr_set(["a1", "a2"]),
        _config(),
        _attr_groups([["a1", "a2"]]),
    )
    assert len(result.groups) == 1
    chunk_keys = [rc.source_point_ids for rc in result.groups[0].grouped_chunks]
    assert chunk_keys.count(tuple(shared_source)) == 1


def test_grouped_chunks_source_point_ids_drive_jaccard() -> None:
    """Two attrs sharing source_point_ids should be grouped; attrs with no overlap should not."""
    rerank = [
        RerankAttribute(
            attribute_id="a1",
            rerank_chunks=[_rerank_chunk("c1", 0.9, source_ids=[10, 100])],
        ),
        RerankAttribute(
            attribute_id="a2",
            rerank_chunks=[_rerank_chunk("c2", 0.8, source_ids=[10, 100])],
        ),
        RerankAttribute(
            attribute_id="a3",
            rerank_chunks=[_rerank_chunk("c3", 0.7, source_ids=[90, 900])],
        ),
    ]
    # plan groups: a1,a2 together; a3 alone
    result = build_grouped_context_result(
        rerank,
        _attr_set(["a1", "a2", "a3"]),
        _config(jaccard_min=0.5),
        _attr_groups([["a1", "a2"], ["a3"]]),
    )
    groups_by_attrs = {frozenset(g.attribute_ids) for g in result.groups}
    assert frozenset({"a1", "a2"}) in groups_by_attrs
    assert frozenset({"a3"}) in groups_by_attrs


def test_grouped_chunks_different_windows_same_section_both_appear() -> None:
    """Variant B: two blocks from same section, different windows → both in grouped context."""
    section_id = 10
    rerank = [
        RerankAttribute(
            attribute_id="a1",
            rerank_chunks=[
                _rerank_chunk("c1", 0.9, source_ids=[section_id, 100, 101], section_id=section_id),
            ],
        ),
        RerankAttribute(
            attribute_id="a2",
            rerank_chunks=[
                _rerank_chunk("c2", 0.8, source_ids=[section_id, 176, 177], section_id=section_id),
            ],
        ),
    ]
    result = build_grouped_context_result(
        rerank,
        _attr_set(["a1", "a2"]),
        _config(jaccard_min=0.0),
        _attr_groups([["a1", "a2"]]),
    )
    assert len(result.groups) == 1
    chunk_keys = {rc.source_point_ids for rc in result.groups[0].grouped_chunks}
    assert (section_id, 100, 101) in chunk_keys
    assert (section_id, 176, 177) in chunk_keys


def test_grouped_chunks_do_not_include_rerank_score() -> None:
    """Grouped chunks are LLM context, not scored rerank results."""
    source = [10, 100]
    rerank = [
        RerankAttribute(
            attribute_id="a1",
            rerank_chunks=[_rerank_chunk("shared", 0.3, source_ids=source)],
        ),
        RerankAttribute(
            attribute_id="a2",
            rerank_chunks=[_rerank_chunk("shared", 0.9, source_ids=source)],
        ),
    ]
    result = build_grouped_context_result(
        rerank,
        _attr_set(["a1", "a2"]),
        _config(),
        _attr_groups([["a1", "a2"]]),
    )
    grouped_chunk = result.groups[0].grouped_chunks[0]
    assert isinstance(grouped_chunk, MergedChunk)
    assert "rerank_score" not in grouped_chunk.model_dump()


def test_grouped_chunks_no_double_serialization_of_content() -> None:
    """model_copy preserves original content without re-validating through dict."""
    large_content = "x" * 10_000
    rerank = [
        RerankAttribute(
            attribute_id="a1",
            rerank_chunks=[
                RerankChunk(
                    source_point_ids=[1],
                    display_point_id=1,
                    content=large_content,
                    header_path=[],
                    rerank_score=0.7,
                    section_id=1,
                )
            ],
        )
    ]
    result = build_grouped_context_result(
        rerank,
        _attr_set(["a1"]),
        _config(),
        _attr_groups([["a1"]]),
    )
    assert result.groups[0].grouped_chunks[0].content is large_content
