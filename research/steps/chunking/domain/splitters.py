"""Splitters for structure and table chunks.

Token count uses the embedder HuggingFace tokenizer (same model as ``EMBEDDINGS``).
Structure text is split by separators; tables by HTML rows with header repeated in each part.
"""

from __future__ import annotations

import re
from collections.abc import Callable
from functools import lru_cache

from langchain_text_splitters import RecursiveCharacterTextSplitter
from transformers import AutoTokenizer, PreTrainedTokenizerBase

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
_ROWSPAN_ATTR_PATTERN = re.compile(r"""\browspan\s*=\s*(?:["'](\d+)["']|(\d+))""", re.IGNORECASE)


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


def _raise_atom_too_large(
    *,
    table_uid: str,
    row_index: int,
    max_tokens: int,
) -> None:
    uid_part = f"table_uid={table_uid!r}, " if table_uid else ""
    raise ValueError(
        f"table HTML rowspan atom exceeds max_chunk_tokens "
        f"({uid_part}row_index={row_index}, max_tokens={max_tokens})"
    )


def split_table_html(
    html: str,
    max_tokens: int,
    length_function: Callable[[str], int],
    *,
    table_uid: str = "",
) -> list[str]:
    """Split HTML table by data rows; header ``<tr>`` is repeated in each part.

    Cuts only at rowspan-safe boundaries (approach A): after greedily taking the
    furthest fitting closed block, never leave an open rowspan across a chunk
    boundary. If the minimal closed atom starting at the next data row does not
    fit in ``max_tokens`` (single oversized row or multi-row rowspan block),
    raise with ``table_uid`` and ``row_index``.
    """
    if length_function(html) <= max_tokens:
        return [html]

    rows = _parse_table_rows(html)
    if len(rows) < 2:
        _raise_atom_too_large(table_uid=table_uid, row_index=0, max_tokens=max_tokens)

    header_row = rows[0]
    data_rows = rows[1:]
    n_data = len(data_rows)

    parts: list[str] = []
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

        if best_end is None:
            _raise_atom_too_large(table_uid=table_uid, row_index=start + 1, max_tokens=max_tokens)

        parts.append(_wrap_table_chunk(header_row, data_rows[start : best_end + 1]))
        start = best_end + 1

    return parts
