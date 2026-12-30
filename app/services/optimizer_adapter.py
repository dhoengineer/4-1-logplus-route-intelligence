from __future__ import annotations

import csv
import json
import math
import re
import shutil
import sys
import os
import tempfile
import uuid
from datetime import datetime, timedelta
from decimal import Decimal, ROUND_CEILING
from pathlib import Path
from typing import Any
from zoneinfo import ZoneInfo

import pandas as pd

PROJECT_ROOT = Path(__file__).resolve().parents[2]
SRC_ROOT = PROJECT_ROOT / "src"
if str(SRC_ROOT) not in sys.path:
    sys.path.insert(0, str(SRC_ROOT))

INPUT_ROOT = PROJECT_ROOT / "data" / "samples" / "phase14_bekasi_pilot" / "phase14g_inputs"
RUNS_ROOT = (
    Path(tempfile.gettempdir()) / "logplus_dashboard_runs"
    if os.environ.get("VERCEL")
    else PROJECT_ROOT / "reports" / "dashboard_runs"
)
SESSION_PATTERN = re.compile(r"^SHD-BKS-00[1-6]$")
VEHICLE_COLORS = {
    "VEH001": "#1e3a5f",
    "VEH002": "#0f766e",
    "VEH003": "#a16207",
    "VEH004": "#64748b",
}


class DashboardInputError(ValueError):
    """Raised when user-edited dashboard input is invalid."""


def _read_csv(path: Path) -> pd.DataFrame:
    if not path.is_file():
        raise DashboardInputError(f"File input tidak ditemukan: {path.name}")
    return pd.read_csv(path, encoding="utf-8-sig", dtype=str, keep_default_na=False)


def _write_csv(frame: pd.DataFrame, path: Path) -> None:
    frame.to_csv(path, index=False, encoding="utf-8-sig")


def _iso_seconds(value: str) -> datetime:
    try:
        return datetime.fromisoformat(str(value).strip())
    except (TypeError, ValueError) as exc:
        raise DashboardInputError(f"Format datetime tidak valid: {value!r}") from exc


def _fmt_dt(value: datetime) -> str:
    return value.isoformat(timespec="seconds")


def _jakarta_datetime(value: str) -> datetime:
    parsed = _iso_seconds(value)
    zone = ZoneInfo("Asia/Jakarta")
    if parsed.tzinfo is None:
        return parsed.replace(tzinfo=zone)
    return parsed.astimezone(zone)


def _fmt_decimal(value: Decimal) -> str:
    text = format(value.normalize(), "f")
    return "0" if text in {"", "-0"} else text


def _safe_records(frame: pd.DataFrame) -> list[dict[str, Any]]:
    if frame is None or frame.empty:
        return []
    return json.loads(frame.to_json(orient="records", date_format="iso"))


def get_sessions() -> list[dict[str, Any]]:
    sessions = _read_csv(INPUT_ROOT / "sessions.csv")
    stops = _read_csv(INPUT_ROOT / "delivery_stops.csv")
    counts = stops.groupby("session_id").size().to_dict()
    result = []
    for row in sessions.to_dict(orient="records"):
        session_id = row["session_id"]
        result.append({
            "session_id": session_id,
            "batch_id": row["batch_id"],
            "delivery_date": row["delivery_date"],
            "day_of_week": row.get("day_of_week", ""),
            "depot_location_id": row["depot_location_id"],
            "stops_total": int(counts.get(session_id, 0)),
            "report_label": row.get("report_label", "SIMULATION ONLY"),
        })
    return result


