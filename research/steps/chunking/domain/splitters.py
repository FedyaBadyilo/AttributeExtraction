"""Splitters for structure and table chunks.

Both use token count via embedder tokenize API: structure by separators, tables by rows
(header repeated in each part).
"""

import re
from collections.abc import Callable

import httpx
from langchain_text_splitters import RecursiveCharacterTextSplitter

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

_TABLE_SEP_PATTERN = re.compile(r"^\|[\s\-|]+\|$")


def make_token_count_fn(
    tokenize_url: str,
    model: str,
    *,
    add_special_tokens: bool = True,
    timeout: float = 30.0,
    verify_ssl: bool = False,
) -> Callable[[str], int]:
    """Build a token-count function that calls POST /tokenize (embedder API)."""

    def _count(text: str) -> int:
        if not text.strip():
            return 0
        with httpx.Client(verify=verify_ssl, timeout=timeout) as client:
            response = client.post(
                tokenize_url,
                json={
                    "prompt": text,
                    "model": model,
                    "add_special_tokens": add_special_tokens,
                },
            )
            response.raise_for_status()
            data = response.json()
            return int(data["count"])

    cache: dict[str, int] = {}

    def cached_count(text: str) -> int:
        if text not in cache:
            cache[text] = _count(text)
        return cache[text]

    return cached_count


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


def split_table_markdown(
    md: str,
    max_tokens: int,
    length_function: Callable[[str], int],
) -> list[str]:
    """Split markdown table by data rows; header block is repeated in each part."""
    lines = md.split("\n")
    sep_index = None
    for i, line in enumerate(lines):
        if _TABLE_SEP_PATTERN.match(line):
            sep_index = i
            break
    if sep_index is None:
        return [md]

    header_lines = lines[: sep_index + 1]
    data_lines = lines[sep_index + 1 :]
    header_block = "\n".join(header_lines)

    if length_function(md) <= max_tokens:
        return [md]

    parts: list[str] = []
    start = 0
    while start < len(data_lines):
        end = start
        part_lines: list[str] = []
        while end < len(data_lines):
            candidate = data_lines[start : end + 1]
            part_text = header_block + "\n" + "\n".join(candidate)
            if length_function(part_text) <= max_tokens:
                part_lines = candidate
                end += 1
            else:
                break
        if not part_lines:
            part_lines = [data_lines[start]]
            end = start + 1
        part = header_block + "\n" + "\n".join(part_lines)
        parts.append(part)
        start = end
    return parts
