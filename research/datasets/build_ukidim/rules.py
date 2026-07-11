from __future__ import annotations

EXCLUSIONS: dict[str, str] = {
    "Att-0000000340": "source_for_extract=0: Обозначение продукции (марка) (Англ.)",
    "Att-0000000341": "source_for_extract=0: Обозначение технических условий (ГОСТ, EN, DIN) (Англ.)",
    "Att-0000000385": "source_for_extract=0: Условное обозначение двигателя (Англ.)",
    "Att-0000000749": (
        "source_for_extract=0: Код документа с заданием на разработку "
        "и производство образца продукции (Англ.)"
    ),
    "REC_Protege_Material_En": "source_for_extract=0: Основной конструкционный материал (марка) (Англ.)",
    "REC_Protege_Revision_number": "source_for_extract=0: Извещение об изменении",
    "REC_Protege_str2144": "source_for_extract=0: Наименование МТР (Англ.)",
    "Title": "absent_from_ground_truth_export: Наименование (по ТУ)",
    "TitleEn": "source_for_extract=0: Наименование (Англ.)",
}


def apply_extraction_flags(attr: dict) -> dict:
    exclusion_reason = EXCLUSIONS.get(attr["attr_id"])
    attr["for_extraction"] = exclusion_reason is None
    attr["exclusion_reason"] = exclusion_reason
    return attr
