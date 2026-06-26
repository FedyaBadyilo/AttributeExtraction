from __future__ import annotations

from research.steps.attribute_grouping.domain.models import AttrType
from research.steps.extraction.eval.matching import (
    confidence_label,
    label_for_case,
    match_values,
)
from research.steps.extraction.eval.models import StringJudgeCase


class FakeJudge:
    def __init__(self, result: bool) -> None:
        self.result = result
        self.call_count = 0

    def __call__(self, case: StringJudgeCase) -> bool:
        self.call_count += 1
        return self.result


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


def test_range_match_parses_gt_delimiter() -> None:
    result = match_values(gt_value="00‡300", pred_value=[0, 300], attr_type=AttrType.RANGE)

    assert result.is_match
    assert result.match_method == "range_exact"


def test_enum_list_match_ignores_order() -> None:
    result = match_values(
        gt_value=["под золотник", "на золотник"],
        pred_value=["на золотник", "под золотник"],
        attr_type=AttrType.ENUM_LIST,
    )

    assert result.is_match


def test_string_judge_used_for_complex_string() -> None:
    judge = FakeJudge(result=True)
    case = StringJudgeCase(
        attr_id="a1",
        attr_name="Attr",
        gt_value="Общество с ограниченной ответственностью Ромашка",
        pred_value="ООО Ромашка",
    )

    result = match_values(
        gt_value=case.gt_value,
        pred_value=case.pred_value,
        attr_type=AttrType.STRING,
        judge_case=case,
        string_judge=judge,
    )

    assert result.is_match
    assert result.string_judge_used
    assert judge.call_count == 1
