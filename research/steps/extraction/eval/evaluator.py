from __future__ import annotations

import json
import tempfile
from collections import Counter, OrderedDict
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from typing import Any, TypeVar

from research.steps.attribute_grouping.domain.models import ClassAttribute
from research.steps.extraction.domain.models import ExtractedAttributesDocument
from research.steps.extraction.eval.matching import (
    confidence_label,
    label_for_case,
    match_values,
    needs_string_judge,
)
from research.steps.extraction.eval.models import (
    EvalAttribute,
    EvalRow,
    EvalSummary,
    GroundTruthSlot,
    PredictionSlot,
    SlotKey,
    StringJudgeCase,
    UnitJudgeCase,
)

StringJudge = Callable[[StringJudgeCase], bool]
UnitJudge = Callable[[UnitJudgeCase], bool]

_JudgeCaseT = TypeVar("_JudgeCaseT")

_CLASS_ATTR_FIELDS = frozenset(ClassAttribute.model_fields)
_CORRECT_LABELS = frozenset({"TP", "TN"})


def _to_class_attribute(raw: dict[str, Any]) -> ClassAttribute:
    return ClassAttribute.model_validate({k: raw[k] for k in _CLASS_ATTR_FIELDS})


def _extractable_attrs_by_class(raw_sets: dict[str, list[dict[str, Any]]]) -> dict[str, dict[str, ClassAttribute]]:
    by_class: dict[str, dict[str, ClassAttribute]] = {}
    for class_code, raw_attrs in raw_sets.items():
        attrs = {}
        for raw in raw_attrs:
            attr = _to_class_attribute(raw)
            if attr.for_extraction:
                attrs[attr.attr_id] = attr
        by_class[class_code] = attrs
    return by_class


def build_eval_universe(
    examples: list[dict[str, Any]],
    raw_class_attribute_sets: dict[str, list[dict[str, Any]]],
) -> list[EvalAttribute]:
    attrs_by_class = _extractable_attrs_by_class(raw_class_attribute_sets)
    universe: list[EvalAttribute] = []
    for example in examples:
        eos_id = int(example["eos_id"])
        class_code = str(example["class_code"])
        if class_code not in attrs_by_class:
            raise ValueError(f"class_code {class_code!r} not found in class_attribute_sets")
        for attr in attrs_by_class[class_code].values():
            universe.append(
                EvalAttribute(
                    eos_id=eos_id,
                    class_code=class_code,
                    attr_id=attr.attr_id,
                    attr_name=attr.attr_name,
                    attr_type=attr.attr_type,
                )
            )
    return universe


def build_ground_truth_index(rows: list[dict[str, Any]]) -> dict[tuple[int, str], GroundTruthSlot]:
    index: dict[tuple[int, str], GroundTruthSlot] = {}
    for row in rows:
        eos_id = int(row["gid"])
        attr_id = str(row["attr_id"])
        key = (eos_id, attr_id)
        if key in index:
            raise ValueError(f"Duplicate GT row for eos_id={eos_id}, attr_id={attr_id}")
        index[key] = GroundTruthSlot(
            eos_id=eos_id,
            attr_id=attr_id,
            attr_name=str(row["attr_name"]),
            value=row.get("value"),
        )
    return index


def load_prediction_document(path: Path, eos_id: int) -> dict[str, PredictionSlot]:
    document = ExtractedAttributesDocument.model_validate_json(path.read_text(encoding="utf-8"))
    by_attr: dict[str, PredictionSlot] = {}
    for item in document.extractions:
        attr_id = item.attribute_id
        if attr_id in by_attr:
            raise ValueError(f"Duplicate prediction for eos_id={eos_id}, attr_id={attr_id}")
        by_attr[attr_id] = PredictionSlot(
            eos_id=eos_id,
            attr_id=attr_id,
            value=None if item.error else item.value,
            unit=item.unit,
            raw_quote=item.raw_quote,
            source_section_id=item.source_section_id,
            top_rerank_section_id=item.top_rerank_section_id,
            rerank_score=item.rerank_score,
            high_confidence=item.high_confidence,
            error=item.error,
        )
    return by_attr


def load_predictions_for_universe(source_dir: Path, eos_ids: list[int]) -> dict[int, dict[str, PredictionSlot]]:
    if not source_dir.is_dir():
        raise NotADirectoryError(f"Extraction eval source must be a directory: {source_dir}")
    predictions: dict[int, dict[str, PredictionSlot]] = {}
    for eos_id in eos_ids:
        path = source_dir / f"{eos_id}_extraction.json"
        if not path.is_file():
            raise FileNotFoundError(f"Missing extraction output: {path}")
        predictions[eos_id] = load_prediction_document(path, eos_id)
    return predictions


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


