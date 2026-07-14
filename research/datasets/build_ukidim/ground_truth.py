from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Any

import xlrd

_UNIT_SUFFIX = " ед.из."
_MIN_CODE_ROW_HITS = 1

NULL_LIKE_STRINGS = frozenset(
    {"-", "", "—", "–", "н.д.", "н/д", "n/a", "отсутствует"}
)


@dataclass(frozen=True)
class SheetSpec:
    sheet: xlrd.sheet.Sheet
    attr_cols: dict[str, int]
    unit_cols: dict[str, int]
    recpart_rows: dict[str, int]
    name_row_idx: int
    code_row_idx: int
    unit_row_idx: int
    data_start_row_idx: int


def _cell_text(value: object) -> str:
    return str(value).replace("\xa0", " ").strip()


def _base_attr_code(code: str) -> str:
    return code[: -len(_UNIT_SUFFIX)] if code.endswith(_UNIT_SUFFIX) else code


def is_null_like(value: object) -> bool:
    if value is None:
        return True
    if isinstance(value, float) and value != value:  # NaN
        return True
    if isinstance(value, str) and value.strip().lower() in NULL_LIKE_STRINGS:
        return True
    return False


def normalize_gt_value(value: object, value_type: str) -> Any:
    if is_null_like(value):
        return None
    if value == 0 or value == 0.0:
        return None
    if value_type == "number":
        try:
            text = str(value).strip().replace(",", ".")
            number = float(text)
            return int(number) if number == int(number) else number
        except (ValueError, TypeError):
            return value
    if value_type == "bool":
        text = str(value).strip().lower()
        if text in ("да", "yes", "true", "1"):
            return True
        if text in ("нет", "no", "false", "0"):
            return False
        return value
    if value_type in ("enum", "string"):
        text = str(value).strip() if value is not None else None
        if text and "|" in text:
            parts = [part.strip() for part in text.split("|")]
            filtered = [part for part in parts if part and not is_null_like(part)]
            if not filtered:
                return None
            return " или ".join(filtered)
        return text
    return value


def resolve_gt_unit(
    *,
    units: list[str] | None,
    value: Any,
    raw_unit: object,
    source: str,
) -> str | None:
    """Require a filled unit when the attribute has code_unit and value is set."""
    if units is None:
        return None
    if value is None:
        return None
    unit = (
        str(raw_unit).strip()
        if raw_unit is not None and str(raw_unit).strip()
        else None
    )
    if unit is None:
        raise ValueError(
            f"{source} has non-null value but missing unit "
            f"(attribute has code_unit / units)"
        )
    return unit


def _find_code_row(
    sheet: xlrd.sheet.Sheet,
    attr_codes: set[str],
) -> tuple[int, dict[str, int], dict[str, int]] | None:
    best_row_idx: int | None = None
    best_attr_cols: dict[str, int] = {}
    best_unit_cols: dict[str, int] = {}

    for row_idx in range(sheet.nrows):
        attr_cols: dict[str, int] = {}
        unit_cols: dict[str, int] = {}
        for col_idx in range(sheet.ncols):
            raw_code = _cell_text(sheet.cell_value(row_idx, col_idx))
            if raw_code.endswith(_UNIT_SUFFIX):
                unit_code = _base_attr_code(raw_code)
                if unit_code in attr_codes:
                    if unit_code in unit_cols:
                        raise ValueError(
                            f"Sheet {sheet.name!r}, row {row_idx + 1}: "
                            f"duplicate unit column for {unit_code!r}"
                        )
                    unit_cols[unit_code] = col_idx
                continue
            code = _base_attr_code(raw_code)
            if code not in attr_codes:
                continue
            if code in attr_cols:
                raise ValueError(
                    f"Sheet {sheet.name!r}, row {row_idx + 1}: duplicate attribute {code!r}"
                )
            attr_cols[code] = col_idx

        if len(attr_cols) > len(best_attr_cols):
            best_row_idx = row_idx
            best_attr_cols = attr_cols
            best_unit_cols = unit_cols

    if best_row_idx is None or len(best_attr_cols) < _MIN_CODE_ROW_HITS:
        return None
    return best_row_idx, best_attr_cols, best_unit_cols


def _find_recpart_rows(
    sheet: xlrd.sheet.Sheet,
    recparts: set[str],
    data_start_row_idx: int,
) -> dict[str, int]:
    rows: dict[str, int] = {}
    if not recparts:
        return rows
    for row_idx in range(data_start_row_idx, sheet.nrows):
        for col_idx in range(sheet.ncols):
            value = _cell_text(sheet.cell_value(row_idx, col_idx))
            if value not in recparts:
                continue
            if value in rows:
                raise ValueError(
                    f"Sheet {sheet.name!r}: RECPart {value!r} found more than once "
                    f"(rows {rows[value] + 1} and {row_idx + 1})"
                )
            rows[value] = row_idx
    return rows


