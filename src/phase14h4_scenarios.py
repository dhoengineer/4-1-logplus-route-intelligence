"""Build isolated Phase 14H.4 capacity and deadline stress scenarios.

All generated data are SIMULATION ONLY. The Phase 14G source is treated as
read-only. Each scenario copies the complete input directory and modifies
only its declared target file/columns.

Capacity stress modifies capacity_kg and capacity_m3 in
vehicle_shift_availability_template.csv (the per-session/per-shift capacity
records consumed by the Phase 14G.2 optimizer). vehicle_master.csv and all
other files remain byte-identical because its schema was not part of the
confirmed 14H.4 input inspection.

Deadline stress applies an earlier latest-service-finish deadline to rows
whose deadline_type is exactly "time_window". It moves
latest_arrival_before_service_datetime by the same number of minutes so the
service-duration relationship remains consistent. earliest_service_start,
service duration, and every date_only row remain unchanged.

Tightened windows that become mathematically infeasible are retained and
flagged in the audit/manifest. Such a row is an intentional stress-test
condition, not a generator failure.
"""

from __future__ import annotations

import csv
import hashlib
import json
import shutil
import tempfile
from datetime import datetime, timedelta
from decimal import Decimal, InvalidOperation
from pathlib import Path
from typing import Any

LABEL = "SIMULATION ONLY"
AVAILABILITY_FILE = "vehicle_shift_availability_template.csv"
STOPS_FILE = "delivery_stops.csv"
TIME_WINDOWS_FILE = "time_windows.csv"

CAPACITY_SCENARIOS: dict[str, Decimal] = {
    "capacity_90pct": Decimal("0.90"),
    "capacity_80pct": Decimal("0.80"),
}
DEADLINE_SCENARIOS: dict[str, int] = {
    "deadline_minus_15min": 15,
    "deadline_minus_30min": 30,
}
SCENARIOS: dict[str, dict[str, Any]] = {
    **{
        name: {
            "kind": "capacity",
            "factor": factor,
            "target_file": AVAILABILITY_FILE,
            "target_columns": ["capacity_kg", "capacity_m3"],
        }
        for name, factor in CAPACITY_SCENARIOS.items()
    },
    **{
        name: {
            "kind": "deadline",
            "advance_minutes": minutes,
            "target_file": TIME_WINDOWS_FILE,
            "target_columns": [
                "latest_service_finish_datetime",
                "latest_arrival_before_service_datetime",
            ],
        }
        for name, minutes in DEADLINE_SCENARIOS.items()
    },
}

