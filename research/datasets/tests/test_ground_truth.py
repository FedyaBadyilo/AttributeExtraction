from __future__ import annotations

from research.datasets.build.ground_truth import (
    is_empty_ground_truth_value,
    normalize_ground_truth_row,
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
