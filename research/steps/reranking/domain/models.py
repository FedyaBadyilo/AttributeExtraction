from __future__ import annotations

from pydantic import BaseModel

from research.steps.retrieval.domain.models import MergedChunk


class RerankChunk(MergedChunk):
    rerank_score: float


class RerankAttribute(BaseModel):
    attribute_id: str
    rerank_chunks: list[RerankChunk]


class GroupedChunks(BaseModel):
    attribute_ids: list[str]
    grouped_chunks: list[RerankChunk]


class GroupedContextResult(BaseModel):
    groups: list[GroupedChunks]
    rerank_result: list[RerankAttribute]
