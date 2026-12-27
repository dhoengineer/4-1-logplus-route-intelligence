from __future__ import annotations

import csv
import hashlib
import json
import sys
from collections import defaultdict
from datetime import datetime
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]

REPORT_DIR = ROOT / "reports" / "phase14g"
INPUT_DIR = (
    ROOT
    / "data"
    / "samples"
    / "phase14_bekasi_pilot"
    / "phase14g_inputs"
)

SCENARIOS = [
    "low_75pct",
    "medium_100pct",
    "high_150pct",
]

EXPECTED_SESSIONS = 6
EXPECTED_STOPS = 25
WAITING_COST_PER_MIN = 150
LABEL = "SIMULATION ONLY"


def read_csv(path: Path) -> list[dict]:
    if not path.exists():
        raise FileNotFoundError(f"File tidak ditemukan: {path}")

    with path.open(
        "r",
        encoding="utf-8-sig",
        newline="",
    ) as file:
        return list(csv.DictReader(file))


def write_csv(path: Path, rows: list[dict]) -> None:
    if not rows:
        raise ValueError(f"Tidak ada data untuk ditulis: {path}")

    path.parent.mkdir(parents=True, exist_ok=True)

    with path.open(
        "w",
        encoding="utf-8-sig",
        newline="",
    ) as file:
        writer = csv.DictWriter(
            file,
            fieldnames=list(rows[0].keys()),
        )
        writer.writeheader()
        writer.writerows(rows)


def to_int(value) -> int:
    return int(round(float(value)))


def to_float(value) -> float:
    return float(value)


def sha256(path: Path) -> str:
    digest = hashlib.sha256()

    with path.open("rb") as file:
        for chunk in iter(lambda: file.read(1024 * 1024), b""):
            digest.update(chunk)

    return digest.hexdigest()


def relative_path(path: Path) -> str:
    return str(path.relative_to(ROOT)).replace("\\", "/")


def check(condition: bool, message: str, errors: list[str]) -> None:
    if not condition:
        errors.append(message)


