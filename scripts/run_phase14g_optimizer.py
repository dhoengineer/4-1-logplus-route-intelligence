from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[1]
SRC_DIR = PROJECT_ROOT / "src"

if str(SRC_DIR) not in sys.path:
    sys.path.insert(0, str(SRC_DIR))

from phase14g_optimizer import Phase14GError, run_phase14g


def check_validation_report(input_dir: Path) -> None:
    candidates = [
        input_dir / "phase14g_validation_report.json",
        PROJECT_ROOT
        / "reports"
        / "phase14g"
        / "phase14g_validation_report.json",
    ]

    report_path = next(
        (path for path in candidates if path.exists()),
        None,
    )

    if report_path is None:
        print(
            "WARNING: phase14g_validation_report.json tidak ditemukan. "
            "Modul akan tetap melakukan pemeriksaan struktur input."
        )
        return

    report = json.loads(report_path.read_text(encoding="utf-8"))

    optimizer_ready = report.get("optimizer_ready")
    unresolved_availability = int(
        report.get("unresolved_availability_rows", 0)
    )
    unresolved_fixed_cost = int(
        report.get("unresolved_fixed_cost_rows", 0)
    )

    if optimizer_ready is not True:
        raise Phase14GError(
            "Optimizer belum siap menurut validator: optimizer_ready bukan true."
        )

    if unresolved_availability > 0 or unresolved_fixed_cost > 0:
        raise Phase14GError(
            "Masih terdapat baris availability atau fixed cost yang belum lengkap."
        )

    status = str(report.get("status", ""))
    if "BLOCKED" in status.upper():
        print(
            "WARNING: teks status validator masih mengandung BLOCKED, "
            "tetapi optimizer_ready=true dan unresolved rows=0. "
            "Periksa dan sinkronkan label status validator."
        )

    print("Dataset readiness: PASS")
    print("Availability unresolved:", unresolved_availability)
    print("Fixed cost unresolved:", unresolved_fixed_cost)


def main() -> None:
    parser = argparse.ArgumentParser(
        description=(
            "Run Phase 14G.2 Multi-Shift VRPTW using OR-Tools. "
            "All inputs are SIMULATION ONLY."
        )
    )

    parser.add_argument(
        "--input-dir",
        default=str(
            PROJECT_ROOT
            / "data"
            / "samples"
            / "phase14_bekasi_pilot"
            / "phase14g_inputs"
        ),
        help="Folder input Phase 14G.",
    )
    parser.add_argument(
        "--output-dir",
        default=str(PROJECT_ROOT / "reports" / "phase14g"),
        help="Folder output laporan Phase 14G.",
    )
    parser.add_argument(
        "--session-id",
        default=None,
        help="Opsional: jalankan hanya satu sesi, misalnya SHD-BKS-001.",
    )
    parser.add_argument(
        "--time-limit",
        type=int,
        default=15,
        help="Batas waktu pencarian solver per sesi dalam detik.",
    )
    parser.add_argument(
        "--cost-scenario",
        default="medium_100pct",
        choices=[
            "baseline",
            "template",
            "low_75pct",
            "medium_100pct",
            "high_150pct",
        ],
        help="Skenario fixed cost yang digunakan.",
    )
    parser.add_argument(
        "--waiting-cost-per-min",
        type=int,
        default=150,
        help="Penalti waktu tunggu dalam IDR-equivalent per menit.",
    )

    args = parser.parse_args()

    input_dir = Path(args.input_dir)
    output_dir = Path(args.output_dir)

    if not input_dir.is_absolute():
        input_dir = PROJECT_ROOT / input_dir

    if not output_dir.is_absolute():
        output_dir = PROJECT_ROOT / output_dir

    try:
        check_validation_report(input_dir)

        result = run_phase14g(
            project_dir=PROJECT_ROOT,
            input_dir=input_dir,
            output_dir=output_dir,
            session_id=args.session_id,
            time_limit_seconds=args.time_limit,
            cost_scenario=args.cost_scenario,
            waiting_cost_per_min=args.waiting_cost_per_min,
        )

    except (Phase14GError, FileNotFoundError, ValueError) as exc:
        print("\nPHASE 14G.2 FAILED")
        print(f"Reason: {exc}")
        raise SystemExit(1) from exc

    print("\n" + "=" * 60)
    print("PHASE 14G.2 — MULTI-SHIFT VRPTW")
    print("SIMULATION ONLY")
    print("=" * 60)

    print("Overall status:", result["status"])
    print("Cost scenario:", args.cost_scenario)
    print("Output folder:", result["output_dir"])
    print("Report:", result["report_path"])

    summary = result["session_summary"]

    if not summary.empty:
        columns = [
            "session_id",
            "status",
            "stops_served",
            "vehicles_used",
            "vehicle_shifts_used",
            "total_distance_km",
            "estimated_total_cost_idr",
            "total_wait_min",
            "waiting_cost_idr",
            "objective_cost_idr_equivalent",
        ]

        available_columns = [
            column for column in columns if column in summary.columns
        ]

        print("\nSESSION SUMMARY")
        print(summary[available_columns].to_string(index=False))

    print("\nOutput files:")
    print("- phase14g_route_plan.csv")
    print("- phase14g_vehicle_shift_summary.csv")
    print("- phase14g_session_summary.csv")
    print("- phase14g_run_metadata.json")
    print("- phase14g_optimization_report.md")


if __name__ == "__main__":
    main()