def build_eval_rows(
    *,
    universe: list[EvalAttribute],
    gt_index: dict[SlotKey, GroundTruthSlot],
    predictions_by_eos: dict[int, dict[str, PredictionSlot]],
    string_verdicts: dict[SlotKey, bool] | None = None,
) -> list[EvalRow]:
    rows: list[EvalRow] = []
    string_verdicts = string_verdicts or {}
    for slot in universe:
        key = _slot_key(slot.eos_id, slot.attr_id)
        if key not in gt_index:
            raise ValueError(
                f"Missing GT row for for_extraction slot eos_id={slot.eos_id}, "
                f"attr_id={slot.attr_id}"
            )
        predictions = predictions_by_eos[slot.eos_id]
        if slot.attr_id not in predictions:
            raise ValueError(
                f"Missing prediction for eos_id={slot.eos_id}, attr_id={slot.attr_id}"
            )

        gt = gt_index[key]
        pred = predictions[slot.attr_id]
        string_judge_verdict = string_verdicts.get(key)
        match = match_values(
            gt_value=gt.value,
            pred_value=pred.value,
            attr_type=slot.attr_type,
            string_judge_verdict=string_judge_verdict,
        )
        base_label = label_for_case(gt.value, pred.value, match.is_match)
        conf_label = confidence_label(pred.high_confidence)
        rows.append(
            EvalRow(
                eos_id=slot.eos_id,
                class_code=slot.class_code,
                attr_id=slot.attr_id,
                attr_name=slot.attr_name,
                attr_type=slot.attr_type,
                gt_value=gt.value,
                pred_value=pred.value,
                pred_unit=pred.unit,
                raw_quote=pred.raw_quote,
                source_section_id=pred.source_section_id,
                top_rerank_section_id=pred.top_rerank_section_id,
                rerank_score=pred.rerank_score,
                high_confidence=pred.high_confidence,
                extraction_error=pred.error,
                value_match=match.value_match,
                unit_match=match.unit_match,
                is_match=match.is_match,
                match_method=match.match_method,
                string_judge_used=match.string_judge_used,
                base_label=base_label,
                confidence_label=conf_label,
            )
        )
    return rows


_METRIC_RATE_DECIMALS = 4


def _safe_rate(numerator: int, denominator: int) -> float:
    if denominator == 0:
        return 0.0
    return round(numerator / denominator, _METRIC_RATE_DECIMALS)


def compute_metrics(rows: list[EvalRow]) -> dict[str, float]:
    count = len(rows)
    labels = Counter(row.base_label for row in rows)
    confidence = Counter(row.confidence_label for row in rows)
    errors = sum(1 for row in rows if row.extraction_error)
    correct = labels["TP"] + labels["TN"]
    hc_rows = [row for row in rows if row.confidence_label == "HC"]
    lc_rows = [row for row in rows if row.confidence_label == "LC"]
    hc_correct = sum(1 for row in hc_rows if row.base_label in _CORRECT_LABELS)
    lc_correct = sum(1 for row in lc_rows if row.base_label in _CORRECT_LABELS)

    metrics: "OrderedDict[str, float]" = OrderedDict()
    metrics["accuracy"] = _safe_rate(correct, count)
    metrics["count"] = float(count)
    metrics["errors"] = float(errors)
    metrics["hc_rate"] = _safe_rate(confidence["HC"], count)
    metrics["lc_rate"] = _safe_rate(confidence["LC"], count)
    metrics["hc_accuracy"] = _safe_rate(hc_correct, len(hc_rows))
    metrics["lc_accuracy"] = _safe_rate(lc_correct, len(lc_rows))
    metrics["tp_rate"] = _safe_rate(labels["TP"], count)
    metrics["tn_rate"] = _safe_rate(labels["TN"], count)
    metrics["fp1_rate"] = _safe_rate(labels["FP_1"], count)
    metrics["fp2_rate"] = _safe_rate(labels["FP_2"], count)
    metrics["fn_rate"] = _safe_rate(labels["FN"], count)
    metrics["tp_count"] = float(labels["TP"])
    metrics["tn_count"] = float(labels["TN"])
    metrics["fp1_count"] = float(labels["FP_1"])
    metrics["fp2_count"] = float(labels["FP_2"])
    metrics["fn_count"] = float(labels["FN"])
    return dict(metrics)


def _dump_json(path: Path, payload: Any) -> None:
    path.write_text(
        json.dumps(payload, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )


def _dump_jsonl(path: Path, rows: list[dict[str, Any]]) -> None:
    path.write_text(
        "\n".join(json.dumps(row, ensure_ascii=False) for row in rows) + "\n",
        encoding="utf-8",
    )


def _error_row(row: EvalRow) -> dict[str, Any]:
    return {
        "eos_id": row.eos_id,
        "attr_id": row.attr_id,
        "attr_name": row.attr_name,
        "attr_type": row.attr_type.value,
        "gt_value": row.gt_value,
        "pred_value": row.pred_value,
        "base_label": row.base_label,
        "confidence_label": row.confidence_label,
        "raw_quote": row.raw_quote,
        "match_method": row.match_method,
    }


def write_artifacts(
    *,
    rows: list[EvalRow],
    summary: EvalSummary,
) -> dict[str, Path]:
    artifact_dir = Path(tempfile.mkdtemp(prefix="extraction-eval-"))
    rows_path = artifact_dir / "rows.jsonl"
    summary_path = artifact_dir / "summary.json"
    _dump_jsonl(rows_path, [row.model_dump(mode="json") for row in rows])
    _dump_json(summary_path, summary.model_dump(mode="json"))

    artifacts = {
        "summary.json": summary_path,
        "rows.jsonl": rows_path,
    }
    error_groups = {
        "errors/fp_1.json": [row for row in rows if row.base_label == "FP_1"],
        "errors/fp_2.json": [row for row in rows if row.base_label == "FP_2"],
        "errors/fn.json": [row for row in rows if row.base_label == "FN"],
        "errors/technical.json": [row for row in rows if row.extraction_error],
    }
    for key, group_rows in error_groups.items():
        path = artifact_dir / Path(key).name
        _dump_json(path, [_error_row(row) for row in group_rows])
        artifacts[key] = path
    return artifacts
