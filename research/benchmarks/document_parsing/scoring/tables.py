"""Strict pipe-table conversion and positional TEDS scoring."""

from __future__ import annotations

import html
import re

from table_recognition_metric import TEDS

from research.benchmarks.document_parsing.canonicalize import (
    PipeTable,
    canonicalize_ground_truth,
    canonicalize_pair,
    parse_pipe_tables,
)
from research.benchmarks.document_parsing.scoring.models import (
    TablePairScore,
    TableScores,
)

_BR_RE = re.compile(r"<br\s*/?>", re.IGNORECASE)


def _cell_html(cell: str) -> str:
    parts = _BR_RE.split(cell)
    return "<br/>".join(html.escape(html.unescape(part), quote=False) for part in parts)


def _table_to_html(table: PipeTable) -> str:
    rows: list[str] = []
    body_start = 0
    if table.has_header:
        cells = "".join(f"<td>{_cell_html(cell)}</td>" for cell in table.rows[0])
        rows.append(f"<thead><tr>{cells}</tr></thead>")
        body_start = 1
    body = "".join(
        "<tr>" + "".join(f"<td>{_cell_html(cell)}</td>" for cell in row) + "</tr>"
        for row in table.rows[body_start:]
    )
    rows.append(f"<tbody>{body}</tbody>")
    return "<html><body><table>" + "".join(rows) + "</table></body></html>"


def markdown_tables_to_html(markdown: str) -> list[str]:
    """Convert every table in a Markdown string to strict TEDS-compatible HTML."""
    canonical = canonicalize_ground_truth(markdown)
    return [_table_to_html(table) for table in parse_pipe_tables(canonical)]


def _bounded(score: float) -> float:
    return max(0.0, min(1.0, float(score)))


def score_tables(pred_markdown: str, gt_markdown: str) -> TableScores:
    """Score tables positionally; every missing or extra slot contributes zero."""
    canonical_pred, canonical_gt = canonicalize_pair(pred_markdown, gt_markdown)
    pred_tables = parse_pipe_tables(canonical_pred)
    gt_tables = parse_pipe_tables(canonical_gt)
    slot_count = max(len(pred_tables), len(gt_tables))
    if slot_count == 0:
        return TableScores(
            pred_count=0,
            gt_count=0,
            pairs=[],
            teds=1.0,
            teds_structure=1.0,
        )

    content_metric = TEDS(structure_only=False)
    structure_metric = TEDS(structure_only=True)
    pairs: list[TablePairScore] = []
    for position in range(slot_count):
        pred_present = position < len(pred_tables)
        gt_present = position < len(gt_tables)
        if pred_present and gt_present:
            pred_html = _table_to_html(pred_tables[position])
            gt_html = _table_to_html(gt_tables[position])
            teds = _bounded(content_metric(pred_html, gt_html))
            teds_structure = _bounded(structure_metric(pred_html, gt_html))
        else:
            teds = 0.0
            teds_structure = 0.0
        pairs.append(
            TablePairScore(
                position=position,
                pred_present=pred_present,
                gt_present=gt_present,
                teds=teds,
                teds_structure=teds_structure,
            )
        )

    return TableScores(
        pred_count=len(pred_tables),
        gt_count=len(gt_tables),
        pairs=pairs,
        teds=sum(pair.teds for pair in pairs) / slot_count,
        teds_structure=sum(pair.teds_structure for pair in pairs) / slot_count,
    )
