import pytest

from research.steps.chunking.domain.splitters import split_structure_text, split_table_html

SAMPLE_TABLE = (
    "<table>"
    "<tr><td>col1</td><td>col2</td></tr>"
    "<tr><td>a</td><td>b</td></tr>"
    "<tr><td>c</td><td>d</td></tr>"
    "<tr><td>e</td><td>f</td></tr>"
    "</table>"
)

HEADER = "<tr><td>col1</td><td>col2</td></tr>"


def _char_count(text: str) -> int:
    return len(text)


def test_split_table_html_keeps_small_table_intact() -> None:
    parts = split_table_html(SAMPLE_TABLE, max_tokens=10_000, length_function=_char_count)
    assert parts == [SAMPLE_TABLE]


def test_split_table_html_repeats_header() -> None:
    # header + one data row is 79 chars; force split after each data row
    parts = split_table_html(SAMPLE_TABLE, max_tokens=79, length_function=_char_count)
    assert len(parts) == 3
    for part in parts:
        assert part.startswith("<table>" + HEADER)
        assert part.endswith("</table>")
        assert part.count("<tr>") == 2


def test_split_table_html_keeps_rowspan_atom_together() -> None:
    table = (
        "<table>"
        "<tr><td>h1</td><td>h2</td></tr>"
        "<tr><td rowspan=\"2\">ab</td><td>r1</td></tr>"
        "<tr><td>r2</td></tr>"
        "<tr><td>c</td><td>d</td></tr>"
        "</table>"
    )
    header = "<tr><td>h1</td><td>h2</td></tr>"
    rowspan_pair = (
        '<tr><td rowspan="2">ab</td><td>r1</td></tr>'
        "<tr><td>r2</td></tr>"
    )
    # Fits header + rowspan atom, but not header + atom + last row
    atom_len = len("<table>" + header + rowspan_pair + "</table>")
    parts = split_table_html(table, max_tokens=atom_len, length_function=_char_count)
    assert len(parts) == 2
    assert rowspan_pair in parts[0]
    assert "<tr><td>c</td><td>d</td></tr>" in parts[1]
    assert parts[0].startswith("<table>" + header)
    assert parts[1].startswith("<table>" + header)


def test_split_table_html_fail_fast_on_single_oversized_row() -> None:
    table = (
        "<table>"
        "<tr><td>h</td></tr>"
        "<tr><td>this-row-is-intentionally-long-xxxxxxxx</td></tr>"
        "<tr><td>short</td></tr>"
        "</table>"
    )
    header = "<tr><td>h</td></tr>"
    long_row = "<tr><td>this-row-is-intentionally-long-xxxxxxxx</td></tr>"
    one = "<table>" + header + long_row + "</table>"
    with pytest.raises(ValueError, match=r"table_uid='t-uid'.*row_index=1"):
        split_table_html(
            table,
            max_tokens=len(one) - 1,
            length_function=_char_count,
            table_uid="t-uid",
        )


def test_split_table_html_fail_fast_when_rowspan_atom_exceeds_budget() -> None:
    table = (
        "<table>"
        "<tr><td>h1</td><td>h2</td></tr>"
        "<tr><td rowspan=\"3\">big</td><td>r1</td></tr>"
        "<tr><td>r2</td></tr>"
        "<tr><td>r3</td></tr>"
        "</table>"
    )
    header = "<tr><td>h1</td><td>h2</td></tr>"
    atom = (
        '<tr><td rowspan="3">big</td><td>r1</td></tr>'
        "<tr><td>r2</td></tr>"
        "<tr><td>r3</td></tr>"
    )
    atom_len = len("<table>" + header + atom + "</table>")
    with pytest.raises(ValueError, match=r"table_uid='t-uid'.*row_index=1"):
        split_table_html(
            table,
            max_tokens=atom_len - 1,
            length_function=_char_count,
            table_uid="t-uid",
        )


def test_split_structure_text_respects_token_limit() -> None:
    text = "alpha. beta; gamma\ndelta"
    parts = split_structure_text(text, max_tokens=10, length_function=_char_count)
    assert len(parts) >= 2
