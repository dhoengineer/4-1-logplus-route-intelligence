"""Build immutable-input Phase 14H travel-time stress scenarios.

All generated data are SIMULATION ONLY. The Phase 14G source directory is
read-only from this module's perspective. Only duration_min in the two
specified travel matrices is transformed; every other input file is copied
byte-for-byte.
"""

from __future__ import annotations

import csv
import hashlib
import json
import math
import shutil
import tempfile
from datetime import datetime
from decimal import Decimal, InvalidOperation, ROUND_CEILING
from pathlib import Path
from typing import Any

LABEL = "SIMULATION ONLY"
SCENARIOS: dict[str, Decimal] = {
    "plus_10pct": Decimal("1.10"),
    "plus_20pct": Decimal("1.20"),
    "plus_30pct": Decimal("1.30"),
}
TRAVEL_FILES = (
    "travel_matrix_estimated.csv",
    "travel_matrix_by_vehicle_type.csv",
)
REQUIRED_COLUMNS = {
    "travel_matrix_estimated.csv": {
        "from_location_id",
        "to_location_id",
        "distance_km",
        "duration_min",
    },
    "travel_matrix_by_vehicle_type.csv": {
        "vehicle_type",
        "from_location_id",
        "to_location_id",
        "distance_km",
        "duration_min",
    },
}


class ScenarioBuildError(RuntimeError):
    """Raised when source validation or scenario creation fails."""


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _relative_file_hashes(directory: Path) -> dict[str, str]:
    return {
        path.relative_to(directory).as_posix(): sha256_file(path)
        for path in sorted(directory.rglob("*"))
        if path.is_file()
    }


def _read_csv(path: Path) -> tuple[list[str], list[dict[str, str]]]:
    try:
        with path.open("r", encoding="utf-8-sig", newline="") as handle:
            reader = csv.DictReader(handle)
            if not reader.fieldnames:
                raise ScenarioBuildError(f"CSV tidak memiliki header: {path}")
            headers = list(reader.fieldnames)
            rows = list(reader)
    except UnicodeDecodeError as exc:
        raise ScenarioBuildError(f"CSV bukan UTF-8 yang valid: {path}") from exc
    return headers, rows


