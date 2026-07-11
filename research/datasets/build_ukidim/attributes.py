from __future__ import annotations

from pathlib import Path
from typing import Any

import pandas as pd

from research.datasets.build_ukidim import measure_units, rules

ALLOWED_TYPES = frozenset({"string", "number", "enum", "bool"})
LIST_VALUES_SKIP = frozenset({"-", "", "—", "–", "н.д.", "н/д", "n/a", "N/A"})

REQUIRED_COLUMNS = (
    "code",
    "code_unit",
    "name",
    "description",
    "type",
    "enum_list",
)


def _clean_description(value: Any) -> str | None:
    if pd.isna(value) or not str(value).strip():
        return None
    text = str(value).strip().replace("_x000D_", "\n")
    return text if text else None


def _normalize_type(raw: Any) -> str:
    if pd.isna(raw) or str(raw).strip() == "":
        return "string"
    value = str(raw).strip().lower()
    aliases = {
        "str": "string",
        "text": "string",
        "float": "number",
        "int": "number",
        "integer": "number",
        "boolean": "bool",
        "list": "enum",
    }
    value = aliases.get(value, value)
    if value not in ALLOWED_TYPES:
        raise ValueError(f"Unsupported attribute type: {raw!r}")
    return value


def _parse_for_extract(value: Any) -> bool:
    if pd.isna(value):
        return True
    if isinstance(value, bool):
        return value
    if isinstance(value, (int, float)) and not isinstance(value, bool):
        if float(value) == 0.0:
            return False
        if float(value) == 1.0:
            return True
    text = str(value).strip().lower()
    if text in ("0", "false", "нет", "no"):
        return False
    if text in ("1", "true", "да", "yes"):
        return True
    raise ValueError(f"Cannot parse for_extract: {value!r}")


def _parse_enum_list(raw: Any) -> list[str] | None:
    if pd.isna(raw) or not str(raw).strip():
        return None
    values: list[str] = []
    seen: set[str] = set()
    for part in str(raw).split(";"):
        text = part.strip()
        if not text or text in LIST_VALUES_SKIP:
            continue
        norm = " ".join(text.split()).casefold()
        if norm in seen:
            continue
        seen.add(norm)
        values.append(text)
    return values or None


def _for_extract_column(columns: list[str]) -> str:
    if "for_extract" in columns:
        return "for_extract"
    if "for_extraction" in columns:
        return "for_extraction"
    raise ValueError(f"Missing for_extract column; have {columns}")


def load_attributes_dataframe(path: Path) -> pd.DataFrame:
    if not path.exists():
        raise FileNotFoundError(f"Attributes file not found: {path}")
    df = pd.read_excel(path, sheet_name=0, header=0)
    df.columns = [str(c).strip() for c in df.columns]
    missing = [c for c in REQUIRED_COLUMNS if c not in df.columns]
    if missing:
        raise ValueError(f"{path}: missing columns {missing}; have {list(df.columns)}")
    return df


def load_class_attributes(
    path: Path,
    *,
    measure_unit_groups: dict[str, Any],
) -> list[dict]:
    df = load_attributes_dataframe(path)
    fe_col = _for_extract_column(list(df.columns))
    attrs: list[dict] = []
    seen_codes: set[str] = set()

    for _, row in df.iterrows():
        code = str(row["code"]).strip() if pd.notna(row["code"]) else ""
        if not code:
            raise ValueError(f"{path}: empty attribute code")
        if code in seen_codes:
            raise ValueError(f"{path}: duplicate attribute code {code!r}")
        seen_codes.add(code)

        attr_type = _normalize_type(row["type"])
        code_unit_raw = row["code_unit"]
        has_unit = pd.notna(code_unit_raw) and str(code_unit_raw).strip() != ""
        units: list[str] | None = None
        if has_unit:
            units = measure_units.unit_symbols_for_dsn(
                measure_unit_groups,
                str(code_unit_raw).strip(),
            )

        allowed_values = _parse_enum_list(row["enum_list"])
        if attr_type == "enum" and not allowed_values:
            raise ValueError(f"{path}: enum attribute {code!r} has empty enum_list")

        name = str(row["name"]).strip() if pd.notna(row["name"]) else ""
        if not name:
            raise ValueError(f"{path}: empty name for attribute {code!r}")

        # Source for_extract is used only to sanity-check against rules.EXCLUSIONS.
        source_for_extract = _parse_for_extract(row[fe_col])
        attr = {
            "attr_id": code,
            "attr_name": name,
            "attr_type": attr_type,
            "descr": _clean_description(row["description"]),
            "req_data": None,
            "req_attr": None,
            "is_main": None,
            "units": units,
            "allowed_values": allowed_values,
            "for_extraction": True,
            "exclusion_reason": None,
            "_source_for_extract": source_for_extract,
        }
        attrs.append(rules.apply_extraction_flags(attr))

    for attr in attrs:
        source_flag = attr.pop("_source_for_extract")
        # rules.EXCLUSIONS may override Excel for_extract=true (e.g. missing from GT export).
        if (not source_flag) and attr["for_extraction"]:
            raise ValueError(
                f"{path}: attribute {attr['attr_id']!r} has for_extract=false in Excel "
                f"but is missing from rules.EXCLUSIONS"
            )

    return attrs


def attr_meta_by_id(attrs: list[dict]) -> dict[str, dict]:
    return {attr["attr_id"]: attr for attr in attrs}
