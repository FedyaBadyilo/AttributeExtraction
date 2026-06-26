"""Tests for downstream context placeholder sanitization."""

from research.steps.common.downstream_text import (
    remove_attachment_placeholders,
    sanitize_context_for_extraction,
)


def test_remove_attachment_placeholders_strips_full_blocks() -> None:
    content = (
        "\n<attachment attach_c60cc382-e522-4a37-ba86-8f735ce0f88a>\n\n"
        "\n<attachment attach_848fcf06-1848-4320-b859-4aeb1829c27c>\n\n"
    )

    assert remove_attachment_placeholders(content) == ""


def test_sanitize_context_for_extraction_strips_full_table_blocks() -> None:
    content = (
        "## **Таблица Б.2**\n\n"
        "\n<table 84a00e5b-0000-0000-0000-000000000001>\n\n"
        "\n<table 5755ea1f-0000-0000-0000-000000000002>\n\n"
    )

    assert sanitize_context_for_extraction(content) == "## **Таблица Б.2**\n\n"


def test_sanitize_context_for_extraction_preserves_surrounding_text() -> None:
    content = (
        "before\n<attachment attach_123>\n\n"
        "middle\n<table table_456>\n\n"
        "after"
    )

    assert sanitize_context_for_extraction(content) == "beforemiddleafter"


def test_remove_attachment_placeholders_leaves_bare_token() -> None:
    content = "before <attachment attach_123> after"

    assert remove_attachment_placeholders(content) == content
