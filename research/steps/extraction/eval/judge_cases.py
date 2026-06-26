from __future__ import annotations

from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor
from typing import TypeVar

from research.steps.extraction.eval.matching import needs_string_judge
from research.steps.extraction.eval.models import (
    EvalAttribute,
    GroundTruthSlot,
    PredictionSlot,
    SlotKey,
    StringJudgeCase,
    UnitJudgeCase,
)

StringJudge = Callable[[StringJudgeCase], bool]
UnitJudge = Callable[[UnitJudgeCase], bool]
_JudgeCaseT = TypeVar("_JudgeCaseT")


def _slot_key(eos_id: int, attr_id: str) -> SlotKey:
    return eos_id, attr_id


def collect_string_judge_cases(
    *,
    universe: list[EvalAttribute],
    gt_index: dict[SlotKey, GroundTruthSlot],
    predictions_by_eos: dict[int, dict[str, PredictionSlot]],
) -> list[StringJudgeCase]:
    cases: list[StringJudgeCase] = []
    for slot in universe:
        key = _slot_key(slot.eos_id, slot.attr_id)
        gt = gt_index[key]
        pred = predictions_by_eos[slot.eos_id][slot.attr_id]
        if not needs_string_judge(
            gt_value=gt.value,
            pred_value=pred.value,
            attr_type=slot.attr_type,
        ):
            continue
        cases.append(
            StringJudgeCase(
                eos_id=slot.eos_id,
                attr_id=slot.attr_id,
                attr_name=slot.attr_name,
                gt_value=str(gt.value),
                pred_value=str(pred.value),
                raw_quote=pred.raw_quote,
            )
        )
    return cases


def collect_unit_judge_cases(
    *,
    universe: list[EvalAttribute],
    gt_index: dict[SlotKey, GroundTruthSlot],
    predictions_by_eos: dict[int, dict[str, PredictionSlot]],
    string_verdicts: dict[SlotKey, bool],
) -> list[UnitJudgeCase]:
    _ = (universe, gt_index, predictions_by_eos, string_verdicts)
    return []


def _resolve_judge_cases(
    cases: list[_JudgeCaseT],
    judge: Callable[[_JudgeCaseT], bool],
    *,
    max_workers: int,
    key_fn: Callable[[_JudgeCaseT], SlotKey],
) -> dict[SlotKey, bool]:
    if not cases:
        return {}

    def _run_one(case: _JudgeCaseT) -> tuple[SlotKey, bool]:
        return key_fn(case), judge(case)

    with ThreadPoolExecutor(max_workers=max_workers) as executor:
        pairs = list(executor.map(_run_one, cases))
    return dict(pairs)


def resolve_string_judges(
    cases: list[StringJudgeCase],
    judge: StringJudge,
    *,
    max_workers: int,
) -> dict[SlotKey, bool]:
    return _resolve_judge_cases(
        cases,
        judge,
        max_workers=max_workers,
        key_fn=lambda case: _slot_key(case.eos_id, case.attr_id),
    )


def resolve_unit_judges(
    cases: list[UnitJudgeCase],
    judge: UnitJudge,
    *,
    max_workers: int,
) -> dict[SlotKey, bool]:
    return _resolve_judge_cases(
        cases,
        judge,
        max_workers=max_workers,
        key_fn=lambda case: _slot_key(case.eos_id, case.attr_id),
    )
