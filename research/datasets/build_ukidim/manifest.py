from __future__ import annotations

from pathlib import Path

from openpyxl import load_workbook

from research.datasets.build_ukidim.ids import assert_no_gid_collisions, recpart_to_gid

MANIFEST_COLUMNS = {
    "Идентификатор ЕОС НСИ": "gid",
    "Имя файла с расширением": "pdf_filename",
    "Номер для обработки": "file_priority",
    "Идентификатор варианта исполнения": "variant_execution_id",
    "Код класса": "class_code",
    "RECPart": "recpart",
}


def _cell_str(value: object) -> str | None:
    if value is None:
        return None
    text = str(value).replace("\xa0", " ").strip()
    return text if text else None


def read_manifest(path: Path) -> list[dict]:
    workbook = load_workbook(path, read_only=True, data_only=True)
    worksheet = workbook.active
    rows = worksheet.iter_rows(values_only=True)
    header = [str(cell).strip() if cell is not None else "" for cell in next(rows)]
    missing = [name for name in MANIFEST_COLUMNS if name not in header]
    if missing:
        workbook.close()
        raise ValueError(f"Manifest {path} missing columns: {missing}; have {header}")
    column_map = {MANIFEST_COLUMNS[name]: header.index(name) for name in MANIFEST_COLUMNS}

    examples: list[dict] = []
    for row in rows:
        if row is None or all(cell is None or str(cell).strip() == "" for cell in row):
            continue
        gid = int(row[column_map["gid"]])
        recpart = _cell_str(row[column_map["recpart"]])
        if not recpart:
            raise ValueError(f"Empty RECPart in manifest row with gid={gid}")
        expected_gid = recpart_to_gid(recpart)
        if gid != expected_gid:
            raise ValueError(
                f"Manifest gid {gid} does not match hash(RECPart={recpart!r})={expected_gid}"
            )
        variant = _cell_str(row[column_map["variant_execution_id"]])
        class_code = _cell_str(row[column_map["class_code"]])
        if not class_code:
            raise ValueError(f"Empty class_code for RECPart={recpart!r}")
        pdf_filename = _cell_str(row[column_map["pdf_filename"]])
        if not pdf_filename:
            raise ValueError(f"Empty pdf_filename for RECPart={recpart!r}")
        examples.append(
            {
                "gid": gid,
                "eos_id": gid,
                "pdf_filename": pdf_filename,
                "file_priority": int(row[column_map["file_priority"]]),
                "variant_execution_id": variant,
                "class_code": class_code,
                "recpart": recpart,
            }
        )

    workbook.close()
    if not examples:
        raise ValueError(f"Manifest {path} has no data rows")

    recpart_to_id = {ex["recpart"]: ex["gid"] for ex in examples}
    assert_no_gid_collisions(recpart_to_id)

    # Same RECPart must keep consistent class_code / gid
    by_recpart: dict[str, dict] = {}
    for ex in examples:
        prev = by_recpart.get(ex["recpart"])
        if prev is None:
            by_recpart[ex["recpart"]] = ex
            continue
        if prev["gid"] != ex["gid"] or prev["class_code"] != ex["class_code"]:
            raise ValueError(
                f"Inconsistent manifest rows for RECPart={ex['recpart']!r}: "
                f"{prev} vs {ex}"
            )

    return examples


def ensure_pdfs_exist(examples: list[dict], pdf_dir: Path) -> None:
    missing = sorted(
        {
            ex["pdf_filename"]
            for ex in examples
            if not (pdf_dir / ex["pdf_filename"]).is_file()
        }
    )
    if missing:
        raise FileNotFoundError(f"Missing PDFs in {pdf_dir}: {missing}")
