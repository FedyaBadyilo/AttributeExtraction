from __future__ import annotations

import pytest

from research.steps.attribute_grouping.domain.models import AttrType
from research.steps.extraction.eval.matching import (
    confidence_label,
    label_for_case,
    match_values,
)
def test_label_for_case() -> None:
    assert label_for_case(None, None, True) == "TN"
    assert label_for_case(None, "x", False) == "FP_1"
    assert label_for_case("x", None, False) == "FN"
    assert label_for_case("x", "x", True) == "TP"
    assert label_for_case("x", "y", False) == "FP_2"


def test_confidence_label_maps_none_to_lc() -> None:
    assert confidence_label(True) == "HC"
    assert confidence_label(False) == "LC"
    assert confidence_label(None) == "LC"


def test_number_match() -> None:
    result = match_values(gt_value="10", pred_value=10, attr_type=AttrType.NUMBER)

    assert result.is_match
    assert result.match_method == "number_exact"


def test_range_match() -> None:
    result = match_values(gt_value=[0, 300], pred_value=[0, 300], attr_type=AttrType.RANGE)

    assert result.is_match
    assert result.match_method == "range_exact"


def test_number_match_rejects_invalid_gt() -> None:
    with pytest.raises(ValueError):
        match_values(gt_value="not-a-number", pred_value=10, attr_type=AttrType.NUMBER)


def test_enum_list_match_ignores_order() -> None:
    result = match_values(
        gt_value=["под золотник", "на золотник"],
        pred_value=["на золотник", "под золотник"],
        attr_type=AttrType.ENUM_LIST,
    )

    assert result.is_match


def test_string_judge_used_for_complex_string() -> None:
    result = match_values(
        gt_value="Общество с ограниченной ответственностью Ромашка",
        pred_value="ООО Ромашка",
        attr_type=AttrType.STRING,
        string_judge_verdict=True,
    )

    assert result.is_match
    assert result.string_judge_used
    assert result.match_method == "string_llm_judge"
