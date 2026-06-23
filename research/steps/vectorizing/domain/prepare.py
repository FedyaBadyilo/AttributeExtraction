"""Prepare chunk text for dense and BM25 indexing."""

from __future__ import annotations

import re

_RE_TABLE_PLACEHOLDER = re.compile(r"<table [^>]+>")
_RE_ATTACH_PLACEHOLDER = re.compile(r"<attachment [^>]+>")
_RE_BOLD = re.compile(r"\*\*(.+?)\*\*", re.DOTALL)
_RE_ITALIC = re.compile(r"\*(.+?)\*", re.DOTALL)
_RE_HEADER_PREFIX = re.compile(r"^#{1,6}\s+", re.MULTILINE)


def strip_markdown_for_indexing(content: str) -> str:
    """Remove markdown symbols from chunk content for cleaner indexing."""
    content = _RE_TABLE_PLACEHOLDER.sub("", content)
    content = _RE_ATTACH_PLACEHOLDER.sub("", content)
    content = _RE_BOLD.sub(r"\1", content)
    content = _RE_ITALIC.sub(r"\1", content)
    content = _RE_HEADER_PREFIX.sub("", content)
    return content


def add_header_path_prefix(content: str, header_path: list[str]) -> str:
    """Prefix content with header path for better retrieval context."""
    path_str = " -> ".join(header_path)
    return f"[{path_str}]\n{content}"


def prepare_content_for_indexing(content: str, header_path: list[str]) -> str:
    """Clean markdown then add header path prefix. Used for dense + BM25 vectors only."""
    return add_header_path_prefix(strip_markdown_for_indexing(content), header_path)
