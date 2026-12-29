from __future__ import annotations

import csv
import tempfile
import unittest
from pathlib import Path

from src.phase14h_availability_scenarios import (
    AVAILABILITY_FILE,
    DISABLED_MARKER,
    EXPECTED_VEHICLES,
    REQUIRED_INPUT_FILES,
    ScenarioBuildError,
    build_availability_scenarios,
)

HEADER = [
    "session_id", "batch_id", "delivery_date", "vehicle_id", "vehicle_type",
    "capacity_kg", "capacity_m3", "base_location_id", "cost_per_km_idr",
    "shift_id", "shift_label", "fixed_cost_idr", "available_from", "available_until",
    "candidate_observed_in", "availability_confirmation", "report_label",
]
VEHICLE_TYPES = {
    "VEH001": "Blind Van",
    "VEH002": "Pick Up Box (L300)",
    "VEH003": "Light Truck Box (CDE 4 Roda)",
    "VEH004": "Medium Truck Box (CDD 6 Roda)",
}


def write_csv(path: Path, fieldnames: list[str], rows: list[dict[str, str]]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=fieldnames)
        writer.writeheader()
        writer.writerows(rows)


def make_source(root: Path) -> Path:
    source = root / "phase14g_inputs"
    source.mkdir(parents=True)

    # Minimal but structurally valid companion inputs. They are copied byte-for-byte.
    companion_content = {
        "locations.csv": "location_id,location_name\nLOC001,Depot\nLOC002,Stop\n",
        "sessions.csv": "session_id,batch_id\nSHD-BKS-001,BAT-BKS-001\n",
        "time_windows.csv": "session_id,stop_id,earliest_service_start_datetime\nSHD-BKS-001,STOP-001,2026-12-15T07:00:00\n",
        "vehicle_master.csv": "vehicle_id,vehicle_type\nVEH001,Blind Van\n",
        "observed_route_legs.csv": "from_location_id,to_location_id,distance_km,duration_min\nLOC001,LOC002,1,5\n",
        "travel_matrix_estimated.csv": "from_location_id,to_location_id,distance_km,duration_min\nLOC001,LOC002,1,5\n",
        "travel_matrix_by_vehicle_type.csv": "vehicle_type,from_location_id,to_location_id,distance_km,duration_min\nBlind Van,LOC001,LOC002,1,5\n",
        "phase14g_cost_sensitivity.csv": "scenario_id,vehicle_id,fixed_cost_idr\nmedium_100pct,VEH001,75000\n",
    }
    for name, content in companion_content.items():
        (source / name).write_text(content, encoding="utf-8")

    stops = [
        {"session_id": "SHD-BKS-001", "stop_id": "STOP-001", "weight_kg": "50", "volume_m3": "0.5"},
        {"session_id": "SHD-BKS-002", "stop_id": "STOP-002", "weight_kg": "75", "volume_m3": "0.7"},
    ]
    write_csv(source / "delivery_stops.csv", list(stops[0]), stops)

    rows: list[dict[str, str]] = []
    for session_idx in range(1, 7):
        session_id = f"SHD-BKS-{session_idx:03d}"
        batch_id = f"BAT-BKS-{session_idx:03d}"
        date = f"2026-12-{14 + session_idx:02d}"
        for vehicle_idx, vehicle_id in enumerate(EXPECTED_VEHICLES, start=1):
            for shift_code, shift_label, start, end in (
                ("PAGI", "Shift Pagi", f"{date}T05:00:00+07:00", f"{date}T18:00:00+07:00"),
                ("MALAM", "Shift Malam", f"{date}T18:30:00+07:00", f"{date}T01:00:00+07:00"),
            ):
                rows.append({
                    "session_id": session_id,
                    "batch_id": batch_id,
                    "delivery_date": date,
                    "vehicle_id": vehicle_id,
                    "vehicle_type": VEHICLE_TYPES[vehicle_id],
                    "capacity_kg": str(700 + vehicle_idx * 100),
                    "capacity_m3": str(4.0 + vehicle_idx * 0.5),
                    "base_location_id": "LOC001",
                    "cost_per_km_idr": str(2800 + vehicle_idx * 400),
                    "shift_id": f"{session_id}-{shift_code}",
                    "shift_label": shift_label,
                    "fixed_cost_idr": str(50000 + vehicle_idx * 25000),
                    "available_from": start,
                    "available_until": end,
                    "candidate_observed_in": "ALL_FLEET_SIMULATION_ASSUMPTION",
                    "availability_confirmation": "SIMULATION_ASSUMPTION_APPROVED",
                    "report_label": "SIMULATION ONLY",
                })
    write_csv(source / AVAILABILITY_FILE, HEADER, rows)
    return source