def get_session(session_id: str) -> dict[str, Any]:
    if not SESSION_PATTERN.fullmatch(session_id):
        raise DashboardInputError("Session Bekasi Pilot tidak dikenal.")

    sessions = _read_csv(INPUT_ROOT / "sessions.csv")
    session_rows = sessions[sessions.session_id == session_id]
    if session_rows.empty:
        raise DashboardInputError(f"Session {session_id} tidak ditemukan.")
    session = session_rows.iloc[0].to_dict()

    stops = _read_csv(INPUT_ROOT / "delivery_stops.csv")
    stops = stops[stops.session_id == session_id].copy()
    windows = _read_csv(INPUT_ROOT / "time_windows.csv")
    windows = windows[windows.session_id == session_id].copy()
    locations = _read_csv(INPUT_ROOT / "locations.csv")
    availability = _read_csv(INPUT_ROOT / "vehicle_shift_availability_template.csv")
    availability = availability[availability.session_id == session_id].copy()
    vehicle_master = _read_csv(INPUT_ROOT / "vehicle_master.csv")

    window_cols = [
        "stop_id", "deadline_type", "earliest_service_start_datetime",
        "latest_service_finish_datetime", "latest_arrival_before_service_datetime",
        "window_interpretation",
    ]
    location_cols = ["location_id", "location_name", "latitude", "longitude"]
    stops = stops.merge(windows[[c for c in window_cols if c in windows.columns]], on="stop_id", how="left", validate="one_to_one")
    stops = stops.merge(locations[location_cols], on="location_id", how="left", suffixes=("", "_location"), validate="many_to_one")

    stop_records: list[dict[str, Any]] = []
    for row in stops.to_dict(orient="records"):
        deadline_type = row.get("deadline_type", "time_window")
        stop_records.append({
            "stop_id": row["stop_id"],
            "location_id": row["location_id"],
            "location_name": row.get("location_name_location") or row.get("location_name", ""),
            "weight_kg": float(row["weight_kg"]),
            "volume_m3": float(row["volume_m3"]),
            "service_duration_min": int(float(row["service_duration_min"])),
            "deadline_type": deadline_type,
            "service_date": row["earliest_service_start_datetime"][:10],
            "earliest_service_start_datetime": row["earliest_service_start_datetime"],
            "latest_service_finish_datetime": row["latest_service_finish_datetime"],
            "latest_arrival_before_service_datetime": row["latest_arrival_before_service_datetime"],
        })

    master_by_id = {r["vehicle_id"]: r for r in vehicle_master.to_dict(orient="records")}
    vehicle_records = []
    for vehicle_id, group in availability.groupby("vehicle_id", sort=True):
        row = group.iloc[0].to_dict()
        master = master_by_id.get(vehicle_id, {})
        vehicle_records.append({
            "vehicle_id": vehicle_id,
            "vehicle_type": row["vehicle_type"],
            "capacity_kg": float(master.get("capacity_kg") or row["capacity_kg"]),
            "capacity_m3": float(master.get("capacity_m3") or row["capacity_m3"]),
            "cost_per_km_idr": float(row["cost_per_km_idr"]),
            "fixed_cost_idr": float(row["fixed_cost_idr"]),
            "enabled": True,
            "shifts": int(group["shift_id"].nunique()),
        })

    location_records = []
    for row in locations.to_dict(orient="records"):
        location_records.append({
            "location_id": row["location_id"],
            "location_name": row["location_name"],
            "latitude": float(row["latitude"]),
            "longitude": float(row["longitude"]),
            "is_depot": row["location_id"] == session["depot_location_id"],
        })

    return {
        "session": {
            "session_id": session_id,
            "batch_id": session["batch_id"],
            "delivery_date": session["delivery_date"],
            "day_of_week": session.get("day_of_week", ""),
            "depot_location_id": session["depot_location_id"],
            "report_label": "SIMULATION ONLY",
        },
        "stops": stop_records,
        "vehicles": vehicle_records,
        "locations": location_records,
    }


def stop_template_csv(session_id: str) -> str:
    detail = get_session(session_id)
    fields = [
        "stop_id", "location_id", "weight_kg", "volume_m3", "service_duration_min",
        "deadline_type", "service_date", "earliest_service_start_datetime",
        "latest_service_finish_datetime",
    ]
    import io
    buffer = io.StringIO()
    writer = csv.DictWriter(buffer, fieldnames=fields, lineterminator="\n")
    writer.writeheader()
    for row in detail["stops"]:
        writer.writerow({key: row.get(key, "") for key in fields})
    return buffer.getvalue()


