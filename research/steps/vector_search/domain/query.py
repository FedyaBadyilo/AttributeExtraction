"""Retrieval query construction from catalog attributes."""

from __future__ import annotations

from research.steps.attribute_grouping.domain.models import ClassAttribute


def build_attribute_retrieval_query(attr: ClassAttribute) -> str | None:
    """Build one compact query string for dense + BM25 search."""
    name = attr.attr_name.strip()
    if not name:
        return None
    return name
