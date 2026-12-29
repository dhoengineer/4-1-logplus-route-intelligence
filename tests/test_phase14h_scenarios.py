from __future__ import annotations

import csv
import json
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SRC = ROOT / "src"
sys.path.insert(0, str(SRC))

from phase14h_scenarios import ScenarioBuildError, build_scenarios  # noqa: E402


class Phase14HScenarioTests(unittest.TestCase):
    def setUp(self) -> None:
        self.temp = tempfile.TemporaryDirectory()
        self.root = Path(self.temp.name)
        self.source = self.root / "phase14g_inputs"
        self.source.mkdir()
        self.output = self.root / "phase14h_inputs"
        self.reports = self.root / "reports"

        self._write_csv(
            self.source / "travel_matrix_estimated.csv",
            ["from_location_id", "to_location_id", "distance_km", "duration_min", "report_label"],
            [
                {"from_location_id": "LOC001", "to_location_id": "LOC002", "distance_km": "5.5", "duration_min": "28", "report_label": "SIMULATION ONLY"},
                {"from_location_id": "LOC002", "to_location_id": "LOC001", "distance_km": "5.5", "duration_min": "30.2", "report_label": "SIMULATION ONLY"},
            ],
        )
        self._write_csv(
            self.source / "travel_matrix_by_vehicle_type.csv",
            ["vehicle_type", "from_location_id", "to_location_id", "distance_km", "duration_min", "report_label"],
            [
                {"vehicle_type": "Blind Van", "from_location_id": "LOC001", "to_location_id": "LOC002", "distance_km": "5.5", "duration_min": "27", "report_label": "SIMULATION ONLY"},
                {"vehicle_type": "Pick Up Box", "from_location_id": "LOC001", "to_location_id": "LOC002", "distance_km": "5.5", "duration_min": "29", "report_label": "SIMULATION ONLY"},
            ],
        )
        (self.source / "delivery_stops.csv").write_text(
            "session_id,stop_id\nSHD-BKS-001,STOP-101\n", encoding="utf-8"
        )
        (self.source / "phase14g_metadata.json").write_text(
            json.dumps({"report_label": "SIMULATION ONLY"}), encoding="utf-8"
        )

    def tearDown(self) -> None:
        self.temp.cleanup()

    @staticmethod
    def _write_csv(path: Path, headers: list[str], rows: list[dict[str, str]]) -> None:
        with path.open("w", encoding="utf-8", newline="") as handle:
            writer = csv.DictWriter(handle, fieldnames=headers, lineterminator="\n")
            writer.writeheader()
            writer.writerows(rows)

    @staticmethod
    def _read_csv(path: Path) -> list[dict[str, str]]:
        with path.open("r", encoding="utf-8-sig", newline="") as handle:
            return list(csv.DictReader(handle))

    def test_builds_three_scenarios_and_preserves_source(self) -> None:
        original_bytes = {
            path.name: path.read_bytes() for path in self.source.iterdir() if path.is_file()
        }
        result = build_scenarios(self.source, self.output, self.reports)

        self.assertEqual(result["status"], "GENERATOR_PASS")
        self.assertTrue(result["source_unchanged"])
        self.assertEqual(result["scenario_count"], 3)
        for filename, contents in original_bytes.items():
            self.assertEqual((self.source / filename).read_bytes(), contents)

        expected = {
            "plus_10pct": (["31", "34"], ["30", "32"]),
            "plus_20pct": (["34", "37"], ["33", "35"]),
            "plus_30pct": (["37", "40"], ["36", "38"]),
        }
        for scenario, (estimated_durations, vehicle_durations) in expected.items():
            scenario_dir = self.output / scenario
            estimated = self._read_csv(scenario_dir / "travel_matrix_estimated.csv")
            by_vehicle = self._read_csv(scenario_dir / "travel_matrix_by_vehicle_type.csv")
            self.assertEqual([r["duration_min"] for r in estimated], estimated_durations)
            self.assertEqual([r["duration_min"] for r in by_vehicle], vehicle_durations)
            self.assertEqual(estimated[0]["distance_km"], "5.5")
            self.assertEqual(estimated[0]["report_label"], "SIMULATION ONLY")
            self.assertEqual(
                (scenario_dir / "delivery_stops.csv").read_bytes(),
                (self.source / "delivery_stops.csv").read_bytes(),
            )

        self.assertTrue((self.reports / "PHASE14H_SCENARIO_MANIFEST.json").is_file())
        self.assertTrue((self.reports / "PHASE14H_SCENARIO_MANIFEST.csv").is_file())
        self.assertTrue((self.reports / "plus_10pct_transform_audit.csv").is_file())

    def test_existing_scenario_folder_is_not_overwritten_by_default(self) -> None:
        self.output.mkdir()
        existing = self.output / "plus_10pct"
        existing.mkdir(parents=True)
        marker = existing / "keep.txt"
        marker.write_text("keep", encoding="utf-8")
        with self.assertRaises(ScenarioBuildError):
            build_scenarios(self.source, self.output, self.reports)
        self.assertEqual(marker.read_text(encoding="utf-8"), "keep")

    def test_duplicate_od_is_rejected(self) -> None:
        path = self.source / "travel_matrix_estimated.csv"
        rows = self._read_csv(path)
        self._write_csv(path, list(rows[0]), rows + [dict(rows[0])])
        with self.assertRaises(ScenarioBuildError):
            build_scenarios(self.source, self.output, self.reports)

    def test_invalid_nonpositive_duration_is_rejected(self) -> None:
        path = self.source / "travel_matrix_estimated.csv"
        rows = self._read_csv(path)
        rows[0]["duration_min"] = "0"
        self._write_csv(path, list(rows[0]), rows)
        with self.assertRaises(ScenarioBuildError):
            build_scenarios(self.source, self.output, self.reports)


if __name__ == "__main__":
    unittest.main()
