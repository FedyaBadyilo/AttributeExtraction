from __future__ import annotations

import math
import re
from typing import Any

from research.steps.attribute_grouping.domain.models import AttrType
from research.steps.extraction.eval.models import (
    BaseLabel,
    ConfidenceLabel,
    MatchResult,
)

_WS_RE = re.compile(r"\s+")
_RANGE_SEPARATOR = "‡"


def confidence_label(high_confidence: bool | None) -> ConfidenceLabel:
    return "HC" if high_confidence is True else "LC"


def label_for_case(gt_value: Any, pred_value: Any, is_match: bool) -> BaseLabel:
    if gt_value is None and pred_value is None:
        return "TN"
    if gt_value is None and pred_value is not None:
        return "FP_1"
    if gt_value is not None and pred_value is None:
        return "FN"
    return "TP" if is_match else "FP_2"


def _edit_distance(left: str, right: str) -> int:
    if left == right:
        return 0
    if not left:
        return len(right)
    if not right:
        return len(left)

    previous = list(range(len(right) + 1))
    for i, left_char in enumerate(left, start=1):
        current = [i]
        for j, right_char in enumerate(right, start=1):
            insert_cost = current[j - 1] + 1
            delete_cost = previous[j] + 1
            replace_cost = previous[j - 1] + (left_char != right_char)
            current.append(min(insert_cost, delete_cost, replace_cost))
        previous = current
    return previous[-1]


def _normalize_string(value: str) -> str:
    return _WS_RE.sub(" ", value.replace("\u00a0", " ")).strip()


def needs_string_judge(*, gt_value: Any, pred_value: Any, attr_type: AttrType) -> bool:
    if gt_value is None or pred_value is None:
        return False
    if attr_type in (
        AttrType.NUMBER,
        AttrType.RANGE,
        AttrType.ENUM,
        AttrType.ENUM_LIST,
        AttrType.BOOL,
    ):
        return False
    deterministic_match, _ = _matches_string_deterministic(str(gt_value), str(pred_value))
    return not deterministic_match


def _matches_string_deterministic(gt_value: str, pred_value: str) -> tuple[bool, str]:
    gt_text = _normalize_string(gt_value)
    pred_text = _normalize_string(pred_value)
    if gt_text.casefold() == pred_text.casefold():
        return True, "string_casefold_exact"

    distance = _edit_distance(gt_text, pred_text)
    tolerance = max(1, len(gt_text) // 5)
    if distance <= tolerance:
        return True, "string_edit_distance"
    return False, "string_needs_judge"


def _matches_number(gt_value: Any, pred_value: Any) -> bool:
    try:
        gt_number = float(gt_value)
        pred_number = float(pred_value)
    except (TypeError, ValueError):
        return False
    return math.isclose(gt_number, pred_number, rel_tol=0.0, abs_tol=0.0)


def _parse_range(value: Any) -> list[float] | None:
    if isinstance(value, list) and len(value) == 2:
        try:
            return [float(value[0]), float(value[1])]
        except (TypeError, ValueError):
            return None
    if isinstance(value, str) and _RANGE_SEPARATOR in value:
        parts = value.split(_RANGE_SEPARATOR)
        if len(parts) != 2:
            return None
        try:
            return [float(parts[0]), float(parts[1])]
        except ValueError:
            return None
    return None


def _matches_range(gt_value: Any, pred_value: Any) -> bool:
    gt_range = _parse_range(gt_value)
    pred_range = _parse_range(pred_value)
    if gt_range is None or pred_range is None:
        return False
    return (
        math.isclose(gt_range[0], pred_range[0], rel_tol=0.0, abs_tol=0.0)
        and math.isclose(gt_range[1], pred_range[1], rel_tol=0.0, abs_tol=0.0)
    )


def _matches_enum_list(gt_value: Any, pred_value: Any) -> bool:
    if isinstance(gt_value, list):
        gt_items = gt_value
    else:
        gt_items = [gt_value]
    if not isinstance(pred_value, list):
        pred_items = [pred_value]
    else:
        pred_items = pred_value
    return {str(item) for item in gt_items} == {str(item) for item in pred_items}


def match_values(
    *,
    gt_value: Any,
    pred_value: Any,
    attr_type: AttrType,
    string_judge_verdict: bool | None = None,
) -> MatchResult:
    if gt_value is None and pred_value is None:
        return MatchResult(value_match=True, is_match=True, match_method="both_null")
    if gt_value is None or pred_value is None:
        return MatchResult(value_match=False, is_match=False, match_method="one_null")

    if attr_type == AttrType.NUMBER:
        value_match = _matches_number(gt_value, pred_value)
        return MatchResult(
            value_match=value_match,
            is_match=value_match,
            match_method="number_exact",
        )

    if attr_type == AttrType.RANGE:
        value_match = _matches_range(gt_value, pred_value)
        return MatchResult(
            value_match=value_match,
            is_match=value_match,
            match_method="range_exact",
        )

    if attr_type == AttrType.ENUM:
        value_match = str(gt_value) == str(pred_value)
        return MatchResult(
            value_match=value_match,
            is_match=value_match,
            match_method="enum_exact",
        )

    if attr_type == AttrType.ENUM_LIST:
        value_match = _matches_enum_list(gt_value, pred_value)
        return MatchResult(
            value_match=value_match,
            is_match=value_match,
            match_method="enum_list_set",
        )

    if attr_type == AttrType.BOOL:
        value_match = gt_value == pred_value
        return MatchResult(
            value_match=value_match,
            is_match=value_match,
            match_method="bool_exact",
        )

    deterministic_match, method = _matches_string_deterministic(str(gt_value), str(pred_value))
    if deterministic_match:
        return MatchResult(value_match=True, is_match=True, match_method=method)

    if string_judge_verdict is not None:
        return MatchResult(
            value_match=string_judge_verdict,
            is_match=string_judge_verdict,
            match_method="string_llm_judge",
            string_judge_used=True,
        )

    return MatchResult(value_match=False, is_match=False, match_method=method)