def _validate_header_rows(spec: SheetSpec) -> None:
    sheet = spec.sheet
    unit_row_label = _cell_text(sheet.cell_value(spec.unit_row_idx, 0))
    if unit_row_label != "Единицы измерения":
        raise ValueError(
            f"Sheet {sheet.name!r}: expected units row after codes "
            f"(row {spec.unit_row_idx + 1} col1='Единицы измерения'), got {unit_row_label!r}"
        )
    for code, col_idx in spec.attr_cols.items():
        name = _cell_text(sheet.cell_value(spec.name_row_idx, col_idx))
        if not name:
            raise ValueError(
                f"Sheet {sheet.name!r}: empty attribute name for {code!r} "
                f"above codes, column {col_idx + 1}"
            )


def _row_label(sheet: xlrd.sheet.Sheet, row_idx: int) -> str:
    if row_idx >= sheet.nrows:
        return ""
    return _cell_text(sheet.cell_value(row_idx, 0))


def _strict_aligned_rows(
    sheet: xlrd.sheet.Sheet,
    anchor: SheetSpec,
    recparts: set[str],
) -> dict[str, int]:
    rows: dict[str, int] = {}
    for recpart in recparts:
        anchor_row = anchor.recpart_rows[recpart]
        if anchor_row >= sheet.nrows:
            raise ValueError(
                f"Sheet {sheet.name!r}: no row {anchor_row + 1} for RECPart {recpart!r}"
            )
        expected = _row_label(anchor.sheet, anchor_row)
        got = _row_label(sheet, anchor_row)
        if got != expected:
            raise ValueError(
                f"Sheet {sheet.name!r}: row {anchor_row + 1} not aligned with "
                f"anchor {anchor.sheet.name!r} for RECPart {recpart!r}: "
                f"expected {expected!r}, got {got!r}"
            )
        rows[recpart] = anchor_row
    return rows


def _validate_complete_recpart_rows(
    sheet_name: str,
    rows: dict[str, int],
    recparts: set[str],
) -> None:
    missing = sorted(recparts - set(rows))
    if missing:
        raise ValueError(
            f"Sheet {sheet_name!r}: missing RECPart rows from registry: {missing}"
        )


def discover_attribute_sheets(
    workbook: xlrd.book.Book,
    attr_codes: set[str],
    attr_codes_with_unit: set[str],
    recparts: set[str],
    *,
    source_label: str,
) -> list[SheetSpec]:
    specs: list[SheetSpec] = []
    code_sources: dict[str, str] = {}

    for sheet in workbook.sheets():
        code_row = _find_code_row(sheet, attr_codes)
        if code_row is None:
            continue
        code_row_idx, attr_cols, unit_cols = code_row
        name_row_idx = code_row_idx - 1
        unit_row_idx = code_row_idx + 1
        data_start_row_idx = code_row_idx + 2
        if name_row_idx < 0:
            raise ValueError(f"Sheet {sheet.name!r}: code row cannot be first")
        if unit_row_idx >= sheet.nrows:
            raise ValueError(f"Sheet {sheet.name!r}: missing units row after codes")

        direct_recpart_rows = _find_recpart_rows(sheet, recparts, data_start_row_idx)
        for code, col_idx in attr_cols.items():
            source = f"{sheet.name!r}, codes row {code_row_idx + 1}, col {col_idx + 1}"
            prev = code_sources.get(code)
            if prev is not None:
                raise ValueError(f"Attribute {code!r} found in multiple places: {prev}; {source}")
            code_sources[code] = source

        spec = SheetSpec(
            sheet=sheet,
            attr_cols=attr_cols,
            unit_cols=unit_cols,
            recpart_rows=direct_recpart_rows,
            name_row_idx=name_row_idx,
            code_row_idx=code_row_idx,
            unit_row_idx=unit_row_idx,
            data_start_row_idx=data_start_row_idx,
        )
        _validate_header_rows(spec)
        specs.append(spec)

    found_codes = set(code_sources)
    missing_codes = sorted(attr_codes - found_codes)
    if missing_codes:
        raise ValueError(
            f"GT file {source_label}: attributes missing from sheets: {missing_codes}"
        )

    # GT may contain unit columns for attrs without code_unit in attributes_set.
    # Ignore those columns; only enforce unit columns when code_unit is set.
    missing_unit_cols: list[str] = []
    for spec in specs:
        for code in sorted(set(spec.attr_cols) & attr_codes_with_unit):
            if code not in spec.unit_cols:
                missing_unit_cols.append(
                    f"{code} ({spec.sheet.name!r}, codes row {spec.code_row_idx + 1})"
                )
    if missing_unit_cols:
        raise ValueError(
            f"GT file {source_label}: missing unit columns for attrs with code_unit: "
            f"{missing_unit_cols}"
        )

    anchor_specs = [spec for spec in specs if spec.recpart_rows]
    for spec in anchor_specs:
        _validate_complete_recpart_rows(spec.sheet.name, spec.recpart_rows, recparts)
    anchors_with_all = [spec for spec in anchor_specs if set(spec.recpart_rows) >= recparts]
    if not anchors_with_all:
        raise ValueError(
            f"GT file {source_label}: no anchor sheet with all registry RECParts"
        )
    anchor = anchors_with_all[0]

    strict_specs: list[SheetSpec] = []
    for spec in specs:
        if spec.recpart_rows:
            strict_specs.append(spec)
            continue
        rows = _strict_aligned_rows(spec.sheet, anchor, recparts)
        strict_specs.append(
            SheetSpec(
                sheet=spec.sheet,
                attr_cols=spec.attr_cols,
                unit_cols=spec.unit_cols,
                recpart_rows=rows,
                name_row_idx=spec.name_row_idx,
                code_row_idx=spec.code_row_idx,
                unit_row_idx=spec.unit_row_idx,
                data_start_row_idx=spec.data_start_row_idx,
            )
        )
    return strict_specs


