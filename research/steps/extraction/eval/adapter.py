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


def _as_param_value(value: object) -> str:
    return str(value)


def _add_param(params: dict[str, str], key: str, value: object) -> None:
    params[key] = _as_param_value(value)


def _add_model_params(
    params: dict[str, str],
    *,
    config: dict,
    section: str,
    key: str,
    registry_name: str,
) -> None:
    registry = config[registry_name]
    model_key = str(config[section][key])
    model_config = registry[model_key]
    prefix = f"{section}.{key}"
    _add_param(params, prefix, model_key)
    _add_param(params, f"{prefix}.model", model_config["model"])


def _add_nested_model_params(
    params: dict[str, str],
    *,
    config: dict,
    section: str,
    subsection: str,
    key: str,
    registry_name: str,
) -> None:
    registry = config[registry_name]
    model_key = str(config[section][subsection][key])
    model_config = registry[model_key]
    prefix = f"{section}.{subsection}.{key}"
    _add_param(params, prefix, model_key)
    _add_param(params, f"{prefix}.model", model_config["model"])


def _pipeline_params_from_config() -> dict[str, str]:
    config = get_config_and_env()
    params: dict[str, str] = {}

    _add_param(params, "ATTRIBUTE_GROUPING.min_group_size", config["ATTRIBUTE_GROUPING"]["min_group_size"])
    _add_param(params, "ATTRIBUTE_GROUPING.max_group_size", config["ATTRIBUTE_GROUPING"]["max_group_size"])
    _add_param(params, "ATTRIBUTE_GROUPING.tight_sim_threshold", config["ATTRIBUTE_GROUPING"]["tight_sim_threshold"])
    _add_param(params, "ATTRIBUTE_GROUPING.max_partition_size", config["ATTRIBUTE_GROUPING"]["max_partition_size"])
    _add_param(params, "ATTRIBUTE_GROUPING.max_concurrent_requests", config["ATTRIBUTE_GROUPING"]["max_concurrent_requests"])
    _add_model_params(
        params,
        config=config,
        section="ATTRIBUTE_GROUPING",
        key="llm_model_key",
        registry_name="MODELS",
    )
    _add_model_params(
        params,
        config=config,
        section="ATTRIBUTE_GROUPING",
        key="embedder_model_key",
        registry_name="EMBEDDINGS",
    )

    _add_param(params, "CHUNKING.max_chunk_tokens", config["CHUNKING"]["max_chunk_tokens"])
    _add_param(params, "CHUNKING.min_chunk_tokens", config["CHUNKING"]["min_chunk_tokens"])
    _add_model_params(
        params,
        config=config,
        section="CHUNKING",
        key="embedder_model_key",
        registry_name="EMBEDDINGS",
    )

    _add_model_params(
        params,
        config=config,
        section="VECTORIZING",
        key="embedder_model_key",
        registry_name="EMBEDDINGS",
    )

    _add_param(params, "RETRIEVAL.embed_batch_size", config["RETRIEVAL"]["embed_batch_size"])
    _add_param(params, "RETRIEVAL.prefetch_limit_dense", config["RETRIEVAL"]["prefetch_limit_dense"])
    _add_param(params, "RETRIEVAL.prefetch_limit_bm25", config["RETRIEVAL"]["prefetch_limit_bm25"])
    _add_param(params, "RETRIEVAL.limit", config["RETRIEVAL"]["limit"])
    _add_model_params(
        params,
        config=config,
        section="RETRIEVAL",
        key="embedder_model_key",
        registry_name="EMBEDDINGS",
    )

    _add_param(params, "MERGE.expansion_char_budget_structure", config["MERGE"]["expansion_char_budget_structure"])
    _add_param(params, "MERGE.expansion_char_budget_table", config["MERGE"]["expansion_char_budget_table"])

    _add_param(params, "RERANKING.rerank.top_k", config["RERANKING"]["rerank"]["top_k"])
    _add_param(params, "RERANKING.rerank.fallback_top_k", config["RERANKING"]["rerank"]["fallback_top_k"])
    _add_param(params, "RERANKING.rerank.max_concurrent_requests", config["RERANKING"]["rerank"]["max_concurrent_requests"])
    _add_nested_model_params(
        params,
        config=config,
        section="RERANKING",
        subsection="rerank",
        key="llm_model_key",
        registry_name="MODELS",
    )
    _add_param(
        params,
        "RERANKING.grouping.merge_chunk_jaccard_min",
        config["RERANKING"]["grouping"]["merge_chunk_jaccard_min"],
    )
    _add_param(
        params,
        "RERANKING.grouping.max_group_size",
        config["RERANKING"]["grouping"]["max_group_size"],
    )

    _add_param(params, "EXTRACTION.max_concurrent_requests", config["EXTRACTION"]["max_concurrent_requests"])
    _add_param(params, "EXTRACTION.confidence.threshold_value", config["EXTRACTION"]["confidence"]["threshold_value"])
    _add_param(params, "EXTRACTION.confidence.threshold_null", config["EXTRACTION"]["confidence"]["threshold_null"])
    _add_param(params, "EXTRACTION.confidence.max_second_score", config["EXTRACTION"]["confidence"]["max_second_score"])
    _add_model_params(
        params,
        config=config,
        section="EXTRACTION",
        key="llm_model_key",
        registry_name="MODELS",
    )
    return params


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

    def _build_eval_rows_with_default_judge(
        self,
        *,
        universe,
        gt_index,
        predictions_by_eos,
    ):
        judge_case_count = count_string_judge_cases(
            universe=universe,
            gt_index=gt_index,
            predictions_by_eos=predictions_by_eos,
        )
        if judge_case_count == 0:
            return build_eval_rows(
                universe=universe,
                gt_index=gt_index,
                predictions_by_eos=predictions_by_eos,
                string_judge=None,
            ), None

        langfuse_handler = get_langfuse_handler()
        with CompletionProgressCallback(
            judge_case_count,
            desc="Eval judge",
            unit="case",
        ) as progress:
            callbacks = [h for h in [langfuse_handler, progress] if h is not None]
            string_judge = LLMStringJudge(callbacks=callbacks)
            return build_eval_rows(
                universe=universe,
                gt_index=gt_index,
                predictions_by_eos=predictions_by_eos,
                string_judge=string_judge,
            ), string_judge

    def evaluate(self, source: str | Path) -> EvalResult:
        source_dir = Path(source)
        examples = load_examples_manifest()
        universe = build_eval_universe(examples, load_class_attribute_sets())
        gt_index = build_ground_truth_index(load_ground_truth())
        eos_ids = sorted({slot.eos_id for slot in universe})
        predictions_by_eos = load_predictions_for_universe(source_dir, eos_ids)

        string_judge: StringJudge | None = self._string_judge
        if string_judge is None and self._use_default_string_judge:
            rows, string_judge = self._build_eval_rows_with_default_judge(
                universe=universe,
                gt_index=gt_index,
                predictions_by_eos=predictions_by_eos,
            )
        else:
            rows = build_eval_rows(
                universe=universe,
                gt_index=gt_index,
                predictions_by_eos=predictions_by_eos,
                string_judge=string_judge,
            )

        metrics = compute_metrics(rows)
        summary = EvalSummary(
            string_judge_enabled=self._use_default_string_judge or self._string_judge is not None,
            string_judge_call_count=int(getattr(string_judge, "call_count", 0)),
            source=str(source_dir),
        )
        artifacts = write_artifacts(rows=rows, summary=summary)
        params = _pipeline_params_from_config()
        return EvalResult(metrics=metrics, params=params, artifacts=artifacts)
