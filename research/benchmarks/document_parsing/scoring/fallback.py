"""Helpers when prediction Markdown fails the strict pipe-table parser."""

from __future__ import annotations

from research.benchmarks.document_parsing.canonicalize.markdown import (
    _BR_RE,
    _SEPARATOR_CELL_RE,
    _split_pipe_row,
    canonicalize_pair,
    normalize_inline_text,
    normalize_unicode,
)

_TABLE_FORMAT_ERROR_MARKERS = (
    "Ragged pipe table",
    "Table separator must occur",
    "Pipe table has no content rows",
    "Malformed pipe-table row",
)


def is_table_format_error(exc: BaseException) -> bool:
    message = str(exc)
    return any(marker in message for marker in _TABLE_FORMAT_ERROR_MARKERS)


def demote_pipe_rows_to_text(markdown: str) -> str:
    """Turn `|…|` rows into plain lines so the strict scorer can run without tables."""
    lines = normalize_unicode(markdown).replace("\r\n", "\n").replace("\r", "\n").split("\n")
    output: list[str] = []
    for line in lines:
        stripped = line.strip()
        if not (stripped.startswith("|") and stripped.endswith("|") and len(stripped) >= 2):
            output.append(line)
            continue
        try:
            cells = _split_pipe_row(line)
        except ValueError:
            visible = normalize_inline_text(stripped.strip("|"))
            if visible:
                output.append(visible)
            continue
        if cells and all(_SEPARATOR_CELL_RE.fullmatch(cell.strip()) for cell in cells):
            continue
        parts = [
            normalize_inline_text(_BR_RE.sub(" ", cell))
            for cell in cells
            if normalize_inline_text(_BR_RE.sub(" ", cell))
        ]
        if parts:
            output.append(" ".join(parts))
    return "\n".join(output)


def prediction_for_scoring(pred_markdown: str, gt_markdown: str) -> tuple[str, str | None]:
    """Return ``(pred_used_for_metrics, table_parse_error_or_none)``."""
    try:
        canonicalize_pair(pred_markdown, gt_markdown)
    except ValueError as exc:
        if not is_table_format_error(exc):
            raise
        return demote_pipe_rows_to_text(pred_markdown), str(exc)
    return pred_markdown, None


__all__ = [
    "demote_pipe_rows_to_text",
    "is_table_format_error",
    "prediction_for_scoring",
]
