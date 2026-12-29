from __future__ import annotations

import csv
import hashlib
import json
import math
import os
import shutil
import tempfile
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

LABEL = "SIMULATION ONLY"
AVAILABILITY_FILE = "vehicle_shift_availability_template.csv"
STOPS_FILE = "delivery_stops.csv"
EXPECTED_SESSIONS = 6
EXPECTED_VEHICLES = ("VEH001", "VEH002", "VEH003", "VEH004")
EXPECTED_ROWS_PER_VEHICLE = 12
EXPECTED_ROWS_TOTAL = 48
DISABLED_CAPACITY_KG = 0.0
DISABLED_CAPACITY_M3 = 0.0
DISABLED_MARKER = "PHASE14H3_UNAVAILABLE_ZERO_CAPACITY_SIMULATION"
REQUIRED_COLUMNS = {
    "session_id", "batch_id", "delivery_date", "vehicle_id", "vehicle_type",
    "capacity_kg", "capacity_m3", "base_location_id", "cost_per_km_idr",
    "shift_id", "shift_label", "fixed_cost_idr", "available_from", "available_until",
    "candidate_observed_in", "availability_confirmation", "report_label",
}
REQUIRED_INPUT_FILES = (
    "locations.csv", "sessions.csv", STOPS_FILE, "time_windows.csv", "vehicle_master.csv",
    AVAILABILITY_FILE, "observed_route_legs.csv", "travel_matrix_estimated.csv",
    "travel_matrix_by_vehicle_type.csv", "phase14g_cost_sensitivity.csv",
)

class ScenarioBuildError(ValueError):
    """Raised when source data cannot safely be transformed."""

def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()

def read_csv(path: Path) -> tuple[list[str], list[dict[str, str]]]:
    if not path.is_file():
        raise FileNotFoundError(path)
    with path.open("r", encoding="utf-8-sig", newline="") as handle:
        reader = csv.DictReader(handle)
        if not reader.fieldnames:
            raise ScenarioBuildError(f"CSV has no header: {path.name}")
        return list(reader.fieldnames), [dict(row) for row in reader]

def _number(value: str, label: str) -> float:
    try:
        result = float(value)
    except (TypeError, ValueError) as exc:
        raise ScenarioBuildError(f"Invalid numeric {label}: {value!r}") from exc
    if not math.isfinite(result):
        raise ScenarioBuildError(f"Non-finite {label}: {value!r}")
    return result

