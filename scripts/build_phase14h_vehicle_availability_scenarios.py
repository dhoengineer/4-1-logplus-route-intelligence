from __future__ import annotations

import argparse
import sys
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[1]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from src.phase14h_availability_scenarios import build_availability_scenarios


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Build Phase 14H.3 vehicle-availability stress scenarios. SIMULATION ONLY."
    )
    parser.add_argument(
        "--input-dir",
        default="data/samples/phase14_bekasi_pilot/phase14g_inputs",
        help="Immutable Phase 14G source input directory.",
    )
    parser.add_argument(
        "--output-root",
        default="data/samples/phase14_bekasi_pilot/phase14h_inputs/vehicle_availability_stress",
        help="Root directory for generated availability scenarios.",
    )
    parser.add_argument(
        "--report-dir",
        default="reports/phase14h/vehicle_availability_stress/generator",
        help="Directory for scenario manifests.",
    )
    parser.add_argument(
        "--overwrite",
        action="store_true",
        help="Replace existing scenario folders and manifests after validation.",
    )
    return parser.parse_args()


def main() -> int:
    args = parse_args()
    try:
        result = build_availability_scenarios(
            input_dir=args.input_dir,
            output_root=args.output_root,
            report_dir=args.report_dir,
            overwrite=args.overwrite,
        )
    except Exception as exc:
        print("Status: GENERATOR_FAILED")
        print(f"Error: {exc}")
        return 1

    print("=" * 64)
    print("PHASE 14H.3 - VEHICLE AVAILABILITY STRESS SCENARIO GENERATOR")
    print("=" * 64)
    print(f"Status: {result['status']}")
    print(f"Scenarios: {result['scenario_count']}")
    print(f"Source availability rows: {result['source_rows']}")
    print("Candidate vehicle IDs per session: 4 (preserved)")
    print("Availability rows per scenario: 48 (preserved)")
    print("Source Phase 14G: unchanged")
    print(f"Manifest JSON: {result['manifest_json']}")
    print(f"Manifest CSV: {result['manifest_csv']}")
    print("Report label: SIMULATION ONLY")
    for scenario in result["scenarios"]:
        print(
            f"- {scenario['scenario_id']}: disabled={scenario['unavailable_vehicle_id']} "
            f"({scenario['unavailable_vehicle_type']}), "
            f"zero-capacity rows={scenario['vehicle_shift_rows_disabled']}, "
            f"total rows={scenario['availability_rows_total']}, "
            f"candidate vehicles/session={scenario['candidate_vehicles_per_session']}, "
            f"non-availability files unchanged={scenario['non_availability_files_unchanged']}"
        )
    print("=" * 64)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
