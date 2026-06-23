import uuid
from unittest.mock import patch

from qdrant_client.http.models import PointStruct, SparseVector

from research.steps.chunking.domain.models import Chunk, StructureChunkMetadata
from research.steps.vectorizing.domain.points import (
    DENSE_VECTOR_NAME,
    SPARSE_VECTOR_NAME,
    build_point,
    new_point_id,
)


def test_build_point_uses_hybrid_vectors() -> None:
    chunk = Chunk(chunk_index=0, content="text", metadata=StructureChunkMetadata())
    sparse_vec = SparseVector(indices=[1], values=[0.5])
    point = build_point(chunk, [0.1, 0.2], sparse_vec, point_id="fixed-id")

    assert point.id == "fixed-id"
    assert point.vector[DENSE_VECTOR_NAME] == [0.1, 0.2]
    assert point.vector[SPARSE_VECTOR_NAME] == sparse_vec
    assert point.payload["content"] == "text"


@patch("research.steps.vectorizing.domain.points.uuid.uuid4")
def test_new_point_id_returns_uuid_string(mock_uuid4) -> None:
    mock_uuid4.return_value = uuid.UUID("22222222-2222-2222-2222-222222222222")
    assert new_point_id() == "22222222-2222-2222-2222-222222222222"

    point = build_point(
        Chunk(chunk_index=0, content="x", metadata=StructureChunkMetadata()),
        [0.0],
        SparseVector(indices=[], values=[]),
    )
    assert isinstance(point, PointStruct)
    assert point.id == "22222222-2222-2222-2222-222222222222"
