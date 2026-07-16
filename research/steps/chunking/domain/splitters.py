"""Splitters for structure and table chunks.

Token count uses the embedder HuggingFace tokenizer (same model as ``EMBEDDINGS``).
Structure text is split by separators; tables by HTML rows with header repeated in each part.
Oversized rowspan atoms escalate: mid-span row partition, then mid-cell text split.
"""

from __future__ import annotations

import re
from collections.abc import Callable
from dataclasses import dataclass
from functools import lru_cache

from langchain_text_splitters import RecursiveCharacterTextSplitter
from transformers import AutoTokenizer, PreTrainedTokenizerBase

from research.steps.chunking.domain.models import TableSeam

STRUCTURE_SEPARATORS = [
    ".\n\n",
    ";\n\n",
    "\n\n",
    ".\n",
    ";\n",
    "\n",
    ". ",
    "; ",
    " ",
]

_TR_PATTERN = re.compile(r"<tr\b[^>]*>.*?</tr>", re.IGNORECASE | re.DOTALL)
_CELL_OPEN_PATTERN = re.compile(r"<t[dh]\b([^>]*)>", re.IGNORECASE)
_CELL_FULL_PATTERN = re.compile(
    r"(<t[dh]\b[^>]*>)(.*?)(</t[dh]>)",
    re.IGNORECASE | re.DOTALL,
)
_ROWSPAN_ATTR_PATTERN = re.compile(r"""\browspan\s*=\s*(?:["'](\d+)["']|(\d+))""", re.IGNORECASE)


@dataclass(frozen=True)
class TableSplitPart:
    """One table HTML fragment and how it joins to the next fragment."""

    content: str
    seam_to_next: TableSeam | None = None


@lru_cache(maxsize=4)
def _load_tokenizer(model: str) -> PreTrainedTokenizerBase:
    return AutoTokenizer.from_pretrained(model)


def make_token_count_fn(
    model: str,
    *,
    add_special_tokens: bool = True,
) -> Callable[[str], int]:
    """Build a cached token-count function using the embedder HuggingFace tokenizer."""
    tokenizer = _load_tokenizer(model)
    cache: dict[str, int] = {}

    def count_tokens(text: str) -> int:
        if not text.strip():
            return 0
        if text not in cache:
            cache[text] = len(tokenizer.encode(text, add_special_tokens=add_special_tokens))
        return cache[text]

    return count_tokens


def split_structure_text(
    text: str,
    max_tokens: int,
    length_function: Callable[[str], int],
) -> list[str]:
    """Split structure text by separator hierarchy; size measured in tokens."""
    splitter = RecursiveCharacterTextSplitter(
        chunk_size=max_tokens,
        chunk_overlap=0,
        separators=STRUCTURE_SEPARATORS,
        keep_separator="end",
        length_function=length_function,
    )
    return splitter.split_text(text)


def _parse_table_rows(html: str) -> list[str]:
    return _TR_PATTERN.findall(html)


def _row_rowspans(row_html: str) -> list[int]:
    spans: list[int] = []
    for attrs in _CELL_OPEN_PATTERN.findall(row_html):
        match = _ROWSPAN_ATTR_PATTERN.search(attrs)
        if match:
            spans.append(int(match.group(1) or match.group(2)))
        else:
            spans.append(1)
    return spans


def _close_rowspans(rows: list[str], start: int, end: int) -> int:
    """Extend ``end`` until every rowspan starting in ``[start, end]`` is closed."""
    n = len(rows)
    while True:
        required = end
        for i in range(start, end + 1):
            for rowspan in _row_rowspans(rows[i]):
                if rowspan < 1:
                    raise ValueError(f"invalid rowspan={rowspan} in table row {i}")
                required = max(required, i + rowspan - 1)
        if required >= n:
            raise ValueError(
                f"rowspan extends past last table row (row_index={start}, required_end={required}, n_rows={n})"
            )
        if required == end:
            return end
        end = required


def _wrap_table_chunk(header_row: str, data_rows: list[str]) -> str:
    return "<table>" + header_row + "".join(data_rows) + "</table>"


def _raise_split_failed(
    *,
    table_uid: str,
    row_index: int,
    max_tokens: int,
    reason: str,
) -> None:
    uid_part = f"table_uid={table_uid!r}, " if table_uid else ""
    raise ValueError(
        f"table HTML split failed ({reason}; {uid_part}row_index={row_index}, max_tokens={max_tokens})"
    )


