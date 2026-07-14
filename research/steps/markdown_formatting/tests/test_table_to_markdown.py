"""Tests for table → markdown conversion."""

from dedoc.api.schema.cell_with_meta import CellWithMeta
from dedoc.api.schema.line_with_meta import LineWithMeta
from dedoc.api.schema.table import Table
from dedoc.api.schema.table_metadata import TableMetadata

from research.benchmarks.document_parsing.canonicalize.markdown import parse_pipe_tables

from research.steps.markdown_formatting.domain.tables.table_to_markdown import (
    dedoc_table_to_markdown,
)


def _line(text: str) -> LineWithMeta:
    return LineWithMeta(text=text, annotations=[])


def _cell(
    text: str,
    *,
    rowspan: int = 1,
    colspan: int = 1,
    invisible: bool = False,
) -> CellWithMeta:
    return CellWithMeta(
        lines=[_line(text)] if text else [],
        rowspan=rowspan,
        colspan=colspan,
        invisible=invisible,
    )


def _table(rows: list[list[CellWithMeta]], uid: str = "t1") -> Table:
    return Table(
        cells=rows,
        metadata=TableMetadata(page_id=0, uid=uid, rotated_angle=0.0, title=""),
    )


def test_dedoc_table_to_markdown_keeps_literal_angle_brackets() -> None:
    """Regression: unescaped '<' must not swallow following cells via HTML parse."""
    table = _table(
        [
            [_cell("name"), _cell("value")],
            [_cell("сила < 10 Н"), _cell("ok")],
            [_cell("after"), _cell("still here")],
        ]
    )
    md = dedoc_table_to_markdown(table)

    assert "сила < 10 Н" in md
    assert "ok" in md
    assert "still here" in md
    assert "</td>" not in md
    assert "</table>" not in md
    assert md.count("\n") >= 3  # header + sep + at least 2 data rows


def test_dedoc_table_to_markdown_skips_invisible_cells() -> None:
    table = _table(
        [
            [_cell("A", colspan=2), _cell("dup", invisible=True)],
            [_cell("b"), _cell("c")],
        ]
    )
    md = dedoc_table_to_markdown(table)
    lines = md.splitlines()
    assert lines[0].startswith("| 0 | A |")
    assert "dup" not in md
    assert "| 1 | b | c |" in md


def test_dedoc_table_to_markdown_escapes_pipe_and_backslash_in_cells() -> None:
    table = _table(
        [
            [_cell("name"), _cell("range"), _cell("path")],
            [_cell("item"), _cell("24270 | 32270"), _cell(r"C:\docs")],
        ]
    )
    md = dedoc_table_to_markdown(table)

    assert r"24270 \| 32270" in md
    assert r"C:\\docs" in md
    table_parsed = parse_pipe_tables(md)[0]
    assert all(len(row) == table_parsed.column_count for row in table_parsed.rows)
    assert table_parsed.rows[1][2] == "24270 | 32270"
    assert table_parsed.rows[1][3] == r"C:\docs"


def test_dedoc_table_to_markdown_uses_merged_ref_for_long_text() -> None:
    long = "x" * 120
    table = _table(
        [
            [_cell(long, colspan=2), _cell("ignored", invisible=True)],
            [_cell("r1c0"), _cell("r1c1")],
        ]
    )
    md = dedoc_table_to_markdown(table, max_cell_text_len=100)
    assert long in md.splitlines()[0]
    assert "<!-- merged r=0 c=0 -->" in md.splitlines()[0]
