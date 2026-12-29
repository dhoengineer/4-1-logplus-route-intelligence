from __future__ import annotations

import argparse
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from src.phase14h4_deadline_scenarios import ScenarioBuildError, build_deadline_scenarios


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Build slack-aware Phase 14H.4 deadline scenarios. SIMULATION ONLY."
    )
    parser.add_argument(
        "--input-dir",
        default="data/samples/phase14_bekasi_pilot/phase14g_inputs",
        help="Read-only Phase 14G input directory.",
    )
    parser.add_argument(
        "--output-dir",
        default="data/samples/phase14_bekasi_pilot/phase14h4_deadline_stress_v2",
        help="New output root, a sibling of the existing phase14h_inputs folder.",
    )
    parser.add_argument(
        "--report-dir",
        default="reports/phase14h/deadline_stress_v2/generator",
        help="New manifest and audit report directory.",
    )
    args = parser.parse_args()

    protected_phase14h = Path("data/samples/phase14_bekasi_pilot/phase14h_inputs").resolve()
    try:
        result = build_deadline_scenarios(
            args.input_dir,
            args.output_dir,
            args.report_dir,
            protected_paths=[protected_phase14h],
        )
    except ScenarioBuildError as exc:
        print("\nPHASE 14H.4 DEADLINE V2 GENERATOR FAILED")
        print("Reason:", exc)
        return 1

    print("=" * 68)
    print("PHASE 14H.4 - SLACK-AWARE DEADLINE STRESS GENERATOR V2")
    print("=" * 68)
    print("Status:", result["status"])
    print("Scenarios:", result["scenario_count"])
    print("Phase 14G source unchanged:", result["source_unchanged"])
    print("Existing Phase 14H input unchanged:", result["protected_paths_unchanged"])
    print("Output:", result["output_dir"])
    print("Manifest JSON:", result["manifest_json"])
    print("Manifest CSV:", result["manifest_csv"])
    for name, info in result["scenarios"].items():
        print(f"\n{name}")
        print("  Status:", info["status"])
        print("  Time-window rows:", info["time_window_rows"])
        print("  Date-only rows unchanged:", info["date_only_rows_unchanged"])
        print("  Infeasible windows:", info["mathematically_infeasible_time_windows"])
        if info["kind"] == "valid_slack_capped_deadline_stress":
            print("  Requested reduction:", info["requested_reduction_min"], "minutes")
            print("  Stops capped by slack:", info["stops_capped_by_slack"])
        else:
            print("  Target:", info["target_session_id"], info["target_stop_id"])
            print("  Slack before/after:", info["available_slack_before_min"], "/", info["slack_after_min"], "minutes")
    print("\nReport label: SIMULATION ONLY")
    print("=" * 68)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
