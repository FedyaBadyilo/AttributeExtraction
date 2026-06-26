from __future__ import annotations

import re
from typing import Any

_PLACEHOLDER_VALUES = frozenset({
    "-",
    "—",
    "–",
    "-‡-",
    "n/a",
    "na",
    "null",
    "none",
    "нет",
    "н/д",
    "н\\д",
})


def is_empty_ground_truth_value(value: object) -> bool:
    if value is None:
        return True
    text = str(value).strip()
    if not text:
        return True
    normalized = re.sub(r"\s+", "", text).lower()
    return normalized in _PLACEHOLDER_VALUES


def normalize_ground_truth_row(row: dict[str, Any]) -> dict[str, Any]:
    normalized = dict(row)
    if is_empty_ground_truth_value(normalized.get("value")):
        normalized["value"] = None
    return normalized
