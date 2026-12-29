"""Build isolated, slack-aware Phase 14H.4 deadline scenarios.

SIMULATION ONLY. The Phase 14G input is read-only. The generator creates
three new scenario folders in a separate output root and never edits the
existing Phase 14H input tree.

Valid scenarios cap each stop's actual deadline reduction at its available
service-window slack. The invalid STOP-602 scenario deliberately applies a
15-minute reduction without the slack cap, producing a separately auditable
validation-negative dataset.
"""

from __future__ import annotations

import csv
import hashlib
import json
import shutil
import tempfile
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any, Iterable

LABEL = "SIMULATION ONLY"
STOPS_FILE = "delivery_stops.csv"
TIME_WINDOWS_FILE = "time_windows.csv"
AVAILABILITY_FILE = "vehicle_shift_availability_template.csv"

VALID_SCENARIOS = {
    "deadline_minus_15min_valid": 15,
    "deadline_minus_30min_valid": 30,
}
INVALID_SCENARIO = "deadline_invalid_STOP602"
INVALID_TARGET_STOP_ID = "STOP-602"
INVALID_TARGET_SESSION_ID = "SHD-BKS-006"
INVALID_REQUESTED_REDUCTION_MIN = 15
SCENARIO_NAMES = [*VALID_SCENARIOS, INVALID_SCENARIO]

STOP_REQUIRED_COLUMNS = {
    "session_id", "batch_id", "stop_id", "service_duration_min",
    "deadline_type_normalized",
}
WINDOW_REQUIRED_COLUMNS = {
    "session_id", "batch_id", "stop_id", "deadline_type",
    "earliest_service_start_datetime", "latest_service_finish_datetime",
    "latest_arrival_before_service_datetime", "service_duration_min",
    "report_label",
}
AUDIT_FIELDS = [
    "scenario_id", "session_id", "batch_id", "stop_id", "deadline_type",
    "earliest_service_start_datetime", "latest_finish_original",
    "latest_finish_transformed", "latest_arrival_original",
    "latest_arrival_transformed", "service_duration_min",
    "available_slack_before_min", "requested_reduction_min",
    "actual_reduction_min", "unapplied_reduction_min", "slack_after_min",
    "window_feasible_after_stress", "transformation_action", "report_label",
]


class ScenarioBuildError(RuntimeError):
    """Raised when source data or output paths fail safety/integrity checks."""


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def directory_hashes(directory: Path) -> dict[str, str]:
    if not directory.exists():
        return {}
    return {
        path.relative_to(directory).as_posix(): sha256_file(path)
        for path in sorted(directory.rglob("*"))
        if path.is_file()
    }


def _read_csv(path: Path) -> tuple[list[str], list[dict[str, str]]]:
    try:
        with path.open("r", encoding="utf-8-sig", newline="") as stream:
            reader = csv.DictReader(stream)
            if not reader.fieldnames:
                raise ScenarioBuildError(f"CSV tidak memiliki header: {path}")
            return list(reader.fieldnames), list(reader)
    except UnicodeDecodeError as exc:
        raise ScenarioBuildError(f"CSV bukan UTF-8 yang valid: {path}") from exc