class Phase14H3ScenarioTests(unittest.TestCase):
    def test_builds_four_scenarios_and_disables_exactly_one_vehicle_with_zero_capacity(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            source = make_source(root)
            result = build_availability_scenarios(source, root / "out", root / "reports")
            self.assertEqual(result["status"], "GENERATOR_PASS")
            self.assertEqual(result["scenario_count"], 4)
            for vehicle_id in EXPECTED_VEHICLES:
                scenario = root / "out" / f"vehicle_{vehicle_id.lower()}_unavailable"
                with (scenario / AVAILABILITY_FILE).open(encoding="utf-8-sig", newline="") as handle:
                    rows = list(csv.DictReader(handle))
                self.assertEqual(len(rows), 48)
                self.assertEqual({r["vehicle_id"] for r in rows}, set(EXPECTED_VEHICLES))
                disabled = [r for r in rows if r["vehicle_id"] == vehicle_id]
                active = [r for r in rows if r["vehicle_id"] != vehicle_id]
                self.assertEqual(len(disabled), 12)
                self.assertEqual(len(active), 36)
                self.assertTrue(all(float(r["capacity_kg"]) == 0 for r in disabled))
                self.assertTrue(all(float(r["capacity_m3"]) == 0 for r in disabled))
                self.assertTrue(all(r["candidate_observed_in"] == DISABLED_MARKER for r in disabled))
                self.assertTrue(all(float(r["capacity_kg"]) > 0 and float(r["capacity_m3"]) > 0 for r in active))
                by_session = {}
                for row in rows:
                    by_session.setdefault(row["session_id"], set()).add(row["vehicle_id"])
                self.assertEqual(len(by_session), 6)
                self.assertTrue(all(v == set(EXPECTED_VEHICLES) for v in by_session.values()))

    def test_non_availability_files_are_byte_identical(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            source = make_source(root)
            build_availability_scenarios(source, root / "out", root / "reports")
            scenario = root / "out" / "vehicle_veh001_unavailable"
            for name in REQUIRED_INPUT_FILES:
                if name == AVAILABILITY_FILE:
                    continue
                self.assertEqual((source / name).read_bytes(), (scenario / name).read_bytes())

    def test_existing_outputs_are_not_overwritten_by_default(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            source = make_source(root)
            output, reports = root / "out", root / "reports"
            build_availability_scenarios(source, output, reports)
            with self.assertRaises(FileExistsError):
                build_availability_scenarios(source, output, reports)

    def test_incomplete_vehicle_shift_coverage_is_rejected(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            source = make_source(root)
            path = source / AVAILABILITY_FILE
            with path.open(encoding="utf-8", newline="") as handle:
                rows = list(csv.DictReader(handle))
            rows.pop()
            write_csv(path, HEADER, rows)
            with self.assertRaises(ScenarioBuildError):
                build_availability_scenarios(source, root / "out", root / "reports")

    def test_duplicate_vehicle_shift_key_is_rejected(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            source = make_source(root)
            path = source / AVAILABILITY_FILE
            with path.open(encoding="utf-8", newline="") as handle:
                rows = list(csv.DictReader(handle))
            rows[-1] = dict(rows[0])
            write_csv(path, HEADER, rows)
            with self.assertRaises(ScenarioBuildError):
                build_availability_scenarios(source, root / "out", root / "reports")

    def test_nonpositive_delivery_demand_rejected_for_zero_capacity_proxy(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            source = make_source(root)
            write_csv(source / "delivery_stops.csv",
                      ["session_id", "stop_id", "weight_kg", "volume_m3"],
                      [{"session_id": "SHD-BKS-001", "stop_id": "STOP-ZERO", "weight_kg": "0", "volume_m3": "0"}])
            with self.assertRaises(ScenarioBuildError):
                build_availability_scenarios(source, root / "out", root / "reports")


if __name__ == "__main__":
    unittest.main(verbosity=2)