def _replace_cell_inner(row_html: str, cell_col: int, new_inner: str) -> str:
    matches = list(_CELL_FULL_PATTERN.finditer(row_html))
    if cell_col < 0 or cell_col >= len(matches):
        raise ValueError(f"cell_col={cell_col} out of range for row with {len(matches)} cells")
    match = matches[cell_col]
    return row_html[: match.start(2)] + new_inner + row_html[match.end(2) :]


def _split_row_mid_cell(
    header_row: str,
    row_html: str,
    max_tokens: int,
    length_function: Callable[[str], int],
    *,
    table_uid: str,
    row_index: int,
) -> list[TableSplitPart]:
    """Split one oversized data row by cutting the longest cell's inner text."""
    cells = list(_CELL_FULL_PATTERN.finditer(row_html))
    if not cells:
        _raise_split_failed(
            table_uid=table_uid,
            row_index=row_index,
            max_tokens=max_tokens,
            reason="oversized row has no cells",
        )
        raise AssertionError("unreachable")

    cell_col = max(range(len(cells)), key=lambda i: length_function(cells[i].group(2)))
    empty_row = _replace_cell_inner(row_html, cell_col, "")
    if length_function(_wrap_table_chunk(header_row, [empty_row])) > max_tokens:
        _raise_split_failed(
            table_uid=table_uid,
            row_index=row_index,
            max_tokens=max_tokens,
            reason="header+row wrapper exceeds max_chunk_tokens",
        )

    inner = cells[cell_col].group(2)

    def wrap_len(frag: str) -> int:
        return length_function(
            _wrap_table_chunk(header_row, [_replace_cell_inner(row_html, cell_col, frag)])
        )

    # Wrap-aware exact slices of ``inner`` (lossless when concatenated).
    fragments: list[str] = []
    start = 0
    n = len(inner)
    while start < n:
        lo, hi = start + 1, n
        best: int | None = None
        while lo <= hi:
            mid = (lo + hi) // 2
            if wrap_len(inner[start:mid]) <= max_tokens:
                best = mid
                lo = mid + 1
            else:
                hi = mid - 1
        if best is None:
            _raise_split_failed(
                table_uid=table_uid,
                row_index=row_index,
                max_tokens=max_tokens,
                reason="mid-cell fragment still exceeds max_chunk_tokens",
            )
            raise AssertionError("unreachable")

        cut = best
        window = inner[start:best]
        for sep in STRUCTURE_SEPARATORS:
            idx = window.rfind(sep)
            if idx == -1:
                continue
            candidate = start + idx + len(sep)
            if candidate > start and wrap_len(inner[start:candidate]) <= max_tokens:
                cut = candidate
                break
        fragments.append(inner[start:cut])
        start = cut

    parts: list[TableSplitPart] = []
    for i, frag in enumerate(fragments):
        content = _wrap_table_chunk(header_row, [_replace_cell_inner(row_html, cell_col, frag)])
        seam = (
            TableSeam(kind="cell", cell_col=cell_col)
            if i < len(fragments) - 1
            else None
        )
        parts.append(TableSplitPart(content=content, seam_to_next=seam))
    return parts


def _split_oversized_atom(
    header_row: str,
    data_rows: list[str],
    start: int,
    atom_end: int,
    max_tokens: int,
    length_function: Callable[[str], int],
    *,
    table_uid: str,
) -> list[TableSplitPart]:
    """Partition an oversized rowspan atom via mid-span, then mid-cell per row if needed."""
    out: list[TableSplitPart] = []
    i = start
    while i <= atom_end:
        one_row = _wrap_table_chunk(header_row, [data_rows[i]])
        if length_function(one_row) > max_tokens:
            out.extend(
                _split_row_mid_cell(
                    header_row,
                    data_rows[i],
                    max_tokens,
                    length_function,
                    table_uid=table_uid,
                    row_index=i + 1,
                )
            )
            i += 1
            continue

        best_j = i
        for j in range(i + 1, atom_end + 1):
            candidate = _wrap_table_chunk(header_row, data_rows[i : j + 1])
            if length_function(candidate) <= max_tokens:
                best_j = j
            else:
                break
        out.append(
            TableSplitPart(
                content=_wrap_table_chunk(header_row, data_rows[i : best_j + 1]),
                seam_to_next=None,
            )
        )
        i = best_j + 1

    for k in range(len(out) - 1):
        if out[k].seam_to_next is None:
            out[k] = TableSplitPart(content=out[k].content, seam_to_next=TableSeam(kind="span"))
    return out


