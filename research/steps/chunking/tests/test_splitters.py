from research.steps.chunking.domain.splitters import split_structure_text, split_table_markdown

SAMPLE_TABLE = "| col1 | col2 |\n| --- | --- |\n| a | b |\n| c | d |\n| e | f |"


def _char_count(text: str) -> int:
    return len(text)


def test_split_table_markdown_keeps_small_table_intact() -> None:
    parts = split_table_markdown(SAMPLE_TABLE, max_tokens=10_000, length_function=_char_count)
    assert parts == [SAMPLE_TABLE]


def test_split_table_markdown_repeats_header() -> None:
    parts = split_table_markdown(SAMPLE_TABLE, max_tokens=45, length_function=_char_count)
    assert len(parts) >= 2
    for part in parts:
        assert part.startswith("| col1 | col2 |")
        assert "| --- | --- |" in part


def test_split_structure_text_respects_token_limit() -> None:
    text = "alpha. beta; gamma\ndelta"
    parts = split_structure_text(text, max_tokens=10, length_function=_char_count)
    assert len(parts) >= 2
