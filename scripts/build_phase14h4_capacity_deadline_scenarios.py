from __future__ import annotations

import argparse
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from src.phase14h4_scenarios import ScenarioBuildError, build_scenarios


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Build Phase 14H.4 capacity and deadline stress scenarios. SIMULATION ONLY."
    )
    parser.add_argument(
        "--input-dir",
        default="data/samples/phase14_bekasi_pilot/phase14g_inputs",
        help="Folder input Phase 14G (default: data/samples/phase14_bekasi_pilot/phase14g_inputs).",
    )
    parser.add_argument(
        "--output-dir",
        default="data/samples/phase14_bekasi_pilot/phase14h_inputs/capacity_deadline_stress",
        help="Folder output skenario Phase 14H.4.",
    )
    parser.add_argument(
        "--report-dir",
        default="reports/phase14h/capacity_deadline_stress/generator",
        help="Folder manifest dan audit generator.",
    )
    parser.add_argument(
        "--overwrite",
        action="store_true",
        help="Ganti empat folder output skenario yang sudah ada secara eksplisit.",
    )
    args = parser.parse_args()

    try:
        result = build_scenarios(
            args.input_dir,
            args.output_dir,
            args.report_dir,
            overwrite=args.overwrite,
        )
    except ScenarioBuildError as exc:
        print("\nPHASE 14H.4 GENERATOR FAILED")
        print("Reason:", exc)
        return 1

    print("=" * 64)
    print("PHASE 14H.4 - CAPACITY & DEADLINE STRESS SCENARIO GENERATOR")
    print("=" * 64)
    print("Status:", result["status"])
    print("Scenarios:", result["scenario_count"])
    print("Phase 14G source unchanged:", result["source_unchanged"])
    print("Input scenarios:", result["output_dir"])
    print("Manifest JSON:", result["manifest_json"])
    print("Manifest CSV:", result["manifest_csv"])
    print("Report label: SIMULATION ONLY")
    for name, scenario in result["scenarios"].items():
        if scenario["kind"] == "capacity":
            print(
                f"- {name}: factor={scenario['capacity_factor']}, "
                f"availability rows={scenario['rows']}, modified rows={scenario['rows_transformed']}, "
                "both weight+volume capacity"
            )
        else:
            print(
                f"- {name}: deadline advanced={scenario['deadline_advanced_min']} min, "
                f"time_window modified={scenario['time_window_rows_transformed']}, "
                f"date_only unchanged={scenario['date_only_rows_unchanged']}, "
                f"mathematically infeasible={scenario['mathematically_infeasible_time_windows']}, "
                f"stops={';'.join(scenario['infeasible_stop_ids']) or 'none'}"
            )
    print("=" * 64)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
