"""Canonical Markdown contract for the document parsing benchmark."""

from research.benchmarks.document_parsing.canonicalize.markdown import (
    CANONICALIZATION_VERSION,
    PipeTable,
    canonicalize_ground_truth,
    canonicalize_pair,
    markdown_to_plain_text,
    normalize_inline_text,
    normalize_unicode,
    parse_pipe_tables,
    render_pipe_table,
)

__all__ = [
    "CANONICALIZATION_VERSION",
    "PipeTable",
    "canonicalize_ground_truth",
    "canonicalize_pair",
    "markdown_to_plain_text",
    "normalize_inline_text",
    "normalize_unicode",
    "parse_pipe_tables",
    "render_pipe_table",
]