def parse_uploaded_stops_csv(content: bytes, session_id: str) -> list[dict[str, Any]]:
    import io

    try:
        frame = pd.read_csv(io.BytesIO(content), dtype=str, keep_default_na=False)
    except Exception as exc:
        raise DashboardInputError(f"CSV tidak dapat dibaca: {exc}") from exc
    required = {
        "stop_id", "location_id", "weight_kg", "volume_m3", "service_duration_min", "deadline_type"
    }
    missing = required - set(frame.columns)
    if missing:
        raise DashboardInputError(f"Kolom CSV wajib tidak tersedia: {', '.join(sorted(missing))}")

    locations = _read_csv(INPUT_ROOT / "locations.csv")
    valid_locations = set(locations.location_id.astype(str)) - {"LOC001"}
    results = []
    for index, row in frame.iterrows():
        line = index + 2
        try:
            if row["location_id"] not in valid_locations:
                raise DashboardInputError(f"Lokasi {row['location_id']!r} tidak ada di locations.csv.")
            deadline_type = row["deadline_type"].strip()
            if deadline_type not in {"time_window", "date_only"}:
                raise DashboardInputError("deadline_type harus time_window atau date_only.")
            service_value = float(row["service_duration_min"])
            if not service_value.is_integer():
                raise DashboardInputError("service_duration_min harus bilangan bulat.")
            item = {
                "stop_id": row["stop_id"].strip(),
                "location_id": row["location_id"].strip(),
                "weight_kg": float(row["weight_kg"]),
                "volume_m3": float(row["volume_m3"]),
                "service_duration_min": int(service_value),
                "deadline_type": deadline_type,
                "service_date": row.get("service_date", "") or row.get("delivery_date", "") or get_session(session_id)["session"]["delivery_date"],
                "earliest_service_start_datetime": row.get("earliest_service_start_datetime", ""),
                "latest_service_finish_datetime": row.get("latest_service_finish_datetime", ""),
            }
            if deadline_type == "time_window" and (not item["earliest_service_start_datetime"] or not item["latest_service_finish_datetime"]):
                raise DashboardInputError("time_window membutuhkan earliest_service_start_datetime dan latest_service_finish_datetime.")
            if item["weight_kg"] < 0 or item["volume_m3"] < 0 or item["service_duration_min"] <= 0:
                raise DashboardInputError("Muatan tidak boleh negatif dan service duration harus positif.")
            results.append(item)
        except (ValueError, DashboardInputError) as exc:
            raise DashboardInputError(f"CSV baris {line}: {exc}") from exc
    if not results:
        raise DashboardInputError("CSV tidak memiliki baris stop.")
    if len({x["stop_id"] for x in results}) != len(results):
        raise DashboardInputError("stop_id duplikat di CSV.")
    return results


