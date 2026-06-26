"""Entrypoint: LLM rerank + semantic grouping per eos_id.

Usage:
    python -m research.steps.reranking.run
"""

from __future__ import annotations

import json
import logging
from collections import defaultdict
from pathlib import Path

from infra.config import get_config_and_env
from infra.config.loader import config_logger
from infra.qdrant import get_qdrant_client
from research.datasets.access import load_class_attribute_sets, load_examples_manifest
from research.steps.attribute_grouping.domain.models import (
    AttributeGroups,
    ClassAttribute,
    ClassAttributeSet,
)
from research.steps.merge.domain.models import MergeResult
from research.steps.ocr.domain.models import SourceFile
from research.steps.retrieval.domain.models import AttributeSearchResult
from research.steps.retrieval.domain.query import normalize_execution_variant
from research.steps.reranking.domain import run_reranking

logger = logging.getLogger(__name__)

RETRIEVAL_OUTPUT_DIR = Path(__file__).resolve().parents[2] / "retrieval" / "output"
MERGE_OUTPUT_DIR = Path(__file__).resolve().parents[2] / "merge" / "output"
ATTR_GROUPING_OUTPUT_DIR = Path(__file__).resolve().parents[2] / "attribute_grouping" / "output"
OUTPUT_DIR = Path(__file__).resolve().parent.parent / "output"
_CLASS_ATTR_FIELDS = frozenset(ClassAttribute.model_fields)


def _to_class_attribute(raw: dict) -> ClassAttribute:
    return ClassAttribute.model_validate({k: raw[k] for k in _CLASS_ATTR_FIELDS})


def _execution_variant_for_eos(entries: list[SourceFile]) -> str | None:
    for sf in sorted(entries, key=lambda row: row.file_priority, reverse=True):
        variant = normalize_execution_variant(sf.variant_execution_id)
        if variant:
            return variant
    return None


def _load_attr_set(class_code: str) -> ClassAttributeSet:
    raw_sets = load_class_attribute_sets()
    if class_code not in raw_sets:
        raise ValueError(f"class_code {class_code!r} not found in class_attribute_sets.json")
    raw_attrs = raw_sets[class_code]
    attrs = {
        a.attr_id: a
        for raw in raw_attrs
        if (a := _to_class_attribute(raw)).for_extraction
    }
    if not attrs:
        raise ValueError(f"No for_extraction attributes for class {class_code!r}")
    return ClassAttributeSet(class_code=class_code, attributes=attrs)


def _load_attribute_groups() -> tuple[AttributeGroups, str]:
    group_files = sorted(ATTR_GROUPING_OUTPUT_DIR.glob("*.json"))
    if len(group_files) != 1:
        raise ValueError(
            f"Expected exactly one attribute groups JSON in {ATTR_GROUPING_OUTPUT_DIR}, "
            f"found {len(group_files)}"
        )
    path = group_files[0]
    class_code = path.stem.removesuffix("_attribute_groups")
    attr_groups = AttributeGroups.model_validate_json(path.read_text(encoding="utf-8"))
    return attr_groups, class_code


def main() -> None:
    config = get_config_and_env()
    qdrant = get_qdrant_client(config)
    source_files = [SourceFile.model_validate(e) for e in load_examples_manifest()]
    priority_by_filename = {sf.pdf_filename: sf.file_priority for sf in source_files}

    by_eos_id: dict[int, list[SourceFile]] = defaultdict(list)
    for sf in source_files:
        by_eos_id[sf.eos_id].append(sf)

    attr_groups, class_code = _load_attribute_groups()
    attr_set = _load_attr_set(class_code)

    OUTPUT_DIR.mkdir(parents=True, exist_ok=True)
    eos_ids = sorted(by_eos_id)
    total_eos = len(eos_ids)

    for i, eos_id in enumerate(eos_ids, start=1):
        search_path = RETRIEVAL_OUTPUT_DIR / f"{eos_id}_search.json"
        if not search_path.is_file():
            raise FileNotFoundError(f"Missing retrieval search output: {search_path}")

        search_rows = [
            AttributeSearchResult.model_validate(row)
            for row in json.loads(search_path.read_text(encoding="utf-8"))
        ]
        merge_path = MERGE_OUTPUT_DIR / f"{eos_id}_merge.json"
        if not merge_path.is_file():
            raise FileNotFoundError(f"Missing merge output: {merge_path}")

        merge_results = [
            MergeResult.model_validate(row)
            for row in json.loads(merge_path.read_text(encoding="utf-8"))
        ]
        priority_by_point_id = {
            hit.id: priority_by_filename.get(hit.payload.metadata.file_name, 0)
            for row in search_rows
            for hit in row.chunks
        }
        execution_variant = _execution_variant_for_eos(by_eos_id[eos_id])
        collection_name = config["QDRANT_COLLECTION_TEMPLATE"].format(eos_id=eos_id)

        logger.info(
            "[%d/%d] eos_id=%s  attrs=%d  execution_variant=%s",
            i,
            total_eos,
            eos_id,
            len(attr_set.attributes),
            execution_variant,
        )
        result = run_reranking(
            merge_results,
            attr_set,
            config,
            attr_groups,
            qdrant=qdrant,
            collection_name=collection_name,
            priority_by_point_id=priority_by_point_id,
            execution_variant=execution_variant,
        )
        out_path = OUTPUT_DIR / f"{eos_id}_reranking.json"
        out_path.write_text(
            result.model_dump_json(indent=2),
            encoding="utf-8",
        )
        logger.info(
            "Saved reranking: %d groups, %d attrs -> %s",
            len(result.groups),
            len(result.rerank_result),
            out_path,
        )


if __name__ == "__main__":
    config_logger()
    main()
