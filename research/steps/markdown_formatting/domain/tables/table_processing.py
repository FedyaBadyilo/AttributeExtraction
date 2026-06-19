"""
Processing of content.tables: convert to markdown and to list of FormattedTable.
Not used during structure walk. Independent from structure package.
"""

from bs4 import BeautifulSoup
from dedoc.api.api_utils import table2html
from dedoc.api.schema.document_content import DocumentContent
from dedoc.api.schema.table import Table

from research.steps.markdown_formatting.domain.models import FormattedTable
from research.steps.markdown_formatting.domain.tables.html_table_to_markdown import (
    preprocess_dedoc_table_html,
    single_table_to_markdown,
)


def build_table_markdown_map(tables: list[Table]) -> dict[str, str]:
    """
    From content.tables build {table_uid: markdown_string}.
    Uses dedoc Table + table2html, then preprocess + custom single_table_to_markdown.
    """
    if not tables:
        return {}

    table2id = {t.metadata.uid: i for i, t in enumerate(tables)}
    result: dict[str, str] = {}

    for api_table in tables:
        uid = api_table.metadata.uid
        html = table2html(api_table, table2id)
        html = preprocess_dedoc_table_html(html)
        soup = BeautifulSoup(html, "html.parser")
        table_tag = soup.find("table")
        if table_tag:
            result[uid] = single_table_to_markdown(table_tag, fill_mark="")
        else:
            result[uid] = ""

    return result


def process_tables(content: DocumentContent) -> list[FormattedTable]:
    """Build list of FormattedTable from content.tables (uid + markdown)."""
    table_markdown_by_uid = build_table_markdown_map(content.tables)
    return [FormattedTable(uid=uid, markdown=md) for uid, md in table_markdown_by_uid.items()]
