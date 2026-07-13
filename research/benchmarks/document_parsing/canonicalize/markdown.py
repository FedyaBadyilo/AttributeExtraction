"""Backend-independent canonicalization for benchmark Markdown."""

from __future__ import annotations

import html
import re
import unicodedata
from collections.abc import Callable

from pydantic import BaseModel, ConfigDict, Field

CANONICALIZATION_VERSION = "1.0"

_ATTACHMENT_RE = re.compile(r"<attachment\b[^>]*>", re.IGNORECASE)
_UNRESOLVED_TABLE_RE = re.compile(r"<table\b[^>]*\buid\s*=", re.IGNORECASE)
_MERGED_RE = re.compile(r"^<!--\s*merged\s+r=(\d+)\s+c=(\d+)\s*-->$")
_COMMENT_RE = re.compile(r"<!--.*?-->")
_BR_RE = re.compile(r"<br\s*/?>", re.IGNORECASE)
_HEADING_RE = re.compile(r"^(#{1,6})\s+(.+?)\s*#*\s*$")
_LIST_RE = re.compile(r"^(\s*)([-+*]|(?:\d+\.)+\d*|\d+\))\s+(.+)$")
_LINK_RE = re.compile(r"!?\[([^\]]*)\]\([^)]+\)")
_BOLD_RE = re.compile(r"(\*\*|__)(.+?)\1")
_ITALIC_STAR_RE = re.compile(r"(?<!\*)\*([^*\n]+)\*(?!\*)")
_ITALIC_UNDERSCORE_RE = re.compile(r"(?<!\w)_([^_\n]+)_(?!\w)")
_CODE_RE = re.compile(r"`([^`\n]+)`")
_SEPARATOR_CELL_RE = re.compile(r"^:?-{3,}:?$")


class PipeTable(BaseModel):
    """A strict table in the benchmark pipe-Markdown subset."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    start_line: int = Field(ge=0)
    end_line: int = Field(ge=1)
    rows: list[list[str]]
    has_header: bool

    @property
    def column_count(self) -> int:
        return len(self.rows[0])

    @property
    def data_row_count(self) -> int:
        return len(self.rows) - int(self.has_header)


def normalize_unicode(text: str) -> str:
    """Apply the benchmark's Unicode normalization without changing case."""
    if not isinstance(text, str):
        raise TypeError("Markdown must be a string")
    return unicodedata.normalize("NFKC", text).replace("ё", "е").replace("Ё", "Е")


def normalize_inline_text(text: str) -> str:
    """Keep visible inline text while removing Markdown presentation wrappers."""
    value = normalize_unicode(text)
    value = _LINK_RE.sub(r"\1", value)
    value = _CODE_RE.sub(r"\1", value)
    value = _BOLD_RE.sub(r"\2", value)
    value = _ITALIC_STAR_RE.sub(r"\1", value)
    value = _ITALIC_UNDERSCORE_RE.sub(r"\1", value)
    value = _COMMENT_RE.sub("", value)
    value = re.sub(r"\\([\\`*_{}\[\]()#+.!|>-])", r"\1", value)
    return " ".join(value.split())


def _split_pipe_row(line: str) -> list[str]:
    stripped = line.strip()
    if not (stripped.startswith("|") and stripped.endswith("|")):
        raise ValueError(f"Malformed pipe-table row: {line!r}")

    cells: list[str] = []
    current: list[str] = []
    content = stripped[1:-1]
    index = 0
    while index < len(content):
        char = content[index]
        if char == "\\" and index + 1 < len(content) and content[index + 1] in ("\\", "|"):
            current.append(content[index + 1])
            index += 2
            continue
        if char == "|":
            cells.append("".join(current))
            current = []
        else:
            current.append(char)
        index += 1
    cells.append("".join(current))
    return cells


def _normalize_cell(cell: str) -> str:
    value = normalize_unicode(cell).strip()
    merged = _MERGED_RE.fullmatch(value)
    if merged:
        return f"<!-- merged r={merged.group(1)} c={merged.group(2)} -->"

    marker = "\x00BR\x00"
    value = _BR_RE.sub(marker, value)
    value = normalize_inline_text(value)
    return value.replace(marker, "<br>")


