"""Load processed dataset artifacts as raw JSON structures.
"""

from __future__ import annotations

import json
from pathlib import Path

PROCESSED_DIR = Path(__file__).resolve().parent / "processed"
EXAMPLES_MANIFEST_FILENAME = "examples_manifest.json"
CLASS_ATTRIBUTE_SETS_FILENAME = "class_attribute_sets.json"


def load_examples_manifest() -> list[dict]:
    path = PROCESSED_DIR / EXAMPLES_MANIFEST_FILENAME
    return json.loads(path.read_text(encoding="utf-8"))


def load_class_attribute_sets() -> dict[str, list[dict]]:
    path = PROCESSED_DIR / CLASS_ATTRIBUTE_SETS_FILENAME
    return json.loads(path.read_text(encoding="utf-8"))
