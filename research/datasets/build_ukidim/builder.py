from __future__ import annotations

from pathlib import Path

from research.datasets.build_ukidim import (
    attributes,
    ground_truth,
    io,
    manifest,
    measure_units,
    validate,
)


def build_dataset(
    *,
    manifest_path: Path,
    ukidim_root: Path,
    output_dir: Path,
) -> None:
    pdf_dir = ukidim_root / "pdf"
    meta_root = ukidim_root / "meta"
    dmf_path = ukidim_root / "Единицы измерения из DMF.xlsb"

    examples = manifest.read_manifest(manifest_path)
    manifest.ensure_pdfs_exist(examples, pdf_dir)

    class_codes = sorted({ex["class_code"] for ex in examples})
    validate.validate_class_codes_have_meta(set(class_codes), meta_root)

    measure_groups = measure_units.load_measure_units_groups(dmf_path)

    class_attribute_sets: dict[str, list[dict]] = {}
    for class_code in class_codes:
        class_attribute_sets[class_code] = attributes.load_class_attributes(
            meta_root / class_code / "attributes_set.xlsx",
            measure_unit_groups=measure_groups,
        )

    # recpart → gid mapping kept in memory for GT join
    recpart_to_gid_by_class: dict[str, dict[str, int]] = {}
    for ex in examples:
        by_class = recpart_to_gid_by_class.setdefault(ex["class_code"], {})
        prev = by_class.get(ex["recpart"])
        if prev is not None and prev != ex["gid"]:
            raise ValueError(
                f"RECPart {ex['recpart']!r} maps to multiple gids: {prev} and {ex['gid']}"
            )
        by_class[ex["recpart"]] = ex["gid"]

    ground_truth_rows: list[dict] = []
    for class_code, recpart_to_gid in sorted(recpart_to_gid_by_class.items()):
        gt_path = meta_root / class_code / "ground_truth.xls"
        class_rows = ground_truth.load_ground_truth_rows(
            gt_path,
            recpart_to_gid=recpart_to_gid,
            class_attrs=class_attribute_sets[class_code],
        )
        ground_truth_rows.extend(class_rows)

    examples_out = [
        {
            "eos_id": ex["eos_id"],
            "pdf_filename": ex["pdf_filename"],
            "file_priority": ex["file_priority"],
            "variant_execution_id": ex["variant_execution_id"],
            "class_code": ex["class_code"],
        }
        for ex in examples
    ]

    output_dir.mkdir(parents=True, exist_ok=True)
    io.write_examples_manifest(output_dir / "examples_manifest.json", examples_out)
    io.write_class_attribute_sets(output_dir / "class_attribute_sets.json", class_attribute_sets)
    io.write_ground_truth(output_dir / "ground_truth.jsonl", ground_truth_rows)
