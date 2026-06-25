"""Sanitize context text before downstream LLM-facing steps."""

from __future__ import annotations

import re

from research.steps.markdown_formatting.domain.structure.annotations.processors.attach.processor import (
    ATTACH_PLACEHOLDER_TEMPLATE,
)
from research.steps.markdown_formatting.domain.structure.annotations.processors.table.processor import (
    TABLE_PLACEHOLDER_TEMPLATE,
)

_ATTACH_PH_RE = re.compile(
    re.escape(ATTACH_PLACEHOLDER_TEMPLATE).replace(re.escape("{}"), r"[^\s>]+")
)
_TABLE_PH_RE = re.compile(
    re.escape(TABLE_PLACEHOLDER_TEMPLATE).replace(re.escape("{}"), r"[^\s>]+")
)


def remove_attachment_placeholders(content: str) -> str:
    """Remove internal attachment markers from downstream context artifacts."""
    return _ATTACH_PH_RE.sub("", content)


def sanitize_context_for_extraction(content: str) -> str:
    """Remove unresolved internal placeholders before building extraction prompts."""
    content = remove_attachment_placeholders(content)
    return _TABLE_PH_RE.sub("", content)
