"""Output models for chunking step.

Serialization to JSON via ``model_dump(mode="json")``.
Each chunk is either structure (merged header/list/body text) or table (one table markdown).
"""

from typing import Annotated, ClassVar, Literal, Union

from pydantic import AliasChoices, BaseModel, Field

ROOT_HEADER_LABEL = "Титульный лист"


class ChunkMetadataBase(BaseModel):
    """Base chunk metadata; discriminated by ``chunk_type``."""

    CHUNK_TYPE_STRUCTURE: ClassVar[str] = "structure"
    CHUNK_TYPE_TABLE: ClassVar[str] = "table"

    chunk_type: Literal["structure", "table"] = Field(description="Chunk type for union discriminator")
    file_name: str = Field(
        default="",
        description="Полное имя файла-источника (pdf_filename из examples_manifest.json)",
    )
    header_path: list[str] = Field(
        default_factory=list,
        description=(
            "Path of header titles (level_1=1 only) from root to current section; "
            f"[{ROOT_HEADER_LABEL}] before first header"
        ),
    )


class StructureChunkMetadata(ChunkMetadataBase):
    """Metadata for a structure chunk: pages and table uids referenced in the chunk."""

    chunk_type: Literal["structure"] = ChunkMetadataBase.CHUNK_TYPE_STRUCTURE
    page_numbers: list[int] | None = Field(
        default=None,
        description="1-based page numbers this chunk spans (sorted unique)",
    )
    table_uids: list[str] = Field(
        default_factory=list,
        description="Table uids referenced in this chunk (order of appearance)",
    )


class TableChunkMetadata(ChunkMetadataBase):
    """Metadata for a table chunk."""

    chunk_type: Literal["table"] = ChunkMetadataBase.CHUNK_TYPE_TABLE
    table_uid: str = Field(description="Table unique identifier")
    table_chunk_index: int = Field(description="Zero-based index of this split within its table")


ChunkMetadata = Annotated[
    Union[StructureChunkMetadata, TableChunkMetadata],
    Field(discriminator="chunk_type"),
]


class Chunk(BaseModel):
    """One chunk in document order: structure text or a single table markdown."""

    chunk_index: int = Field(description="Zero-based index of the chunk")
    content: str = Field(
        description="Chunk content: merged structure text or table markdown",
        validation_alias=AliasChoices("content", "text"),
    )
    metadata: ChunkMetadata


class ChunkedDocument(BaseModel):
    """Root output of ``chunk_document`` (one artifact per PDF)."""

    eos_id: int = Field(description="Идентификатор ЕОС НСИ из examples_manifest.json")
    pdf_filename: str = Field(description="Имя PDF-файла из examples_manifest.json")
    chunks: list[Chunk] = Field(default_factory=list, description="Chunks in document order")
