from __future__ import annotations

import csv
import json
import tempfile
import unittest
from datetime import datetime
from pathlib import Path

from src.phase14h4_deadline_scenarios import (
    INVALID_SCENARIO,
    ScenarioBuildError,
    build_deadline_scenarios,
)


class DeadlineScenarioGeneratorTests(unittest.TestCase):
    def setUp(self) -> None:
        self.temp = tempfile.TemporaryDirectory()
        self.root = Path(self.temp.name)
        self.source = self.root / "phase14g_inputs"
        self.output = self.root / "phase14h4_deadline_stress_v2"
        self.reports = self.root / "reports" / "deadline_v2"
        self.protected = self.root / "phase14h_inputs"
        self.source.mkdir(parents=True)
        self.protected.mkdir(parents=True)
        (self.protected / "keep.txt").write_text("legacy phase14h remains untouched", encoding="utf-8")
        self._write_fixture()

    def tearDown(self) -> None:
        self.temp.cleanup()

    def _write_csv(self, path: Path, headers: list[str], rows: list[dict[str, str]]) -> None:
        with path.open("w", encoding="utf-8", newline="") as stream:
            writer = csv.DictWriter(stream, fieldnames=headers, lineterminator="\n")
            writer.writeheader()
            writer.writerows(rows)

    def _write_fixture(self) -> None:
        stop_headers = [
            "session_id", "batch_id", "stop_id", "service_duration_min",
            "deadline_type_normalized", "report_label",
        ]
        stops = [
            {"session_id": "SHD-BKS-006", "batch_id": "BAT-BKS-006", "stop_id": "STOP-601", "service_duration_min": "30", "deadline_type_normalized": "time_window", "report_label": "SIMULATION ONLY"},
            {"session_id": "SHD-BKS-006", "batch_id": "BAT-BKS-006", "stop_id": "STOP-602", "service_duration_min": "25", "deadline_type_normalized": "time_window", "report_label": "SIMULATION ONLY"},
            {"session_id": "SHD-BKS-006", "batch_id": "BAT-BKS-006", "stop_id": "STOP-603", "service_duration_min": "20", "deadline_type_normalized": "time_window", "report_label": "SIMULATION ONLY"},
            {"session_id": "SHD-BKS-006", "batch_id": "BAT-BKS-006", "stop_id": "STOP-604", "service_duration_min": "15", "deadline_type_normalized": "date_only", "report_label": "SIMULATION ONLY"},
        ]
        self._write_csv(self.source / "delivery_stops.csv", stop_headers, stops)

        window_headers = [
            "session_id", "batch_id", "stop_id", "deadline_type",
            "earliest_service_start_datetime", "latest_service_finish_datetime",
            "latest_arrival_before_service_datetime", "service_duration_min",
            "timezone", "report_label",
        ]
        windows = [
            {"session_id": "SHD-BKS-006", "batch_id": "BAT-BKS-006", "stop_id": "STOP-601", "deadline_type": "time_window", "earliest_service_start_datetime": "2026-12-21T08:00:00", "latest_service_finish_datetime": "2026-12-21T10:00:00", "latest_arrival_before_service_datetime": "2026-12-21T09:30:00", "service_duration_min": "30", "timezone": "Asia/Jakarta", "report_label": "SIMULATION ONLY"},
            {"session_id": "SHD-BKS-006", "batch_id": "BAT-BKS-006", "stop_id": "STOP-602", "deadline_type": "time_window", "earliest_service_start_datetime": "2026-12-21T08:30:00", "latest_service_finish_datetime": "2026-12-21T09:00:00", "latest_arrival_before_service_datetime": "2026-12-21T08:35:00", "service_duration_min": "25", "timezone": "Asia/Jakarta", "report_label": "SIMULATION ONLY"},
            {"session_id": "SHD-BKS-006", "batch_id": "BAT-BKS-006", "stop_id": "STOP-603", "deadline_type": "time_window", "earliest_service_start_datetime": "2026-12-21T10:00:00", "latest_service_finish_datetime": "2026-12-21T11:00:00", "latest_arrival_before_service_datetime": "2026-12-21T10:40:00", "service_duration_min": "20", "timezone": "Asia/Jakarta", "report_label": "SIMULATION ONLY"},
            {"session_id": "SHD-BKS-006", "batch_id": "BAT-BKS-006", "stop_id": "STOP-604", "deadline_type": "date_only", "earliest_service_start_datetime": "2026-12-21T00:00:00", "latest_service_finish_datetime": "2026-12-21T23:59:59", "latest_arrival_before_service_datetime": "2026-12-21T23:44:59", "service_duration_min": "15", "timezone": "Asia/Jakarta", "report_label": "SIMULATION ONLY"},
        ]
        self._write_csv(self.source / "time_windows.csv", window_headers, windows)
        self._write_csv(
            self.source / "vehicle_shift_availability_template.csv",
            ["session_id", "vehicle_id", "capacity_kg"],
            [{"session_id": "SHD-BKS-006", "vehicle_id": "VEH001", "capacity_kg": "800"}],
        )
        (self.source / "vehicle_master.csv").write_text("example,unchanged\nA,B\n", encoding="utf-8")

    @staticmethod
    def _rows(path: Path) -> list[dict[str, str]]:
        with path.open("r", encoding="utf-8-sig", newline="") as stream:
            return list(csv.DictReader(stream))

    def _build(self) -> dict:
        return build_deadline_scenarios(
            self.source,
            self.output,
            self.reports,
            protected_paths=[self.protected],
        )

    def test_builds_three_separate_scenarios_and_preserves_source_and_legacy_phase14h(self) -> None:
        result = self._build()
        self.assertEqual(result["status"], "GENERATOR_PASS")
        self.assertEqual(result["scenario_count"], 3)
        self.assertTrue(result["source_unchanged"])
        self.assertTrue(result["protected_paths_unchanged"])
        self.assertEqual(sorted(p.name for p in self.output.iterdir()), sorted([
            "deadline_minus_15min_valid", "deadline_minus_30min_valid", INVALID_SCENARIO
        ]))
        manifest = json.loads(Path(result["manifest_json"]).read_text(encoding="utf-8"))
        self.assertEqual(manifest["status"], "GENERATOR_PASS")
        self.assertTrue(manifest["valid_scenarios_have_zero_infeasible_windows"])
        self.assertEqual((self.protected / "keep.txt").read_text(encoding="utf-8"), "legacy phase14h remains untouched")

    def test_valid_scenarios_cap_stop602_at_five_minutes_and_apply_full_reduction_elsewhere(self) -> None:
        self._build()
        for name, requested in [("deadline_minus_15min_valid", 15), ("deadline_minus_30min_valid", 30)]:
            rows = self._rows(self.output / name / "time_windows.csv")
            by_stop = {r["stop_id"]: r for r in rows}
            self.assertEqual(by_stop["STOP-602"]["latest_service_finish_datetime"], "2026-12-21T08:55:00")
            self.assertEqual(by_stop["STOP-602"]["latest_arrival_before_service_datetime"], "2026-12-21T08:30:00")
            self.assertEqual(by_stop["STOP-601"]["latest_service_finish_datetime"], f"2026-12-21T09:{60-requested:02d}:00")
            self.assertEqual(by_stop["STOP-603"]["latest_service_finish_datetime"], f"2026-12-21T10:{60-requested:02d}:00")
            original_date_only = next(r for r in self._rows(self.source / "time_windows.csv") if r["stop_id"] == "STOP-604")
            self.assertEqual(by_stop["STOP-604"], original_date_only)
            audit = self._rows(self.reports / f"{name}_transform_audit.csv")
            stop602 = next(r for r in audit if r["stop_id"] == "STOP-602")
            self.assertEqual(stop602["available_slack_before_min"], "5")
            self.assertEqual(stop602["requested_reduction_min"], str(requested))
            self.assertEqual(stop602["actual_reduction_min"], "5")
            self.assertEqual(stop602["unapplied_reduction_min"], str(requested - 5))
            self.assertEqual(stop602["slack_after_min"], "0")
            self.assertEqual(stop602["window_feasible_after_stress"], "True")
            self.assertEqual(stop602["transformation_action"], "CAPPED_AT_AVAILABLE_SLACK")

    def test_invalid_scenario_makes_only_stop602_infeasible_by_ten_minutes(self) -> None:
        self._build()
        rows = self._rows(self.output / INVALID_SCENARIO / "time_windows.csv")
        by_stop = {r["stop_id"]: r for r in rows}
        self.assertEqual(by_stop["STOP-602"]["latest_service_finish_datetime"], "2026-12-21T08:45:00")
        self.assertEqual(by_stop["STOP-602"]["latest_arrival_before_service_datetime"], "2026-12-21T08:20:00")
        audit = self._rows(self.reports / f"{INVALID_SCENARIO}_transform_audit.csv")
        invalid = [r for r in audit if r["window_feasible_after_stress"] == "False"]
        self.assertEqual(len(invalid), 1)
        self.assertEqual(invalid[0]["stop_id"], "STOP-602")
        self.assertEqual(invalid[0]["available_slack_before_min"], "5")
        self.assertEqual(invalid[0]["actual_reduction_min"], "15")
        self.assertEqual(invalid[0]["slack_after_min"], "-10")
        source_by_stop = {r["stop_id"]: r for r in self._rows(self.source / "time_windows.csv")}
        for stop_id, transformed in by_stop.items():
            if stop_id != "STOP-602":
                self.assertEqual(transformed, source_by_stop[stop_id])

    def test_only_time_windows_csv_changes_inside_scenario_copies(self) -> None:
        before = {p.name: p.read_bytes() for p in self.source.iterdir() if p.is_file()}
        self._build()
        after = {p.name: p.read_bytes() for p in self.source.iterdir() if p.is_file()}
        self.assertEqual(before, after)
        for scenario in ["deadline_minus_15min_valid", "deadline_minus_30min_valid", INVALID_SCENARIO]:
            scenario_dir = self.output / scenario
            for name, content in before.items():
                if name != "time_windows.csv":
                    self.assertEqual((scenario_dir / name).read_bytes(), content)

    def test_existing_output_is_never_overwritten(self) -> None:
        self._build()
        original = (self.output / "deadline_minus_15min_valid" / "time_windows.csv").read_bytes()
        with self.assertRaises(ScenarioBuildError):
            self._build()
        self.assertEqual((self.output / "deadline_minus_15min_valid" / "time_windows.csv").read_bytes(), original)

    def test_rejects_output_inside_or_around_protected_phase14h_inputs(self) -> None:
        with self.assertRaises(ScenarioBuildError):
            build_deadline_scenarios(
                self.source,
                self.protected / "new_stuff",
                self.reports,
                protected_paths=[self.protected],
            )

    def test_rejects_baseline_window_that_is_already_infeasible(self) -> None:
        rows = self._rows(self.source / "time_windows.csv")
        for row in rows:
            if row["stop_id"] == "STOP-601":
                row["latest_service_finish_datetime"] = "2026-12-21T08:20:00"
                row["latest_arrival_before_service_datetime"] = "2026-12-21T07:50:00"
        self._write_csv(self.source / "time_windows.csv", list(rows[0]), rows)
        with self.assertRaises(ScenarioBuildError):
            self._build()


if __name__ == "__main__":
    unittest.main(verbosity=2)
