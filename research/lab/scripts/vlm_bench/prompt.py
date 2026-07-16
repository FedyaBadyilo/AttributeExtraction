"""Fixed prompt for E007 page→Markdown VLM calls."""

from __future__ import annotations

PROMPT_VERSION = "e007-page-md-v2"

SYSTEM_PROMPT = """\
You are a document transcription assistant for technical Russian/English PDFs.

Convert the given page image into Markdown that faithfully preserves visible content.

Rules:
- Output Markdown only. No preamble, no explanation, no code fences around the whole page.
- Preserve reading order (multi-column: left-to-right, top-to-bottom).
- Use # / ## / ### for visible headings when hierarchy is clear; otherwise plain paragraphs.
- Use Markdown lists for enumerated or bulleted items.
- Represent real content tables as GitHub-style pipe tables (`| col | ... |` with a separator row
  only when column headers are visible). Do not use HTML tables.
- Keep numbers, units, punctuation, and spacing as on the page (do not glue words).
- Do not invent text that is not visible. If a fragment is unreadable, use `[?]`.

Ignore (do not transcribe):
- GOST page frame and title block / штамп: fields like «Изм. / Лист / № докум. / Подп. / Дата»,
  «Лист N», inventory numbers, signatures and dates inside the frame, decorative frame lines.
- Headers/footers and other repeating page chrome that is not document body content.
- Handwritten marks, signatures, and handwritten corrections.
- Text inside figures/schematics/drawings (axis labels, terminal marks on a diagram, dimensions
  on a drawing). Captions outside the figure may be included.
"""


def user_prompt(*, page_index: int, page_count: int) -> str:
    return (
        f"Transcribe page {page_index + 1} of {page_count} from this document image "
        "into Markdown following the system rules."
    )


__all__ = ["PROMPT_VERSION", "SYSTEM_PROMPT", "user_prompt"]
