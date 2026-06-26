from __future__ import annotations

from research.datasets.build.ground_truth import (
    is_empty_ground_truth_value,
    normalize_ground_truth_row,
    parse_nci_range_value,
)


def test_empty_ground_truth_placeholders() -> None:
    for value in (None, "", "   ", "-", "—", " -‡- ", "n/a", "Н/Д"):
        assert is_empty_ground_truth_value(value)


def test_non_empty_ground_truth_value() -> None:
    assert not is_empty_ground_truth_value("0‡300")
    assert not is_empty_ground_truth_value("4")


def test_normalize_ground_truth_row_clears_empty_value() -> None:
    row = {"gid": 1, "attr_id": "a1", "attr_name": "Attr", "value": "-"}

    assert normalize_ground_truth_row(row) == {
        "gid": 1,
        "attr_id": "a1",
        "attr_name": "Attr",
        "value": None,
    }
    assert row["value"] == "-"


def test_parse_nci_range_value() -> None:
    assert parse_nci_range_value("0,12‡0,12") == [0.12, 0.12]
    assert parse_nci_range_value("00‡300") == [0.0, 300.0]
    assert parse_nci_range_value("0‡70") == [0.0, 70.0]


def test_normalize_ground_truth_row_parses_range() -> None:
    row = {
        "gid": 1,
        "attr_id": "attr6526",
        "attr_name": "Мощность привода",
        "value": "0,12‡0,12",
    }

    assert normalize_ground_truth_row(row, attr_type="Диапазон") == {
        "gid": 1,
        "attr_id": "attr6526",
        "attr_name": "Мощность привода",
        "value": [0.12, 0.12],
    }


def test_normalize_ground_truth_row_keeps_non_range_value() -> None:
    row = {"gid": 1, "attr_id": "a1", "attr_name": "Attr", "value": "0,12‡0,12"}

    assert normalize_ground_truth_row(row, attr_type="Строка") == row