def validate_source(input_dir: Path) -> dict[str, Any]:
    input_dir = Path(input_dir).resolve()
    missing_files = [name for name in REQUIRED_INPUT_FILES if not (input_dir / name).is_file()]
    if missing_files:
        raise ScenarioBuildError(f"Missing required Phase 14G input files: {missing_files}")

    fieldnames, rows = read_csv(input_dir / AVAILABILITY_FILE)
    missing = sorted(REQUIRED_COLUMNS - set(fieldnames))
    if missing:
        raise ScenarioBuildError(f"Availability CSV missing columns: {missing}")
    if len(rows) != EXPECTED_ROWS_TOTAL:
        raise ScenarioBuildError(f"Expected {EXPECTED_ROWS_TOTAL} availability rows; found {len(rows)}")

    sessions = sorted({r["session_id"].strip() for r in rows})
    vehicles = sorted({r["vehicle_id"].strip() for r in rows})
    if len(sessions) != EXPECTED_SESSIONS:
        raise ScenarioBuildError(f"Expected {EXPECTED_SESSIONS} sessions; found {sessions}")
    if tuple(vehicles) != EXPECTED_VEHICLES:
        raise ScenarioBuildError(f"Expected fleet {EXPECTED_VEHICLES}; found {tuple(vehicles)}")

    keys = [(r["session_id"].strip(), r["vehicle_id"].strip(), r["shift_id"].strip()) for r in rows]
    if len(keys) != len(set(keys)):
        raise ScenarioBuildError("Duplicate (session_id, vehicle_id, shift_id) keys")

    by_vehicle = {v: [] for v in EXPECTED_VEHICLES}
    by_session = {s: [] for s in sessions}
    for r in rows:
        v, s = r["vehicle_id"].strip(), r["session_id"].strip()
        by_vehicle[v].append(r)
        by_session[s].append(r)
        for col in ("available_from", "available_until", "fixed_cost_idr"):
            if not r[col].strip():
                raise ScenarioBuildError(f"Unresolved {col}: {s}/{v}/{r['shift_id']}")
        if r["availability_confirmation"].strip() != "SIMULATION_ASSUMPTION_APPROVED":
            raise ScenarioBuildError(f"Unexpected availability confirmation: {s}/{v}")
        if _number(r["capacity_kg"], "capacity_kg") <= 0 or _number(r["capacity_m3"], "capacity_m3") <= 0:
            raise ScenarioBuildError(f"Source capacity must be positive: {s}/{v}/{r['shift_id']}")

    for v, group in by_vehicle.items():
        if len(group) != EXPECTED_ROWS_PER_VEHICLE:
            raise ScenarioBuildError(f"{v}: expected 12 rows, found {len(group)}")
        if {r["session_id"].strip() for r in group} != set(sessions):
            raise ScenarioBuildError(f"{v} does not cover all six sessions")
        for session in sessions:
            if len({r["shift_id"].strip() for r in group if r["session_id"].strip() == session}) != 2:
                raise ScenarioBuildError(f"{v}/{session} must have two shifts")
    for s, group in by_session.items():
        if len(group) != 8 or {r["vehicle_id"].strip() for r in group} != set(EXPECTED_VEHICLES):
            raise ScenarioBuildError(f"{s} must retain exactly four candidate vehicles/eight vehicle-shifts")

    stop_fields, stop_rows = read_csv(input_dir / STOPS_FILE)
    if not {"weight_kg", "volume_m3"}.issubset(stop_fields):
        raise ScenarioBuildError("delivery_stops.csv must contain weight_kg and volume_m3")
    if not stop_rows:
        raise ScenarioBuildError("delivery_stops.csv is empty")
    for stop in stop_rows:
        kg = _number(stop["weight_kg"], f"weight_kg for {stop.get('stop_id', '?')}")
        m3 = _number(stop["volume_m3"], f"volume_m3 for {stop.get('stop_id', '?')}")
        if kg < 0 or m3 < 0 or (kg == 0 and m3 == 0):
            raise ScenarioBuildError(
                f"Cannot disable a vehicle using zero capacity: stop {stop.get('stop_id', '?')} "
                "must have positive weight or volume demand"
            )

    return {
        "input_dir": str(input_dir), "sessions": sessions, "vehicles": vehicles,
        "availability_rows": len(rows), "fieldnames": fieldnames, "rows": rows,
        "stops_count": len(stop_rows),
    }

def _write_disabled_availability(source_path: Path, destination_path: Path, vehicle_id: str) -> tuple[int, int]:
    fieldnames, rows = read_csv(source_path)
    changed = 0
    for row in rows:
        if row["vehicle_id"].strip() == vehicle_id:
            row["capacity_kg"] = str(DISABLED_CAPACITY_KG)
            row["capacity_m3"] = str(DISABLED_CAPACITY_M3)
            row["candidate_observed_in"] = DISABLED_MARKER
            changed += 1
    if changed != EXPECTED_ROWS_PER_VEHICLE:
        raise ScenarioBuildError(f"Expected to disable 12 rows for {vehicle_id}; changed {changed}")
    destination_path.parent.mkdir(parents=True, exist_ok=True)
    with destination_path.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=fieldnames, extrasaction="raise")
        writer.writeheader()
        writer.writerows(rows)
    _, written = read_csv(destination_path)
    if len(written) != EXPECTED_ROWS_TOTAL:
        raise ScenarioBuildError(f"Candidate rows must remain 48; found {len(written)}")
    for r in written:
        is_disabled = r["vehicle_id"].strip() == vehicle_id
        if is_disabled:
            if _number(r["capacity_kg"], "disabled capacity_kg") != 0 or _number(r["capacity_m3"], "disabled capacity_m3") != 0:
                raise ScenarioBuildError(f"{vehicle_id} capacity was not set to zero")
            if r["candidate_observed_in"] != DISABLED_MARKER:
                raise ScenarioBuildError(f"{vehicle_id} missing disabled marker")
        else:
            if r["candidate_observed_in"] == DISABLED_MARKER:
                raise ScenarioBuildError(f"Non-target vehicle marked unavailable: {r['vehicle_id']}")
    return changed, len(written)