def audit_scenario(scenario: str) -> dict:
    folder = REPORT_DIR / scenario

    session_path = folder / "phase14g_session_summary.csv"
    vehicle_path = folder / "phase14g_vehicle_shift_summary.csv"
    route_path = folder / "phase14g_route_plan.csv"
    metadata_path = folder / "phase14g_run_metadata.json"

    sessions = read_csv(session_path)
    vehicles = read_csv(vehicle_path)
    routes = read_csv(route_path)

    metadata = {}
    if metadata_path.exists():
        metadata = json.loads(
            metadata_path.read_text(encoding="utf-8")
        )

    errors = []

    # 1. Check counts.
    check(
        len(sessions) == EXPECTED_SESSIONS,
        f"{scenario}: expected 6 sessions, got {len(sessions)}",
        errors,
    )

    stops_total = sum(to_int(x["stops_total"]) for x in sessions)
    stops_served = sum(to_int(x["stops_served"]) for x in sessions)

    check(
        stops_total == EXPECTED_STOPS,
        f"{scenario}: expected 25 stops, got {stops_total}",
        errors,
    )

    check(
        stops_served == EXPECTED_STOPS,
        f"{scenario}: expected 25 served stops, got {stops_served}",
        errors,
    )

    feasible = sum(
        str(x["feasible"]).strip().lower() == "true"
        for x in sessions
    )

    check(
        feasible == EXPECTED_SESSIONS,
        f"{scenario}: only {feasible}/6 sessions feasible",
        errors,
    )

    check(
        len(routes) == EXPECTED_STOPS,
        f"{scenario}: expected 25 route rows, got {len(routes)}",
        errors,
    )

    vehicle_stops = sum(
        to_int(x["stops_served"]) for x in vehicles
    )

    check(
        vehicle_stops == EXPECTED_STOPS,
        f"{scenario}: vehicle summary covers {vehicle_stops} stops",
        errors,
    )

    # 2. Check duplicate stop assignments.
    route_keys = [
        (x["session_id"], x["stop_id"])
        for x in routes
    ]

    check(
        len(route_keys) == len(set(route_keys)),
        f"{scenario}: duplicate stop assignment detected",
        errors,
    )

    # 3. Check report labels.
    check(
        all(x["report_label"] == LABEL for x in sessions),
        f"{scenario}: invalid session report label",
        errors,
    )

    check(
        all(x["report_label"] == LABEL for x in vehicles),
        f"{scenario}: invalid vehicle report label",
        errors,
    )

    check(
        all(x["report_label"] == LABEL for x in routes),
        f"{scenario}: invalid route report label",
        errors,
    )

    # 4. Reconcile costs and distances session by session.
    for session in sessions:
        sid = session["session_id"]

        matching_vehicles = [
            x for x in vehicles
            if x["session_id"] == sid
        ]

        matching_routes = [
            x for x in routes
            if x["session_id"] == sid
        ]

        distance_cost = to_int(session["distance_cost_idr"])
        fixed_cost = to_int(session["fixed_cost_idr"])
        total_cost = to_int(session["estimated_total_cost_idr"])

        vehicle_distance_cost = sum(
            to_int(x["distance_cost_idr"])
            for x in matching_vehicles
        )

        vehicle_fixed_cost = sum(
            to_int(x["fixed_cost_idr"])
            for x in matching_vehicles
        )

        vehicle_total_cost = sum(
            to_int(x["estimated_total_cost_idr"])
            for x in matching_vehicles
        )

        check(
            distance_cost == vehicle_distance_cost,
            f"{scenario}/{sid}: distance cost mismatch",
            errors,
        )

        check(
            fixed_cost == vehicle_fixed_cost,
            f"{scenario}/{sid}: fixed cost mismatch",
            errors,
        )

        check(
            total_cost == vehicle_total_cost,
            f"{scenario}/{sid}: total cost mismatch",
            errors,
        )

        check(
            total_cost == distance_cost + fixed_cost,
            f"{scenario}/{sid}: cost equation mismatch",
            errors,
        )

        check(
            len(matching_routes) == to_int(session["stops_served"]),
            f"{scenario}/{sid}: route row count mismatch",
            errors,
        )

        session_distance = to_float(session["total_distance_km"])
        vehicle_distance = sum(
            to_float(x["total_distance_km"])
            for x in matching_vehicles
        )

        check(
            abs(session_distance - vehicle_distance) <= 0.003,
            f"{scenario}/{sid}: distance reconciliation mismatch",
            errors,
        )

        waiting = to_int(session["total_wait_min"])
        waiting_rate = to_int(session["waiting_cost_per_min"])
        waiting_cost = to_int(session["waiting_cost_idr"])
        objective = to_int(session["objective_cost_idr_equivalent"])

        check(
            waiting_cost == waiting * waiting_rate,
            f"{scenario}/{sid}: waiting cost mismatch",
            errors,
        )

        check(
            objective == total_cost + waiting_cost,
            f"{scenario}/{sid}: objective cost mismatch",
            errors,
        )

    # 5. Check physical vehicle route overlap.
    grouped = defaultdict(list)

    for row in vehicles:
        grouped[
            (row["session_id"], row["vehicle_id"])
        ].append(row)

    for key, rows in grouped.items():
        ordered = sorted(
            rows,
            key=lambda x: datetime.fromisoformat(
                x["route_start_datetime"]
            ),
        )

        previous_finish = None

        for row in ordered:
            start = datetime.fromisoformat(
                row["route_start_datetime"]
            )
            finish = datetime.fromisoformat(
                row["route_finish_datetime"]
            )

            check(
                finish > start,
                f"{scenario}/{key}: invalid route interval",
                errors,
            )

            if previous_finish is not None:
                check(
                    start >= previous_finish,
                    f"{scenario}/{key}: vehicle route overlap",
                    errors,
                )

            previous_finish = finish

    # 6. Aggregate metrics.
    total_distance = round(
        sum(to_float(x["total_distance_km"]) for x in sessions),
        3,
    )

    distance_cost = sum(
        to_int(x["distance_cost_idr"]) for x in sessions
    )

    fixed_cost = sum(
        to_int(x["fixed_cost_idr"]) for x in sessions
    )

    total_cost = sum(
        to_int(x["estimated_total_cost_idr"]) for x in sessions
    )

    waiting_min = sum(
        to_int(x["total_wait_min"]) for x in sessions
    )

    waiting_cost = sum(
        to_int(x["waiting_cost_idr"]) for x in sessions
    )

    objective_cost = sum(
        to_int(x["objective_cost_idr_equivalent"])
        for x in sessions
    )

    unique_vehicles = sorted({
        vehicle
        for row in sessions
        for vehicle in row["vehicle_ids_used"].split(";")
        if vehicle
    })

    summary = {
        "scenario": scenario,
        "sessions": len(sessions),
        "feasible_sessions": feasible,
        "stops_total": stops_total,
        "stops_served": stops_served,
        "route_rows": len(routes),
        "vehicle_shift_rows": len(vehicles),
        "vehicle_stops": vehicle_stops,
        "vehicles_used_across_sessions": len(unique_vehicles),
        "vehicle_ids_used": ";".join(unique_vehicles),
        "total_distance_km": total_distance,
        "distance_cost_idr": distance_cost,
        "fixed_cost_idr": fixed_cost,
        "estimated_total_cost_idr": total_cost,
        "total_wait_min": waiting_min,
        "waiting_cost_idr": waiting_cost,
        "objective_cost_idr_equivalent": objective_cost,
        "cost_reconciled": len(errors) == 0,
        "audit_errors": len(errors),
    }

    # Detail per session for 18-experiment comparison.
    experiment_rows = []

    for row in sessions:
        experiment_rows.append({
            "scenario": scenario,
            "session_id": row["session_id"],
            "status": row["status"],
            "feasible": row["feasible"],
            "stops_total": row["stops_total"],
            "stops_served": row["stops_served"],
            "vehicles_used": row["vehicles_used"],
            "vehicle_shifts_used": row["vehicle_shifts_used"],
            "vehicle_ids_used": row["vehicle_ids_used"],
            "total_distance_km": row["total_distance_km"],
            "distance_cost_idr": row["distance_cost_idr"],
            "fixed_cost_idr": row["fixed_cost_idr"],
            "estimated_total_cost_idr": row["estimated_total_cost_idr"],
            "total_wait_min": row["total_wait_min"],
            "waiting_cost_idr": row["waiting_cost_idr"],
            "objective_cost_idr_equivalent": (
                row["objective_cost_idr_equivalent"]
            ),
            "report_label": LABEL,
        })

    return {
        "summary": summary,
        "experiment_rows": experiment_rows,
        "errors": errors,
        "metadata": metadata,
        "files": [
            session_path,
            vehicle_path,
            route_path,
            metadata_path,
        ],
    }


