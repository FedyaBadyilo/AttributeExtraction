"""Tests for post-Jaccard re-merge in post_merge/runner.py."""

from __future__ import annotations

from unittest.mock import MagicMock, patch

from research.steps.extraction.domain.prompts import _format_context
from research.steps.reranking.domain.models import GroupedChunks, GroupedContextResult, RerankAttribute, RerankChunk
from research.steps.reranking.domain.post_merge.runner import rebuild_grouped_chunks
from research.steps.retrieval.domain.merge.context_merge import MergedChunkRow

_PATCH_BUILD = "research.steps.reranking.domain.post_merge.runner.build_merged_section"


def _rerank_chunk(
    *,
    merged_chunk_id: str,
    section_id: int,
    source_point_ids: list[int],
    rerank_score: float,
) -> RerankChunk:
    return RerankChunk(
        merged_chunk_id=merged_chunk_id,
        source_point_ids=source_point_ids,
        display_point_id=section_id,
        content=f"old-{merged_chunk_id}",
        header_path=["Section"],
        section_id=section_id,
        rerank_score=rerank_score,
    )


def test_rebuild_grouped_chunks_unions_table_point_ids() -> None:
    section_id = 10
    grouped = GroupedContextResult(
        groups=[
            GroupedChunks(
                attribute_ids=["a1", "a2"],
                grouped_chunks=[
                    _rerank_chunk(
                        merged_chunk_id="c1",
                        section_id=section_id,
                        source_point_ids=[section_id, 1, 2],
                        rerank_score=0.8,
                    ),
                    _rerank_chunk(
                        merged_chunk_id="c2",
                        section_id=section_id,
                        source_point_ids=[section_id, 2, 3],
                        rerank_score=0.6,
                    ),
                ],
            )
        ],
        rerank_result=[
            RerankAttribute(attribute_id="a1", rerank_chunks=[]),
            RerankAttribute(attribute_id="a2", rerank_chunks=[]),
        ],
    )

    def _fake_build(sec_id: int, table_ids: list[int], qdrant, collection_name, **kwargs) -> MergedChunkRow:
        assert sec_id == section_id
        assert set(table_ids) == {1, 2, 3}
        return MergedChunkRow(
            display_point_id=section_id,
            merged_text="rebuilt-content",
            header_path=["Section"],
            source_point_ids=sorted([section_id, *table_ids]),
            section_id=section_id,
        )

    with patch(_PATCH_BUILD, side_effect=_fake_build):
        result = rebuild_grouped_chunks(grouped, MagicMock(), "col")

    assert len(result.groups) == 1
    assert len(result.groups[0].grouped_chunks) == 1
    rebuilt = result.groups[0].grouped_chunks[0]
    assert rebuilt.content == "rebuilt-content"
    assert set(rebuilt.source_point_ids) == {section_id, 1, 2, 3}


def test_rebuild_grouped_chunks_preserves_rerank_score_from_original() -> None:
    section_id = 10
    grouped = GroupedContextResult(
        groups=[
            GroupedChunks(
                attribute_ids=["a1"],
                grouped_chunks=[
                    _rerank_chunk(
                        merged_chunk_id="c1",
                        section_id=section_id,
                        source_point_ids=[section_id, 1],
                        rerank_score=0.95,
                    ),
                ],
            )
        ],
        rerank_result=[RerankAttribute(attribute_id="a1", rerank_chunks=[])],
    )

    with patch(
        _PATCH_BUILD,
        return_value=MergedChunkRow(
            display_point_id=section_id,
            merged_text="new",
            header_path=[],
            source_point_ids=[section_id, 1],
            section_id=section_id,
        ),
    ):
        result = rebuild_grouped_chunks(grouped, MagicMock(), "col")

    assert result.groups[0].grouped_chunks[0].rerank_score == 0.95
    assert result.rerank_result == grouped.rerank_result


def test_rebuild_grouped_chunks_removes_attachment_placeholders() -> None:
    section_id = 10
    grouped = GroupedContextResult(
        groups=[
            GroupedChunks(
                attribute_ids=["a1"],
                grouped_chunks=[
                    _rerank_chunk(
                        merged_chunk_id="c1",
                        section_id=section_id,
                        source_point_ids=[section_id],
                        rerank_score=0.95,
                    ),
                ],
            )
        ],
        rerank_result=[RerankAttribute(attribute_id="a1", rerank_chunks=[])],
    )

    with patch(
        _PATCH_BUILD,
        return_value=MergedChunkRow(
            display_point_id=section_id,
            merged_text="before <attachment attach_123> after",
            header_path=[],
            source_point_ids=[section_id],
            section_id=section_id,
        ),
    ):
        result = rebuild_grouped_chunks(grouped, MagicMock(), "col")

    rebuilt = result.groups[0].grouped_chunks[0]
    assert rebuilt.content == "before  after"
    assert "<attachment" not in rebuilt.content


def test_extraction_context_removes_internal_placeholders() -> None:
    chunk = RerankChunk(
        merged_chunk_id="c1",
        source_point_ids=[1],
        display_point_id=1,
        content="before <attachment attach_123> middle <table table_456> after",
        header_path=["Section"],
        section_id=1,
        rerank_score=0.8,
    )

    context = _format_context([chunk], priority_by_point_id={1: 2})

    assert "<attachment" not in context
    assert "<table" not in context
    assert "before  middle  after" in context