REQUIRED_COLUMNS: dict[str, set[str]] = {
    STOPS_FILE: {
        "session_id", "batch_id", "stop_id", "weight_kg", "volume_m3",
        "service_duration_min", "deadline_type_normalized",
    },
    TIME_WINDOWS_FILE: {
        "session_id", "batch_id", "stop_id", "deadline_type",
        "earliest_service_start_datetime", "latest_service_finish_datetime",
        "latest_arrival_before_service_datetime", "service_duration_min",
        "timezone", "report_label",
    },
    AVAILABILITY_FILE: {
        "session_id", "batch_id", "delivery_date", "vehicle_id", "vehicle_type",
        "capacity_kg", "capacity_m3", "base_location_id", "cost_per_km_idr",
        "shift_id", "shift_label", "fixed_cost_idr", "available_from",
        "available_until", "candidate_observed_in", "availability_confirmation",
        "report_label",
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


def _write_csv(path: Path, headers: list[str], rows: list[dict[str, Any]]) -> None:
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


def _decimal(value: str, *, label: str, positive: bool = True) -> Decimal:
    try:
        number = Decimal((value or "").strip())
    except (InvalidOperation, AttributeError) as exc:
        raise ScenarioBuildError(f"Nilai numerik tidak valid untuk {label}: {value!r}") from exc
    if not number.is_finite() or (positive and number <= 0):
        qualifier = "> 0" if positive else "finite"
        raise ScenarioBuildError(f"Nilai {label} harus {qualifier}: {value!r}")
    return number


def _format_decimal(value: Decimal) -> str:
    text = format(value.normalize(), "f")
    return "0" if text in {"-0", ""} else text


def _parse_datetime(value: str, *, label: str) -> datetime:
    try:
        return datetime.fromisoformat((value or "").strip())
    except (ValueError, TypeError) as exc:
        raise ScenarioBuildError(f"Datetime tidak valid untuk {label}: {value!r}") from exc


def _key(row: dict[str, str]) -> tuple[str, str, str]:
    return (
        (row.get("session_id") or "").strip(),
        (row.get("batch_id") or "").strip(),
        (row.get("stop_id") or "").strip(),
    )


def _validate_source(input_dir: Path) -> dict[str, Any]:
    if not input_dir.is_dir():
        raise ScenarioBuildError(f"Folder input Phase 14G tidak ditemukan: {input_dir}")

    required_paths = [input_dir / name for name in (STOPS_FILE, TIME_WINDOWS_FILE, AVAILABILITY_FILE)]
    missing_files = [str(path) for path in required_paths if not path.is_file()]
    if missing_files:
        raise ScenarioBuildError("File wajib tidak ditemukan: " + ", ".join(missing_files))

    loaded: dict[str, tuple[list[str], list[dict[str, str]]]] = {}
    for filename in (STOPS_FILE, TIME_WINDOWS_FILE, AVAILABILITY_FILE):
        headers, rows = _read_csv(input_dir / filename)
        missing = REQUIRED_COLUMNS[filename] - set(headers)
        if missing:
            raise ScenarioBuildError(f"Kolom wajib hilang pada {filename}: {sorted(missing)}")
        if not rows:
            raise ScenarioBuildError(f"CSV wajib kosong: {filename}")
        loaded[filename] = (headers, rows)

    stop_headers, stop_rows = loaded[STOPS_FILE]
    window_headers, window_rows = loaded[TIME_WINDOWS_FILE]
    av_headers, av_rows = loaded[AVAILABILITY_FILE]

    stop_map: dict[tuple[str, str, str], dict[str, str]] = {}
    for i, row in enumerate(stop_rows, start=2):
        key = _key(row)
        if not all(key):
            raise ScenarioBuildError(f"Key stop kosong pada {STOPS_FILE} baris {i}")
        if key in stop_map:
            raise ScenarioBuildError(f"Stop duplikat {key} pada {STOPS_FILE}")
        stop_map[key] = row
        _decimal(row["weight_kg"], label=f"weight_kg {key}", positive=False)
        _decimal(row["volume_m3"], label=f"volume_m3 {key}", positive=False)
        _decimal(row["service_duration_min"], label=f"service_duration_min {key}")

    window_map: dict[tuple[str, str, str], dict[str, str]] = {}
    type_counts: dict[str, int] = {}
    for i, row in enumerate(window_rows, start=2):
        key = _key(row)
        if not all(key):
            raise ScenarioBuildError(f"Key time window kosong pada baris {i}")
        if key in window_map:
            raise ScenarioBuildError(f"Time window duplikat {key}")
        window_map[key] = row
        deadline_type = (row.get("deadline_type") or "").strip()
        if deadline_type not in {"time_window", "date_only"}:
            raise ScenarioBuildError(
                f"deadline_type harus time_window/date_only pada {key}: {deadline_type!r}"
            )
        type_counts[deadline_type] = type_counts.get(deadline_type, 0) + 1
        stop = stop_map.get(key)
        if stop is None:
            raise ScenarioBuildError(f"Time window tidak memiliki pasangan delivery stop: {key}")
        expected_type = (stop.get("deadline_type_normalized") or "").strip()
        if expected_type != deadline_type:
            raise ScenarioBuildError(
                f"deadline_type tidak cocok antara stop dan window pada {key}: "
                f"{expected_type!r} vs {deadline_type!r}"
            )
        stop_duration = _decimal(stop["service_duration_min"], label=f"stop service duration {key}")
        window_duration = _decimal(row["service_duration_min"], label=f"window service duration {key}")
        if stop_duration != window_duration:
            raise ScenarioBuildError(f"service_duration_min berbeda antara stop dan window pada {key}")
        earliest = _parse_datetime(row["earliest_service_start_datetime"], label=f"earliest {key}")
        latest_finish = _parse_datetime(row["latest_service_finish_datetime"], label=f"latest finish {key}")
        latest_arrival = _parse_datetime(row["latest_arrival_before_service_datetime"], label=f"latest arrival {key}")
        if latest_finish < earliest:
            raise ScenarioBuildError(f"latest_service_finish lebih awal dari earliest_service_start pada {key}")
        if (latest_arrival + timedelta(minutes=float(window_duration))) != latest_finish:
            raise ScenarioBuildError(
                f"latest_arrival_before_service + service_duration tidak sama dengan latest_service_finish pada {key}"
            )
    if set(window_map) != set(stop_map):
        missing_windows = sorted(set(stop_map) - set(window_map))
        extra_windows = sorted(set(window_map) - set(stop_map))
        raise ScenarioBuildError(
            f"Relasi stop/time window tidak lengkap. Missing windows={missing_windows}; extra windows={extra_windows}"
        )

    av_keys: set[tuple[str, str, str]] = set()
    session_vehicles: dict[str, set[str]] = {}
    session_shifts: dict[str, set[str]] = {}
    vehicle_types: dict[str, str] = {}
    vehicle_capacity_values: dict[str, set[tuple[Decimal, Decimal]]] = {}
    sessions = {key[0] for key in stop_map}
    for i, row in enumerate(av_rows, start=2):
        session = (row.get("session_id") or "").strip()
        vehicle = (row.get("vehicle_id") or "").strip()
        shift = (row.get("shift_id") or "").strip()
        key = (session, vehicle, shift)
        if not all(key):
            raise ScenarioBuildError(f"Key availability kosong pada baris {i}")
        if key in av_keys:
            raise ScenarioBuildError(f"Vehicle-shift duplikat: {key}")
        av_keys.add(key)
        if session not in sessions:
            raise ScenarioBuildError(f"Availability session tidak ditemukan pada stops: {session}")
        session_vehicles.setdefault(session, set()).add(vehicle)
        session_shifts.setdefault(session, set()).add(shift)
        vehicle_type = (row.get("vehicle_type") or "").strip()
        if not vehicle_type:
            raise ScenarioBuildError(f"vehicle_type kosong untuk {key}")
        if vehicle in vehicle_types and vehicle_types[vehicle] != vehicle_type:
            raise ScenarioBuildError(f"vehicle_type tidak konsisten untuk {vehicle}")
        vehicle_types[vehicle] = vehicle_type
        kg = _decimal(row["capacity_kg"], label=f"capacity_kg {key}")
        m3 = _decimal(row["capacity_m3"], label=f"capacity_m3 {key}")
        vehicle_capacity_values.setdefault(vehicle, set()).add((kg, m3))
        if not (row.get("report_label") or "").strip():
            raise ScenarioBuildError(f"report_label kosong pada availability {key}")

    if len(sessions) != 6:
        raise ScenarioBuildError(f"Diharapkan 6 session, ditemukan {len(sessions)}")
    expected_vehicles: set[str] | None = None
    expected_shift_count = 2
    for session in sorted(sessions):
        vehicles = session_vehicles.get(session, set())
        shifts = session_shifts.get(session, set())
        if len(vehicles) != 4:
            raise ScenarioBuildError(f"Session {session} harus memiliki 4 kandidat kendaraan, ditemukan {len(vehicles)}")
        if expected_vehicles is None:
            expected_vehicles = set(vehicles)
        elif vehicles != expected_vehicles:
            raise ScenarioBuildError(f"Komposisi kandidat kendaraan tidak konsisten pada {session}")
        if len(shifts) != expected_shift_count:
            raise ScenarioBuildError(f"Session {session} harus memiliki 2 jenis shift, ditemukan {len(shifts)}")
        for vehicle in vehicles:
            pairs = [key for key in av_keys if key[0] == session and key[1] == vehicle]
            if len(pairs) != expected_shift_count:
                raise ScenarioBuildError(
                    f"Kendaraan {vehicle} pada {session} harus memiliki 2 baris shift, ditemukan {len(pairs)}"
                )
    for vehicle, capacity_set in vehicle_capacity_values.items():
        if len(capacity_set) != 1:
            raise ScenarioBuildError(f"Kapasitas baseline tidak konsisten antar shift/session untuk {vehicle}")

    return {
        "loaded": loaded,
        "stop_count": len(stop_rows),
        "time_window_count": len(window_rows),
        "deadline_type_counts": type_counts,
        "availability_rows": len(av_rows),
        "sessions": sorted(sessions),
        "vehicle_ids": sorted(vehicle_types),
        "vehicle_types": vehicle_types,
        "source_capacity_by_vehicle": {
            vehicle: {
                "capacity_kg": str(next(iter(values))[0]),
                "capacity_m3": str(next(iter(values))[1]),
            }
            for vehicle, values in vehicle_capacity_values.items()
        },
    }


def _transform_capacity(
    source_file: Path,
    output_file: Path,
    scenario_id: str,
    factor: Decimal,
) -> tuple[dict[str, Any], list[dict[str, Any]]]:
    headers, rows = _read_csv(source_file)
    output_rows: list[dict[str, Any]] = []
    audit: list[dict[str, Any]] = []
    totals = {"capacity_kg": Decimal("0"), "capacity_m3": Decimal("0")}
    new_totals = {"capacity_kg": Decimal("0"), "capacity_m3": Decimal("0")}
    changed = 0
    for row_index, source_row in enumerate(rows, start=1):
        row: dict[str, Any] = dict(source_row)
        for column in ("capacity_kg", "capacity_m3"):
            original = _decimal(source_row[column], label=f"{column} row {row_index}")
            transformed = original * factor
            if transformed <= 0:
                raise ScenarioBuildError(f"Hasil kapasitas tidak positif pada {column} row {row_index}")
            row[column] = _format_decimal(transformed)
            totals[column] += original
            new_totals[column] += transformed
        changed += 1
        audit.append({
            "scenario_id": scenario_id,
            "session_id": source_row.get("session_id", ""),
            "vehicle_id": source_row.get("vehicle_id", ""),
            "vehicle_type": source_row.get("vehicle_type", ""),
            "shift_id": source_row.get("shift_id", ""),
            "capacity_kg_original": source_row["capacity_kg"],
            "capacity_kg_transformed": row["capacity_kg"],
            "capacity_m3_original": source_row["capacity_m3"],
            "capacity_m3_transformed": row["capacity_m3"],
            "capacity_factor": str(factor),
            "report_label": LABEL,
        })
        output_rows.append(row)

    _write_csv(output_file, headers, output_rows)
    out_headers, written = _read_csv(output_file)
    if out_headers != headers or len(written) != len(rows):
        raise ScenarioBuildError(f"Header/row count berubah setelah transformasi {scenario_id}")
    for i, (before, after) in enumerate(zip(rows, written), start=1):
        for column in headers:
            if column in {"capacity_kg", "capacity_m3"}:
                expected = _format_decimal(_decimal(before[column], label=f"{column} row {i}") * factor)
                if after[column] != expected:
                    raise ScenarioBuildError(f"Transformasi {column} tidak sesuai pada baris {i}")
            elif before[column] != after[column]:
                raise ScenarioBuildError(f"Kolom {column} berubah tanpa izin pada {scenario_id}, baris {i}")

    summary = {
        "scenario_id": scenario_id,
        "target_file": AVAILABILITY_FILE,
        "rows": len(rows),
        "rows_transformed": changed,
        "capacity_factor": str(factor),
        "capacity_kg_sum_original": str(totals["capacity_kg"]),
        "capacity_kg_sum_transformed": str(new_totals["capacity_kg"]),
        "capacity_m3_sum_original": str(totals["capacity_m3"]),
        "capacity_m3_sum_transformed": str(new_totals["capacity_m3"]),
        "source_sha256": sha256_file(source_file),
        "output_sha256": sha256_file(output_file),
        "report_label": LABEL,
    }
    return summary, audit


def _transform_deadline(
    stops: list[dict[str, str]],
    source_file: Path,
    output_file: Path,
    scenario_id: str,
    advance_minutes: int,
) -> tuple[dict[str, Any], list[dict[str, Any]]]:
    headers, rows = _read_csv(source_file)
    stop_map = {_key(row): row for row in stops}
    output_rows: list[dict[str, Any]] = []
    audit: list[dict[str, Any]] = []
    count_time_window = 0
    count_date_only_unchanged = 0
    infeasible: list[dict[str, Any]] = []
    delta = timedelta(minutes=advance_minutes)

    for row_index, source_row in enumerate(rows, start=1):
        row: dict[str, Any] = dict(source_row)
        key = _key(source_row)
        deadline_type = (source_row.get("deadline_type") or "").strip()
        stop_row = stop_map[key]
        service_min = int(_decimal(source_row["service_duration_min"], label=f"service duration {key}"))
        earliest = _parse_datetime(source_row["earliest_service_start_datetime"], label=f"earliest {key}")
        original_finish = _parse_datetime(source_row["latest_service_finish_datetime"], label=f"latest finish {key}")
        original_arrival = _parse_datetime(source_row["latest_arrival_before_service_datetime"], label=f"latest arrival {key}")
        new_finish = original_finish
        new_arrival = original_arrival
        modified = False

        if deadline_type == "time_window":
            count_time_window += 1
            new_finish = original_finish - delta
            new_arrival = original_arrival - delta
            row["latest_service_finish_datetime"] = new_finish.isoformat(timespec="seconds")
            row["latest_arrival_before_service_datetime"] = new_arrival.isoformat(timespec="seconds")
            modified = True
        elif deadline_type == "date_only":
            count_date_only_unchanged += 1
        else:
            raise ScenarioBuildError(f"deadline_type tidak dikenal pada {key}: {deadline_type!r}")

        latest_possible_finish_from_open = earliest + timedelta(minutes=service_min)
        feasible = new_finish >= latest_possible_finish_from_open
        slack_min = int((new_finish - latest_possible_finish_from_open).total_seconds() // 60)
        audit_row = {
            "scenario_id": scenario_id,
            "session_id": key[0],
            "batch_id": key[1],
            "stop_id": key[2],
            "deadline_type": deadline_type,
            "earliest_service_start_datetime": source_row["earliest_service_start_datetime"],
            "latest_finish_original": source_row["latest_service_finish_datetime"],
            "latest_finish_transformed": row["latest_service_finish_datetime"],
            "latest_arrival_original": source_row["latest_arrival_before_service_datetime"],
            "latest_arrival_transformed": row["latest_arrival_before_service_datetime"],
            "service_duration_min": service_min,
            "deadline_advanced_min": advance_minutes if modified else 0,
            "latest_finish_minus_earliest_start_min": int((new_finish - earliest).total_seconds() // 60),
            "required_service_duration_min": service_min,
            "service_window_slack_min": slack_min,
            "window_feasible_after_stress": feasible,
            "modified": modified,
            "source_deadline_type_normalized": stop_row.get("deadline_type_normalized", ""),
            "report_label": LABEL,
        }
        audit.append(audit_row)
        if modified and not feasible:
            infeasible.append({
                "session_id": key[0],
                "batch_id": key[1],
                "stop_id": key[2],
                "reason": "latest finish precedes earliest service start + service duration",
                "slack_min": slack_min,
            })
        output_rows.append(row)

    _write_csv(output_file, headers, output_rows)
    out_headers, written = _read_csv(output_file)
    if out_headers != headers or len(written) != len(rows):
        raise ScenarioBuildError(f"Header/row count berubah setelah transformasi {scenario_id}")
    for i, (before, after) in enumerate(zip(rows, written), start=1):
        key = _key(before)
        if before["deadline_type"] == "date_only":
            if before != after:
                raise ScenarioBuildError(f"Record date_only berubah pada {scenario_id}: {key}")
        else:
            for column in headers:
                if column in {"latest_service_finish_datetime", "latest_arrival_before_service_datetime"}:
                    continue
                if before[column] != after[column]:
                    raise ScenarioBuildError(
                        f"Kolom {column} berubah tanpa izin pada {scenario_id}: {key}"
                    )
            expected_finish = (
                _parse_datetime(before["latest_service_finish_datetime"], label=f"finish {key}")
                - delta
            ).isoformat(timespec="seconds")
            expected_arrival = (
                _parse_datetime(before["latest_arrival_before_service_datetime"], label=f"arrival {key}")
                - delta
            ).isoformat(timespec="seconds")
            if after["latest_service_finish_datetime"] != expected_finish:
                raise ScenarioBuildError(f"Latest finish salah ditransformasikan pada {key}")
            if after["latest_arrival_before_service_datetime"] != expected_arrival:
                raise ScenarioBuildError(f"Latest arrival salah ditransformasikan pada {key}")

    summary = {
        "scenario_id": scenario_id,
        "target_file": TIME_WINDOWS_FILE,
        "rows": len(rows),
        "time_window_rows_transformed": count_time_window,
        "date_only_rows_unchanged": count_date_only_unchanged,
        "deadline_advanced_min": advance_minutes,
        "mathematically_infeasible_time_windows": len(infeasible),
        "infeasible_stop_ids": [item["stop_id"] for item in infeasible],
        "source_sha256": sha256_file(source_file),
        "output_sha256": sha256_file(output_file),
        "report_label": LABEL,
    }
    return summary, audit


def build_scenarios(
    input_dir: str | Path,
    output_dir: str | Path,
    report_dir: str | Path,
    *,
    overwrite: bool = False,
) -> dict[str, Any]:
    """Build two capacity and two deadline scenarios from one immutable source."""
    source = Path(input_dir).expanduser().resolve()
    output_root = Path(output_dir).expanduser().resolve()
    reports = Path(report_dir).expanduser().resolve()
    if source == output_root or source in output_root.parents:
        raise ScenarioBuildError("Folder output tidak boleh berada di dalam folder input Phase 14G.")
    if output_root == source.parent:
        raise ScenarioBuildError("Folder output tidak boleh menggantikan parent input Phase 14G.")

    source_info = _validate_source(source)
    source_hashes_before = _relative_file_hashes(source)
    if not source_hashes_before:
        raise ScenarioBuildError("Folder input sumber tidak memiliki file.")

    output_root.mkdir(parents=True, exist_ok=True)
    existing = [output_root / name for name in SCENARIOS if (output_root / name).exists()]
    if existing and not overwrite:
        names = ", ".join(path.name for path in existing)
        raise ScenarioBuildError(
            f"Folder output sudah ada ({names}); tidak ada yang ditimpa. Gunakan --overwrite secara sengaja."
        )

    staging_parent = Path(tempfile.mkdtemp(prefix="phase14h4_stress_", dir=str(output_root.parent)))
    scenario_manifest: dict[str, Any] = {}
    audit_outputs: list[tuple[str, list[dict[str, Any]]]] = []
    try:
        stops = source_info["loaded"][STOPS_FILE][1]
        for scenario_id, config in SCENARIOS.items():
            staged = staging_parent / scenario_id
            shutil.copytree(source, staged)
            target_name = config["target_file"]
            source_target = source / target_name
            staged_target = staged / target_name
            if config["kind"] == "capacity":
                summary, audit = _transform_capacity(
                    source_target, staged_target, scenario_id, config["factor"]
                )
            else:
                summary, audit = _transform_deadline(
                    stops, source_target, staged_target, scenario_id, config["advance_minutes"]
                )

            source_hashes = _relative_file_hashes(source)
            staged_hashes = _relative_file_hashes(staged)
            if set(source_hashes) != set(staged_hashes):
                raise ScenarioBuildError(f"Daftar file berbeda pada skenario {scenario_id}")
            for relative, digest in source_hashes.items():
                if relative == target_name:
                    continue
                if staged_hashes[relative] != digest:
                    raise ScenarioBuildError(f"File non-target berubah pada {scenario_id}: {relative}")

            summary.update({
                "kind": config["kind"],
                "modified_columns": config["target_columns"],
            })
            scenario_manifest[scenario_id] = {
                **summary,
                "input_path": str(output_root / scenario_id),
                "file_count": len(staged_hashes),
                "target_file_only_modified": True,
                "status": "TRANSFORM_PASS",
            }
            audit_outputs.append((scenario_id, audit))

        source_hashes_after = _relative_file_hashes(source)
        if source_hashes_before != source_hashes_after:
            raise ScenarioBuildError("Integritas input Phase 14G berubah selama generator berjalan")

        # Promote only after all four staged scenarios and their audits pass.
        for scenario_id in SCENARIOS:
            final_path = output_root / scenario_id
            staged_path = staging_parent / scenario_id
            if final_path.exists():
                if not overwrite:
                    raise ScenarioBuildError(f"Folder sudah ada dan tidak boleh ditimpa: {final_path}")
                shutil.rmtree(final_path)
            shutil.move(str(staged_path), str(final_path))

        reports.mkdir(parents=True, exist_ok=True)
        audit_manifest_rows: list[dict[str, Any]] = []
        for scenario_id, rows in audit_outputs:
            if scenario_id.startswith("capacity_"):
                headers = [
                    "scenario_id", "session_id", "vehicle_id", "vehicle_type", "shift_id",
                    "capacity_kg_original", "capacity_kg_transformed", "capacity_m3_original",
                    "capacity_m3_transformed", "capacity_factor", "report_label",
                ]
            else:
                headers = [
                    "scenario_id", "session_id", "batch_id", "stop_id", "deadline_type",
                    "earliest_service_start_datetime", "latest_finish_original",
                    "latest_finish_transformed", "latest_arrival_original",
                    "latest_arrival_transformed", "service_duration_min",
                    "deadline_advanced_min", "latest_finish_minus_earliest_start_min",
                    "required_service_duration_min", "service_window_slack_min",
                    "window_feasible_after_stress", "modified",
                    "source_deadline_type_normalized", "report_label",
                ]
            audit_path = reports / f"{scenario_id}_transform_audit.csv"
            _write_csv(audit_path, headers, rows)
            audit_manifest_rows.append({
                "scenario_id": scenario_id,
                "audit_file": audit_path.name,
                "audit_rows": len(rows),
                "report_label": LABEL,
            })

        manifest = {
            "phase": "14H.4",
            "experiment": "capacity_and_deadline_stress",
            "status": "GENERATOR_PASS",
            "generated_at": datetime.now().astimezone().isoformat(),
            "report_label": LABEL,
            "source_input_dir": str(source),
            "scenario_output_dir": str(output_root),
            "source_unchanged": source_hashes_before == source_hashes_after,
            "source_files_sha256_before": source_hashes_before,
            "source_files_sha256_after": source_hashes_after,
            "source_profile": {
                "stops": source_info["stop_count"],
                "time_window_rows": source_info["time_window_count"],
                "deadline_type_counts": source_info["deadline_type_counts"],
                "availability_rows": source_info["availability_rows"],
                "sessions": source_info["sessions"],
                "vehicle_ids": source_info["vehicle_ids"],
                "source_capacity_by_vehicle": source_info["source_capacity_by_vehicle"],
            },
            "scenario_design": {
                "capacity": "Multiply both capacity_kg and capacity_m3 in all 48 per-shift availability rows; keep costs, time windows, and all other files unchanged.",
                "deadline": "For deadline_type=time_window only, advance latest_service_finish_datetime by 15/30 minutes and advance latest_arrival_before_service_datetime by the same amount. Keep earliest start and service duration unchanged. date_only rows are unchanged.",
                "deadline_infeasibility_policy": "Mathematically infeasible tightened windows are retained and explicitly flagged; generator still passes so optimizer can be tested against them.",
                "vehicle_master_policy": "vehicle_master.csv remains byte-identical. Capacity stress is applied to per-shift capacity records in vehicle_shift_availability_template.csv.",
            },
            "scenarios": scenario_manifest,
            "audit_files": audit_manifest_rows,
            "limitations": [
                "SIMULATION ONLY; no real fleet capacity or customer deadline claims.",
                "Capacity multipliers are controlled assumptions applied to both weight and volume capacity.",
                "Deadline stress shortens only the latest service finish, not the earliest opening time.",
                "date_only windows are never narrowed because source data provide no narrower hour limits.",
                "Some deadline stress rows may become mathematically infeasible by design.",
                "vehicle_master.csv and all non-target files are preserved byte-for-byte.",
            ],
        }
        manifest_json = reports / "PHASE14H4_CAPACITY_DEADLINE_MANIFEST.json"
        manifest_json.write_text(json.dumps(manifest, indent=2, ensure_ascii=False), encoding="utf-8")
        manifest_csv = reports / "PHASE14H4_CAPACITY_DEADLINE_MANIFEST.csv"
        manifest_rows = []
        for scenario_id, summary in scenario_manifest.items():
            manifest_rows.append({
                "scenario_id": scenario_id,
                "kind": summary["kind"],
                "target_file": summary["target_file"],
                "rows": summary["rows"],
                "capacity_factor": summary.get("capacity_factor", ""),
                "deadline_advanced_min": summary.get("deadline_advanced_min", ""),
                "time_window_rows_transformed": summary.get("time_window_rows_transformed", ""),
                "date_only_rows_unchanged": summary.get("date_only_rows_unchanged", ""),
                "mathematically_infeasible_time_windows": summary.get("mathematically_infeasible_time_windows", ""),
                "infeasible_stop_ids": ";".join(summary.get("infeasible_stop_ids", [])),
                "source_sha256": summary["source_sha256"],
                "output_sha256": summary["output_sha256"],
                "report_label": LABEL,
            })
        csv_headers = [
            "scenario_id", "kind", "target_file", "rows", "capacity_factor",
            "deadline_advanced_min", "time_window_rows_transformed",
            "date_only_rows_unchanged", "mathematically_infeasible_time_windows",
            "infeasible_stop_ids", "source_sha256", "output_sha256", "report_label",
        ]
        _write_csv(manifest_csv, csv_headers, manifest_rows)

        return {
            "status": "GENERATOR_PASS",
            "scenario_count": len(SCENARIOS),
            "source_unchanged": True,
            "source_dir": str(source),
            "output_dir": str(output_root),
            "report_dir": str(reports),
            "manifest_json": str(manifest_json),
            "manifest_csv": str(manifest_csv),
            "scenarios": scenario_manifest,
        }
    finally:
        shutil.rmtree(staging_parent, ignore_errors=True)
