from __future__ import annotations

from pathlib import Path

import pytest
from openpyxl import Workbook

from research.datasets.build_ukidim.ground_truth import (
    is_null_like,
    normalize_gt_value,
    resolve_gt_unit,
)
from research.datasets.build_ukidim.ids import assert_no_gid_collisions, recpart_to_gid
from research.datasets.build_ukidim.manifest import read_manifest


def test_recpart_to_gid_stable_and_positive() -> None:
    gid = recpart_to_gid("RECPart-1897379")
    assert gid == recpart_to_gid("RECPart-1897379")
    assert gid > 0
    assert gid < (1 << 53)


def test_recpart_to_gid_strips_whitespace() -> None:
    assert recpart_to_gid("RECPart-1") == recpart_to_gid("  RECPart-1  ")


def test_assert_no_gid_collisions_passes_for_unique_map() -> None:
    mapping = {
        "RECPart-1": recpart_to_gid("RECPart-1"),
        "RECPart-2": recpart_to_gid("RECPart-2"),
    }
    assert_no_gid_collisions(mapping)


def test_normalize_gt_value_null_like_and_zero() -> None:
    assert is_null_like("-")
    assert is_null_like("н/д")
    assert normalize_gt_value("-", "string") is None
    assert normalize_gt_value(0, "number") is None
    assert normalize_gt_value(0.0, "number") is None


def test_normalize_gt_value_number_bool_enum_pipe() -> None:
    assert normalize_gt_value("12,5", "number") == 12.5
    assert normalize_gt_value("Да", "bool") is True
    assert normalize_gt_value("нет", "bool") is False
    assert normalize_gt_value("A|B", "enum") == "A или B"
    assert normalize_gt_value("A|-|B", "enum") == "A или B"


def test_resolve_gt_unit_requires_unit_for_non_null_value() -> None:
    assert resolve_gt_unit(units=None, value=12, raw_unit=None, source="x") is None
    assert resolve_gt_unit(units=["кг"], value=None, raw_unit=None, source="x") is None
    assert resolve_gt_unit(units=["кг"], value=12, raw_unit="кг", source="x") == "кг"
    with pytest.raises(ValueError, match="missing unit"):
        resolve_gt_unit(units=["кг"], value=12, raw_unit=None, source="x: attr_id='a1'")


def test_read_manifest_fixture(tmp_path: Path) -> None:
    path = tmp_path / "manifest.xlsx"
    wb = Workbook()
    ws = wb.active
    ws.append(
        [
            "Идентификатор ЕОС НСИ",
            "Имя файла с расширением",
            "Номер для обработки",
            "Идентификатор варианта исполнения",
            "Код класса",
            "RECPart",
        ]
    )
    recpart = "RECPart-TEST-1"
    gid = recpart_to_gid(recpart)
    ws.append([gid, "doc.pdf", 0, None, "bak", recpart])
    ws.append([gid, "doc-supp.pdf", 1, "exec-1", "bak", recpart])
    wb.save(path)

    examples = read_manifest(path)
    assert len(examples) == 2
    assert examples[0]["eos_id"] == gid
    assert examples[0]["recpart"] == recpart
    assert examples[0]["class_code"] == "bak"
    assert examples[1]["file_priority"] == 1
    assert examples[1]["variant_execution_id"] == "exec-1"
