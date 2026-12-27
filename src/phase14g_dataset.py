
from __future__ import annotations

from pathlib import Path
from typing import Any
import json
import math

import numpy as np
import pandas as pd

VEHICLE_RATES_IDR_PER_KM = {
    "VEH001": 3200.0,
    "VEH002": 3800.0,
    "VEH003": 4800.0,
    "VEH004": 6500.0,
}

REQUIRED_SOURCE_COLUMNS = {
    "batch_id", "delivery_date", "leg_seq", "stop_id", "vehicle_id",
    "vehicle_type", "vehicle_capacity_kg", "vehicle_capacity_m3",
    "planned_departure_batch", "origin_location_id", "origin_name",
    "origin_lat", "origin_lon", "dest_location_id", "dest_name",
    "dest_lat", "dest_lon", "weight_kg", "volume_m3", "deadline_type",
    "deadline_date", "window_start", "window_end", "unloading_time_min",
    "actual_departure_time", "actual_arrival_time", "actual_distance_km",
    "actual_drive_duration_min", "data_source",
}


def haversine_km(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
    radius_km = 6371.0088
    p1, p2 = math.radians(lat1), math.radians(lat2)
    dp, dl = math.radians(lat2 - lat1), math.radians(lon2 - lon1)
    a = math.sin(dp / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dl / 2) ** 2
    return 2 * radius_km * math.asin(math.sqrt(a))


def session_id_from_batch(batch_id: str) -> str:
    value = str(batch_id).strip()
    if value.startswith("BAT-"):
        return "SHD-" + value[4:]
    if value.startswith("BAT"):
        return "SHD-" + value[3:].lstrip("-_")
    raise ValueError(f"Unsupported batch_id format: {batch_id!r}")


def _source_read(path: Path) -> pd.DataFrame:
    if not path.is_file():
        raise FileNotFoundError(f"Scenario source CSV not found: {path}")
    df = pd.read_csv(path, dtype=str, keep_default_na=False)
    missing = sorted(REQUIRED_SOURCE_COLUMNS - set(df.columns))
    if missing:
        raise ValueError(f"Scenario source is missing required columns: {missing}")
    if df.empty:
        raise ValueError("Scenario source CSV contains no records")
    return df


def _build_locations(source: pd.DataFrame) -> pd.DataFrame:
    records: dict[str, dict[str, Any]] = {}
    for row in source.itertuples(index=False):
        for location_id, name, lat_raw, lon_raw in (
            (str(row.origin_location_id), str(row.origin_name), row.origin_lat, row.origin_lon),
            (str(row.dest_location_id), str(row.dest_name), row.dest_lat, row.dest_lon),
        ):
            lat, lon = pd.to_numeric(pd.Series([lat_raw]), errors="coerce").iloc[0], pd.to_numeric(pd.Series([lon_raw]), errors="coerce").iloc[0]
            if pd.isna(lat) or pd.isna(lon):
                raise ValueError(f"Missing coordinates for location {location_id}")
            item = {
                "location_id": location_id, "location_name": name,
                "latitude": float(lat), "longitude": float(lon),
                "timezone": "Asia/Jakarta", "data_source": "bekasi_pilot_simulation",
                "report_label": "SIMULATION ONLY",
            }
            if location_id in records:
                old = records[location_id]
                if abs(old["latitude"] - item["latitude"]) > 1e-5 or abs(old["longitude"] - item["longitude"]) > 1e-5:
                    raise ValueError(f"Conflicting coordinates for {location_id}")
                if old["location_name"] != name and name:
                    raise ValueError(f"Conflicting names for {location_id}")
            else:
                records[location_id] = item
    return pd.DataFrame(records.values()).sort_values("location_id").reset_index(drop=True)


def _build_sessions(source: pd.DataFrame) -> pd.DataFrame:
    rows = []
    for batch_id, group in source.groupby("batch_id", sort=True):
        ordered = group.assign(_leg=pd.to_numeric(group["leg_seq"], errors="coerce")).sort_values("_leg")
        first = ordered.iloc[0]
        sid = session_id_from_batch(batch_id)
        rows.append({
            "session_id": sid, "batch_id": batch_id,
            "delivery_date": str(first["delivery_date"]),
            "day_of_week": str(first.get("day_of_week", "")),
            "depot_location_id": str(first["origin_location_id"]),
            "planned_departure_batch": str(first["planned_departure_batch"]),
            "report_label": "SIMULATION ONLY",
            "data_source": "bekasi_pilot_simulation",
        })
    return pd.DataFrame(rows).sort_values("delivery_date").reset_index(drop=True)


def _make_datetime(date_value: str, time_value: str) -> str:
    return pd.Timestamp(f"{date_value} {time_value}").isoformat()


def _build_stops_and_windows(source: pd.DataFrame) -> tuple[pd.DataFrame, pd.DataFrame]:
    deliveries = source[
        ~source["stop_id"].astype(str).str.upper().str.startswith("RETURN")
        & (source["deadline_type"].astype(str).str.lower() != "depot_return")
    ].copy()
    if deliveries.duplicated(["batch_id", "stop_id"]).any():
        raise ValueError("Duplicate delivery stop_id within a batch")

    stop_rows, window_rows = [], []
    for row in deliveries.to_dict(orient="records"):
        batch_id, stop_id = str(row["batch_id"]), str(row["stop_id"])
        sid = session_id_from_batch(batch_id)
        source_type = str(row["deadline_type"]).strip().lower()
        date_value = str(row["deadline_date"] or row["delivery_date"])
        service = int(round(float(row["unloading_time_min"])))
        if service < 0:
            raise ValueError(f"Negative service duration at {sid}/{stop_id}")

        if source_type == "date_only":
            normalized_type, start_text, end_text = "date_only", "00:00:00", "23:59:59"
        else:
            if not str(row["window_start"]).strip() or not str(row["window_end"]).strip():
                raise ValueError(f"Time-window stop has blank window values: {sid}/{stop_id}")
            normalized_type = "time_window"
            start_text, end_text = str(row["window_start"]).strip(), str(row["window_end"]).strip()
            if len(start_text) == 5:
                start_text += ":00"
            if len(end_text) == 5:
                end_text += ":00"

        start_dt = pd.Timestamp(_make_datetime(date_value, start_text))
        end_dt = pd.Timestamp(_make_datetime(date_value, end_text))
        if end_dt < start_dt:
            end_dt += pd.Timedelta(days=1)
        latest_arrival = end_dt - pd.Timedelta(minutes=service)

        stop_rows.append({
            "session_id": sid, "batch_id": batch_id, "delivery_date": str(row["delivery_date"]),
            "stop_id": stop_id, "location_id": str(row["dest_location_id"]),
            "location_name": str(row["dest_name"]), "weight_kg": float(row["weight_kg"]),
            "volume_m3": float(row["volume_m3"]), "service_duration_min": service,
            "priority": str(row.get("priority", "")), "deadline_type_source": source_type,
            "deadline_type_normalized": normalized_type, "report_label": "SIMULATION ONLY",
            "data_source": "bekasi_pilot_simulation",
        })
        window_rows.append({
            "session_id": sid, "batch_id": batch_id, "stop_id": stop_id,
            "deadline_type": normalized_type,
            "earliest_service_start_datetime": start_dt.isoformat(),
            "latest_service_finish_datetime": end_dt.isoformat(),
            "latest_arrival_before_service_datetime": latest_arrival.isoformat(),
            "service_duration_min": service, "timezone": "Asia/Jakarta",
            "deadline_source_ref": f"pilot_bekasi_multidrop_delivery-v2.csv#{stop_id}",
            "window_interpretation": (
                "Full local calendar day; source says date-only/flexible and provides no narrower hours."
                if normalized_type == "date_only"
                else "Source time window copied exactly; service must finish by window end."
            ),
            "report_label": "SIMULATION ONLY", "data_source": "bekasi_pilot_simulation",
        })
    stops = pd.DataFrame(stop_rows).sort_values(["delivery_date", "stop_id"]).reset_index(drop=True)
    windows = pd.DataFrame(window_rows).sort_values(["batch_id", "stop_id"]).reset_index(drop=True)
    return stops, windows


def _build_vehicles(source: pd.DataFrame) -> pd.DataFrame:
    rows = []
    for vehicle_id, group in source.groupby("vehicle_id", sort=True):
        types = set(group["vehicle_type"].astype(str))
        kg = set(pd.to_numeric(group["vehicle_capacity_kg"], errors="coerce").dropna().tolist())
        m3 = set(pd.to_numeric(group["vehicle_capacity_m3"], errors="coerce").dropna().tolist())
        first_legs = group.loc[pd.to_numeric(group["leg_seq"], errors="coerce") == 1]
        bases = set(first_legs["origin_location_id"].astype(str))
        if len(types) != 1 or len(kg) != 1 or len(m3) != 1 or len(bases) > 1:
            raise ValueError(f"Inconsistent master attributes for vehicle {vehicle_id}")
        if vehicle_id not in VEHICLE_RATES_IDR_PER_KM:
            raise ValueError(f"No user-provided distance rate configured for {vehicle_id}")
        rows.append({
            "vehicle_id": vehicle_id, "vehicle_type": next(iter(types)),
            "capacity_kg": float(next(iter(kg))), "capacity_m3": float(next(iter(m3))),
            "base_location_id": next(iter(bases)) if bases else "LOC001",
            "cost_per_km_idr": VEHICLE_RATES_IDR_PER_KM[vehicle_id],
            "fixed_cost_idr": "", "fixed_cost_status": "not_provided_requires_input",
            "available_from": "", "available_until": "",
            "availability_status": "not_provided_requires_input",
            "report_label": "SIMULATION ONLY", "data_source": "bekasi_pilot_simulation",
        })
    return pd.DataFrame(rows).sort_values("vehicle_id").reset_index(drop=True)


def _build_observed_legs(source: pd.DataFrame) -> pd.DataFrame:
    rows = []
    for idx, row in source.iterrows():
        distance, duration = float(row["actual_distance_km"]), float(row["actual_drive_duration_min"])
        if distance <= 0 or duration <= 0:
            continue
        rows.append({
            "batch_id": str(row["batch_id"]), "session_id": session_id_from_batch(str(row["batch_id"])),
            "delivery_date": str(row["delivery_date"]), "leg_seq": int(float(row["leg_seq"])),
            "stop_id": str(row["stop_id"]), "vehicle_id": str(row["vehicle_id"]),
            "vehicle_type": str(row["vehicle_type"]), "from_location_id": str(row["origin_location_id"]),
            "to_location_id": str(row["dest_location_id"]), "distance_km": distance,
            "drive_duration_min": duration, "actual_departure_time": str(row["actual_departure_time"]),
            "actual_arrival_time": str(row["actual_arrival_time"]),
            "leg_kind": "depot_return" if str(row["deadline_type"]).lower() == "depot_return" else "delivery",
            "source_row_number": int(idx) + 2, "report_label": "SIMULATION ONLY",
            "data_source": "bekasi_pilot_simulation",
        })
    return pd.DataFrame(rows)


def _build_travel_matrices(locations: pd.DataFrame, observed: pd.DataFrame):
    loc = locations.set_index("location_id")
    ratios, global_speeds = [], []
    speeds_by_type: dict[str, list[float]] = {}
    observed_by_pair: dict[tuple[str, str], list[tuple[float, float]]] = {}
    observed_by_pair_type: dict[tuple[str, str, str], list[tuple[float, float]]] = {}

    for row in observed.itertuples(index=False):
        a, b = loc.loc[row.from_location_id], loc.loc[row.to_location_id]
        direct = haversine_km(a.latitude, a.longitude, b.latitude, b.longitude)
        if direct > 0:
            ratios.append(float(row.distance_km) / direct)
        speed = float(row.distance_km) * 60.0 / float(row.drive_duration_min)
        if speed > 0:
            global_speeds.append(speed)
            speeds_by_type.setdefault(row.vehicle_type, []).append(speed)
        observed_by_pair.setdefault((row.from_location_id, row.to_location_id), []).append(
            (float(row.distance_km), float(row.drive_duration_min))
        )
        observed_by_pair_type.setdefault((row.from_location_id, row.to_location_id, row.vehicle_type), []).append(
            (float(row.distance_km), float(row.drive_duration_min))
        )

    if not ratios or not global_speeds:
        raise ValueError("Cannot calibrate OD estimates: no valid observed distance/duration legs")
    detour = max(1.0, float(np.median(ratios)))
    global_speed = float(np.median(global_speeds))
    vehicle_types = sorted(set(observed["vehicle_type"].astype(str)))
    type_speeds = {
        t: float(np.median(speeds_by_type[t])) if speeds_by_type.get(t) else global_speed
        for t in vehicle_types
    }

    pair_rows, type_rows = [], []
    ids = locations["location_id"].astype(str).tolist()
    for from_id in ids:
        for to_id in ids:
            if from_id == to_id:
                continue
            a, b = loc.loc[from_id], loc.loc[to_id]
            direct = haversine_km(a.latitude, a.longitude, b.latitude, b.longitude)
            pair_obs = observed_by_pair.get((from_id, to_id), [])
            if pair_obs:
                distance = float(np.median([v[0] for v in pair_obs]))
                duration = max(1, int(math.ceil(float(np.median([v[1] for v in pair_obs])))))
                d_method, t_method = "observed_directed_leg_median", "observed_directed_leg_median"
                samples = len(pair_obs)
            else:
                distance = direct * detour
                duration = max(1, int(math.ceil(distance * 60.0 / global_speed)))
                d_method, t_method, samples = "haversine_x_median_observed_detour_factor", "distance_divided_by_global_median_observed_speed", 0

            pair_rows.append({
                "from_location_id": from_id, "to_location_id": to_id,
                "distance_km": round(distance, 3), "duration_min": duration,
                "distance_method": d_method, "duration_method": t_method,
                "observed_directed_samples": samples, "median_detour_factor_used": round(detour, 4),
                "median_global_speed_kmh_used": round(global_speed, 3),
                "data_source": "bekasi_pilot_estimated_synthetic", "report_label": "SIMULATION ONLY",
            })

            for vehicle_type in vehicle_types:
                typed_obs = observed_by_pair_type.get((from_id, to_id, vehicle_type), [])
                if typed_obs:
                    typed_duration = max(1, int(math.ceil(float(np.median([v[1] for v in typed_obs])))))
                    method = "observed_directed_leg_for_vehicle_type"
                elif pair_obs:
                    typed_duration = duration
                    method = "observed_directed_leg_vehicle_type_not_separated"
                else:
                    typed_duration = max(1, int(math.ceil(distance * 60.0 / type_speeds[vehicle_type])))
                    method = "distance_divided_by_vehicle_type_median_observed_speed"
                type_rows.append({
                    "vehicle_type": vehicle_type, "from_location_id": from_id,
                    "to_location_id": to_id, "distance_km": round(distance, 3),
                    "duration_min": typed_duration, "duration_method": method,
                    "vehicle_type_median_speed_kmh_used": round(type_speeds[vehicle_type], 3),
                    "data_source": "bekasi_pilot_estimated_synthetic", "report_label": "SIMULATION ONLY",
                })

    return pd.DataFrame(pair_rows), pd.DataFrame(type_rows), detour, type_speeds, global_speed


def _build_availability_template(sessions, vehicles, phase14c_dir, source):
    candidates: dict[str, dict[str, set[str]]] = {}

    def add(sid: str, vid: str, origin: str):
        candidates.setdefault(sid, {}).setdefault(vid, set()).add(origin)

    for row in source.to_dict(orient="records"):
        add(session_id_from_batch(row["batch_id"]), str(row["vehicle_id"]), "scenario_actual_vehicle")

    if phase14c_dir and phase14c_dir.is_dir():
        for filename in ("dispatcher_plan_stops.csv", "ai_recommendation_stops.csv", "shadow_actual_outcomes.csv"):
            path = phase14c_dir / filename
            if not path.exists():
                continue
            frame = pd.read_csv(path, dtype=str, keep_default_na=False)
            if {"session_id", "vehicle_id"}.issubset(frame.columns):
                for sid, vid in frame[["session_id", "vehicle_id"]].drop_duplicates().itertuples(index=False, name=None):
                    add(str(sid), str(vid), filename)

    master = vehicles.set_index("vehicle_id").to_dict(orient="index")
    rows = []
    for session in sessions.itertuples(index=False):
        for vid, origins in sorted(candidates.get(session.session_id, {}).items()):
            v = master.get(vid, {})
            rows.append({
                "session_id": session.session_id, "batch_id": session.batch_id,
                "delivery_date": session.delivery_date, "vehicle_id": vid,
                "vehicle_type": v.get("vehicle_type", ""),
                "capacity_kg": v.get("capacity_kg", ""), "capacity_m3": v.get("capacity_m3", ""),
                "base_location_id": v.get("base_location_id", session.depot_location_id),
                "cost_per_km_idr": v.get("cost_per_km_idr", ""),
                "shift_id": "", "shift_label": "", "fixed_cost_idr": "", "available_from": "", "available_until": "",
                "candidate_observed_in": ";".join(sorted(origins)),
                "availability_confirmation": "REQUIRED", "report_label": "SIMULATION ONLY",
            })
    return pd.DataFrame(rows)


def build_phase14g_dataset(source_csv, output_dir, phase14c_dir=None, overwrite=False):
    source_path, out_dir = Path(source_csv).resolve(), Path(output_dir).resolve()
    if out_dir.exists() and any(out_dir.iterdir()) and not overwrite:
        raise FileExistsError(f"Output directory is not empty: {out_dir}; backup then use --overwrite if intended.")
    out_dir.mkdir(parents=True, exist_ok=True)

    source = _source_read(source_path)
    locations = _build_locations(source)
    sessions = _build_sessions(source)
    stops, windows = _build_stops_and_windows(source)
    vehicles = _build_vehicles(source)
    observed = _build_observed_legs(source)
    matrix, matrix_by_type, detour, type_speeds, global_speed = _build_travel_matrices(locations, observed)
    availability = _build_availability_template(
        sessions, vehicles, Path(phase14c_dir).resolve() if phase14c_dir else None, source
    )

    outputs = {
        "locations.csv": locations, "sessions.csv": sessions,
        "delivery_stops.csv": stops, "time_windows.csv": windows,
        "vehicle_master.csv": vehicles, "vehicle_shift_availability_template.csv": availability,
        "observed_route_legs.csv": observed, "travel_matrix_estimated.csv": matrix,
        "travel_matrix_by_vehicle_type.csv": matrix_by_type,
    }
    for filename, frame in outputs.items():
        frame.to_csv(out_dir / filename, index=False)

    expected_pairs = len(locations) * (len(locations) - 1)
    unique_pairs = matrix[["from_location_id", "to_location_id"]].drop_duplicates().shape[0]
    report = {
        "report_label": "SIMULATION ONLY", "source_file": source_path.name,
        "source_data_source_values": sorted(source["data_source"].astype(str).unique().tolist()),
        "location_count": int(len(locations)), "session_count": int(len(sessions)),
        "delivery_stop_count": int(len(stops)), "vehicle_count": int(len(vehicles)),
        "observed_leg_count_including_depot_returns": int(len(observed)),
        "expected_directed_od_pairs": int(expected_pairs), "actual_directed_od_pairs": int(unique_pairs),
        "matrix_complete": bool(len(matrix) == expected_pairs and unique_pairs == expected_pairs),
        "detour_factor_median_calibrated_from_observed_legs": round(detour, 4),
        "global_median_speed_kmh_from_observed_legs": round(global_speed, 3),
        "vehicle_type_median_speeds_kmh": {k: round(v, 3) for k, v in type_speeds.items()},
        "availability_template_rows": int(len(availability)), "availability_confirmed_rows": 0,
        "fixed_costs_provided": False, "optimizer_ready": False,
        "blockers": [
            "Vehicle availability by session/shift has not been confirmed.",
            "Fixed vehicle/shift costs are not present in the scenario source.",
            "Missing OD distances/durations are estimates calibrated from simulated observed legs, not verified road routing data.",
        ],
    }
    (out_dir / "phase14g_metadata.json").write_text(json.dumps(report, indent=2), encoding="utf-8")

    lines = [
        "# Phase 14G Dataset Build Report", "",
        "**SIMULATION ONLY — not company operational data.**", "",
        f"- Source: `{source_path.name}`", f"- Locations: {len(locations)}",
        f"- Sessions: {len(sessions)}", f"- Delivery stops: {len(stops)}",
        f"- Vehicles observed: {len(vehicles)}", f"- Observed route legs including returns: {len(observed)}",
        f"- Directed OD pairs: {unique_pairs}/{expected_pairs}",
        f"- Median road-detour factor: {detour:.4f}",
        f"- Global median observed speed: {global_speed:.2f} km/h", "",
        "## Methods and limitations",
        "- Names, coordinates, delivery records, service duration and windows are copied from the supplied simulation scenario.",
        "- Date-only deadlines are normalized to 00:00:00–23:59:59 Asia/Jakarta, following Phase 14E.",
        "- Existing directed route legs use the median observed simulation distance/duration.",
        "- Missing distances use Haversine distance × median observed detour factor.",
        "- Missing durations use estimated distance divided by median observed speed; vehicle-type rows use their type median where available.",
        "- These are estimated synthetic OD values, not OSRM road distances or verified real-world travel times.",
        "- Distance rates use the user-provided simulation assumptions: VEH001 3200, VEH002 3800, VEH003 4800, VEH004 6500 IDR/km.",
        "- Fixed/shift costs and vehicle availability are intentionally blank pending confirmation.", "",
        "Do not copy these files into `data/processed` or `data/real`.",
    ]
    (out_dir / "phase14g_build_report.md").write_text("\n".join(lines), encoding="utf-8")
    return report


def validate_phase14g_dataset(dataset_dir):
    directory = Path(dataset_dir)
    names = [
        "locations.csv", "sessions.csv", "delivery_stops.csv", "time_windows.csv",
        "vehicle_master.csv", "vehicle_shift_availability_template.csv",
        "observed_route_legs.csv", "travel_matrix_estimated.csv", "travel_matrix_by_vehicle_type.csv",
    ]
    missing = [name for name in names if not (directory / name).is_file()]
    if missing:
        return {"status": "FAIL", "missing_files": missing, "structural_errors": [f"Missing files: {missing}"]}

    locations = pd.read_csv(directory / "locations.csv")
    sessions = pd.read_csv(directory / "sessions.csv")
    stops = pd.read_csv(directory / "delivery_stops.csv")
    windows = pd.read_csv(directory / "time_windows.csv")
    vehicles = pd.read_csv(directory / "vehicle_master.csv")
    availability = pd.read_csv(directory / "vehicle_shift_availability_template.csv", keep_default_na=False)
    matrix = pd.read_csv(directory / "travel_matrix_estimated.csv")

    errors = []
    n, expected_pairs = len(locations), len(locations) * (len(locations) - 1)
    pair_count = matrix[["from_location_id", "to_location_id"]].drop_duplicates().shape[0]
    if locations["location_id"].duplicated().any():
        errors.append("Duplicate location_id values")
    if stops.duplicated(["batch_id", "stop_id"]).any():
        errors.append("Duplicate stop_id within batch")
    if windows.duplicated(["batch_id", "stop_id"]).any():
        errors.append("Duplicate time window within batch")
    if set(zip(stops.batch_id, stops.stop_id)) != set(zip(windows.batch_id, windows.stop_id)):
        errors.append("Stop/time-window keys do not match")
    if matrix.duplicated(["from_location_id", "to_location_id"]).any():
        errors.append("Duplicate directed OD pairs")
    if len(matrix) != expected_pairs or pair_count != expected_pairs:
        errors.append(f"OD matrix incomplete: {pair_count}/{expected_pairs}")
    if (pd.to_numeric(matrix.distance_km, errors="coerce") <= 0).any():
        errors.append("Non-positive/invalid OD distances")
    if (pd.to_numeric(matrix.duration_min, errors="coerce") <= 0).any():
        errors.append("Non-positive/invalid OD durations")
    if not set(matrix.from_location_id).union(set(matrix.to_location_id)).issubset(set(locations.location_id)):
        errors.append("OD matrix references unknown locations")

    unresolved_availability = int(
        ((availability["available_from"].astype(str).str.strip() == "")
         | (availability["available_until"].astype(str).str.strip() == "")).sum()
    )
    unresolved_fixed = int(availability["fixed_cost_idr"].astype(str).str.strip().eq("").sum())
    profile = {
        "locations_14_expected": len(locations) == 14,
        "sessions_6_expected": len(sessions) == 6,
        "delivery_stops_25_expected": len(stops) == 25,
        "vehicles_4_expected": len(vehicles) == 4,
        "directed_pairs_182_expected": len(matrix) == 182,
    }
    if errors:
        status = "FAIL"
    elif all(profile.values()):
        status = "DATASET_PASS_OPTIMIZER_BLOCKED"
    else:
        status = "DATASET_PASS_PROFILE_REVIEW_REQUIRED"

    return {
        "status": status,
        "profile_counts": {
            "locations": len(locations), "sessions": len(sessions),
            "delivery_stops": len(stops), "vehicles": len(vehicles),
            "directed_od_pairs": len(matrix), "expected_directed_od_pairs": expected_pairs,
        },
        "expected_bekasi_profile": profile, "structural_errors": errors,
        "unresolved_availability_rows": unresolved_availability,
        "unresolved_fixed_cost_rows": unresolved_fixed,
        "optimizer_ready": bool(not errors and unresolved_availability == 0 and unresolved_fixed == 0),
        "notes": [
            "A complete estimated OD matrix is not verified road routing data.",
            "Optimizer remains blocked until availability and fixed/shift costs are confirmed.",
            "SIMULATION ONLY.",
        ],
    }
