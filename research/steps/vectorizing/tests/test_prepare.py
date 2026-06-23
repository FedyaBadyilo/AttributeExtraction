from research.steps.vectorizing.domain.prepare import prepare_content_for_indexing


def test_prepare_content_strips_markdown_and_adds_header_path() -> None:
    content = "# **1. Раздел**\nТекст <table uid=1> и **жирный**."
    result = prepare_content_for_indexing(content, ["Титульный лист", "1. Раздел"])
    assert result.startswith("[Титульный лист -> 1. Раздел]\n")
    assert "<table" not in result
    assert "**" not in result
    assert "жирный" in result


def test_prepare_content_empty_header_path() -> None:
    result = prepare_content_for_indexing("plain", [])
    assert result == "[]\nplain"