def _fill_missing_row_seams(parts: list[TableSplitPart]) -> list[TableSplitPart]:
    if not parts:
        return parts
    filled: list[TableSplitPart] = []
    for i, part in enumerate(parts):
        if i == len(parts) - 1:
            filled.append(TableSplitPart(content=part.content, seam_to_next=None))
        elif part.seam_to_next is None:
            filled.append(TableSplitPart(content=part.content, seam_to_next=TableSeam(kind="row")))
        else:
            filled.append(part)
    return filled


_SYNTHETIC_HEADER = "<tr></tr>"


def _row_empty_longest_wrap_tokens(
    header_row: str,
    row_html: str,
    length_function: Callable[[str], int],
) -> int:
    cells = list(_CELL_FULL_PATTERN.finditer(row_html))
    if not cells:
        return length_function(_wrap_table_chunk(header_row, [row_html]))
    cell_col = max(range(len(cells)), key=lambda i: length_function(cells[i].group(2)))
    empty_row = _replace_cell_inner(row_html, cell_col, "")
    return length_function(_wrap_table_chunk(header_row, [empty_row]))


def _should_demote_header(
    header_row: str,
    data_rows: list[str],
    max_tokens: int,
    length_function: Callable[[str], int],
) -> bool:
    """True when the repeated header leaves no mid-cell budget for an oversized row."""
    if length_function(_wrap_table_chunk(header_row, [])) > max_tokens:
        return True
    for row_html in data_rows:
        full = length_function(_wrap_table_chunk(header_row, [row_html]))
        if full <= max_tokens:
            continue
        if _row_empty_longest_wrap_tokens(header_row, row_html, length_function) > max_tokens:
            return True
    return False


def split_table_html(
    html: str,
    max_tokens: int,
    length_function: Callable[[str], int],
    *,
    table_uid: str = "",
) -> list[TableSplitPart]:
    """Split HTML table by data rows; header ``<tr>`` is repeated in each part.

    Prefer rowspan-safe row cuts. If a minimal closed atom exceeds ``max_tokens``,
    partition it mid-span (row groups without rowspan close), then mid-cell on any
    single row that still exceeds the budget. Seams describe how adjacent parts join.

    When the first row is too large to use as a repeated header (no mid-cell budget
    left for data), demote all rows to data under a synthetic empty header.
    """
    if length_function(html) <= max_tokens:
        return [TableSplitPart(content=html, seam_to_next=None)]

    rows = _parse_table_rows(html)
    if not rows:
        _raise_split_failed(
            table_uid=table_uid,
            row_index=0,
            max_tokens=max_tokens,
            reason="no table rows",
        )
        raise AssertionError("unreachable")

    if len(rows) == 1:
        return _fill_missing_row_seams(
            _split_row_mid_cell(
                "",
                rows[0],
                max_tokens,
                length_function,
                table_uid=table_uid,
                row_index=0,
            )
        )

    header_row = rows[0]
    data_rows = rows[1:]
    if _should_demote_header(header_row, data_rows, max_tokens, length_function):
        header_row = _SYNTHETIC_HEADER
        data_rows = rows

    n_data = len(data_rows)

    parts: list[TableSplitPart] = []
    start = 0
    while start < n_data:
        best_end: int | None = None
        cursor = start
        while cursor < n_data:
            closed_end = _close_rowspans(data_rows, start, cursor)
            part_text = _wrap_table_chunk(header_row, data_rows[start : closed_end + 1])
            if length_function(part_text) <= max_tokens:
                best_end = closed_end
                cursor = closed_end + 1
            else:
                break

        if best_end is not None:
            parts.append(
                TableSplitPart(
                    content=_wrap_table_chunk(header_row, data_rows[start : best_end + 1]),
                    seam_to_next=None,
                )
            )
            start = best_end + 1
            continue

        atom_end = _close_rowspans(data_rows, start, start)
        parts.extend(
            _split_oversized_atom(
                header_row,
                data_rows,
                start,
                atom_end,
                max_tokens,
                length_function,
                table_uid=table_uid,
            )
        )
        start = atom_end + 1

    return _fill_missing_row_seams(parts)
