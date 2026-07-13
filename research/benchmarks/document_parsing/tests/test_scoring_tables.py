"""Offline table-metric tests."""

from __future__ import annotations

import pytest

from research.benchmarks.document_parsing.scoring import (
    markdown_tables_to_html,
    score_tables,
)


def test_perfect_table_match_with_pred_formatter_index() -> None:
    pred = "| 0 | A | B |\n| --- | --- | --- |\n| 1 | x | y |"
    gt = "| A | B |\n| --- | --- |\n| x | y |"

    scores = score_tables(pred, gt)

    assert scores.pred_count == scores.gt_count == 1
    assert scores.teds == 1.0
    assert scores.teds_structure == 1.0
    assert scores.pairs[0].pred_present
    assert scores.pairs[0].gt_present


def test_cell_typo_changes_teds_but_not_teds_structure() -> None:
    pred = "| A |\n| --- |\n| typo |"
    gt = "| A |\n| --- |\n| value |"

    scores = score_tables(pred, gt)

    assert 0.0 < scores.teds < 1.0
    assert scores.teds_structure == 1.0


def test_multiline_br_is_preserved_for_teds() -> None:
    pred = "| key | line 1 line 2 |"
    gt = "| key | line 1<br>line 2 |"

    scores = score_tables(pred, gt)

    assert scores.teds < 1.0
    assert scores.teds_structure == 1.0
    assert "<br/>" in markdown_tables_to_html(gt)[0]


def test_missing_table_adds_zero_positional_slot() -> None:
    first = "| A |\n| --- |\n| x |"
    second = "| B |\n| --- |\n| y |"

    scores = score_tables(first, first + "\n\n" + second)

    assert scores.pred_count == 1
    assert scores.gt_count == 2
    assert len(scores.pairs) == 2
    assert scores.pairs[0].teds == 1.0
    assert scores.pairs[1].teds == 0.0
    assert not scores.pairs[1].pred_present
    assert scores.teds == pytest.approx(0.5)
    assert scores.teds_structure == pytest.approx(0.5)


def test_extra_table_adds_zero_positional_slot() -> None:
    first = "| A |"
    second = "| B |"

    scores = score_tables(first + "\n\n" + second, first)

    assert scores.pred_count == 2
    assert scores.gt_count == 1
    assert scores.pairs[1].pred_present
    assert not scores.pairs[1].gt_present
    assert scores.teds == pytest.approx(0.5)


def test_no_tables_is_perfect_not_zero() -> None:
    scores = score_tables("plain prediction", "plain reference")

    assert scores.pred_count == scores.gt_count == 0
    assert scores.pairs == []
    assert scores.teds == 1.0
    assert scores.teds_structure == 1.0


def test_multi_header_rows_follow_separator_semantics() -> None:
    markdown = (
        "| Group A | Group A |\n"
        "| --- | --- |\n"
        "| Column 1 | Column 2 |\n"
        "| x | y |"
    )

    scores = score_tables(markdown, markdown)

    assert scores.teds == 1.0
    assert scores.teds_structure == 1.0


def test_html_conversion_escapes_literal_markup() -> None:
    converted = markdown_tables_to_html("| a < b | x & y |")[0]

    assert "a &lt; b" in converted
    assert "x &amp; y" in converted