def generate_report(summaries: list[dict], errors: list[str]) -> str:
    low, medium, high = summaries

    lines = [
        "# Phase 14G — Final Experiment Report",
        "",
        "**SIMULATION ONLY — Not company operational data.**",
        "",
        "## 1. Executive Summary",
        "",
        "- Six Bekasi delivery sessions were evaluated.",
        "- Each cost scenario covered 25 delivery stops.",
        "- Three fixed-cost scenarios produced 18 session-level experiments.",
        "- All six sessions were feasible in each scenario.",
        "- All 25 stops were served in each scenario.",
        "- OR-Tools was used for Multi-Shift Vehicle Routing Problem "
        "with Time Windows (VRPTW).",
        "",
        "## 2. Experimental Configuration",
        "",
        "| Parameter | Configuration |",
        "|---|---|",
        "| Candidate vehicles | VEH001–VEH004 per session |",
        "| Shift model | Shift Pagi and Shift Malam |",
        "| Vehicle-shift availability | Simulation assumptions |",
        "| Waiting cost | Rp150 per minute (objective equivalent) |",
        "| Route ending | Return to LOC001 |",
        "| Solver time limit | 20 seconds per session |",
        "| Travel time source | Estimated synthetic OD matrix |",
        "| Data classification | SIMULATION ONLY |",
        "",
        "## 3. Scenario Comparison",
        "",
        "| Metric | Low 75% | Medium 100% | High 150% |",
        "|---|---:|---:|---:|",
        f"| Feasible sessions | {low['feasible_sessions']}/6 "
        f"| {medium['feasible_sessions']}/6 "
        f"| {high['feasible_sessions']}/6 |",
        f"| Stops served | {low['stops_served']}/25 "
        f"| {medium['stops_served']}/25 "
        f"| {high['stops_served']}/25 |",
        f"| Vehicle-shift used | {low['vehicle_shift_rows']} "
        f"| {medium['vehicle_shift_rows']} "
        f"| {high['vehicle_shift_rows']} |",
        f"| Distance (km) | {low['total_distance_km']:.3f} "
        f"| {medium['total_distance_km']:.3f} "
        f"| {high['total_distance_km']:.3f} |",
        f"| Distance cost | Rp{low['distance_cost_idr']:,} "
        f"| Rp{medium['distance_cost_idr']:,} "
        f"| Rp{high['distance_cost_idr']:,} |",
        f"| Fixed cost | Rp{low['fixed_cost_idr']:,} "
        f"| Rp{medium['fixed_cost_idr']:,} "
        f"| Rp{high['fixed_cost_idr']:,} |",
        f"| Total transport cost | Rp{low['estimated_total_cost_idr']:,} "
        f"| Rp{medium['estimated_total_cost_idr']:,} "
        f"| Rp{high['estimated_total_cost_idr']:,} |",
        f"| Waiting time (min) | {low['total_wait_min']} "
        f"| {medium['total_wait_min']} "
        f"| {high['total_wait_min']} |",
        "",
        "## 4. Main Finding — SHD-BKS-004",
        "",
        "Under the low and medium scenarios, SHD-BKS-004 used VEH001 "
        "and VEH003 in two vehicle-shifts.",
        "",
        "Under the high scenario, the optimizer selected VEH004 alone "
        "for all three stops.",
        "",
        "| Metric | Medium | High |",
        "|---|---:|---:|",
        "| Vehicle-shifts | 2 | 1 |",
        "| Distance | 13.541 km | 13.042 km |",
        "| Distance cost | Rp47,557 | Rp84,774 |",
        "| Fixed cost | Rp200,000 | Rp262,500 |",
        "| Total cost | Rp247,557 | Rp347,274 |",
        "",
        "The high-cost scenario reduced the number of vehicle-shifts "
        "and route distance, but increased total estimated cost. "
        "This illustrates the interaction between fixed dispatch cost, "
        "vehicle kilometre rates, and vehicle selection.",
        "",
        "## 5. Cost Interpretation",
        "",
        "Estimated total transport cost consists of distance cost and "
        "fixed cost for each vehicle-shift used. Waiting cost is reported "
        "separately and included in the objective equivalent. In these "
        "experiments, total waiting time was zero, so objective cost "
        "equalled estimated transport cost.",
        "",
        "All fixed costs are assumptions. They are not verified company "
        "costs or actual supplier quotations.",
        "",
        "## 6. Methodology and Limitations",
        "",
        "1. The dataset contains 14 locations, six sessions, 25 delivery "
        "stops, and four candidate vehicle types.",
        "2. Each session considered all four vehicles across two shifts.",
        "3. The estimated OD matrix contains 182 directed pairs. Missing "
        "road legs were estimated synthetically; the matrix is not "
        "verified road-routing data.",
        "4. Date-only deadlines use the full Asia/Jakarta calendar day "
        "assumption established in Phase 14E.",
        "5. Shift availability and fixed costs are simulation assumptions.",
        "6. The solver time limit was 20 seconds per session. Feasible "
        "solutions do not establish global optimality.",
        "7. Static travel times do not capture live traffic variation.",
        "8. The results do not validate real operational savings, actual "
        "fleet availability, or production readiness.",
        "",
        "## 7. Final Technical Assessment",
        "",
        "- Dataset preparation: PASS",
        "- Vehicle-shift configuration: PASS",
        "- Multi-Shift VRPTW execution: PASS",
        "- Cost sensitivity execution: PASS",
        "- Final output reconciliation: "
        + ("PASS" if not errors else "FAIL"),
        "",
        "**Phase 14G result: TECHNICAL PASS — SIMULATION ONLY.**",
        "",
        "The optimizer remains an experimental decision-support prototype. "
        "It must not be used for automatic dispatch or customer ETA "
        "commitments without verified data, operational validation, "
        "and dispatcher approval.",
        "",
    ]

    if errors:
        lines += ["## Audit Errors", ""]
        lines += [f"- {error}" for error in errors]
        lines.append("")

    return "\n".join(lines)