def _is_separator_row(cells: list[str]) -> bool:
    return bool(cells) and all(_SEPARATOR_CELL_RE.fullmatch(cell.strip()) for cell in cells)


def parse_pipe_tables(markdown: str) -> list[PipeTable]:
    """Parse all tables, rejecting malformed or ragged benchmark table blocks."""
    lines = normalize_unicode(markdown).replace("\r\n", "\n").replace("\r", "\n").split("\n")
    tables: list[PipeTable] = []
    index = 0

    while index < len(lines):
        stripped = lines[index].strip()
        starts = stripped.startswith("|")
        ends = stripped.endswith("|")
        if starts != ends:
            raise ValueError(f"Malformed pipe-table boundary at line {index + 1}")
        if not starts:
            index += 1
            continue

        start = index
        raw_rows: list[list[str]] = []
        while index < len(lines):
            candidate = lines[index].strip()
            if not (candidate.startswith("|") and candidate.endswith("|")):
                break
            raw_rows.append([_normalize_cell(cell) for cell in _split_pipe_row(lines[index])])
            index += 1

        column_count = len(raw_rows[0])
        if column_count == 0 or any(len(row) != column_count for row in raw_rows):
            raise ValueError(f"Ragged pipe table beginning at line {start + 1}")

        separator_positions = [
            row_index for row_index, row in enumerate(raw_rows) if _is_separator_row(row)
        ]
        if separator_positions not in ([], [1]):
            raise ValueError(
                f"Table separator must occur exactly after the first row at line {start + 1}"
            )

        has_header = separator_positions == [1]
        rows = raw_rows[:1] + raw_rows[2:] if has_header else raw_rows
        if not rows:
            raise ValueError(f"Pipe table has no content rows at line {start + 1}")
        tables.append(
            PipeTable(
                start_line=start,
                end_line=index,
                rows=rows,
                has_header=has_header,
            )
        )

    return tables


def render_pipe_table(table: PipeTable) -> str:
    """Render a parsed table in one deterministic pipe-Markdown form."""
    escaped_rows = [
        [cell.replace("\\", "\\\\").replace("|", "\\|") for cell in row]
        for row in table.rows
    ]
    lines = ["| " + " | ".join(row) + " |" for row in escaped_rows]
    if table.has_header:
        lines.insert(1, "| " + " | ".join(["---"] * table.column_count) + " |")
    return "\n".join(lines)


def _has_formatter_index(table: PipeTable) -> bool:
    if not table.has_header:
        return False
    return all(row and row[0] == str(row_index) for row_index, row in enumerate(table.rows))


def _without_index(table: PipeTable) -> PipeTable:
    rows = [row[1:] for row in table.rows]
    if not rows[0]:
        raise ValueError("Formatter index column cannot be the table's only column")
    return PipeTable(
        start_line=table.start_line,
        end_line=table.end_line,
        rows=rows,
        has_header=table.has_header,
    )


def _expand_merged_comments(table: PipeTable) -> PipeTable:
    expanded: list[list[str]] = []
    for row in table.rows:
        expanded_row: list[str] = []
        for cell in row:
            merged = _MERGED_RE.fullmatch(cell)
            if not merged:
                expanded_row.append(cell)
                continue
            source_row = int(merged.group(1))
            source_col = int(merged.group(2))
            if source_row >= len(table.rows) or source_col >= table.column_count:
                raise ValueError(f"Merged-cell reference is outside table: {cell}")
            source = table.rows[source_row][source_col]
            if _MERGED_RE.fullmatch(source):
                raise ValueError(f"Merged-cell reference must point to an origin cell: {cell}")
            expanded_row.append(source)
        expanded.append(expanded_row)
    return PipeTable(
        start_line=table.start_line,
        end_line=table.end_line,
        rows=expanded,
        has_header=table.has_header,
    )


