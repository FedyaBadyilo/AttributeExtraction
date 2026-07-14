"""Convert dedoc ``Table.cells`` directly to markdown (no HTML round-trip)."""

from __future__ import annotations

from typing import Any

from dedoc.api.schema.table import Table


def _normalize_cell_text(text: str) -> str:
    return " ".join(text.split())


def _merged_ref(row: int, col: int) -> str:
    """Comment marker for a merged cell; hidden in markdown render."""
    return f"<!-- merged r={row} c={col} -->"


def _escape_pipe_cell(text: str) -> str:
    """Escape cell text for benchmark pipe-Markdown (matches canonicalize render)."""
    return text.replace("\\", "\\\\").replace("|", "\\|")


def _cell_dicts_to_markdown(
    rows: list[list[dict[str, Any]]],
    fill_mark: str = "",
    max_cell_text_len: int = 100,
) -> str:
    """Build markdown from row/cell dicts with text/rowspan/colspan/is_empty."""
    if not rows or all(not r for r in rows):
        return ""

    max_cols = max(sum(c["colspan"] for c in row) for row in rows)
    grid: list[list[dict[str, str]]] = [
        [{"type": "unfilled", "value": ""} for _ in range(max_cols)]
        for _ in range(len(rows))
    ]

    for i, row in enumerate(rows):
        col_pos = 0
        for cell in row:
            while col_pos < max_cols and grid[i][col_pos]["type"] != "unfilled":
                col_pos += 1
            if col_pos >= max_cols:
                break
            grid[i][col_pos] = {
                "type": "original_empty" if cell["is_empty"] else "original",
                "value": fill_mark if cell["is_empty"] else cell["text"],
            }
            text = cell["text"] or ""
            use_comment = len(text) > max_cell_text_len and len(text) != 0
            filled_value = (
                _merged_ref(i, col_pos) if use_comment else (text or fill_mark)
            )
            for r in range(i, i + cell["rowspan"]):
                for c in range(col_pos, col_pos + cell["colspan"]):
                    if (r, c) == (i, col_pos):
                        continue
                    if r < len(grid) and c < max_cols:
                        grid[r][c] = {"type": "filled", "value": filled_value}
            col_pos += cell["colspan"]

    def _render_row(cells: list[str]) -> str:
        return "| " + " | ".join(_escape_pipe_cell(cell) for cell in cells) + " |"

    lines: list[str] = []
    if grid:
        headers = ["0"] + [c["value"] for c in grid[0]]
        lines.append(_render_row(headers))
        lines.append(_render_row(["---"] * len(headers)))
        for row_idx, row in enumerate(grid[1:], start=1):
            cells = [str(row_idx)] + [c["value"] or fill_mark for c in row]
            lines.append(_render_row(cells))
    return "\n".join(lines)


def dedoc_table_to_markdown(
    table: Table,
    fill_mark: str = "",
    max_cell_text_len: int = 100,
) -> str:
    """
    Convert a dedoc API ``Table`` to markdown.

    Invisible cells are skipped. Cell text is plain text, so characters like
    ``<`` stay literal and cannot break an HTML parser.
    First column is a 0-based row index so merged-cell references stay
    unambiguous when the table is later split into chunks.
    """
    rows: list[list[dict[str, Any]]] = []
    for row in table.cells:
        out_row: list[dict[str, Any]] = []
        for cell in row:
            if cell.invisible:
                continue
            text = _normalize_cell_text("\n".join(line.text for line in cell.lines))
            out_row.append(
                {
                    "text": text,
                    "rowspan": cell.rowspan,
                    "colspan": cell.colspan,
                    "is_empty": not text,
                }
            )
        rows.append(out_row)
    return _cell_dicts_to_markdown(
        rows, fill_mark=fill_mark, max_cell_text_len=max_cell_text_len
    )
