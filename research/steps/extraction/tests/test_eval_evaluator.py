from __future__ import annotations

import json
from pathlib import Path

import pytest

from research.steps.extraction.eval.adapter import ExtractionEvalAdapter
from research.steps.extraction.eval.evaluator import (
    build_eval_rows,
    build_eval_universe,
    build_ground_truth_index,
    compute_metrics,
    load_predictions_for_universe,
)


def _raw_attr(attr_id: str, attr_name: str, attr_type: str = "Строка") -> dict:
    return {
        "attr_id": attr_id,
        "attr_name": attr_name,
        "descr": None,
        "attr_type": attr_type,
        "for_extraction": True,
        "units": None,
        "allowed_values": None,
    }


def _write_extraction(path: Path, rows: list[dict]) -> None:
    path.write_text(json.dumps({"extractions": rows}, ensure_ascii=False), encoding="utf-8")


def test_compute_metrics_priority_and_values() -> None:
    universe = build_eval_universe(
        [{"eos_id": 1, "class_code": "c1"}],
        {"c1": [_raw_attr("a1", "A1"), _raw_attr("a2", "A2"), _raw_attr("a3", "A3")]},
    )
    gt = build_ground_truth_index([
        {"gid": 1, "attr_id": "a1", "attr_name": "A1", "value": "x"},
        {"gid": 1, "attr_id": "a2", "attr_name": "A2", "value": None},
        {"gid": 1, "attr_id": "a3", "attr_name": "A3", "value": "z"},
    ])
    predictions = {
        1: {
            "a1": _prediction("a1", "x", high_confidence=True),
            "a2": _prediction("a2", "hallucinated", high_confidence=False),
            "a3": _prediction("a3", None, high_confidence=None, error=True),
        }
    }

    rows = build_eval_rows(
        universe=universe,
        gt_index=gt,
        predictions_by_eos=predictions,
        string_judge=None,
    )
    metrics = compute_metrics(rows)

    assert list(metrics) == [
        "accuracy",
        "count",
        "errors",
        "hc_rate",
        "lc_rate",
        "hc_accuracy",
        "lc_accuracy",
        "tp_rate",
        "tn_rate",
        "fp1_rate",
        "fp2_rate",
        "fn_rate",
        "tp_count",
        "tn_count",
        "fp1_count",
        "fp2_count",
        "fn_count",
    ]
    assert metrics["accuracy"] == pytest.approx(1 / 3)
    assert metrics["count"] == 3
    assert metrics["errors"] == 1
    assert metrics["hc_accuracy"] == 1
    assert metrics["lc_accuracy"] == 0
    assert metrics["tp_count"] == 1
    assert metrics["fp1_count"] == 1
    assert metrics["fn_count"] == 1


def _prediction(
    attr_id: str,
    value: object,
    *,
    high_confidence: bool | None,
    error: bool = False,
) -> object:
    from research.steps.extraction.eval.models import PredictionSlot

    return PredictionSlot(
        eos_id=1,
        attr_id=attr_id,
        value=value,
        high_confidence=high_confidence,
        error=error,
    )


def test_missing_gt_row_fails_fast() -> None:
    universe = build_eval_universe(
        [{"eos_id": 1, "class_code": "c1"}],
        {"c1": [_raw_attr("a1", "A1")]},
    )

    with pytest.raises(ValueError, match="Missing GT row"):
        build_eval_rows(
            universe=universe,
            gt_index={},
            predictions_by_eos={1: {"a1": _prediction("a1", None, high_confidence=False)}},
            string_judge=None,
        )


def test_duplicate_prediction_fails_fast(tmp_path: Path) -> None:
    _write_extraction(
        tmp_path / "1_extraction.json",
        [
            {"attribute_id": "a1", "value": "x"},
            {"attribute_id": "a1", "value": "y"},
        ],
    )

    with pytest.raises(ValueError, match="Duplicate prediction"):
        load_predictions_for_universe(tmp_path, [1])


def test_adapter_smoke_without_default_llm(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    source = tmp_path / "output"
    source.mkdir()
    _write_extraction(source / "1_extraction.json", [{"attribute_id": "a1", "value": "x"}])

    monkeypatch.setattr(
        "research.steps.extraction.eval.adapter.load_examples_manifest",
        lambda: [{"eos_id": 1, "class_code": "c1"}],
    )
    monkeypatch.setattr(
        "research.steps.extraction.eval.adapter.load_class_attribute_sets",
        lambda: {"c1": [_raw_attr("a1", "A1")]},
    )
    monkeypatch.setattr(
        "research.steps.extraction.eval.adapter.load_ground_truth",
        lambda: [{"gid": 1, "attr_id": "a1", "attr_name": "A1", "value": "x"}],
    )
    monkeypatch.setattr(
        "research.steps.extraction.eval.adapter.get_config_and_env",
        lambda: {
            "EXTRACTION": {
                "llm_model_key": "base_llm",
                "confidence": {
                    "threshold_value": 1.0,
                    "threshold_null": 0.5,
                    "max_second_score": 0.5,
                },
            },
            "MODELS": {"base_llm": {"model": "test-model"}},
        },
    )

    result = ExtractionEvalAdapter(use_default_string_judge=False).evaluate(source)

    assert result.metrics["accuracy"] == 1
    assert result.metrics["count"] == 1
    assert result.params == {
        "EXTRACTION.llm_model_key": "base_llm",
        "EXTRACTION.llm_model": "test-model",
        "EXTRACTION.confidence.threshold_value": "1.0",
        "EXTRACTION.confidence.threshold_null": "0.5",
        "EXTRACTION.confidence.max_second_score": "0.5",
    }
    assert "rows.jsonl" in result.artifacts
    assert "summary.json" in result.artifacts