def _write_stop_edits(input_dir: Path, session_id: str, edits: list[dict[str, Any]]) -> None:
    stops_path = input_dir / "delivery_stops.csv"
    windows_path = input_dir / "time_windows.csv"
    locations = _read_csv(input_dir / "locations.csv")
    sessions = _read_csv(input_dir / "sessions.csv")
    session_row = sessions[sessions.session_id == session_id]
    if session_row.empty:
        raise DashboardInputError("Session tidak ada di sumber data.")
    session_meta = session_row.iloc[0].to_dict()
    batch_id, delivery_date = session_meta["batch_id"], session_meta["delivery_date"]
    location_names = dict(zip(locations.location_id, locations.location_name))
    valid_locations = set(location_names) - {"LOC001"}

    base_stops = _read_csv(stops_path)
    base_windows = _read_csv(windows_path)
    others = base_stops[base_stops.session_id != session_id]
    other_windows = base_windows[base_windows.session_id != session_id]
    existing_ids_other_sessions = set(others.stop_id.astype(str))
    base_session = base_stops[base_stops.session_id == session_id]
    base_window_session = base_windows[base_windows.session_id == session_id]
    stop_templates = {r["stop_id"]: r for r in base_session.to_dict(orient="records")}
    window_templates = {r["stop_id"]: r for r in base_window_session.to_dict(orient="records")}
    stop_template = next(iter(stop_templates.values()))
    window_template = next(iter(window_templates.values()))

    ids = [str(item.get("stop_id", "")).strip() for item in edits]
    if not edits:
        raise DashboardInputError("Minimal satu stop harus tersedia.")
    if any(not x for x in ids) or len(set(ids)) != len(ids):
        raise DashboardInputError("Setiap stop harus memiliki stop_id unik.")
    conflicts = set(ids) & existing_ids_other_sessions
    if conflicts:
        raise DashboardInputError(f"stop_id sudah digunakan sesi lain: {', '.join(sorted(conflicts))}")

    new_stop_rows: list[dict[str, Any]] = []
    new_window_rows: list[dict[str, Any]] = []
    for item in edits:
        stop_id = str(item["stop_id"]).strip()
        location_id = str(item["location_id"]).strip()
        if location_id not in valid_locations:
            raise DashboardInputError(f"Lokasi {location_id!r} tidak dikenal atau merupakan depot.")
        weight = float(item["weight_kg"])
        volume = float(item["volume_m3"])
        service = int(item["service_duration_min"])
        if not all(math.isfinite(x) for x in (weight, volume)) or weight < 0 or volume < 0 or service <= 0:
            raise DashboardInputError(f"Muatan/durasi tidak valid pada {stop_id}.")

        row = dict(stop_templates.get(stop_id, stop_template))
        row.update({
            "session_id": session_id,
            "batch_id": batch_id,
            "delivery_date": delivery_date,
            "stop_id": stop_id,
            "location_id": location_id,
            "location_name": location_names[location_id],
            "weight_kg": _fmt_decimal(Decimal(str(weight))),
            "volume_m3": _fmt_decimal(Decimal(str(volume))),
            "service_duration_min": str(service),
            "deadline_type_normalized": item["deadline_type"],
            "report_label": "SIMULATION ONLY",
            "data_source": "bekasi_pilot_simulation_dashboard_edit",
        })
        row["deadline_type_source"] = item["deadline_type"]
        new_stop_rows.append(row)

        deadline_type = item["deadline_type"]
        service_date = str(item.get("service_date") or delivery_date)[:10]
        if deadline_type == "date_only":
            earliest = datetime.fromisoformat(service_date + "T00:00:00")
            finish = datetime.fromisoformat(service_date + "T23:59:59")
        else:
            earliest = _iso_seconds(str(item.get("earliest_service_start_datetime", "")))
            finish = _iso_seconds(str(item.get("latest_service_finish_datetime", "")))
        latest_start = finish - timedelta(minutes=service)
        window = dict(window_templates.get(stop_id, window_template))
        window.update({
            "session_id": session_id,
            "batch_id": batch_id,
            "stop_id": stop_id,
            "deadline_type": deadline_type,
            "earliest_service_start_datetime": _fmt_dt(earliest),
            "latest_service_finish_datetime": _fmt_dt(finish),
            "latest_arrival_before_service_datetime": _fmt_dt(latest_start),
            "service_duration_min": str(service),
            "timezone": "Asia/Jakarta",
            "window_interpretation": "Dashboard edit; service must finish by latest service finish.",
            "report_label": "SIMULATION ONLY",
            "data_source": "bekasi_pilot_simulation_dashboard_edit",
        })
        new_window_rows.append(window)

    output_stops = pd.concat([others, pd.DataFrame(new_stop_rows)], ignore_index=True)
    output_windows = pd.concat([other_windows, pd.DataFrame(new_window_rows)], ignore_index=True)
    _write_csv(output_stops, stops_path)
    _write_csv(output_windows, windows_path)


