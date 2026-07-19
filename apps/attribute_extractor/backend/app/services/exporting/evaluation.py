"""Ground-truth export evaluation.

Full LLM-judge metrics from the old MVP are not ported yet; predictions export still works.
When GT is present we return empty labels/metrics so the Excel workbook builds.
"""

from __future__ import annotations

import logging
from typing import Any

from backend.app.pipeline.runner import PipelineTzResult
from backend.app.schemas import TzPackageRead
from backend.app.services.exporting.models import AttributeColumn, ExportEvaluation

logger = logging.getLogger(__name__)


def evaluate_with_ground_truth(
    packages: list[TzPackageRead],
    result_by_package: dict[str, PipelineTzResult],
    attrs: list[AttributeColumn],
    gt_maps: tuple[dict[tuple[str, str], Any], dict[tuple[str, str], str | None]],
) -> ExportEvaluation:
    del packages, result_by_package, attrs, gt_maps
    logger.warning(
        "GT export metrics are not wired to research/steps/extraction/eval yet; "
        "returning empty evaluation surface"
    )
    return ExportEvaluation(labels_by_recpart={}, metrics={})
