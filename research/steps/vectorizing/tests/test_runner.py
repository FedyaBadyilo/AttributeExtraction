import uuid
from unittest.mock import MagicMock, patch

from research.steps.chunking.domain.models import Chunk, StructureChunkMetadata
from research.steps.vectorizing.domain.runner import index_chunks


@patch("research.steps.vectorizing.domain.runner.embed_bm25")
@patch("research.steps.vectorizing.domain.runner.uuid.uuid4")
@patch("research.steps.vectorizing.domain.runner._embed_texts")
@patch("research.steps.vectorizing.domain.runner._get_embedder_client")
def test_index_chunks_uses_random_uuid_point_ids(
    mock_embedder: MagicMock,
    mock_embed: MagicMock,
    mock_uuid4: MagicMock,
    mock_bm25: MagicMock,
) -> None:
    mock_embedder.return_value = (MagicMock(), "test-model")
    mock_embed.return_value = [[0.1, 0.2]]
    mock_bm25.return_value = [MagicMock()]
    mock_uuid4.return_value = uuid.UUID("11111111-1111-1111-1111-111111111111")

    qdrant = MagicMock()
    qdrant.collection_exists.return_value = False

    chunk = Chunk(
        chunk_index=0,
        content="body",
        metadata=StructureChunkMetadata(file_name="a.pdf"),
    )
    config = {
        "VECTORIZING": {"embedder_model_key": "base_embedder"},
        "EMBEDDINGS": {"base_embedder": {}},
    }

    count = index_chunks([chunk], config, "test-collection", qdrant=qdrant)
    assert count == 1

    qdrant.delete_collection.assert_not_called()
    qdrant.create_collection.assert_called_once()
    upload_kwargs = qdrant.upload_points.call_args.kwargs
    assert upload_kwargs["collection_name"] == "test-collection"
    point = upload_kwargs["points"][0]
    assert point.id == "11111111-1111-1111-1111-111111111111"
    assert point.payload["metadata"]["file_name"] == "a.pdf"
    assert "eos_id" not in point.payload["metadata"]


def test_index_chunks_recreates_existing_collection() -> None:
    qdrant = MagicMock()
    qdrant.collection_exists.return_value = True

    with (
        patch("research.steps.vectorizing.domain.runner._get_embedder_client") as mock_emb_client,
        patch("research.steps.vectorizing.domain.runner._embed_texts", return_value=[[0.1]]),
        patch("research.steps.vectorizing.domain.runner.embed_bm25", return_value=[MagicMock()]),
    ):
        mock_emb_client.return_value = (MagicMock(), "m")
        chunk = Chunk(chunk_index=0, content="x", metadata=StructureChunkMetadata())
        config = {
            "VECTORIZING": {"embedder_model_key": "base_embedder"},
            "EMBEDDINGS": {"base_embedder": {}},
        }
        index_chunks([chunk], config, "col", qdrant=qdrant)

    qdrant.delete_collection.assert_called_once_with("col")
    qdrant.create_collection.assert_called_once()


def test_index_chunks_empty_returns_zero() -> None:
    config = {
        "VECTORIZING": {"embedder_model_key": "base_embedder"},
        "EMBEDDINGS": {"base_embedder": {}},
    }
    assert index_chunks([], config, "col", qdrant=MagicMock()) == 0