def _normalize_non_table_line(line: str) -> str:
    stripped = line.strip()
    if not stripped:
        return ""
    heading = _HEADING_RE.fullmatch(stripped)
    if heading:
        return f"{heading.group(1)} {normalize_inline_text(heading.group(2))}"
    list_item = _LIST_RE.fullmatch(line)
    if list_item:
        indent, marker, body = list_item.groups()
        return f"{indent}{marker} {normalize_inline_text(body)}"
    return normalize_inline_text(_BR_RE.sub(" ", stripped))


def _compact_blank_lines(lines: list[str]) -> str:
    compact: list[str] = []
    for line in lines:
        if line or (compact and compact[-1]):
            compact.append(line)
    while compact and not compact[-1]:
        compact.pop()
    return "\n".join(compact)


def _canonicalize(
    markdown: str,
    table_transform: Callable[[PipeTable, int], PipeTable],
) -> str:
    source = normalize_unicode(markdown).replace("\r\n", "\n").replace("\r", "\n")
    source = _ATTACHMENT_RE.sub("", source)
    if _UNRESOLVED_TABLE_RE.search(source):
        raise ValueError("Unresolved table placeholder in benchmark Markdown")

    lines = source.split("\n")
    tables = parse_pipe_tables(source)
    table_by_start = {table.start_line: (position, table) for position, table in enumerate(tables)}
    output: list[str] = []
    line_index = 0
    while line_index < len(lines):
        found = table_by_start.get(line_index)
        if found is None:
            output.append(_normalize_non_table_line(lines[line_index]))
            line_index += 1
            continue
        position, table = found
        output.extend(render_pipe_table(table_transform(table, position)).splitlines())
        line_index = table.end_line
    return _compact_blank_lines(output)


def canonicalize_ground_truth(markdown: str) -> str:
    """Canonicalize reference Markdown without pred-only artifact removal."""
    return _canonicalize(markdown, lambda table, _: _expand_merged_comments(table))


def canonicalize_pair(pred_markdown: str, gt_markdown: str) -> tuple[str, str]:
    """Canonicalize prediction and GT, using GT only for headerless-table semantics."""
    canonical_gt = canonicalize_ground_truth(gt_markdown)
    gt_tables = parse_pipe_tables(canonical_gt)

    def transform_prediction(table: PipeTable, position: int) -> PipeTable:
        formatter_table = _has_formatter_index(table)
        transformed = _without_index(table) if formatter_table else table
        transformed = _expand_merged_comments(transformed)
        if (
            formatter_table
            and position < len(gt_tables)
            and not gt_tables[position].has_header
        ):
            transformed = transformed.model_copy(update={"has_header": False})
        return transformed

    canonical_pred = _canonicalize(pred_markdown, transform_prediction)
    return canonical_pred, canonical_gt


def _plain_from_canonical(markdown: str) -> str:
    lines = markdown.splitlines()
    tables = parse_pipe_tables(markdown)
    table_by_start = {table.start_line: table for table in tables}
    chunks: list[str] = []
    line_index = 0
    while line_index < len(lines):
        table = table_by_start.get(line_index)
        if table is not None:
            for row in table.rows:
                chunks.extend(
                    normalize_inline_text(html.unescape(_BR_RE.sub(" ", cell)))
                    for cell in row
                    if normalize_inline_text(html.unescape(_BR_RE.sub(" ", cell)))
                )
            line_index = table.end_line
            continue

        line = lines[line_index].strip()
        line_index += 1
        if not line:
            continue
        heading = _HEADING_RE.fullmatch(line)
        if heading:
            line = heading.group(2)
        else:
            list_item = _LIST_RE.fullmatch(line)
            if list_item:
                line = list_item.group(3)
            line = re.sub(r"^>\s*", "", line)
        visible = normalize_inline_text(_BR_RE.sub(" ", line))
        if visible:
            chunks.append(visible)
    return " ".join(chunks)


def markdown_to_plain_text(markdown: str) -> str:
    """Convert canonicalizable Markdown to normalized visible reading-order text."""
    return _plain_from_canonical(canonicalize_ground_truth(markdown))
