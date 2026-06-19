"""
Dedoc HTML table -> Markdown. Preprocess removes display:none cells and auto header.
Logic adapted from html_transfer_md (MIT). Use only for dedoc table2html output.
"""

import re
from typing import Any

from bs4 import BeautifulSoup


def preprocess_dedoc_table_html(html: str) -> str:
    """
    Remove dedoc-specific markup:
    - Cells with style="display: none"
    - Auto header <h4> table N:</h4>
    Use only for HTML produced by dedoc api_utils.table2html.
    """
    soup = BeautifulSoup(html, "html.parser")
    for h4 in soup.find_all("h4"):
        if re.match(r"^\s*table\s+\d+", h4.get_text(strip=True), re.IGNORECASE):
            h4.decompose()
    for tag in soup.find_all(["td", "th"]):
        style = tag.get("style") or ""
        if "display" in style and "none" in style:
            tag.decompose()
    return str(soup)


def _is_hidden_cell(cell: Any) -> bool:
    style = cell.get("style") or ""
    return "display" in style and "none" in style.lower()


def _cell_text(cell: Any) -> str:
    return " ".join(cell.get_text(" ", strip=True).split())


def _merged_ref(row: int, col: int) -> str:
    """HTML comment for merged cell: same content as cell at (row, col). Hidden in markdown render."""
    return f"<!-- merged r={row} c={col} -->"


def single_table_to_markdown(
    table: Any,
    fill_mark: str = "",
    max_cell_text_len: int = 100,
) -> str:
    """
    Convert one <table> tag (BeautifulSoup) to markdown.
    Skips cells with style="display: none". Preserves spaces in cell text.
    First column is a 0-based row index (header row = 0) so that merged-cell
    references stay unambiguous even when the table is split into chunks.
    Merged cells (colspan/rowspan): the first cell always gets the text. For the rest:
    - If text length > max_cell_text_len and != 0: use <!-- merged r=ROW c=COL --> (hidden in display).
    - Otherwise: duplicate the cell text in each merged cell.
    """
    if not table:
        return ""

    rows: list[list[dict[str, Any]]] = []
    for tr in table.find_all("tr"):
        row: list[dict[str, Any]] = []
        for cell in tr.find_all(["th", "td"]):
            if _is_hidden_cell(cell):
                continue
            text = _cell_text(cell)
            rowspan = int(cell.get("rowspan", 1))
            colspan = int(cell.get("colspan", 1))
            row.append({
                "text": text,
                "rowspan": rowspan,
                "colspan": colspan,
                "is_empty": not text and not cell.find(True),
            })
        rows.append(row)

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

    lines: list[str] = []
    if grid:
        headers = ["0"] + [c["value"] for c in grid[0]]
        lines.append("| " + " | ".join(headers) + " |")
        lines.append("| " + " | ".join(["---"] * len(headers)) + " |")
        for row_idx, row in enumerate(grid[1:], start=1):
            cells = [str(row_idx)] + [c["value"] or fill_mark for c in row]
            lines.append("| " + " | ".join(cells) + " |")
    return "\n".join(lines)