def build_availability_scenarios(
    input_dir: str | Path, output_root: str | Path, report_dir: str | Path, overwrite: bool = False
) -> dict[str, Any]:
    source_dir, output_root, report_dir = Path(input_dir).resolve(), Path(output_root).resolve(), Path(report_dir).resolve()
    source_info = validate_source(source_dir)
    if source_dir == output_root or source_dir in output_root.parents:
        raise ScenarioBuildError("Output root must not be inside Phase 14G input directory")
    if source_dir == report_dir or source_dir in report_dir.parents:
        raise ScenarioBuildError("Report directory must not be inside Phase 14G input directory")

    output_root.mkdir(parents=True, exist_ok=True)
    report_dir.mkdir(parents=True, exist_ok=True)
    scenario_ids = [f"vehicle_{v.lower()}_unavailable" for v in EXPECTED_VEHICLES]
    targets = [output_root / sid for sid in scenario_ids]
    manifest_json = report_dir / "PHASE14H3_AVAILABILITY_SCENARIO_MANIFEST.json"
    manifest_csv = report_dir / "PHASE14H3_AVAILABILITY_SCENARIO_MANIFEST.csv"
    if not overwrite:
        existing = [str(p) for p in targets if p.exists()]
        existing += [str(p) for p in (manifest_json, manifest_csv) if p.exists()]
        if existing:
            raise FileExistsError("Refusing to overwrite existing outputs; review and pass --overwrite: " + ", ".join(existing))

    summaries = []
    with tempfile.TemporaryDirectory(prefix="phase14h3_staging_", dir=str(output_root)) as tmp:
        staging = Path(tmp)
        staged = []
        for vehicle_id in EXPECTED_VEHICLES:
            scenario_id = f"vehicle_{vehicle_id.lower()}_unavailable"
            stage_dir = staging / scenario_id
            shutil.copytree(source_dir, stage_dir)
            changed, retained = _write_disabled_availability(
                source_dir / AVAILABILITY_FILE, stage_dir / AVAILABILITY_FILE, vehicle_id
            )
            # Verify all other files remain byte-identical.
            file_audit = []
            for src in sorted(p for p in source_dir.rglob("*") if p.is_file()):
                rel = src.relative_to(source_dir)
                dst = stage_dir / rel
                if not dst.is_file():
                    raise ScenarioBuildError(f"Missing copied source file: {rel}")
                source_hash, scenario_hash = sha256_file(src), sha256_file(dst)
                is_availability = rel.as_posix() == AVAILABILITY_FILE
                if not is_availability and source_hash != scenario_hash:
                    raise ScenarioBuildError(f"Non-availability input changed: {rel}")
                file_audit.append({
                    "relative_path": rel.as_posix(), "source_sha256": source_hash,
                    "scenario_sha256": scenario_hash, "identical_to_source": source_hash == scenario_hash,
                    "transformed_file": is_availability,
                })
            _, scenario_rows = read_csv(stage_dir / AVAILABILITY_FILE)
            if len(scenario_rows) != 48:
                raise ScenarioBuildError("Candidate count integrity failed: expected 48 rows")
            by_session = {}
            for r in scenario_rows:
                by_session.setdefault(r["session_id"], set()).add(r["vehicle_id"])
            if any(vset != set(EXPECTED_VEHICLES) for vset in by_session.values()) or len(by_session) != 6:
                raise ScenarioBuildError("Each session must retain all four candidate vehicle IDs")
            for r in scenario_rows:
                if r["vehicle_id"] == vehicle_id:
                    if float(r["capacity_kg"]) != 0 or float(r["capacity_m3"]) != 0:
                        raise ScenarioBuildError(f"Target vehicle {vehicle_id} is not disabled in all rows")
                else:
                    src_match = next(x for x in source_info["rows"] if
                                     x["session_id"] == r["session_id"] and
                                     x["vehicle_id"] == r["vehicle_id"] and x["shift_id"] == r["shift_id"])
                    for key in source_info["fieldnames"]:
                        if r[key] != src_match[key]:
                            raise ScenarioBuildError(f"Non-target row changed: {r['session_id']}/{r['vehicle_id']}/{key}")

            vh_type = next(r["vehicle_type"] for r in source_info["rows"] if r["vehicle_id"] == vehicle_id)
            summaries.append({
                "scenario_id": scenario_id, "unavailable_vehicle_id": vehicle_id,
                "unavailable_vehicle_type": vh_type, "sessions": 6,
                "availability_rows_total": retained, "candidate_vehicles_per_session": 4,
                "vehicle_shift_rows_disabled": changed, "capacity_kg_after": 0,
                "capacity_m3_after": 0, "report_label": LABEL,
                "availability_file_source_sha256": sha256_file(source_dir / AVAILABILITY_FILE),
                "availability_file_scenario_sha256": sha256_file(stage_dir / AVAILABILITY_FILE),
                "non_availability_files_unchanged": all(x["identical_to_source"] for x in file_audit if not x["transformed_file"]),
                "file_audit": file_audit,
            })
            staged.append((stage_dir, output_root / scenario_id))

        # Only replace scenario folders after all four staged scenarios pass their checks.
        for stage_dir, target_dir in staged:
            if target_dir.exists():
                if not overwrite:
                    raise FileExistsError(target_dir)
                shutil.rmtree(target_dir)
            os.replace(stage_dir, target_dir)

    manifest = {
        "phase": "14H.3", "status": "GENERATOR_PASS", "report_label": LABEL,
        "generated_at_utc": datetime.now(timezone.utc).isoformat(),
        "source_input_dir": str(source_dir), "output_root": str(output_root),
        "source_availability_rows": 48, "scenario_count": 4,
        "method": "Retain all 48 candidate rows and all four vehicle IDs per session; disable the selected vehicle by setting both capacity dimensions to zero for its 12 shift rows.",
        "why_capacity_zero": "The Phase 14G optimizer requires exactly four candidate vehicle IDs per session. Removing rows fails its candidate-count precondition. Zero capacity preserves schema and candidates while preventing the disabled vehicle from carrying positive-demand stops.",
        "assumptions": [
            "Every delivery stop has positive weight or volume demand; generator validates this precondition.",
            "A vehicle with zero kg and zero m3 capacity cannot serve any positive-demand stop.",
            "All results remain SIMULATION ONLY and do not describe actual fleet availability.",
        ],
        "scenario_summaries": summaries,
        "limitations": [
            "The unavailable vehicle remains in the candidate table for schema compatibility but has zero usable capacity.",
            "This is a model-level unavailability proxy, not a physical fleet status record.",
            "Do not interpret candidate vehicle count as usable fleet count.",
            "Phase 14G source input files are not modified.",
        ],
    }
    manifest_json.write_text(json.dumps(manifest, indent=2, ensure_ascii=False), encoding="utf-8")
    flat = [{k:v for k,v in s.items() if k != "file_audit"} for s in summaries]
    with manifest_csv.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=list(flat[0].keys()))
        writer.writeheader(); writer.writerows(flat)
    return {"status": "GENERATOR_PASS", "scenario_count": 4, "source_rows": 48,
            "scenarios": summaries, "manifest_json": str(manifest_json), "manifest_csv": str(manifest_csv)}