def _write_csv(path: Path, headers: list[str], rows: list[dict[str, Any]]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8", newline="") as stream:
        writer = csv.DictWriter(
            stream, fieldnames=headers, extrasaction="raise", lineterminator="\n"
        )
        writer.writeheader()
        writer.writerows(rows)


def _parse_dt(value: str, *, label: str) -> datetime:
    try:
        return datetime.fromisoformat((value or "").strip())
    except (TypeError, ValueError) as exc:
        raise ScenarioBuildError(f"Datetime tidak valid untuk {label}: {value!r}") from exc


def _duration_minutes(value: str, *, label: str) -> int:
    try:
        number = float((value or "").strip())
    except (TypeError, ValueError) as exc:
        raise ScenarioBuildError(f"Durasi tidak valid untuk {label}: {value!r}") from exc
    if not number.is_integer() or number <= 0:
        raise ScenarioBuildError(f"Durasi harus bilangan bulat positif untuk {label}: {value!r}")
    return int(number)


def _minute_difference(later: datetime, earlier: datetime, *, label: str) -> int:
    try:
        seconds = (later - earlier).total_seconds()
    except TypeError as exc:
        raise ScenarioBuildError(f"Timezone datetime tidak konsisten pada {label}") from exc
    minutes = seconds / 60
    if not minutes.is_integer():
        raise ScenarioBuildError(f"Selisih waktu harus presisi menit pada {label}: {minutes}")
    return int(minutes)


def _key(row: dict[str, str]) -> tuple[str, str, str]:
    return tuple((row.get(field) or "").strip() for field in ("session_id", "batch_id", "stop_id"))  # type: ignore[return-value]


def _validate_source(input_dir: Path) -> dict[str, Any]:
    if not input_dir.is_dir():
        raise ScenarioBuildError(f"Folder input tidak ditemukan: {input_dir}")

    stops_path = input_dir / STOPS_FILE
    windows_path = input_dir / TIME_WINDOWS_FILE
    availability_path = input_dir / AVAILABILITY_FILE
    missing_files = [str(path) for path in (stops_path, windows_path, availability_path) if not path.is_file()]
    if missing_files:
        raise ScenarioBuildError("File input wajib tidak ditemukan: " + ", ".join(missing_files))

    stop_headers, stops = _read_csv(stops_path)
    window_headers, windows = _read_csv(windows_path)
    missing_stop = STOP_REQUIRED_COLUMNS - set(stop_headers)
    missing_window = WINDOW_REQUIRED_COLUMNS - set(window_headers)
    if missing_stop:
        raise ScenarioBuildError(f"Kolom delivery_stops.csv hilang: {sorted(missing_stop)}")
    if missing_window:
        raise ScenarioBuildError(f"Kolom time_windows.csv hilang: {sorted(missing_window)}")
    if not stops or not windows:
        raise ScenarioBuildError("delivery_stops.csv dan time_windows.csv tidak boleh kosong")

    stop_map: dict[tuple[str, str, str], dict[str, str]] = {}
    for line, row in enumerate(stops, start=2):
        key = _key(row)
        if not all(key) or key in stop_map:
            raise ScenarioBuildError(f"Key stop kosong/duplikat pada baris {line}: {key}")
        _duration_minutes(row["service_duration_min"], label=f"stop {key}")
        stop_map[key] = row

    window_map: dict[tuple[str, str, str], dict[str, str]] = {}
    deadline_counts: dict[str, int] = {"time_window": 0, "date_only": 0}
    slack_by_key: dict[tuple[str, str, str], int | None] = {}
    for line, row in enumerate(windows, start=2):
        key = _key(row)
        if not all(key) or key in window_map:
            raise ScenarioBuildError(f"Key time window kosong/duplikat pada baris {line}: {key}")
        if key not in stop_map:
            raise ScenarioBuildError(f"Time window tidak memiliki pasangan delivery stop: {key}")

        deadline_type = (row.get("deadline_type") or "").strip()
        if deadline_type not in deadline_counts:
            raise ScenarioBuildError(f"deadline_type tidak dikenal pada {key}: {deadline_type!r}")
        if (stop_map[key].get("deadline_type_normalized") or "").strip() != deadline_type:
            raise ScenarioBuildError(f"deadline_type tidak cocok antara stop dan window pada {key}")

        stop_duration = _duration_minutes(stop_map[key]["service_duration_min"], label=f"stop {key}")
        window_duration = _duration_minutes(row["service_duration_min"], label=f"window {key}")
        if stop_duration != window_duration:
            raise ScenarioBuildError(f"service_duration_min berbeda antara stop dan window pada {key}")

        earliest = _parse_dt(row["earliest_service_start_datetime"], label=f"earliest {key}")
        latest_finish = _parse_dt(row["latest_service_finish_datetime"], label=f"latest finish {key}")
        latest_arrival = _parse_dt(row["latest_arrival_before_service_datetime"], label=f"latest arrival {key}")
        if latest_arrival + timedelta(minutes=window_duration) != latest_finish:
            raise ScenarioBuildError(
                f"latest_arrival_before_service + service_duration tidak sama dengan latest_service_finish pada {key}"
            )

        if deadline_type == "time_window":
            finish_span = _minute_difference(latest_finish, earliest, label=f"service window {key}")
            if finish_span < window_duration:
                raise ScenarioBuildError(f"Time window baseline sudah tidak feasible pada {key}")
            deadline_counts[deadline_type] += 1
            slack_by_key[key] = finish_span - window_duration
        else:
            # date_only can legitimately end at 23:59:59; it is never tightened.
            if latest_finish < earliest + timedelta(minutes=window_duration):
                raise ScenarioBuildError(f"Date-only baseline window sudah tidak feasible pada {key}")
            deadline_counts[deadline_type] += 1
            slack_by_key[key] = None
        window_map[key] = row

    if set(stop_map) != set(window_map):
        missing = sorted(set(stop_map) - set(window_map))
        extra = sorted(set(window_map) - set(stop_map))
        raise ScenarioBuildError(f"Pemetaan stop/time window tidak lengkap. Missing={missing}; extra={extra}")

    return {
        "stops": stops,
        "windows": windows,
        "stop_map": stop_map,
        "slack_by_key": slack_by_key,
        "deadline_counts": deadline_counts,
        "stop_count": len(stops),
        "source_file_count": len(directory_hashes(input_dir)),
    }


def _build_audit_row(
    *, scenario_id: str, source_row: dict[str, str], transformed_row: dict[str, str],
    slack_before: int | None, requested: int, actual: int, action: str, feasible: bool,
) -> dict[str, Any]:
    key = _key(source_row)
    duration = _duration_minutes(source_row["service_duration_min"], label=f"audit {key}")
    earliest = _parse_dt(source_row["earliest_service_start_datetime"], label=f"earliest {key}")
    latest_after = _parse_dt(transformed_row["latest_service_finish_datetime"], label=f"latest after {key}")
    slack_after = None if slack_before is None else slack_before - actual
    return {
        "scenario_id": scenario_id,
        "session_id": key[0],
        "batch_id": key[1],
        "stop_id": key[2],
        "deadline_type": source_row["deadline_type"],
        "earliest_service_start_datetime": source_row["earliest_service_start_datetime"],
        "latest_finish_original": source_row["latest_service_finish_datetime"],
        "latest_finish_transformed": transformed_row["latest_service_finish_datetime"],
        "latest_arrival_original": source_row["latest_arrival_before_service_datetime"],
        "latest_arrival_transformed": transformed_row["latest_arrival_before_service_datetime"],
        "service_duration_min": duration,
        "available_slack_before_min": "" if slack_before is None else slack_before,
        "requested_reduction_min": requested,
        "actual_reduction_min": actual,
        "unapplied_reduction_min": max(0, requested - actual),
        "slack_after_min": "" if slack_after is None else slack_after,
        "window_feasible_after_stress": feasible,
        "transformation_action": action,
        "report_label": LABEL,
    }


def _transform_valid(
    source_rows: list[dict[str, str]], slack_by_key: dict[tuple[str, str, str], int | None],
    scenario_id: str, requested_minutes: int,
) -> tuple[list[dict[str, str]], list[dict[str, Any]], dict[str, Any]]:
    transformed_rows: list[dict[str, str]] = []
    audit: list[dict[str, Any]] = []
    changed = 0
    capped = 0
    date_only_count = 0

    for source_row in source_rows:
        row = dict(source_row)
        key = _key(source_row)
        deadline_type = source_row["deadline_type"]
        if deadline_type == "date_only":
            date_only_count += 1
            audit.append(_build_audit_row(
                scenario_id=scenario_id, source_row=source_row, transformed_row=row,
                slack_before=None, requested=0, actual=0,
                action="DATE_ONLY_UNCHANGED_NOT_APPLICABLE", feasible=True,
            ))
        else:
            slack = slack_by_key[key]
            assert slack is not None
            actual = min(requested_minutes, slack)
            if actual > 0:
                finish = _parse_dt(source_row["latest_service_finish_datetime"], label=f"finish {key}")
                arrival = _parse_dt(source_row["latest_arrival_before_service_datetime"], label=f"arrival {key}")
                delta = timedelta(minutes=actual)
                row["latest_service_finish_datetime"] = (finish - delta).isoformat(timespec="seconds")
                row["latest_arrival_before_service_datetime"] = (arrival - delta).isoformat(timespec="seconds")
                changed += 1
            if actual < requested_minutes:
                capped += 1
                action = "CAPPED_AT_AVAILABLE_SLACK"
            elif actual == 0:
                action = "NO_SLACK_AVAILABLE_NO_CHANGE"
            else:
                action = "FULL_REQUEST_APPLIED"
            feasible = (slack - actual) >= 0
            audit.append(_build_audit_row(
                scenario_id=scenario_id, source_row=source_row, transformed_row=row,
                slack_before=slack, requested=requested_minutes, actual=actual,
                action=action, feasible=feasible,
            ))
        transformed_rows.append(row)

    summary = {
        "scenario_id": scenario_id,
        "kind": "valid_slack_capped_deadline_stress",
        "requested_reduction_min": requested_minutes,
        "time_window_rows": sum(1 for r in source_rows if r["deadline_type"] == "time_window"),
        "time_window_rows_changed": changed,
        "date_only_rows_unchanged": date_only_count,
        "stops_capped_by_slack": capped,
        "mathematically_infeasible_time_windows": sum(1 for r in audit if r["window_feasible_after_stress"] is False),
        "status": "TRANSFORM_PASS" if all(r["window_feasible_after_stress"] for r in audit) else "TRANSFORM_FAIL",
    }
    return transformed_rows, audit, summary


def _transform_invalid_stop602(
    source_rows: list[dict[str, str]], slack_by_key: dict[tuple[str, str, str], int | None],
) -> tuple[list[dict[str, str]], list[dict[str, Any]], dict[str, Any]]:
    matches = [
        row for row in source_rows
        if row.get("stop_id", "").strip() == INVALID_TARGET_STOP_ID
        and row.get("session_id", "").strip() == INVALID_TARGET_SESSION_ID
    ]
    if len(matches) != 1:
        raise ScenarioBuildError(
            f"Diharapkan tepat satu {INVALID_TARGET_STOP_ID} pada {INVALID_TARGET_SESSION_ID}; ditemukan {len(matches)}"
        )
    target_key = _key(matches[0])
    if matches[0]["deadline_type"] != "time_window":
        raise ScenarioBuildError(f"{INVALID_TARGET_STOP_ID} harus bertipe time_window")
    target_slack = slack_by_key[target_key]
    if target_slack is None or target_slack >= INVALID_REQUESTED_REDUCTION_MIN:
        raise ScenarioBuildError(
            f"STOP-602 tidak akan menjadi infeasible dengan pengurangan {INVALID_REQUESTED_REDUCTION_MIN} menit; "
            f"slack baseline={target_slack}"
        )

    output_rows: list[dict[str, str]] = []
    audit: list[dict[str, Any]] = []
    for source_row in source_rows:
        row = dict(source_row)
        key = _key(source_row)
        if key == target_key:
            delta = timedelta(minutes=INVALID_REQUESTED_REDUCTION_MIN)
            finish = _parse_dt(source_row["latest_service_finish_datetime"], label=f"finish {key}")
            arrival = _parse_dt(source_row["latest_arrival_before_service_datetime"], label=f"arrival {key}")
            row["latest_service_finish_datetime"] = (finish - delta).isoformat(timespec="seconds")
            row["latest_arrival_before_service_datetime"] = (arrival - delta).isoformat(timespec="seconds")
            actual = INVALID_REQUESTED_REDUCTION_MIN
            feasible = (target_slack - actual) >= 0
            action = "INTENTIONALLY_INVALID_FULL_REDUCTION_STOP602"
            requested = INVALID_REQUESTED_REDUCTION_MIN
            slack = target_slack
        elif source_row["deadline_type"] == "date_only":
            actual = requested = 0
            feasible = True
            action = "DATE_ONLY_UNCHANGED_NOT_TARGET"
            slack = None
        else:
            actual = requested = 0
            feasible = True
            action = "UNCHANGED_NOT_TARGET"
            slack = slack_by_key[key]

        audit.append(_build_audit_row(
            scenario_id=INVALID_SCENARIO, source_row=source_row, transformed_row=row,
            slack_before=slack, requested=requested, actual=actual,
            action=action, feasible=feasible,
        ))
        output_rows.append(row)

    invalid_rows = [row for row in audit if row["window_feasible_after_stress"] is False]
    if len(invalid_rows) != 1 or invalid_rows[0]["stop_id"] != INVALID_TARGET_STOP_ID:
        raise ScenarioBuildError("Skenario invalid harus membuat hanya STOP-602 tidak feasible")

    summary = {
        "scenario_id": INVALID_SCENARIO,
        "kind": "intentional_invalid_deadline_validation_test",
        "target_session_id": INVALID_TARGET_SESSION_ID,
        "target_stop_id": INVALID_TARGET_STOP_ID,
        "requested_reduction_min": INVALID_REQUESTED_REDUCTION_MIN,
        "actual_reduction_min": INVALID_REQUESTED_REDUCTION_MIN,
        "available_slack_before_min": target_slack,
        "slack_after_min": target_slack - INVALID_REQUESTED_REDUCTION_MIN,
        "time_window_rows": sum(1 for r in source_rows if r["deadline_type"] == "time_window"),
        "date_only_rows_unchanged": sum(1 for r in source_rows if r["deadline_type"] == "date_only"),
        "mathematically_infeasible_time_windows": len(invalid_rows),
        "infeasible_stop_ids": [INVALID_TARGET_STOP_ID],
        "status": "EXPECTED_INVALID_INPUT",
    }
    return output_rows, audit, summary


def _assert_only_deadline_columns_changed(
    source_rows: list[dict[str, str]], output_rows: list[dict[str, str]], scenario_id: str,
) -> None:
    if len(source_rows) != len(output_rows):
        raise ScenarioBuildError(f"Jumlah baris berubah pada {scenario_id}")
    allowed = {"latest_service_finish_datetime", "latest_arrival_before_service_datetime"}
    for before, after in zip(source_rows, output_rows):
        if set(before) != set(after):
            raise ScenarioBuildError(f"Kolom CSV berubah pada {scenario_id}: {_key(before)}")
        for field in before:
            if field not in allowed and before[field] != after[field]:
                raise ScenarioBuildError(f"Kolom tak diizinkan berubah pada {scenario_id}: {_key(before)} / {field}")
        if before["deadline_type"] == "date_only" and before != after:
            raise ScenarioBuildError(f"date_only berubah pada {scenario_id}: {_key(before)}")


def _paths_overlap(left: Path, right: Path) -> bool:
    return left == right or left in right.parents or right in left.parents


def build_deadline_scenarios(
    input_dir: str | Path,
    output_dir: str | Path,
    report_dir: str | Path,
    *,
    protected_paths: Iterable[str | Path] = (),
) -> dict[str, Any]:
    """Create two valid slack-capped scenarios and one invalid STOP-602 case.

    Existing scenario/report outputs are never overwritten. Choose a new
    output/report root to rebuild intentionally.
    """
    source = Path(input_dir).expanduser().resolve()
    output_root = Path(output_dir).expanduser().resolve()
    report_root = Path(report_dir).expanduser().resolve()
    protected = [Path(p).expanduser().resolve() for p in protected_paths]

    if _paths_overlap(source, output_root) or _paths_overlap(source, report_root):
        raise ScenarioBuildError("Output/report tidak boleh berada di dalam, menggantikan, atau menaungi input sumber")
    if _paths_overlap(output_root, report_root):
        raise ScenarioBuildError("Folder skenario dan folder laporan harus terpisah")
    for protected_path in protected:
        if _paths_overlap(output_root, protected_path) or _paths_overlap(report_root, protected_path):
            raise ScenarioBuildError(f"Output/report bertabrakan dengan folder terlindungi: {protected_path}")

    source_info = _validate_source(source)
    source_hashes_before = directory_hashes(source)
    protected_hashes_before = {str(p): directory_hashes(p) for p in protected if p.exists()}
    if not source_hashes_before:
        raise ScenarioBuildError("Folder sumber tidak memiliki file")

    existing_scenarios = [output_root / name for name in SCENARIO_NAMES if (output_root / name).exists()]
    audit_names = [f"{name}_transform_audit.csv" for name in SCENARIO_NAMES]
    manifest_json = report_root / "PHASE14H4_DEADLINE_V2_MANIFEST.json"
    manifest_csv = report_root / "PHASE14H4_DEADLINE_V2_MANIFEST.csv"
    existing_reports = [p for p in [manifest_json, manifest_csv, *(report_root / n for n in audit_names)] if p.exists()]
    if existing_scenarios or existing_reports:
        found = [str(p) for p in [*existing_scenarios, *existing_reports]]
        raise ScenarioBuildError("Output sudah ada dan tidak akan ditimpa: " + ", ".join(found))

    output_root.parent.mkdir(parents=True, exist_ok=True)
    report_root.parent.mkdir(parents=True, exist_ok=True)
    staging_parent = Path(tempfile.mkdtemp(prefix="phase14h4_deadline_v2_", dir=str(output_root.parent)))
    report_staging = Path(tempfile.mkdtemp(prefix="phase14h4_deadline_reports_", dir=str(report_root.parent)))
    scenario_summaries: dict[str, dict[str, Any]] = {}
    source_windows = source_info["windows"]
    try:
        for scenario_id, minutes in VALID_SCENARIOS.items():
            transformed, audit, summary = _transform_valid(
                source_windows, source_info["slack_by_key"], scenario_id, minutes
            )
            _assert_only_deadline_columns_changed(source_windows, transformed, scenario_id)
            staged = staging_parent / scenario_id
            shutil.copytree(source, staged)
            _write_csv(staged / TIME_WINDOWS_FILE, list(source_windows[0].keys()), transformed)
            summary.update({
                "input_path": str(output_root / scenario_id),
                "target_file": TIME_WINDOWS_FILE,
                "modified_columns": ["latest_service_finish_datetime", "latest_arrival_before_service_datetime"],
                "file_count": len(directory_hashes(staged)),
                "source_time_windows_sha256": sha256_file(source / TIME_WINDOWS_FILE),
                "output_time_windows_sha256": sha256_file(staged / TIME_WINDOWS_FILE),
                "target_file_only_modified": True,
                "report_label": LABEL,
            })
            scenario_summaries[scenario_id] = summary
            _write_csv(report_staging / f"{scenario_id}_transform_audit.csv", AUDIT_FIELDS, audit)

        invalid_rows, invalid_audit, invalid_summary = _transform_invalid_stop602(
            source_windows, source_info["slack_by_key"]
        )
        _assert_only_deadline_columns_changed(source_windows, invalid_rows, INVALID_SCENARIO)
        staged = staging_parent / INVALID_SCENARIO
        shutil.copytree(source, staged)
        _write_csv(staged / TIME_WINDOWS_FILE, list(source_windows[0].keys()), invalid_rows)
        invalid_summary.update({
            "input_path": str(output_root / INVALID_SCENARIO),
            "target_file": TIME_WINDOWS_FILE,
            "modified_columns": ["latest_service_finish_datetime", "latest_arrival_before_service_datetime"],
            "file_count": len(directory_hashes(staged)),
            "source_time_windows_sha256": sha256_file(source / TIME_WINDOWS_FILE),
            "output_time_windows_sha256": sha256_file(staged / TIME_WINDOWS_FILE),
            "target_file_only_modified": True,
            "report_label": LABEL,
        })
        scenario_summaries[INVALID_SCENARIO] = invalid_summary
        _write_csv(report_staging / f"{INVALID_SCENARIO}_transform_audit.csv", AUDIT_FIELDS, invalid_audit)

        source_hashes_after = directory_hashes(source)
        protected_hashes_after = {str(p): directory_hashes(p) for p in protected if p.exists()}
        if source_hashes_before != source_hashes_after:
            raise ScenarioBuildError("Integritas input sumber berubah selama generator berjalan")
        if protected_hashes_before != protected_hashes_after:
            raise ScenarioBuildError("Folder Phase 14H lama berubah selama generator berjalan")

        # Verify that only the target CSV differs in each staged scenario.
        for scenario_id in SCENARIO_NAMES:
            staged = staging_parent / scenario_id
            staged_hashes = directory_hashes(staged)
            if set(staged_hashes) != set(source_hashes_before):
                raise ScenarioBuildError(f"Jumlah/daftar file berubah pada skenario {scenario_id}")
            for rel, digest in source_hashes_before.items():
                if rel == TIME_WINDOWS_FILE:
                    continue
                if staged_hashes[rel] != digest:
                    raise ScenarioBuildError(f"File non-target berubah pada {scenario_id}: {rel}")

        manifest = {
            "phase": "14H.4 deadline stress testing revision v2",
            "status": "GENERATOR_PASS",
            "report_label": LABEL,
            "source_input_dir": str(source),
            "output_dir": str(output_root),
            "report_dir": str(report_root),
            "source_unchanged": True,
            "protected_paths_unchanged": True,
            "source_file_count": len(source_hashes_before),
            "stop_count": source_info["stop_count"],
            "deadline_type_counts": source_info["deadline_counts"],
            "valid_rule": "actual_reduction_min = min(requested_reduction_min, available_slack_before_min)",
            "valid_scenarios_have_zero_infeasible_windows": all(
                scenario_summaries[name]["mathematically_infeasible_time_windows"] == 0
                for name in VALID_SCENARIOS
            ),
            "invalid_test": {
                "target_session_id": INVALID_TARGET_SESSION_ID,
                "target_stop_id": INVALID_TARGET_STOP_ID,
                "requested_reduction_min": INVALID_REQUESTED_REDUCTION_MIN,
                "purpose": "Expected validator rejection; intentionally not feasible.",
            },
            "scenarios": scenario_summaries,
            "source_sha256": source_hashes_before,
        }
        (report_staging / manifest_json.name).write_text(
            json.dumps(manifest, indent=2, ensure_ascii=False), encoding="utf-8"
        )
        manifest_rows = []
        for name, info in scenario_summaries.items():
            row = {k: v for k, v in info.items() if not isinstance(v, (dict, list))}
            row["report_label"] = LABEL
            manifest_rows.append(row)
        manifest_headers = sorted({key for row in manifest_rows for key in row})
        _write_csv(report_staging / manifest_csv.name, manifest_headers, manifest_rows)

        # Final no-overwrite checks immediately before promoting staged outputs.
        if any((output_root / name).exists() for name in SCENARIO_NAMES):
            raise ScenarioBuildError("Output scenario muncul saat proses berjalan; tidak ada yang ditimpa")
        if manifest_json.exists() or manifest_csv.exists() or any((report_root / n).exists() for n in audit_names):
            raise ScenarioBuildError("File laporan muncul saat proses berjalan; tidak ada yang ditimpa")

        output_root.mkdir(parents=True, exist_ok=True)
        report_root.mkdir(parents=True, exist_ok=True)
        for name in SCENARIO_NAMES:
            shutil.move(str(staging_parent / name), str(output_root / name))
        for file in report_staging.iterdir():
            shutil.move(str(file), str(report_root / file.name))

        # Final integrity check after promotion.
        if directory_hashes(source) != source_hashes_before:
            raise ScenarioBuildError("Input sumber berubah setelah promosi output")
        for protected_path in protected:
            if protected_path.exists() and directory_hashes(protected_path) != protected_hashes_before.get(str(protected_path), {}):
                raise ScenarioBuildError(f"Folder terlindungi berubah setelah promosi: {protected_path}")

        return {
            "status": "GENERATOR_PASS",
            "scenario_count": len(scenario_summaries),
            "source_unchanged": True,
            "protected_paths_unchanged": True,
            "output_dir": str(output_root),
            "report_dir": str(report_root),
            "manifest_json": str(report_root / manifest_json.name),
            "manifest_csv": str(report_root / manifest_csv.name),
            "scenarios": scenario_summaries,
        }
    finally:
        shutil.rmtree(staging_parent, ignore_errors=True)
        shutil.rmtree(report_staging, ignore_errors=True)
