from __future__ import annotations

from pathlib import Path
from typing import Any

import pandas as pd

SHEET_STATUS = "Статус DMF на дату"
HEADER_ROW = 4
DATA_START_ROW = 6

REQUIRED_AFTER_RENAME = (
    "Код DMF",
    "Обозначение ЕИ (рус.)",
    "Наименование группы ЕИ (рус.)",
    "Наименование группы ЕИ (англ.)",
)


def _unique_columns(row: pd.Series) -> list[str]:
    cols: list[str] = []
    seen: dict[str, int] = {}
    for i, c in enumerate(row):
        c = str(c).strip() if pd.notna(c) else f"col_{i}"
        if c in seen:
            seen[c] += 1
            cols.append(f"{c}__{seen[c]}")
        else:
            seen[c] = 0
            cols.append(c)
    return cols


def _load_status_dataframe(path: Path) -> pd.DataFrame:
    xl = pd.ExcelFile(path, engine="pyxlsb")
    if SHEET_STATUS not in xl.sheet_names:
        raise ValueError(f"В {path} нет листа {SHEET_STATUS!r}, есть: {xl.sheet_names!r}")
    raw = pd.read_excel(path, sheet_name=SHEET_STATUS, header=None, engine="pyxlsb")
    if raw.shape[0] <= DATA_START_ROW:
        raise ValueError(f"Лист {SHEET_STATUS}: недостаточно строк ({raw.shape[0]})")
    colnames = _unique_columns(raw.iloc[HEADER_ROW])
    df = raw.iloc[DATA_START_ROW:].copy()
    df.columns = colnames
    df = df.dropna(how="all")
    missing = [c for c in REQUIRED_AFTER_RENAME if c not in df.columns]
    if missing:
        raise ValueError(f"Лист {SHEET_STATUS}: нет колонок {missing}; есть: {list(df.columns)}")
    return df


def load_measure_units_groups(path: Path) -> dict[str, Any]:
    """Return DMF groups keyed by DSN code (in-memory only)."""
    if not path.exists():
        raise FileNotFoundError(f"Файл справочника единиц не найден: {path}")
    df = _load_status_dataframe(path)
    groups: dict[str, Any] = {}
    for _, row in df.iterrows():
        dsn = str(row["Код DMF"]).strip() if pd.notna(row["Код DMF"]) else ""
        if not dsn or dsn.lower() == "nan":
            continue
        sym_ru = (
            str(row["Обозначение ЕИ (рус.)"]).strip()
            if pd.notna(row["Обозначение ЕИ (рус.)"])
            else ""
        )
        name_ru = (
            str(row["Наименование группы ЕИ (рус.)"]).strip()
            if pd.notna(row["Наименование группы ЕИ (рус.)"])
            else ""
        )
        name_en = (
            str(row["Наименование группы ЕИ (англ.)"]).strip()
            if pd.notna(row["Наименование группы ЕИ (англ.)"])
            else ""
        )
        if dsn not in groups:
            groups[dsn] = {
                "name_ru": name_ru,
                "name_en": name_en,
                "units": [],
            }
        groups[dsn]["units"].append({"symbol_ru": sym_ru})
    return groups


def unit_symbols_for_dsn(groups: dict[str, Any], dsn: str) -> list[str]:
    group = groups.get(dsn)
    if group is None:
        raise ValueError(f"Код группы DSN {dsn!r} отсутствует в справочнике DMF")
    return [u["symbol_ru"] for u in (group.get("units") or []) if u.get("symbol_ru")]
