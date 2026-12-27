from __future__ import annotations

import argparse
import json
from pathlib import Path

import sys

PROJECT_ROOT = Path(__file__).resolve().parents[1]
SRC_DIR = PROJECT_ROOT / "src"

if str(SRC_DIR) not in sys.path:
    sys.path.insert(0, str(SRC_DIR))

from phase14g_dataset import validate_phase14g_dataset


def main() -> None:
    parser = argparse.ArgumentParser(description="Validate Phase 14G simulation dataset.")
    parser.add_argument("--dataset-dir", default="data/samples/phase14_bekasi_pilot/phase14g_inputs")
    args = parser.parse_args()

    result = validate_phase14g_dataset(args.dataset_dir)
    print("SIMULATION ONLY — Phase 14G dataset validation")
    print(json.dumps(result, indent=2))
    report_path = Path(args.dataset_dir) / "phase14g_validation_report.json"
    report_path.write_text(json.dumps(result, indent=2), encoding="utf-8")
    print("Report:", report_path.resolve())


if __name__ == "__main__":
    main()