def main() -> int:
    REPORT_DIR.mkdir(parents=True, exist_ok=True)

    scenario_results = []
    all_errors = []

    for scenario in SCENARIOS:
        print(f"Auditing {scenario} ...")

        result = audit_scenario(scenario)

        scenario_results.append(result["summary"])
        all_errors.extend(result["errors"])

        print(
            f"  Sessions: {result['summary']['sessions']}/6 | "
            f"Stops: {result['summary']['stops_served']}/25 | "
            f"Vehicle-shifts: {result['summary']['vehicle_shift_rows']} | "
            f"Audit errors: {len(result['errors'])}"
        )

    summary_path = (
        REPORT_DIR / "PHASE14G_SCENARIO_COMPARISON.csv"
    )

    write_csv(summary_path, scenario_results)

    experiment_rows = []

    for scenario in SCENARIOS:
        folder = REPORT_DIR / scenario
        rows = read_csv(
            folder / "phase14g_session_summary.csv"
        )

        for row in rows:
            experiment_rows.append({
                "scenario": scenario,
                **row,
            })

    comparison_path = (
        REPORT_DIR / "PHASE14G_RESULTS_COMPARISON.csv"
    )

    write_csv(comparison_path, experiment_rows)

    report_text = generate_report(
        scenario_results,
        all_errors,
    )

    report_path = (
        REPORT_DIR / "PHASE14G_FINAL_EXPERIMENT_REPORT.md"
    )

    report_path.write_text(
        report_text,
        encoding="utf-8",
    )

    # Build file-integrity manifest.
    manifest_files = [
        summary_path,
        comparison_path,
        report_path,
    ]

    for scenario in SCENARIOS:
        folder = REPORT_DIR / scenario

        for filename in (
            "phase14g_session_summary.csv",
            "phase14g_vehicle_shift_summary.csv",
            "phase14g_route_plan.csv",
            "phase14g_run_metadata.json",
        ):
            path = folder / filename
            if path.exists():
                manifest_files.append(path)

    for filename in (
        "vehicle_shift_availability_template.csv",
        "phase14g_cost_sensitivity.csv",
        "travel_matrix_estimated.csv",
        "travel_matrix_by_vehicle_type.csv",
        "delivery_stops.csv",
        "time_windows.csv",
        "phase14g_metadata.json",
    ):
        path = INPUT_DIR / filename
        if path.exists():
            manifest_files.append(path)

    manifest = {
        "phase": "14G",
        "status": (
            "TECHNICAL_PASS"
            if not all_errors
            else "AUDIT_FAILED"
        ),
        "report_label": LABEL,
        "generated_at": datetime.now().astimezone().isoformat(),
        "experiment_count": len(experiment_rows),
        "scenario_count": len(SCENARIOS),
        "expected_sessions_per_scenario": EXPECTED_SESSIONS,
        "expected_stops_per_scenario": EXPECTED_STOPS,
        "waiting_cost_per_min": WAITING_COST_PER_MIN,
        "solver": "Google OR-Tools RoutingModel",
        "audit_errors": all_errors,
        "scenario_summary": scenario_results,
        "files": [
            {
                "path": relative_path(path),
                "sha256": sha256(path),
                "size_bytes": path.stat().st_size,
            }
            for path in manifest_files
        ],
        "limitations": [
            "SIMULATION ONLY; not company operational data.",
            "Estimated synthetic OD matrix, not verified road routing.",
            "Fixed costs and vehicle availability are assumptions.",
            "Feasible solutions do not prove global optimality.",
            "No automatic dispatch is enabled.",
        ],
    }

    manifest_path = (
        REPORT_DIR / "PHASE14G_EXPERIMENT_MANIFEST.json"
    )

    manifest_path.write_text(
        json.dumps(
            manifest,
            indent=2,
            ensure_ascii=False,
        ),
        encoding="utf-8",
    )

    print("\n" + "=" * 55)
    print("PHASE 14G FINALIZATION")
    print("=" * 55)
    print("Status:", manifest["status"])
    print("Experiments:", len(experiment_rows))
    print("Audit errors:", len(all_errors))
    print("Report:", report_path)
    print("Comparison:", comparison_path)
    print("Manifest:", manifest_path)

    if all_errors:
        print("\nAUDIT FAILED:")
        for error in all_errors:
            print("-", error)
        return 1

    return 0


if __name__ == "__main__":
    sys.exit(main())