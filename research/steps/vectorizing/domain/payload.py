"""Qdrant point payload construction."""

from __future__ import annotations

from typing import Any

from research.steps.chunking.domain.models import Chunk


def build_point_payload(chunk: Chunk) -> dict[str, Any]:
    """Build Qdrant payload: content + chunk metadata (no manifest join)."""
    return {
        "content": chunk.content,
        "metadata": chunk.metadata.model_dump(),
    }
