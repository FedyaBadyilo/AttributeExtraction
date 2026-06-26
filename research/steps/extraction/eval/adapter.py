from __future__ import annotations

from pathlib import Path

from infra.config import get_config_and_env
from infra.research_eval.types import BaseEvalAdapter, EvalResult
from research.datasets.access import (
    load_class_attribute_sets,
    load_examples_manifest,
    load_ground_truth,
)
from research.steps.extraction.eval.evaluator import (
    build_eval_rows,
    build_eval_universe,
    build_ground_truth_index,
    compute_metrics,
    load_predictions_for_universe,
    write_artifacts,
)
from research.steps.extraction.eval.judges import LLMStringJudge
from research.steps.extraction.eval.matching import StringJudge
from research.steps.extraction.eval.models import EvalSummary


def _pipeline_params_from_config() -> dict[str, str]:
    config = get_config_and_env()
    extraction_config = config["EXTRACTION"]
    confidence_config = extraction_config["confidence"]
    llm_model_key = str(extraction_config["llm_model_key"])
    llm_config = config["MODELS"][llm_model_key]
    return {
        "EXTRACTION.llm_model_key": llm_model_key,
        "EXTRACTION.llm_model": str(llm_config["model"]),
        "EXTRACTION.confidence.threshold_value": str(confidence_config["threshold_value"]),
        "EXTRACTION.confidence.threshold_null": str(confidence_config["threshold_null"]),
        "EXTRACTION.confidence.max_second_score": str(confidence_config["max_second_score"]),
    }


class ExtractionEvalAdapter(BaseEvalAdapter):
    target = "nsi-attribute-extraction"

    def __init__(
        self,
        *,
        string_judge: StringJudge | None = None,
        use_default_string_judge: bool = True,
    ) -> None:
        self._string_judge = string_judge
        self._use_default_string_judge = use_default_string_judge

    def _get_string_judge(self) -> StringJudge | None:
        if self._string_judge is not None:
            return self._string_judge
        if not self._use_default_string_judge:
            return None
        self._string_judge = LLMStringJudge()
        return self._string_judge

    def evaluate(self, source: str | Path) -> EvalResult:
        source_dir = Path(source)
        examples = load_examples_manifest()
        universe = build_eval_universe(examples, load_class_attribute_sets())
        gt_index = build_ground_truth_index(load_ground_truth())
        eos_ids = sorted({slot.eos_id for slot in universe})
        predictions_by_eos = load_predictions_for_universe(source_dir, eos_ids)
        string_judge = self._get_string_judge()
        rows = build_eval_rows(
            universe=universe,
            gt_index=gt_index,
            predictions_by_eos=predictions_by_eos,
            string_judge=string_judge,
        )
        metrics = compute_metrics(rows)
        summary = EvalSummary(
            string_judge_enabled=string_judge is not None,
            string_judge_call_count=int(getattr(string_judge, "call_count", 0)),
            source=str(source_dir),
        )
        artifacts = write_artifacts(rows=rows, summary=summary)
        params = _pipeline_params_from_config()
        return EvalResult(metrics=metrics, params=params, artifacts=artifacts)
