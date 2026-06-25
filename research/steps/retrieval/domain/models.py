"""Data models for retrieval step: hybrid hits and merged context blocks."""

from pydantic import BaseModel, Field, field_validator

from research.steps.chunking.domain.models import ChunkMetadata


class ChunkPayload(BaseModel):
    """Payload stored in Qdrant per point: content + chunk metadata."""

    content: str = Field(default="", description="Chunk text")
    metadata: ChunkMetadata = Field(description="Chunk metadata from chunking")


class ChunkHit(BaseModel):
    """One search hit: Qdrant point id, score, and typed payload."""

    id: int = Field(description="Qdrant point id (global ordinal within eos_id collection)")
    score: float = Field(description="Search score")
    payload: ChunkPayload = Field(description="Point payload")


class AttributeSearchResult(BaseModel):
    """One attribute after hybrid search, before merge."""

    attribute_id: str = Field(description="Attribute id")
    chunks: list[ChunkHit] = Field(default_factory=list, description="Top chunks from search")


class MergedChunk(BaseModel):
    """One merged context block after structure/table merge."""

    source_point_ids: tuple[int, ...] = Field(description="Canonical Qdrant point ids included in content")
    display_point_id: int = Field(description="Primary Qdrant point id for this merged block")
    content: str = Field(description="Merged markdown/text passed to downstream extraction")
    header_path: list[str] = Field(default_factory=list)
    section_id: int = Field(
        description=(
            "Structure chunk point id this block belongs to. "
            "Same for all blocks built from the same section; "
            "equals display_point_id for structure hits."
        )
    )

    @field_validator("source_point_ids", mode="before")
    @classmethod
    def _canonicalize_source_point_ids(cls, value: object) -> tuple[int, ...]:
        return tuple(sorted({int(point_id) for point_id in value}))


class RetrievalResult(BaseModel):
    """One attribute: hybrid hits plus merged blocks."""

    attribute_id: str = Field(description="Attribute id")
    chunks: list[ChunkHit] = Field(
        default_factory=list,
        description="Hybrid hits in search score order",
    )
    merged_chunks: list[MergedChunk] = Field(
        default_factory=list,
        description="Merged blocks for this attribute in merge order",
    )
