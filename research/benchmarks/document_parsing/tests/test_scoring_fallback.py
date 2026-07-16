"""Tests for split scoring when prediction pipe tables are malformed."""

from __future__ import annotations

from research.benchmarks.document_parsing.scoring import score_document


def test_ragged_pred_still_scores_text_and_zeros_tables() -> None:
    pred = (
        "| Org A | Org B | code |\n"
        "| --- | --- | --- |\n"
        "| **Pos** | **Name** | **Type** | **Code** | **Qty** |\n"
        "| 1 | item | mark | c | 1 |\n"
    )
    gt = (
        "| Pos | Name | Type | Code | Qty |\n"
        "| --- | --- | --- | --- | --- |\n"
        "| 1 | item | mark | c | 1 |\n"
    )

    scores = score_document(pred, gt)

    assert scores.table_parse_error is not None
    assert "Ragged" in scores.table_parse_error
    assert scores.text.token_f1 > 0.5
    assert scores.tables.teds == 0.0
    assert scores.tables.gt_count == 1


def test_valid_tables_leave_table_parse_error_unset() -> None:
    md = "| A | B |\n| --- | --- |\n| 1 | 2 |\n"
    scores = score_document(md, md)
    assert scores.table_parse_error is None
    assert scores.tables.teds == 1.0
    assert scores.text.token_f1 == 1.0
