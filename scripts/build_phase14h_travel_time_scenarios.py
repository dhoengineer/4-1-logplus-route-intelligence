from __future__ import annotations

import argparse
import sys
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[1]
SRC_DIR = PROJECT_ROOT / "src"
if str(SRC_DIR) not in sys.path:
    sys.path.insert(0, str(SRC_DIR))

from phase14h_scenarios import ScenarioBuildError, build_scenarios  # noqa: E402


def main() -> int:
    parser = argparse.ArgumentParser(
        description=(
            "Build Phase 14H.2 travel-time stress inputs (+10%, +20%, +30%). "
            "All outputs are SIMULATION ONLY."
        )
    )
    parser.add_argument(
        "--input-dir",
        type=Path,
        default=Path("data/samples/phase14_bekasi_pilot/phase14g_inputs"),
        help="Folder input Phase 14G asli (read-only).",
    )
    parser.add_argument(
        "--output-dir",
        type=Path,
        default=Path(
            "data/samples/phase14_bekasi_pilot/phase14h_inputs/travel_time_stress"
        ),
        help="Folder untuk tiga salinan input skenario Phase 14H.2.",
    )
    parser.add_argument(
        "--report-dir",
        type=Path,
        default=Path("reports/phase14h/travel_time_stress/generator"),
        help="Folder laporan manifest dan audit transformasi.",
    )
    parser.add_argument(
        "--overwrite",
        action="store_true",
        help="Ganti folder plus_10pct/plus_20pct/plus_30pct yang sudah ada.",
    )
    args = parser.parse_args()

    def resolve(path: Path) -> Path:
        return path if path.is_absolute() else PROJECT_ROOT / path

    try:
        result = build_scenarios(
            input_dir=resolve(args.input_dir),
            output_dir=resolve(args.output_dir),
            report_dir=resolve(args.report_dir),
            overwrite=args.overwrite,
        )
    except (ScenarioBuildError, OSError, ValueError) as exc:
        print(f"GENERATOR_FAILED: {exc}", file=sys.stderr)
        return 1

    print("\n" + "=" * 64)
    print("PHASE 14H.2 — TRAVEL-TIME STRESS SCENARIO GENERATOR")
    print("=" * 64)
    print("Status:", result["status"])
    print("Scenarios:", result["scenario_count"])
    print("Transformed matrices:", result["matrix_summary_count"])
    print("Phase 14G source unchanged:", result["source_unchanged"])
    print("Input scenarios:", result["output_dir"])
    print("Manifest JSON:", result["manifest_json"])
    print("Manifest CSV:", result["manifest_csv"])
    print("Report label: SIMULATION ONLY")
    for scenario_id, scenario in result["scenarios"].items():
        row_counts = ", ".join(
            f"{item['source_file']}={item['rows']} rows"
            for item in scenario["matrix_summaries"]
        )
        print(f"- {scenario_id} ({scenario['multiplier']}x): {row_counts}")
    print("=" * 64)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
