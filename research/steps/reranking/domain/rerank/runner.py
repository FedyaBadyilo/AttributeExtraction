"""
Rerank layer: LLM relevance scoring on merged chunks per attribute.
"""

from __future__ import annotations

import logging
from concurrent.futures import ThreadPoolExecutor
from typing import Any

from langchain_core.messages import HumanMessage, SystemMessage

from infra.llm.callbacks import CompletionProgressCallback
from infra.llm.openai import get_openai_llm
from infra.llm_observability.langfuse import get_langfuse_handler
from research.steps.attribute_grouping.domain.models import ClassAttributeSet
from research.steps.retrieval.domain.models import MergedChunk, RetrievalResult
from research.steps.reranking.domain.models import RerankAttribute, RerankChunk
from research.steps.reranking.domain.rerank.prompts import build_system_prompt, build_user_prompt
from research.steps.reranking.domain.rerank.schemas import (
    build_attribute_rerank_response_model,
    chunk_numbers_to_merged_chunk_ids,
)

logger = logging.getLogger(__name__)


def _merged_chunks_in_prompt_order(
    merged_chunk_ids: list[str],
    merged_chunks_by_id: dict[str, MergedChunk],
) -> list[MergedChunk]:
    """Те же merged chunks и порядок, что уходят в build_user_prompt (пропуск id без записи в индексе)."""
    return [
        merged_chunks_by_id[merged_chunk_id]
        for merged_chunk_id in merged_chunk_ids
        if merged_chunk_id in merged_chunks_by_id
    ]


def _index_merged_chunks_by_id(retrieval_results: list[RetrievalResult]) -> dict[str, MergedChunk]:
    """Словарь merged_chunk_id → MergedChunk по всем атрибутам."""
    merged_chunks_by_id: dict[str, MergedChunk] = {}
    for r in retrieval_results:
        for m in r.merged_chunks:
            merged_chunks_by_id[m.merged_chunk_id] = m
    return merged_chunks_by_id


