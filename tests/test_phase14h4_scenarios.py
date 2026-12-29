from __future__ import annotations

import csv
import tempfile
import unittest
from pathlib import Path

from src.phase14h4_scenarios import ScenarioBuildError, build_scenarios


class Phase14H4ScenarioTests(unittest.TestCase):
    def setUp(self) -> None:
        self.temp = tempfile.TemporaryDirectory()
        self.root = Path(self.temp.name)
        self.source = self.root / "phase14g_inputs"
        self.source.mkdir()
        self.output = self.root / "phase14h_inputs"
        self.reports = self.root / "reports"
        self._write_source()

    def tearDown(self) -> None:
        self.temp.cleanup()

    @staticmethod
    def _write_csv(path: Path, headers: list[str], rows: list[dict[str, str]]) -> None:
        with path.open("w", encoding="utf-8", newline="") as handle:
            writer = csv.DictWriter(handle, fieldnames=headers, lineterminator="\n")
            writer.writeheader()
            writer.writerows(rows)

    def _write_source(self) -> None:
        stop_headers = [
            "session_id", "batch_id", "stop_id", "weight_kg", "volume_m3",
            "service_duration_min", "deadline_type_normalized", "report_label",
        ]
        window_headers = [
            "session_id", "batch_id", "stop_id", "deadline_type",
            "earliest_service_start_datetime", "latest_service_finish_datetime",
            "latest_arrival_before_service_datetime", "service_duration_min",
            "timezone", "report_label",
        ]
        av_headers = [
            "session_id", "batch_id", "delivery_date", "vehicle_id", "vehicle_type",
            "capacity_kg", "capacity_m3", "base_location_id", "cost_per_km_idr",
            "shift_id", "shift_label", "fixed_cost_idr", "available_from",
            "available_until", "candidate_observed_in", "availability_confirmation",
            "report_label",
        ]
        stop_rows = []
        window_rows = []
        # One narrow 30-minute window with 25-minute service to test deliberate infeasibility.
        for i in range(6):
            session = f"S{i+1:03d}"
            batch = f"B{i+1:03d}"
            stop_id = f"STOP-{i+1:03d}"
            dtype = "time_window" if i < 5 else "date_only"
            start = "2026-12-15T08:30:00" if i == 0 else "2026-12-15T00:00:00"
            finish = "2026-12-15T09:00:00" if i == 0 else "2026-12-15T23:59:59"
            duration = "25" if i == 0 else "20"
            arrival = "2026-12-15T08:35:00" if i == 0 else "2026-12-15T23:39:59"
            stop_rows.append({
                "session_id": session, "batch_id": batch, "stop_id": stop_id,
                "weight_kg": "100", "volume_m3": "0.5", "service_duration_min": duration,
                "deadline_type_normalized": dtype, "report_label": "SIMULATION ONLY",
            })
            window_rows.append({
                "session_id": session, "batch_id": batch, "stop_id": stop_id,
                "deadline_type": dtype, "earliest_service_start_datetime": start,
                "latest_service_finish_datetime": finish,
                "latest_arrival_before_service_datetime": arrival,
                "service_duration_min": duration, "timezone": "Asia/Jakarta",
                "report_label": "SIMULATION ONLY",
            })
        self._write_csv(self.source / "delivery_stops.csv", stop_headers, stop_rows)
        self._write_csv(self.source / "time_windows.csv", window_headers, window_rows)

        av_rows = []
        types = ["Blind Van", "Pick Up", "CDE", "CDD"]
        for i in range(6):
            session = f"S{i+1:03d}"
            batch = f"B{i+1:03d}"
            for vehicle_index, vehicle in enumerate(["VEH001", "VEH002", "VEH003", "VEH004"]):
                for shift, label in [("PAGI", "Shift Pagi"), ("MALAM", "Shift Malam")]:
                    av_rows.append({
                        "session_id": session, "batch_id": batch, "delivery_date": "2026-12-15",
                        "vehicle_id": vehicle, "vehicle_type": types[vehicle_index],
                        "capacity_kg": str([800, 1000, 1500, 3500][vehicle_index]),
                        "capacity_m3": str([4.5, 5.5, 8.0, 14.0][vehicle_index]),
                        "base_location_id": "LOC001", "cost_per_km_idr": "3200",
                        "shift_id": f"{session}-{shift}", "shift_label": label,
                        "fixed_cost_idr": "75000", "available_from": "2026-12-15T05:00:00+07:00",
                        "available_until": "2026-12-15T18:00:00+07:00",
                        "candidate_observed_in": "ALL_FLEET_SIMULATION_ASSUMPTION",
                        "availability_confirmation": "SIMULATION_ASSUMPTION_APPROVED",
                        "report_label": "SIMULATION ONLY",
                    })
        self._write_csv(self.source / "vehicle_shift_availability_template.csv", av_headers, av_rows)
        (self.source / "vehicle_master.csv").write_bytes(b"vehicle_id,capacity_kg\nVEH001,800\n")
        (self.source / "other_input.txt").write_bytes(b"keep byte-identical\x00\n")

    @staticmethod
    def _read_rows(path: Path) -> list[dict[str, str]]:
        with path.open("r", encoding="utf-8-sig", newline="") as handle:
            return list(csv.DictReader(handle))

    def test_builds_four_scenarios_and_transforms_only_target_files(self) -> None:
        result = build_scenarios(self.source, self.output, self.reports)
        self.assertEqual(result["status"], "GENERATOR_PASS")
        self.assertEqual(result["scenario_count"], 4)
        self.assertTrue(result["source_unchanged"])
        for scenario in ["capacity_90pct", "capacity_80pct"]:
            rows = self._read_rows(self.output / scenario / "vehicle_shift_availability_template.csv")
            self.assertEqual(len(rows), 48)
            factor = 0.9 if scenario.endswith("90pct") else 0.8
            self.assertAlmostEqual(float(rows[0]["capacity_kg"]), 800 * factor)
            self.assertAlmostEqual(float(rows[0]["capacity_m3"]), 4.5 * factor)
            self.assertEqual(
                (self.output / scenario / "vehicle_master.csv").read_bytes(),
                (self.source / "vehicle_master.csv").read_bytes(),
            )
        for scenario, minutes in [("deadline_minus_15min", 15), ("deadline_minus_30min", 30)]:
            rows = self._read_rows(self.output / scenario / "time_windows.csv")
            tw = rows[0]
            expected_finish = "2026-12-15T08:45:00" if minutes == 15 else "2026-12-15T08:30:00"
            self.assertEqual(tw["latest_service_finish_datetime"], expected_finish)
            date_only = rows[-1]
            source_date_only = self._read_rows(self.source / "time_windows.csv")[-1]
            self.assertEqual(date_only, source_date_only)

    def test_deadline_scenario_flags_narrow_stop_as_infeasible(self) -> None:
        result = build_scenarios(self.source, self.output, self.reports)
        for scenario in ["deadline_minus_15min", "deadline_minus_30min"]:
            info = result["scenarios"][scenario]
            self.assertEqual(info["time_window_rows_transformed"], 5)
            self.assertEqual(info["date_only_rows_unchanged"], 1)
            self.assertEqual(info["mathematically_infeasible_time_windows"], 1)
            self.assertEqual(info["infeasible_stop_ids"], ["STOP-001"])

    def test_capacity_transform_changes_only_capacity_columns(self) -> None:
        source_rows = self._read_rows(self.source / "vehicle_shift_availability_template.csv")
        build_scenarios(self.source, self.output, self.reports)
        output_rows = self._read_rows(self.output / "capacity_90pct" / "vehicle_shift_availability_template.csv")
        for before, after in zip(source_rows, output_rows):
            for column in before:
                if column not in {"capacity_kg", "capacity_m3"}:
                    self.assertEqual(before[column], after[column])

    def test_source_and_all_non_target_files_are_byte_identical(self) -> None:
        source_before = {p.name: p.read_bytes() for p in self.source.iterdir() if p.is_file()}
        build_scenarios(self.source, self.output, self.reports)
        source_after = {p.name: p.read_bytes() for p in self.source.iterdir() if p.is_file()}
        self.assertEqual(source_before, source_after)
        for scenario, target in [
            ("capacity_90pct", "vehicle_shift_availability_template.csv"),
            ("capacity_80pct", "vehicle_shift_availability_template.csv"),
            ("deadline_minus_15min", "time_windows.csv"),
            ("deadline_minus_30min", "time_windows.csv"),
        ]:
            for file in self.source.iterdir():
                if file.is_file() and file.name != target:
                    self.assertEqual(file.read_bytes(), (self.output / scenario / file.name).read_bytes())

    def test_existing_outputs_are_not_overwritten_by_default(self) -> None:
        build_scenarios(self.source, self.output, self.reports)
        with self.assertRaises(ScenarioBuildError):
            build_scenarios(self.source, self.output, self.reports)

    def test_duplicate_availability_key_is_rejected(self) -> None:
        path = self.source / "vehicle_shift_availability_template.csv"
        headers, rows = self._read_rows(path)[0].keys(), self._read_rows(path)
        rows.append(dict(rows[0]))
        self._write_csv(path, list(headers), rows)
        with self.assertRaises(ScenarioBuildError):
            build_scenarios(self.source, self.output, self.reports)

    def test_missing_stop_window_pair_is_rejected(self) -> None:
        path = self.source / "time_windows.csv"
        rows = self._read_rows(path)
        headers = list(rows[0].keys())
        self._write_csv(path, headers, rows[:-1])
        with self.assertRaises(ScenarioBuildError):
            build_scenarios(self.source, self.output, self.reports)


if __name__ == "__main__":
    unittest.main(verbosity=2)
