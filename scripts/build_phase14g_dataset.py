from __future__ import annotations

import argparse
import json
from pathlib import Path

import sys

PROJECT_ROOT = Path(__file__).resolve().parents[1]
SRC_DIR = PROJECT_ROOT / "src"

if str(SRC_DIR) not in sys.path:
    sys.path.insert(0, str(SRC_DIR))

from phase14g_dataset import build_phase14g_dataset


def main() -> None:
    parser = argparse.ArgumentParser(description="Build isolated Phase 14G Bekasi simulation inputs.")
    parser.add_argument("--source-csv", required=True, help="Path to pilot_bekasi_multidrop_delivery-v2.csv")
    parser.add_argument("--output-dir", default="data/samples/phase14_bekasi_pilot/phase14g_inputs")
    parser.add_argument("--phase14c-dir", default="data/samples/phase14_bekasi_pilot")
    parser.add_argument("--overwrite", action="store_true")
    args = parser.parse_args()

    result = build_phase14g_dataset(
        source_csv=args.source_csv,
        output_dir=args.output_dir,
        phase14c_dir=args.phase14c_dir,
        overwrite=args.overwrite,
    )
    print("SIMULATION ONLY — Phase 14G dataset build completed.")
    print(json.dumps(result, indent=2))
    print("Output:", Path(args.output_dir).resolve())


if __name__ == "__main__":
    main()
