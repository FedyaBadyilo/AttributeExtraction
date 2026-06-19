from __future__ import annotations

EXCLUSIONS: dict[str, str] = {
    "attr12090": (
        "pilot_scope: no ground truth in current PDF set "
        "(Максимальный крутящий момент на выходном валу арматуры при перемещении на закрытие)"
    ),
    "attr12091": (
        "pilot_scope: no ground truth in current PDF set "
        "(Максимальный крутящий момент на выходном валу арматуры при перемещении на открытие)"
    ),
    "attr10533": (
        "pilot_policy: no ground truth in current PDF set (Категория сварного соединения)"
    ),
}


def apply_extraction_flags(attr: dict) -> dict:
    exclusion_reason = EXCLUSIONS.get(attr["attr_id"])
    attr["for_extraction"] = exclusion_reason is None
    attr["exclusion_reason"] = exclusion_reason
    return attr
