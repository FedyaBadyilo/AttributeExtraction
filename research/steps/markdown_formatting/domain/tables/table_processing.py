"""
Processing of content.tables: convert to markdown and to list of FormattedTable.
Not used during structure walk. Independent from structure package.
"""

from dedoc.api.schema.document_content import DocumentContent
from dedoc.api.schema.table import Table

from research.steps.markdown_formatting.domain.models import FormattedTable
from research.steps.markdown_formatting.domain.tables.table_to_markdown import (
    dedoc_table_to_markdown,
)


def build_table_markdown_map(tables: list[Table]) -> dict[str, str]:
    """
    From content.tables build {table_uid: markdown_string}.

    Converts cells directly to markdown, so unescaped ``<`` in cell text
    cannot swallow the rest of the table.
    """
    if not tables:
        return {}

    return {
        api_table.metadata.uid: dedoc_table_to_markdown(api_table, fill_mark="")
        for api_table in tables
    }


def process_tables(content: DocumentContent) -> list[FormattedTable]:
    """Build list of FormattedTable from content.tables (uid + markdown)."""
    table_markdown_by_uid = build_table_markdown_map(content.tables)
    return [FormattedTable(uid=uid, markdown=md) for uid, md in table_markdown_by_uid.items()]
