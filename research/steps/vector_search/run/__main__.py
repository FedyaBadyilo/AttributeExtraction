"""Entrypoint: hybrid search per eos_id collection.

Usage:
    python -m research.steps.vector_search.run
"""

from __future__ import annotations

import json
import logging
from collections import defaultdict
from pathlib import Path

from infra.config import get_config_and_env
from infra.config.loader import config_logger
from research.datasets.access import load_class_attribute_sets, load_examples_manifest
from research.steps.attribute_grouping.domain.models import ClassAttribute
from research.steps.vector_search.domain import run_search_and_merge

logger = logging.getLogger(__name__)

OUTPUT_DIR = Path(__file__).resolve().parent.parent / "output"
_CLASS_ATTR_FIELDS = frozenset(ClassAttribute.model_fields)


def _to_class_attribute(raw: dict) -> ClassAttribute:
    return ClassAttribute.model_validate({k: raw[k] for k in _CLASS_ATTR_FIELDS})


def _load_attrs_for_extraction() -> dict[str, ClassAttribute]:
    raw_sets = load_class_attribute_sets()
    attrs_by_id: dict[str, ClassAttribute] = {}
    for raw_attrs in raw_sets.values():
        for raw in raw_attrs:
            attr = _to_class_attribute(raw)
            if attr.for_extraction:
                attrs_by_id[attr.attr_id] = attr
    return attrs_by_id


def main() -> None:
    config = get_config_and_env()
    manifest = load_examples_manifest()
    attrs_by_id = _load_attrs_for_extraction()
    if not attrs_by_id:
        raise ValueError("No attributes with for_extraction=true in class_attribute_sets.json")

    by_eos_id: dict[int, list[dict]] = defaultdict(list)
    for entry in manifest:
        by_eos_id[int(entry["eos_id"])].append(entry)

    OUTPUT_DIR.mkdir(parents=True, exist_ok=True)
    eos_ids = sorted(by_eos_id)
    total_eos = len(eos_ids)

    for i, eos_id in enumerate(eos_ids, start=1):
        collection_name = config["QDRANT_COLLECTION_TEMPLATE"].format(eos_id=eos_id)
        logger.info(
            "[%d/%d] eos_id=%s  attrs=%d  collection=%s",
            i,
            total_eos,
            eos_id,
            len(attrs_by_id),
            collection_name,
        )
        _, vector_results = run_search_and_merge(
            attrs_by_id,
            collection_name,
            config,
        )
        out_path = OUTPUT_DIR / f"{eos_id}_vector_search.json"
        payload = [result.model_dump(mode="json") for result in vector_results]
        out_path.write_text(
            json.dumps(payload, ensure_ascii=False, indent=2),
            encoding="utf-8",
        )
        logger.info("Saved %d attribute results -> %s", len(vector_results), out_path)


if __name__ == "__main__":
    config_logger()
    main()