def rerank_merged_contexts(
    retrieval_results: list[RetrievalResult],
    attr_set: ClassAttributeSet,
    config: dict[str, Any],
    *,
    priority_by_point_id: dict[int, int],
    execution_variant: str | None = None,
) -> list[RerankAttribute]:
    """
    LLM rerank per attribute, truncate to top_k; on failure — pre-rerank order truncated to fallback_top_k.
    Использует из входа retrieval только `attribute_id` и `merged_chunks`.
    Возвращает по одному `RerankAttribute` на атрибут с `RerankChunk` и скорами.
    """
    rerank_cfg = config["RERANKING"]["rerank"]
    model_key = str(rerank_cfg["llm_model_key"])
    top_k = int(rerank_cfg["top_k"])
    fallback_top_k = int(rerank_cfg["fallback_top_k"])
    if fallback_top_k <= top_k:
        raise ValueError(
            "RERANKING.rerank.fallback_top_k must be greater than RERANKING.rerank.top_k "
            f"(got fallback_top_k={fallback_top_k}, top_k={top_k})."
        )
    max_concurrent = int(rerank_cfg["max_concurrent_requests"])
    llm = get_openai_llm(model_key, config)

    langfuse_handler = get_langfuse_handler()

    merged_chunks_by_id = _index_merged_chunks_by_id(retrieval_results)
    active = attr_set.attributes

    new_order: dict[str, list[str]] = {}
    rerank_scores: dict[str, dict[str, float]] = {}

    attr_items = [(r.attribute_id, [m.merged_chunk_id for m in r.merged_chunks]) for r in retrieval_results]
    pending_items: list[tuple[str, list[str]]] = []
    for aid, merged_chunk_ids in attr_items:
        if not merged_chunk_ids:
            new_order[aid] = []
            rerank_scores[aid] = {}
        else:
            pending_items.append((aid, merged_chunk_ids))

    def _apply_rerank_fallback(aid: str, merged_chunk_ids: list[str]) -> None:
        new_order[aid] = merged_chunk_ids[:fallback_top_k]
        rerank_scores[aid] = {
            merged_chunk_id: 0.0 for merged_chunk_id in merged_chunk_ids
        }

    def _run_one(task: dict[str, Any]) -> tuple[str, list[str], Any]:
        try:
            bound = llm.with_structured_output(
                task["response_model"],
                include_raw=True,
                method="function_calling",
            )
            resp = bound.invoke(task["messages"], **task["invoke_config"])
            return task["aid"], task["merged_chunk_ids"], resp
        except Exception as e:
            logger.warning("Rerank fallback for %s: %s", task["aid"], e)
            return task["aid"], task["merged_chunk_ids"], {"fallback_pre_rerank_order": True}

    with CompletionProgressCallback(
        len(pending_items),
        desc="Rerank",
        unit="attr",
    ) as progress_cb:
        tasks: list[dict[str, Any]] = []
        for aid, merged_chunk_ids in pending_items:
            attr = active[aid]
            chunks = _merged_chunks_in_prompt_order(merged_chunk_ids, merged_chunks_by_id)

            user_prompt = build_user_prompt(
                attr_name=attr.attr_name,
                value_type=str(attr.attr_type.value),
                unit_enum_list=attr.units,
                chunks=chunks,
                execution_variant=execution_variant,
                extraction_hint=attr.descr,
                priority_by_point_id=priority_by_point_id,
            )
            system_prompt = build_system_prompt(
                include_extraction_hint=bool(attr.descr),
                include_execution_variant=bool(execution_variant),
            )
            messages = [SystemMessage(content=system_prompt), HumanMessage(content=user_prompt)]

            run_name = f"rerank[{attr.attr_name}]"
            invoke_callbacks: list[Any] = []
            if langfuse_handler:
                invoke_callbacks.append(langfuse_handler)
            invoke_callbacks.append(progress_cb)
            invoke_config: dict[str, Any] = {
                "config": {"callbacks": invoke_callbacks, "run_name": run_name},
            }
            response_model = build_attribute_rerank_response_model(len(chunks))
            tasks.append(
                {
                    "aid": aid,
                    "merged_chunk_ids": merged_chunk_ids,
                    "response_model": response_model,
                    "messages": messages,
                    "invoke_config": invoke_config,
                }
            )

        with ThreadPoolExecutor(max_workers=max_concurrent) as executor:
            task_results = list(executor.map(_run_one, tasks))

    for aid, merged_chunk_ids, resp in task_results:
        if isinstance(resp, dict) and resp.get("fallback_pre_rerank_order"):
            _apply_rerank_fallback(aid, merged_chunk_ids)
            continue

        try:
            if isinstance(resp, dict):
                raw_msg = resp.get("raw")
                if raw_msg is not None:
                    _ = raw_msg.additional_kwargs.get("lc_reasoning")
                if resp.get("parsing_error") is not None or resp.get("parsed") is None:
                    raise ValueError(
                        f"Reranker structured parse failed for {aid}: {resp.get('parsing_error')}"
                    )
                parsed = resp["parsed"]
            else:
                parsed = resp

            chunks_for_attr = _merged_chunks_in_prompt_order(merged_chunk_ids, merged_chunks_by_id)
            chunk_no_to_merged_id = chunk_numbers_to_merged_chunk_ids(chunks_for_attr)
            scored_map: dict[str, float] = {
                chunk_no_to_merged_id[it.chunk_number]: it.relevance_score for it in parsed.scores
            }
            missing_ids = [
                merged_chunk_id
                for merged_chunk_id in merged_chunk_ids
                if merged_chunk_id not in scored_map
            ]
            if missing_ids:
                raise ValueError(
                    f"Reranker returned incomplete scores for {aid}, missing: {missing_ids}"
                )

            pos = {
                merged_chunk_id: i
                for i, merged_chunk_id in enumerate(merged_chunk_ids)
            }
            ordered = sorted(
                merged_chunk_ids,
                key=lambda merged_chunk_id: (
                    -scored_map[merged_chunk_id],
                    pos[merged_chunk_id],
                ),
            )
            ordered = ordered[: max(top_k, 0)]

            new_order[aid] = ordered
            rerank_scores[aid] = {
                merged_chunk_id: scored_map[merged_chunk_id]
                for merged_chunk_id in merged_chunk_ids
            }
        except Exception as e:
            logger.warning(
                "Rerank fallback for %s: %s. Using pre-rerank merge order truncated to fallback_top_k=%d.",
                aid,
                e,
                fallback_top_k,
            )
            _apply_rerank_fallback(aid, merged_chunk_ids)

    out: list[RerankAttribute] = []
    for r in retrieval_results:
        aid = r.attribute_id
        ordered_ids = new_order.get(aid, [m.merged_chunk_id for m in r.merged_chunks])
        scores_for_aid = rerank_scores.get(aid, {})
        rcs: list[RerankChunk] = []
        for merged_chunk_id in ordered_ids:
            if merged_chunk_id not in merged_chunks_by_id:
                continue
            m = merged_chunks_by_id[merged_chunk_id]
            sc = float(scores_for_aid.get(merged_chunk_id, 0.0))
            rcs.append(RerankChunk(**m.model_dump(), rerank_score=sc))
        out.append(RerankAttribute(attribute_id=aid, rerank_chunks=rcs))

    return out
