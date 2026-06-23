from __future__ import annotations

import logging
from pathlib import Path

from infra.config.loader import config_logger
from research.datasets.access import load_class_attribute_sets
from research.steps.attribute_grouping.domain.grouping import run_grouping
from research.steps.attribute_grouping.domain.models import ClassAttribute, ClassAttributeSet

logger = logging.getLogger(__name__)

OUTPUT_DIR = Path(__file__).resolve().parent.parent / "output"
_CLASS_ATTR_FIELDS = frozenset(ClassAttribute.model_fields)


def _to_class_attribute(raw: dict) -> ClassAttribute:
    return ClassAttribute.model_validate({k: raw[k] for k in _CLASS_ATTR_FIELDS})


def main() -> None:
    config_logger()
    raw_sets = load_class_attribute_sets()
    OUTPUT_DIR.mkdir(exist_ok=True)
    for class_code, raw_attrs in raw_sets.items():
        logger.info("Processing class %s — %d attrs", class_code, len(raw_attrs))
        attrs = {
            a.attr_id: a
            for raw in raw_attrs
            if (a := _to_class_attribute(raw)).for_extraction
        }
        logger.info("  for_extraction: %d", len(attrs))
        attr_set = ClassAttributeSet(class_code=class_code, attributes=attrs)
        result = run_grouping(attr_set)
        logger.info("  groups: %d", len(result.groups))
        output_path = OUTPUT_DIR / f"{class_code}_attribute_groups.json"
        output_path.write_text(result.model_dump_json(indent=2), encoding="utf-8")
        logger.info("  Written to %s", output_path)


if __name__ == "__main__":
    main()
