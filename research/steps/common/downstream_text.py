"""Sanitize context text before downstream LLM-facing steps."""

from __future__ import annotations

import re

from research.steps.markdown_formatting.domain.structure.annotations.processors.attach.processor import (
    ATTACH_PLACEHOLDER_TEMPLATE,
    ATTACH_PREFIX,
    ATTACH_SUFFIX,
)
from research.steps.markdown_formatting.domain.structure.annotations.processors.table.processor import (
    TABLE_PLACEHOLDER_TEMPLATE,
    TABLE_PREFIX,
    TABLE_SUFFIX,
)

ATTACH_BLOCK_TEMPLATE = ATTACH_PREFIX + ATTACH_PLACEHOLDER_TEMPLATE + ATTACH_SUFFIX
TABLE_BLOCK_TEMPLATE = TABLE_PREFIX + TABLE_PLACEHOLDER_TEMPLATE + TABLE_SUFFIX


def _block_re(block_template: str) -> re.Pattern[str]:
    pattern = re.escape(block_template).replace(re.escape("{}"), r"[^\s>]+")
    return re.compile(pattern)


_ATTACH_BLOCK_RE = _block_re(ATTACH_BLOCK_TEMPLATE)
_TABLE_BLOCK_RE = _block_re(TABLE_BLOCK_TEMPLATE)


def remove_attachment_placeholders(content: str) -> str:
    """Remove internal attachment markers from downstream context artifacts."""
    return _ATTACH_BLOCK_RE.sub("", content)


def sanitize_context_for_extraction(content: str) -> str:
    """Remove unresolved internal placeholders before building extraction prompts."""
    content = remove_attachment_placeholders(content)
    return _TABLE_BLOCK_RE.sub("", content)
