"""Backend-independent Markdown scoring API."""

from research.benchmarks.document_parsing.scoring.models import (
    CountComparison,
    DocumentScores,
    SequenceScores,
    StructuralCountScores,
    StructureScores,
    TablePairScore,
    TableScores,
    TextScores,
)
from research.benchmarks.document_parsing.scoring.structure import score_structure
from research.benchmarks.document_parsing.scoring.tables import (
    markdown_tables_to_html,
    score_tables,
)
from research.benchmarks.document_parsing.scoring.text import score_text

METRIC_CONTRACT_VERSION = "1.0"


def score_document(pred_markdown: str, gt_markdown: str) -> DocumentScores:
    """Compute every v1 metric from prediction and reference Markdown strings."""
    return DocumentScores(
        text=score_text(pred_markdown, gt_markdown),
        tables=score_tables(pred_markdown, gt_markdown),
        structure=score_structure(pred_markdown, gt_markdown),
    )


__all__ = [
    "METRIC_CONTRACT_VERSION",
    "CountComparison",
    "DocumentScores",
    "SequenceScores",
    "StructuralCountScores",
    "StructureScores",
    "TablePairScore",
    "TableScores",
    "TextScores",
    "markdown_tables_to_html",
    "score_document",
    "score_structure",
    "score_tables",
    "score_text",
]
