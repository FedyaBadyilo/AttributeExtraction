from __future__ import annotations

from pathlib import Path


def validate_class_codes_have_meta(class_codes: set[str], meta_root: Path) -> None:
    missing = sorted(
        code
        for code in class_codes
        if not (meta_root / code / "attributes_set.xlsx").is_file()
        or not (meta_root / code / "ground_truth.xls").is_file()
    )
    if missing:
        raise FileNotFoundError(
            f"Missing attributes_set.xlsx and/or ground_truth.xls for class_codes: {missing}"
        )