def _write_csv(path: Path, headers: list[str], rows: list[dict[str, str]]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(
            handle,
            fieldnames=headers,
            extrasaction="raise",
            lineterminator="\n",
        )
        writer.writeheader()
        writer.writerows(rows)


def _validate_source(input_dir: Path) -> dict[str, tuple[list[str], list[dict[str, str]]]]:
    if not input_dir.exists() or not input_dir.is_dir():
        raise ScenarioBuildError(f"Folder input tidak ditemukan: {input_dir}")

    matrices: dict[str, tuple[list[str], list[dict[str, str]]]] = {}
    for filename in TRAVEL_FILES:
        path = input_dir / filename
        if not path.is_file():
            raise ScenarioBuildError(f"File wajib tidak ditemukan: {path}")

        headers, rows = _read_csv(path)
        missing = REQUIRED_COLUMNS[filename] - set(headers)
        if missing:
            raise ScenarioBuildError(
                f"Kolom wajib hilang pada {filename}: {sorted(missing)}"
            )
        if not rows:
            raise ScenarioBuildError(f"Matriks perjalanan kosong: {filename}")

        seen: set[tuple[str, ...]] = set()
        for row_number, row in enumerate(rows, start=2):
            origin = (row.get("from_location_id") or "").strip()
            destination = (row.get("to_location_id") or "").strip()
            if not origin or not destination:
                raise ScenarioBuildError(
                    f"Origin/destination kosong pada {filename}, baris {row_number}"
                )
            key_values = [origin, destination]
            if "vehicle_type" in headers:
                key_values.insert(0, (row.get("vehicle_type") or "").strip())
            key = tuple(key_values)
            if key in seen:
                raise ScenarioBuildError(
                    f"OD duplikat {key} pada {filename}, baris {row_number}"
                )
            seen.add(key)

            try:
                duration = Decimal((row.get("duration_min") or "").strip())
            except (InvalidOperation, AttributeError) as exc:
                raise ScenarioBuildError(
                    f"duration_min tidak valid pada {filename}, baris {row_number}: "
                    f"{row.get('duration_min')!r}"
                ) from exc
            if not duration.is_finite() or duration <= 0:
                raise ScenarioBuildError(
                    f"duration_min harus finite dan > 0 pada {filename}, baris {row_number}"
                )

        matrices[filename] = (headers, rows)

    return matrices


def _transform_matrix(
    source_path: Path,
    destination_path: Path,
    scenario_id: str,
    multiplier: Decimal,
) -> tuple[dict[str, Any], list[dict[str, Any]]]:
    headers, source_rows = _read_csv(source_path)
    output_rows: list[dict[str, str]] = []
    audit_rows: list[dict[str, Any]] = []
    original_total = Decimal("0")
    transformed_total = 0

    for row_index, source_row in enumerate(source_rows, start=1):
        row = dict(source_row)
        original_text = (source_row.get("duration_min") or "").strip()
        original_value = Decimal(original_text)
        transformed_decimal = (original_value * multiplier).quantize(
            Decimal("1"), rounding=ROUND_CEILING
        )
        transformed_value = int(transformed_decimal)
        row["duration_min"] = str(transformed_value)
        output_rows.append(row)

        original_total += original_value
        transformed_total += transformed_value
        audit_row: dict[str, Any] = {
            "scenario_id": scenario_id,
            "source_file": source_path.name,
            "row_number_data": row_index,
            "from_location_id": source_row.get("from_location_id", ""),
            "to_location_id": source_row.get("to_location_id", ""),
            "duration_original_min": original_text,
            "multiplier": str(multiplier),
            "duration_expected_unrounded_min": str(original_value * multiplier),
            "duration_transformed_min": transformed_value,
            "rounding_method": "ROUND_CEILING_TO_WHOLE_MINUTE",
            "report_label": LABEL,
        }
        if "vehicle_type" in headers:
            audit_row["vehicle_type"] = source_row.get("vehicle_type", "")
        audit_rows.append(audit_row)

    _write_csv(destination_path, headers, output_rows)

    # Independent post-write check: only duration_min may differ.
    output_headers, written_rows = _read_csv(destination_path)
    if output_headers != headers or len(written_rows) != len(source_rows):
        raise ScenarioBuildError(
            f"Header atau row count berubah saat transformasi: {source_path.name}"
        )

    for index, (before, after) in enumerate(zip(source_rows, written_rows), start=1):
        for column in headers:
            if column == "duration_min":
                expected = int(
                    (Decimal(before[column]) * multiplier).quantize(
                        Decimal("1"), rounding=ROUND_CEILING
                    )
                )
                if after[column] != str(expected):
                    raise ScenarioBuildError(
                        f"Transformasi duration_min tidak sesuai pada {source_path.name}, "
                        f"baris {index}"
                    )
            elif before[column] != after[column]:
                raise ScenarioBuildError(
                    f"Kolom selain duration_min berubah pada {source_path.name}, "
                    f"baris {index}, kolom {column}"
                )

    summary = {
        "scenario_id": scenario_id,
        "source_file": source_path.name,
        "rows": len(source_rows),
        "multiplier": str(multiplier),
        "original_duration_sum_min": str(original_total),
        "transformed_duration_sum_min": transformed_total,
        "original_duration_mean_min": str(original_total / len(source_rows)),
        "transformed_duration_mean_min": str(
            Decimal(transformed_total) / len(source_rows)
        ),
        "source_sha256": sha256_file(source_path),
        "output_sha256": sha256_file(destination_path),
        "report_label": LABEL,
    }
    return summary, audit_rows


def build_scenarios(
    input_dir: str | Path,
    output_dir: str | Path,
    report_dir: str | Path,
    *,
    overwrite: bool = False,
) -> dict[str, Any]:
    """Build +10%, +20%, and +30% input copies and audit reports.

    Existing scenario folders are never replaced unless ``overwrite=True``.
    The source input directory is only read and is hash-checked before/after.
    """
    source = Path(input_dir).expanduser().resolve()
    output_root = Path(output_dir).expanduser().resolve()
    reports = Path(report_dir).expanduser().resolve()

    if source == output_root or source in output_root.parents:
        raise ScenarioBuildError(
            "Folder output tidak boleh berada di dalam folder input Phase 14G."
        )
    if output_root == source.parent:
        raise ScenarioBuildError("Folder output tidak boleh menggantikan parent input.")

    _validate_source(source)
    source_hashes_before = _relative_file_hashes(source)

    output_root.mkdir(parents=True, exist_ok=True)
    existing = [output_root / scenario for scenario in SCENARIOS if (output_root / scenario).exists()]
    if existing and not overwrite:
        names = ", ".join(path.name for path in existing)
        raise ScenarioBuildError(
            f"Output skenario sudah ada ({names}). Tidak ada yang ditimpa. "
            "Gunakan --overwrite hanya jika memang ingin mengganti hasil generator sebelumnya."
        )

    staging_parent = Path(
        tempfile.mkdtemp(prefix="phase14h_travel_stress_", dir=str(output_root.parent))
    )
    summaries: list[dict[str, Any]] = []
    manifest_scenarios: dict[str, Any] = {}

    try:
        for scenario_id, multiplier in SCENARIOS.items():
            staged_scenario = staging_parent / scenario_id
            shutil.copytree(source, staged_scenario)

            scenario_summaries: list[dict[str, Any]] = []
            scenario_audit: list[dict[str, Any]] = []
            for filename in TRAVEL_FILES:
                summary, audit_rows = _transform_matrix(
                    source / filename,
                    staged_scenario / filename,
                    scenario_id,
                    multiplier,
                )
                scenario_summaries.append(summary)
                scenario_audit.extend(audit_rows)
                summaries.append(summary)

            # All non-target files must remain byte-identical to the source.
            source_file_hashes = _relative_file_hashes(source)
            staged_file_hashes = _relative_file_hashes(staged_scenario)
            if set(source_file_hashes) != set(staged_file_hashes):
                raise ScenarioBuildError(
                    f"Daftar file berubah pada skenario {scenario_id}."
                )
            for relative_path, source_hash in source_file_hashes.items():
                if relative_path in TRAVEL_FILES:
                    continue
                if staged_file_hashes[relative_path] != source_hash:
                    raise ScenarioBuildError(
                        f"File non-matriks berubah pada {scenario_id}: {relative_path}"
                    )

            manifest_scenarios[scenario_id] = {
                "multiplier": str(multiplier),
                "input_path": str(output_root / scenario_id),
                "file_count": len(staged_file_hashes),
                "matrix_summaries": scenario_summaries,
                "status": "TRANSFORM_PASS",
                "report_label": LABEL,
            }

            audit_path = reports / f"{scenario_id}_transform_audit.csv"
            audit_headers = [
                "scenario_id",
                "source_file",
                "row_number_data",
                "vehicle_type",
                "from_location_id",
                "to_location_id",
                "duration_original_min",
                "multiplier",
                "duration_expected_unrounded_min",
                "duration_transformed_min",
                "rounding_method",
                "report_label",
            ]
            # Some matrices do not have vehicle_type; DictWriter fills it blank.
            _write_csv(audit_path, audit_headers, audit_rows)

        source_hashes_after = _relative_file_hashes(source)
        if source_hashes_before != source_hashes_after:
            raise ScenarioBuildError(
                "Integritas input Phase 14G berubah selama proses. Periksa sumber sebelum melanjutkan."
            )

        # Promote staged outputs only after all three scenarios pass their audits.
        for scenario_id in SCENARIOS:
            final_path = output_root / scenario_id
            staged_path = staging_parent / scenario_id
            if final_path.exists():
                if not overwrite:
                    raise ScenarioBuildError(
                        f"Folder sudah ada dan tidak boleh ditimpa: {final_path}"
                    )
                shutil.rmtree(final_path)
            shutil.move(str(staged_path), str(final_path))

        generated_at = datetime.now().astimezone().isoformat()
        manifest = {
            "phase": "14H.2",
            "experiment": "travel_time_stress",
            "status": "GENERATOR_PASS",
            "generated_at": generated_at,
            "report_label": LABEL,
            "source_input_dir": str(source),
            "scenario_output_dir": str(output_root),
            "source_files_sha256_before": source_hashes_before,
            "source_files_sha256_after": source_hashes_after,
            "source_unchanged": source_hashes_before == source_hashes_after,
            "transformed_columns": ["duration_min"],
            "transformed_files": list(TRAVEL_FILES),
            "rounding_method": "ROUND_CEILING_TO_WHOLE_MINUTE",
            "scenarios": manifest_scenarios,
            "limitations": [
                "SIMULATION ONLY; based on Phase 14G estimated synthetic OD matrices.",
                "Travel-time multipliers are controlled stress assumptions, not observed traffic data.",
                "Distances, service durations, deadlines, capacities, costs, and shifts are unchanged.",
                "No live traffic feed or verified road-routing source is used.",
            ],
        }

        reports.mkdir(parents=True, exist_ok=True)
        manifest_json = reports / "PHASE14H_SCENARIO_MANIFEST.json"
        manifest_json.write_text(
            json.dumps(manifest, indent=2, ensure_ascii=False),
            encoding="utf-8",
        )

        manifest_csv = reports / "PHASE14H_SCENARIO_MANIFEST.csv"
        manifest_rows = []
        for summary in summaries:
            manifest_rows.append(summary)
        manifest_headers = [
            "scenario_id",
            "source_file",
            "rows",
            "multiplier",
            "original_duration_sum_min",
            "transformed_duration_sum_min",
            "original_duration_mean_min",
            "transformed_duration_mean_min",
            "source_sha256",
            "output_sha256",
            "report_label",
        ]
        _write_csv(manifest_csv, manifest_headers, manifest_rows)

        return {
            "status": "GENERATOR_PASS",
            "scenario_count": len(SCENARIOS),
            "matrix_summary_count": len(summaries),
            "source_unchanged": True,
            "input_dir": str(source),
            "output_dir": str(output_root),
            "report_dir": str(reports),
            "manifest_json": str(manifest_json),
            "manifest_csv": str(manifest_csv),
            "scenarios": manifest_scenarios,
        }
    finally:
        shutil.rmtree(staging_parent, ignore_errors=True)