def _apply_stress(input_dir: Path, session_id: str, *, travel_multiplier: float, capacity_percent: float, deadline_reduction_min: int, enabled_vehicle_ids: list[str]) -> None:
    multiplier = Decimal(str(travel_multiplier))
    if multiplier <= 0 or multiplier > Decimal("3.0"):
        raise DashboardInputError("Travel-time multiplier harus berada pada rentang >0 sampai 3.0.")
    capacity_factor = Decimal(str(capacity_percent)) / Decimal("100")
    if capacity_factor <= 0 or capacity_factor > 1:
        raise DashboardInputError("Capacity percentage harus >0 sampai 100%.")
    if deadline_reduction_min < 0 or deadline_reduction_min > 180:
        raise DashboardInputError("Deadline reduction harus antara 0 dan 180 menit.")

    if multiplier != Decimal("1.0"):
        for filename in ("travel_matrix_estimated.csv", "travel_matrix_by_vehicle_type.csv"):
            path = input_dir / filename
            frame = _read_csv(path)
            if "duration_min" not in frame.columns:
                raise DashboardInputError(f"Kolom duration_min tidak tersedia di {filename}.")
            frame["duration_min"] = frame["duration_min"].map(
                lambda value: str(int((Decimal(str(value)) * multiplier).quantize(Decimal("1"), rounding=ROUND_CEILING)))
            )
            _write_csv(frame, path)

    availability_path = input_dir / "vehicle_shift_availability_template.csv"
    availability = _read_csv(availability_path)
    known_vehicles = set(availability.vehicle_id.astype(str))
    if not set(enabled_vehicle_ids).issubset(known_vehicles):
        raise DashboardInputError("Daftar kendaraan aktif berisi ID yang tidak dikenal.")
    if not enabled_vehicle_ids:
        raise DashboardInputError("Minimal satu kendaraan harus diaktifkan.")
    target = availability.session_id == session_id
    for index in availability[target].index:
        vehicle_id = str(availability.at[index, "vehicle_id"])
        for column in ("capacity_kg", "capacity_m3"):
            original = Decimal(str(availability.at[index, column]))
            if vehicle_id not in enabled_vehicle_ids:
                availability.at[index, column] = "0"
            else:
                availability.at[index, column] = _fmt_decimal(original * capacity_factor)
            if vehicle_id not in enabled_vehicle_ids:
                availability.at[index, "candidate_observed_in"] = "DASHBOARD_DISABLED_ZERO_CAPACITY_SIMULATION"
    _write_csv(availability, availability_path)

    if deadline_reduction_min:
        windows_path = input_dir / "time_windows.csv"
        windows = _read_csv(windows_path)
        target_mask = (windows.session_id == session_id) & (windows.deadline_type == "time_window")
        delta = timedelta(minutes=deadline_reduction_min)
        for index in windows[target_mask].index:
            earliest = _iso_seconds(windows.at[index, "earliest_service_start_datetime"])
            finish = _iso_seconds(windows.at[index, "latest_service_finish_datetime"])
            latest_start = _iso_seconds(windows.at[index, "latest_arrival_before_service_datetime"])
            available_slack = max(timedelta(0), latest_start - earliest)
            applied_delta = min(delta, available_slack)
            windows.at[index, "latest_service_finish_datetime"] = _fmt_dt(finish - applied_delta)
            windows.at[index, "latest_arrival_before_service_datetime"] = _fmt_dt(latest_start - applied_delta)
        _write_csv(windows, windows_path)