def collect_attrs_from_sheet(spec: SheetSpec, data_row_idx: int) -> dict[str, dict]:
    attrs: dict[str, dict] = {}
    sheet = spec.sheet
    for code, col_idx in spec.attr_cols.items():
        value = sheet.cell_value(data_row_idx, col_idx)
        unit_from_header = sheet.cell_value(spec.unit_row_idx, col_idx)
        unit = unit_from_header if unit_from_header and str(unit_from_header).strip() else None
        attr_name = _cell_text(sheet.cell_value(spec.name_row_idx, col_idx)) or None
        if value == "" or (
            isinstance(value, float)
            and value == 0.0
            and sheet.cell_type(data_row_idx, col_idx) == xlrd.XL_CELL_EMPTY
        ):
            value = None
        elif isinstance(value, float) and value == int(value):
            value = int(value)
        attrs[code] = {"attribute_name": attr_name, "value": value, "unit": unit}

        unit_col = spec.unit_cols.get(code)
        if unit_col is None:
            continue
        unit_cell = sheet.cell_value(data_row_idx, unit_col)
        unit_from_header = sheet.cell_value(spec.unit_row_idx, unit_col)
        unit_val = unit_cell if (unit_cell and str(unit_cell).strip()) else unit_from_header
        attrs[code]["unit"] = unit_val if unit_val and str(unit_val).strip() else None
    return attrs


def load_ground_truth_rows(
    gt_path: Path,
    *,
    recpart_to_gid: dict[str, int],
    class_attrs: list[dict],
) -> list[dict]:
    attr_by_id = {attr["attr_id"]: attr for attr in class_attrs}
    # Parse GT for extractable attrs (eval universe) — same idea as legacy for_extract mask.
    extractable = [attr for attr in class_attrs if attr["for_extraction"]]
    attr_codes = {attr["attr_id"] for attr in extractable}
    attr_codes_with_unit = {
        attr["attr_id"] for attr in extractable if attr.get("units") is not None
    }
    code_to_name = {attr["attr_id"]: attr["attr_name"] for attr in extractable}
    recparts = set(recpart_to_gid)

    workbook = xlrd.open_workbook(str(gt_path))
    specs = discover_attribute_sheets(
        workbook,
        attr_codes,
        attr_codes_with_unit,
        recparts,
        source_label=str(gt_path),
    )
    if not specs:
        raise ValueError(f"No attribute sheets found in {gt_path}")

    rows: list[dict] = []
    for recpart, gid in sorted(recpart_to_gid.items(), key=lambda item: item[1]):
        merged: dict[str, dict] = {}
        for spec in specs:
            row_idx = spec.recpart_rows.get(recpart)
            if row_idx is None:
                raise ValueError(f"{gt_path}: no row for RECPart {recpart!r}")
            merged.update(collect_attrs_from_sheet(spec, row_idx))

        missing = sorted(attr_codes - set(merged))
        extra = sorted(set(merged) - attr_codes)
        if missing or extra:
            raise ValueError(
                f"{gt_path}: RECPart={recpart!r} attr mismatch; "
                f"missing={missing}; extra={extra}"
            )

        for attr_id, raw in merged.items():
            meta = attr_by_id[attr_id]
            value = normalize_gt_value(raw["value"], meta["attr_type"])
            unit = resolve_gt_unit(
                units=meta.get("units"),
                value=value,
                raw_unit=raw.get("unit"),
                source=f"{gt_path}: gid={gid}, attr_id={attr_id!r}",
            )
            rows.append(
                {
                    "gid": gid,
                    "attr_id": attr_id,
                    "attr_name": code_to_name.get(attr_id) or raw.get("attribute_name") or attr_id,
                    "value": value,
                    "unit": unit,
                }
            )
    return rows
