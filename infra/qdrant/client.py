"""Shared Qdrant client for research pipeline steps."""

from __future__ import annotations

from qdrant_client import QdrantClient

from infra.config import get_config_and_env

_DEFAULT_GRPC_PORT = 6334


def get_qdrant_client(config: dict | None = None) -> QdrantClient:
    """Build a Qdrant client from ``QDRANT_URL`` (``QDRANT_PREFER_GRPC`` / ``QDRANT_GRPC_PORT`` optional)."""
    config = config or get_config_and_env()
    url = config.get("QDRANT_URL", "").strip()
    if not url:
        raise ValueError("QDRANT_URL is not set")

    kwargs: dict = {"url": url, "check_compatibility": False}
    qdrant_timeout = config.get("QDRANT_TIMEOUT")
    if qdrant_timeout is not None:
        kwargs["timeout"] = int(qdrant_timeout)
    prefer_grpc = str(config.get("QDRANT_PREFER_GRPC", "")).strip().lower()
    if prefer_grpc in {"1", "true", "yes", "on"}:
        kwargs["prefer_grpc"] = True
        kwargs["grpc_port"] = int(config.get("QDRANT_GRPC_PORT", _DEFAULT_GRPC_PORT))

    return QdrantClient(**kwargs)
