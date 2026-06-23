from research.steps.chunking.domain.models import Chunk, StructureChunkMetadata
from research.steps.vectorizing.domain.payload import build_point_payload


def test_build_point_payload_uses_chunk_metadata_only() -> None:
    chunk = Chunk(
        chunk_index=0,
        content="**Текст** раздела",
        metadata=StructureChunkMetadata(
            file_name="example.pdf",
            header_path=["Раздел 1"],
            page_numbers=[1],
        ),
    )
    payload = build_point_payload(chunk)
    meta = payload["metadata"]
    assert meta["file_name"] == "example.pdf"
    assert "eos_id" not in meta
    assert "file_priority" not in meta
    assert "pdf_filename" not in meta
    assert payload["content"] == "**Текст** раздела"
    assert meta["chunk_type"] == "structure"
    assert meta["header_path"] == ["Раздел 1"]
