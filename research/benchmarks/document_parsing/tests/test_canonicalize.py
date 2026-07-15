"""Offline tests for the v1 canonical Markdown contract."""

from __future__ import annotations

import pytest

from research.benchmarks.document_parsing.canonicalize import (
    canonicalize_ground_truth,
    canonicalize_pair,
    markdown_to_plain_text,
    parse_pipe_tables,
)


def test_plain_text_normalizes_unicode_wrappers_and_attachments() -> None:
    markdown = (
        "# **Ёлка**\n\n"
        "- [ссылка](https://example.test) и `Ａ`\n"
        "<attachment uid='image-1'>\n"
    )

    assert markdown_to_plain_text(markdown) == "Елка ссылка и A"


def test_prediction_only_strict_formatter_index_is_removed() -> None:
    pred = "| 0 | Name |\n| --- | --- |\n| 1 | Value |"
    gt = "| Name |\n| --- |\n| Value |"

    canonical_pred, canonical_gt = canonicalize_pair(pred, gt)

    assert canonical_pred == canonical_gt
    assert canonicalize_ground_truth(pred).startswith("| 0 | Name |")


def test_non_sequential_first_column_is_not_removed() -> None:
    pred = "| 0 | Name |\n| --- | --- |\n| 2 | Value |"
    gt = "| Name |\n| --- |\n| Value |"

    canonical_pred, _ = canonicalize_pair(pred, gt)

    assert canonical_pred.startswith("| 0 | Name |")
    assert "| 2 | Value |" in canonical_pred


def test_merged_comments_expand_after_index_removal() -> None:
    pred = (
        "| 0 | long text | <!-- merged r=0 c=0 --> |\n"
        "| --- | --- | --- |\n"
        "| 1 | <!-- merged r=0 c=0 --> | tail |"
    )
    gt = "| long text | long text |\n| long text | tail |"

    canonical_pred, canonical_gt = canonicalize_pair(pred, gt)

    assert canonical_pred == canonical_gt
    assert "<!--" not in canonical_pred
    assert not parse_pipe_tables(canonical_pred)[0].has_header


def test_headerless_gt_keeps_first_data_row_and_removes_only_pred_separator() -> None:
    pred = (
        "| 0 | key | value |\n"
        "| --- | --- | --- |\n"
        "| 1 | next | row |"
    )
    gt = "| key | value |\n| next | row |"

    canonical_pred, canonical_gt = canonicalize_pair(pred, gt)
    table = parse_pipe_tables(canonical_pred)[0]

    assert canonical_pred == canonical_gt
    assert table.rows[0] == ["key", "value"]
    assert table.data_row_count == 2


def test_plain_text_flattens_br_and_includes_table_cells() -> None:
    markdown = "| **Ключ** | строка 1<br>строка 2 |\n| --- | --- |\n| x | y |"

    assert markdown_to_plain_text(markdown) == "Ключ строка 1 строка 2 x y"


def test_pipe_and_backslash_survive_canonical_round_trip() -> None:
    markdown = r"| expression | a \| b | C:\docs |"

    canonical = canonicalize_ground_truth(markdown)
    table = parse_pipe_tables(canonical)[0]

    assert table.rows == [["expression", "a | b", r"C:\docs"]]
    assert canonicalize_ground_truth(canonical) == canonical


@pytest.mark.parametrize("markdown", ["Среда |", r"Среда \|"])
def test_one_sided_pipes_are_normalized_as_plain_text(markdown: str) -> None:
    assert parse_pipe_tables(markdown) == []
    assert canonicalize_ground_truth(markdown) == "Среда |"


@pytest.mark.parametrize(
    "markdown",
    [
        "| a | b |\n| --- | --- |\n| only one |",
        "| a |\n| --- |\n| --- |",
    ],
)
def test_strict_pipe_parser_rejects_malformed_recognized_tables(markdown: str) -> None:
    with pytest.raises(ValueError):
        parse_pipe_tables(markdown)


def test_invalid_merged_reference_fails_fast() -> None:
    markdown = "| a | <!-- merged r=9 c=0 --> |"

    with pytest.raises(ValueError, match="outside table"):
        canonicalize_ground_truth(markdown)
