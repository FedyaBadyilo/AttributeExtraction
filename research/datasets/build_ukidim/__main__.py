from __future__ import annotations

import argparse
from pathlib import Path

from infra.config.loader import _project_root
from research.datasets.build_ukidim.builder import build_dataset

DEFAULT_UKIDIM_ROOT = _project_root / "data.local/input_data_ukidim"
DEFAULT_MANIFEST = _project_root / "data.local/input_data_handmade/ukidim_pdf_files_manifest.xlsx"
DEFAULT_OUTPUT = _project_root / "research/datasets/processed/ukidim"


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Build processed ukidim dataset artifacts from Excel/RECPart inputs."
    )
    parser.add_argument(
        "--manifest-path",
        type=Path,
        default=DEFAULT_MANIFEST,
        help="Path to ukidim_pdf_files_manifest.xlsx",
    )
    parser.add_argument(
        "--ukidim-root",
        type=Path,
        default=DEFAULT_UKIDIM_ROOT,
        help="Root of input_data_ukidim (pdf/, meta/, DMF)",
    )
    parser.add_argument(
        "--output-dir",
        type=Path,
        default=DEFAULT_OUTPUT,
        help="Directory for processed ukidim artifacts",
    )
    args = parser.parse_args()

    build_dataset(
        manifest_path=args.manifest_path.resolve(),
        ukidim_root=args.ukidim_root.resolve(),
        output_dir=args.output_dir.resolve(),
    )


if __name__ == "__main__":
    main()