def _build_response(run_id: str, result: dict[str, Any], input_dir: Path, session_id: str, warnings: list[str] | None = None) -> dict[str, Any]:
    route_df: pd.DataFrame = result["route_plan"].copy()
    vehicle_df: pd.DataFrame = result["vehicle_summary"].copy()
    summary_df: pd.DataFrame = result["session_summary"].copy()
    summary = summary_df.iloc[0].to_dict() if not summary_df.empty else {}

    def clean_dict(data: dict[str, Any]) -> dict[str, Any]:
        clean = {}
        for key, value in data.items():
            if pd.isna(value):
                clean[key] = None
            elif hasattr(value, "item"):
                clean[key] = value.item()
            else:
                clean[key] = value
        return clean

    summary = clean_dict(summary)
    stops = _read_csv(input_dir / "delivery_stops.csv")
    stops = stops[stops.session_id == session_id]
    stop_load = {
        row["stop_id"]: (float(row["weight_kg"]), float(row["volume_m3"]))
        for row in stops.to_dict(orient="records")
    }
    windows = _read_csv(input_dir / "time_windows.csv")
    windows = windows[windows.session_id == session_id]
    window_by_stop = {row["stop_id"]: row for row in windows.to_dict(orient="records")}
    location_df = _read_csv(input_dir / "locations.csv")
    location_by_id = {row["location_id"]: row for row in location_df.to_dict(orient="records")}
    session_df = _read_csv(input_dir / "sessions.csv")
    session = session_df[session_df.session_id == session_id].iloc[0].to_dict()
    depot = location_by_id[session["depot_location_id"]]

    availability = _read_csv(input_dir / "vehicle_shift_availability_template.csv")
    availability = availability[availability.session_id == session_id]
    availability_by_shift = {
        (row["vehicle_id"], row["shift_id"]): row
        for row in availability.to_dict(orient="records")
    }

    schedule = []
    for route in route_df.to_dict(orient="records"):
        window = window_by_stop.get(route["stop_id"], {})
        latest_finish = window.get("latest_service_finish_datetime", "")
        service_end = _jakarta_datetime(route["planned_service_end_datetime"])
        slack = None
        if latest_finish:
            slack = int((_jakarta_datetime(latest_finish) - service_end).total_seconds() // 60)
        schedule.append({
            **clean_dict(route),
            "deadline_type": window.get("deadline_type", ""),
            "latest_service_finish_datetime": latest_finish,
            "deadline_slack_min": slack,
        })

    capacity_rows = []
    if not vehicle_df.empty:
        route_grouped = route_df.groupby(["vehicle_id", "shift_id"], sort=True)
        for vehicle in vehicle_df.to_dict(orient="records"):
            key = (vehicle["vehicle_id"], vehicle["shift_id"])
            assigned = route_grouped.get_group(key) if key in route_grouped.groups else pd.DataFrame()
            kg = sum(stop_load.get(str(row["stop_id"]), (0.0, 0.0))[0] for row in assigned.to_dict(orient="records"))
            m3 = sum(stop_load.get(str(row["stop_id"]), (0.0, 0.0))[1] for row in assigned.to_dict(orient="records"))
            av = availability_by_shift[key]
            cap_kg, cap_m3 = float(av["capacity_kg"]), float(av["capacity_m3"])
            capacity_rows.append({
                "vehicle_id": vehicle["vehicle_id"],
                "vehicle_type": vehicle["vehicle_type"],
                "shift_id": vehicle["shift_id"],
                "shift_label": vehicle["shift_label"],
                "stops_served": int(vehicle["stops_served"]),
                "used_kg": round(kg, 3), "capacity_kg": cap_kg,
                "used_m3": round(m3, 3), "capacity_m3": cap_m3,
                "weight_percent": round(kg / cap_kg * 100, 1) if cap_kg > 0 else 0,
                "volume_percent": round(m3 / cap_m3 * 100, 1) if cap_m3 > 0 else 0,
            })

    routes = []
    if not route_df.empty:
        for (vehicle_id, shift_id), group in route_df.groupby(["vehicle_id", "shift_id"], sort=True):
            ordered = group.sort_values("stop_sequence")
            points = [{"location_id": depot["location_id"], "name": depot["location_name"], "lat": float(depot["latitude"]), "lon": float(depot["longitude"]), "kind": "depot"}]
            marker_rows = []
            for row in ordered.to_dict(orient="records"):
                loc = location_by_id.get(str(row["location_id"]))
                if not loc:
                    continue
                point = {"location_id": row["location_id"], "name": loc["location_name"], "lat": float(loc["latitude"]), "lon": float(loc["longitude"]), "kind": "stop", "stop_id": row["stop_id"], "sequence": int(row["stop_sequence"])}
                points.append(point)
                marker_rows.append(point)
            points.append({"location_id": depot["location_id"], "name": depot["location_name"], "lat": float(depot["latitude"]), "lon": float(depot["longitude"]), "kind": "depot"})
            av = availability_by_shift[(vehicle_id, shift_id)]
            routes.append({
                "vehicle_id": vehicle_id,
                "vehicle_type": ordered.iloc[0]["vehicle_type"],
                "shift_id": shift_id,
                "shift_label": ordered.iloc[0]["shift_label"],
                "color": VEHICLE_COLORS.get(vehicle_id, "#475569"),
                "points": points,
                "stops": marker_rows,
                "distance_km": float(vehicle_df[(vehicle_df.vehicle_id == vehicle_id) & (vehicle_df.shift_id == shift_id)].iloc[0]["total_distance_km"]),
                "capacity_kg": float(av["capacity_kg"]),
                "capacity_m3": float(av["capacity_m3"]),
            })

    locations = []
    for row in location_df.to_dict(orient="records"):
        locations.append({
            "location_id": row["location_id"], "location_name": row["location_name"],
            "latitude": float(row["latitude"]), "longitude": float(row["longitude"]),
        })

    response = {
        "run_id": run_id,
        "status": "FEASIBLE" if bool(summary.get("feasible")) else "INFEASIBLE_OR_TIMEOUT",
        "solver_status": summary.get("status", "UNKNOWN"),
        "summary": summary,
        "route_plan": schedule,
        "vehicle_summary": _safe_records(vehicle_df),
        "capacity_utilization": capacity_rows,
        "routes": routes,
        "locations": locations,
        "depot": {"location_id": depot["location_id"], "name": depot["location_name"], "lat": float(depot["latitude"]), "lon": float(depot["longitude"])},
        "report_label": "SIMULATION ONLY",
        "warnings": warnings or [],
        "output_csv_url": f"/api/runs/{run_id}/route.csv",
    }
    return response


def _check_validation_report(input_dir: Path) -> list[str]:
    """Mirror the Phase 14G CLI preflight without treating its legacy label as a block."""
    candidates = [
        input_dir / "phase14g_validation_report.json",
        PROJECT_ROOT / "reports" / "phase14g" / "phase14g_validation_report.json",
    ]
    report_path = next((path for path in candidates if path.is_file()), None)
    if report_path is None:
        return [
            "phase14g_validation_report.json tidak ditemukan. Engine tetap akan memeriksa struktur input."
        ]

    try:
        report = json.loads(report_path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise DashboardInputError(
            f"phase14g_validation_report.json tidak dapat dibaca: {exc}"
        ) from exc

    try:
        unresolved_availability = int(report.get("unresolved_availability_rows", 0))
        unresolved_fixed_cost = int(report.get("unresolved_fixed_cost_rows", 0))
    except (TypeError, ValueError) as exc:
        raise DashboardInputError(
            "Jumlah unresolved pada phase14g_validation_report.json tidak valid."
        ) from exc

    if report.get("optimizer_ready") is not True:
        raise DashboardInputError(
            "Optimizer belum siap menurut validator: optimizer_ready bukan true."
        )
    if unresolved_availability > 0 or unresolved_fixed_cost > 0:
        raise DashboardInputError(
            "Masih terdapat baris availability atau fixed cost yang belum lengkap."
        )

    warnings: list[str] = []
    status = str(report.get("status", ""))
    if "BLOCKED" in status.upper():
        warnings.append(
            "Teks status validator masih mengandung BLOCKED, tetapi optimizer_ready=true "
            "dan unresolved rows=0. Periksa dan sinkronkan label status validator. "
            "Peringatan ini non-blocking dan mengikuti perilaku CLI Phase 14G."
        )
    return warnings


def optimize(payload: dict[str, Any]) -> dict[str, Any]:
    session_id = str(payload["session_id"])
    if not SESSION_PATTERN.fullmatch(session_id):
        raise DashboardInputError("Session Bekasi Pilot tidak dikenal.")
    if not INPUT_ROOT.is_dir():
        raise DashboardInputError("Dataset phase14g_inputs tidak ditemukan.")

    run_id = uuid.uuid4().hex[:12]
    RUNS_ROOT.mkdir(parents=True, exist_ok=True)
    output_dir = RUNS_ROOT / run_id
    try:
        with tempfile.TemporaryDirectory(prefix=f"logplus_{run_id}_") as temp_root:
            input_dir = Path(temp_root) / "phase14g_inputs"
            shutil.copytree(INPUT_ROOT, input_dir)
            if payload.get("stops") is not None:
                _write_stop_edits(input_dir, session_id, payload["stops"])
            _apply_stress(
                input_dir, session_id,
                travel_multiplier=float(payload.get("travel_time_multiplier", 1.0)),
                capacity_percent=float(payload.get("capacity_percent", 100.0)),
                deadline_reduction_min=int(payload.get("deadline_reduction_min", 0)),
                enabled_vehicle_ids=list(payload.get("enabled_vehicle_ids", ["VEH001", "VEH002", "VEH003", "VEH004"])),
            )
            validation_warnings = _check_validation_report(input_dir)

            # Import lazily so the dashboard health page can explain missing OR-Tools cleanly.
            try:
                from phase14g_optimizer import Phase14GError, run_phase14g
            except ImportError as exc:
                raise RuntimeError("OR-Tools / modul Phase 14G belum terpasang. Install requirements-dashboard.txt di environment proyek.") from exc

            try:
                result = run_phase14g(
                    project_dir=PROJECT_ROOT,
                    input_dir=input_dir,
                    output_dir=output_dir,
                    session_id=session_id,
                    time_limit_seconds=int(payload.get("time_limit_seconds", 20)),
                    cost_scenario=str(payload.get("cost_scenario", "medium_100pct")),
                    waiting_cost_per_min=int(payload.get("waiting_cost_per_min", 150)),
                )
            except Phase14GError as exc:
                message = str(exc)
                match = re.search(r"STOP[- ]?\d+", message, flags=re.IGNORECASE)
                if "time window" in message.lower() or "tidak feasible" in message.lower():
                    raise DashboardInputError(json.dumps({
                        "type": "infeasible",
                        "code": "INFEASIBLE_TIME_WINDOW",
                        "message": message,
                        "stop_id": match.group(0).replace(" ", "-").upper() if match else None,
                        "hint": "Periksa earliest service start, service duration, dan latest service finish. Deadline date_only dipertahankan satu hari penuh.",
                    }, ensure_ascii=False)) from exc
                raise DashboardInputError(message) from exc

            response = _build_response(run_id, result, input_dir, session_id, warnings=validation_warnings)
            output_dir.mkdir(parents=True, exist_ok=True)
            metadata = dict(result.get("metadata", {}))
            metadata["input_dir"] = "isolated temporary workspace (removed after run)"
            metadata["dashboard_run_id"] = run_id
            (output_dir / "phase14g_run_metadata.json").write_text(
                json.dumps(metadata, indent=2, ensure_ascii=False), encoding="utf-8"
            )
            (output_dir / "dashboard_result.json").write_text(json.dumps(response, ensure_ascii=False, indent=2), encoding="utf-8")
            (output_dir / "dashboard_request.json").write_text(json.dumps({k: v for k, v in payload.items() if k != "stops"}, ensure_ascii=False, indent=2), encoding="utf-8")
            return response
    except Exception:
        # Remove partial output if the optimizer failed before producing a valid run artifact.
        if output_dir.exists() and not (output_dir / "dashboard_result.json").exists():
            shutil.rmtree(output_dir, ignore_errors=True)
        raise


def get_run(run_id: str) -> dict[str, Any] | None:
    if not re.fullmatch(r"[a-f0-9]{12}", run_id):
        return None
    path = RUNS_ROOT / run_id / "dashboard_result.json"
    if not path.is_file():
        return None
    return json.loads(path.read_text(encoding="utf-8"))
