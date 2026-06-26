from __future__ import annotations

import re
from typing import Any

_RANGE_SEPARATOR = "‡"
_RANGE_ATTR_TYPE = "Диапазон"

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


def parse_nci_number(text: str) -> float:
    return float(text.strip().replace(",", "."))


def parse_nci_range_value(value: str) -> list[float]:
    parts = value.split(_RANGE_SEPARATOR)
    if len(parts) != 2:
        raise ValueError(f"Invalid NCI range value: {value!r}")
    return [parse_nci_number(parts[0]), parse_nci_number(parts[1])]


def is_empty_ground_truth_value(value: object) -> bool:
    if value is None:
        return True
    text = str(value).strip()
    if not text:
        return True
    normalized = re.sub(r"\s+", "", text).lower()
    return normalized in _PLACEHOLDER_VALUES


def normalize_ground_truth_row(
    row: dict[str, Any],
    *,
    attr_type: str | None = None,
) -> dict[str, Any]:
    normalized = dict(row)
    value = normalized.get("value")
    if is_empty_ground_truth_value(value):
        normalized["value"] = None
        return normalized

    if attr_type == _RANGE_ATTR_TYPE:
        if isinstance(value, list):
            if len(value) != 2:
                raise ValueError(
                    f"Invalid preprocessed range for gid={row.get('gid')}, "
                    f"attr_id={row.get('attr_id')}: {value!r}"
                )
            normalized["value"] = [float(value[0]), float(value[1])]
        elif isinstance(value, str):
            normalized["value"] = parse_nci_range_value(value)
        else:
            raise ValueError(
                f"Unsupported range ground truth value for gid={row.get('gid')}, "
                f"attr_id={row.get('attr_id')}: {value!r}"
            )

    return normalized
