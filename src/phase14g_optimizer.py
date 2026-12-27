from __future__ import annotations

import json
import math
import re
from dataclasses import dataclass
from datetime import timedelta
from pathlib import Path
from typing import Any

import pandas as pd
from ortools.constraint_solver import pywrapcp, routing_enums_pb2


TIMEZONE = "Asia/Jakarta"
SIMULATION_LABEL = "SIMULATION ONLY"

DEFAULT_INPUT_DIR = (
    Path("data") / "samples" / "phase14_bekasi_pilot" / "phase14g_inputs"
)
DEFAULT_OUTPUT_DIR = Path("reports") / "phase14g"


class Phase14GError(ValueError):
    """Raised when Phase 14G inputs are incomplete or inconsistent."""


@dataclass
class Phase14GData:
    stops: pd.DataFrame
    windows: pd.DataFrame
    availability: pd.DataFrame
    distance: dict[tuple[str, str], float]
    duration: dict[tuple[str, str], int]
    duration_by_type: dict[tuple[str, str, str], int]
    sensitivity: pd.DataFrame
    metadata: dict[str, Any]


def _find_column(
    frame: pd.DataFrame,
    candidates: tuple[str, ...],
    required: bool = True,
) -> str | None:
    for name in candidates:
        if name in frame.columns:
            return name

    if required:
        raise Phase14GError(
            f"Kolom tidak ditemukan. Salah satu kolom berikut diperlukan: "
            f"{', '.join(candidates)}. Kolom tersedia: {list(frame.columns)}"
        )
    return None


def _value(row: Any, candidates: tuple[str, ...], default: Any = None) -> Any:
    for name in candidates:
        if name in row.index:
            result = row[name]
            if pd.notna(result) and str(result).strip():
                return result
    return default


def _read_csv(path: Path) -> pd.DataFrame:
    if not path.exists():
        raise Phase14GError(f"File input tidak ditemukan: {path}")
    return pd.read_csv(path, encoding="utf-8-sig")


def _parse_local_datetime(value: Any, date_hint: Any = None) -> pd.Timestamp:
    if pd.isna(value):
        raise Phase14GError("Timestamp kosong ditemukan pada input.")

    raw = str(value).strip()

    # Mendukung format jam saja, misalnya 07:30 atau 07:30:00.
    if re.fullmatch(r"\d{1,2}:\d{2}(:\d{2})?", raw):
        if date_hint is None:
            raise Phase14GError(
                f"Nilai jam '{raw}' membutuhkan tanggal referensi."
            )
        raw = f"{pd.Timestamp(date_hint).date()} {raw}"

    try:
        result = pd.Timestamp(raw)
    except Exception as exc:
        raise Phase14GError(f"Timestamp tidak valid: {value!r}") from exc

    if result.tzinfo is None:
        return result.tz_localize(TIMEZONE)

    return result.tz_convert(TIMEZONE)


def _minutes_from_session_midnight(
    value: Any,
    session_date: Any,
    date_hint: Any = None,
) -> int:
    timestamp = _parse_local_datetime(
        value,
        date_hint=date_hint if date_hint is not None else session_date,
    )
    midnight = pd.Timestamp(session_date).tz_localize(TIMEZONE)
    return int(round((timestamp - midnight).total_seconds() / 60))


def _minute_to_iso(minute: int, session_date: Any) -> str:
    midnight = pd.Timestamp(session_date).tz_localize(TIMEZONE)
    return (midnight + timedelta(minutes=int(minute))).isoformat()


def _normalize_session_ids(stops: pd.DataFrame) -> pd.DataFrame:
    result = stops.copy()

    if "session_id" not in result.columns:
        batch_col = _find_column(result, ("batch_id",))
        result["session_id"] = (
            result[batch_col]
            .astype(str)
            .str.replace("BAT-BKS-", "SHD-BKS-", regex=False)
        )

    return result


def _load_matrix(
    input_dir: Path,
    availability: pd.DataFrame,
) -> tuple[
    dict[tuple[str, str], float],
    dict[tuple[str, str], int],
    dict[tuple[str, str, str], int],
]:
    distance_frame = _read_csv(input_dir / "travel_matrix_estimated.csv")

    from_col = _find_column(
        distance_frame,
        ("from_location_id", "origin_location_id", "from_loc"),
    )
    to_col = _find_column(
        distance_frame,
        ("to_location_id", "destination_location_id", "to_loc"),
    )
    distance_col = _find_column(
        distance_frame,
        ("distance_km", "estimated_distance_km"),
    )
    duration_col = _find_column(
        distance_frame,
        ("duration_min", "estimated_duration_min", "travel_time_min"),
        required=False,
    )

    distance: dict[tuple[str, str], float] = {}
    duration: dict[tuple[str, str], int] = {}

    for _, row in distance_frame.iterrows():
        origin = str(row[from_col])
        destination = str(row[to_col])

        distance[(origin, destination)] = float(row[distance_col])

        if duration_col:
            duration[(origin, destination)] = max(
                1, int(math.ceil(float(row[duration_col])))
            )

    typed_path = input_dir / "travel_matrix_by_vehicle_type.csv"
    typed_duration: dict[tuple[str, str, str], int] = {}

    if typed_path.exists():
        typed_frame = _read_csv(typed_path)

        typed_from = _find_column(
            typed_frame,
            ("from_location_id", "origin_location_id", "from_loc"),
        )
        typed_to = _find_column(
            typed_frame,
            ("to_location_id", "destination_location_id", "to_loc"),
        )
        type_col = _find_column(
            typed_frame,
            ("vehicle_type", "vehicle_type_name"),
        )
        typed_duration_col = _find_column(
            typed_frame,
            (
                "duration_min",
                "estimated_duration_min",
                "predicted_duration_min",
                "travel_time_min",
            ),
        )

        for _, row in typed_frame.iterrows():
            key = (
                str(row[type_col]),
                str(row[typed_from]),
                str(row[typed_to]),
            )
            typed_duration[key] = max(
                1, int(math.ceil(float(row[typed_duration_col])))
            )

    # Validasi matriks untuk semua kendaraan dan semua pasangan OD.
    required_types = sorted(availability["vehicle_type"].astype(str).unique())
    locations = sorted(
        set(distance_frame[from_col].astype(str))
        | set(distance_frame[to_col].astype(str))
    )

    missing_distance = []
    missing_duration = []
    missing_typed_duration = []

    for origin in locations:
        for destination in locations:
            if origin == destination:
                continue

            if (origin, destination) not in distance:
                missing_distance.append((origin, destination))

            if (origin, destination) not in duration:
                # Durasi umum boleh digantikan oleh seluruh nilai spesifik tipe.
                if not all(
                    (vehicle_type, origin, destination) in typed_duration
                    for vehicle_type in required_types
                ):
                    missing_duration.append((origin, destination))

            for vehicle_type in required_types:
                if (
                    vehicle_type,
                    origin,
                    destination,
                ) not in typed_duration and (
                    origin,
                    destination,
                ) not in duration:
                    missing_typed_duration.append(
                        (vehicle_type, origin, destination)
                    )

    if missing_distance:
        raise Phase14GError(
            f"Matriks jarak belum lengkap. Pasangan pertama yang hilang: "
            f"{missing_distance[:5]}"
        )

    if missing_duration:
        raise Phase14GError(
            f"Matriks durasi belum lengkap. Pasangan pertama yang hilang: "
            f"{missing_duration[:5]}"
        )

    if missing_typed_duration:
        raise Phase14GError(
            "Durasi belum tersedia untuk beberapa tipe kendaraan. "
            f"Contoh: {missing_typed_duration[:5]}"
        )

    return distance, duration, typed_duration


def _build_window_lookup(
    stops: pd.DataFrame,
    windows: pd.DataFrame,
    session_dates: dict[str, str],
) -> pd.DataFrame:
    """
    Map Phase 14G time windows to OR-Tools service-start constraints.

    Supports the Phase 14G schema:
    - earliest_service_start_datetime
    - latest_service_finish_datetime
    - latest_arrival_before_service_datetime

    All timestamps are interpreted in Asia/Jakarta when timezone-naive.
    """

    stop_id_col = _find_column(stops, ("stop_id",))
    window_stop_col = _find_column(windows, ("stop_id",))

    # Phase 14G schema first, followed by backward-compatible names.
    start_col = _find_column(
        windows,
        (
            "earliest_service_start_datetime",
            "window_start_datetime",
            "earliest_allowed_arrival_datetime",
            "window_start_at",
            "window_start",
            "start_datetime",
        ),
    )

    finish_col = _find_column(
        windows,
        (
            "latest_service_finish_datetime",
            "window_end_datetime",
            "latest_allowed_arrival_datetime",
            "window_end_at",
            "window_end",
            "end_datetime",
        ),
    )

    latest_arrival_col = _find_column(
        windows,
        (
            "latest_arrival_before_service_datetime",
            "latest_service_start_datetime",
            "latest_arrival_datetime",
        ),
        required=False,
    )

    window_service_col = _find_column(
        windows,
        ("service_duration_min",),
        required=False,
    )

    timezone_col = _find_column(
        windows,
        ("timezone", "deadline_timezone"),
        required=False,
    )

    rows_by_stop = {
        str(stop_id): group
        for stop_id, group in windows.groupby(window_stop_col)
    }

    output = []

    for _, stop in stops.iterrows():
        stop_id = str(stop[stop_id_col])
        session_id = str(stop["session_id"])
        session_date = session_dates[session_id]

        matching = rows_by_stop.get(stop_id)

        if matching is None or len(matching) != 1:
            count = 0 if matching is None else len(matching)
            raise Phase14GError(
                f"Stop {stop_id} harus memiliki tepat satu time window. "
                f"Ditemukan: {count}."
            )

        window = matching.iloc[0]

        # Verify timezone metadata.
        if timezone_col:
            timezone_value = str(window[timezone_col]).strip()

            if timezone_value not in ("", "nan", TIMEZONE):
                raise Phase14GError(
                    f"Timezone STOP {stop_id} tidak didukung: "
                    f"{timezone_value}. Expected {TIMEZONE}."
                )

        # Use service duration from stop data as the primary value.
        service = int(
            math.ceil(float(stop["service_duration_min"]))
        )

        # If windows also supply service duration, verify consistency.
        if (
            window_service_col
            and pd.notna(window[window_service_col])
        ):
            window_service = int(
                math.ceil(float(window[window_service_col]))
            )

            if window_service != service:
                raise Phase14GError(
                    f"Service duration tidak konsisten untuk {stop_id}: "
                    f"delivery_stops={service} menit, "
                    f"time_windows={window_service} menit."
                )

        # Parse the earliest service start and latest service finish.
        earliest_ts = _parse_local_datetime(
            window[start_col],
            date_hint=session_date,
        )

        finish_ts = _parse_local_datetime(
            window[finish_col],
            date_hint=session_date,
        )

        # Support windows crossing midnight.
        if finish_ts <= earliest_ts:
            finish_ts += timedelta(days=1)

        midnight = pd.Timestamp(session_date).tz_localize(TIMEZONE)

        earliest_seconds = (
            earliest_ts - midnight
        ).total_seconds()

        finish_seconds = (
            finish_ts - midnight
        ).total_seconds()

        # Use conservative integer-minute rounding:
        # earliest service start rounds upward;
        # latest finish rounds downward.
        earliest_min = int(
            math.ceil(earliest_seconds / 60 - 1e-9)
        )

        finish_min = int(
            math.floor(finish_seconds / 60 + 1e-9)
        )

        # The Phase 14G dataset explicitly supplies the latest
        # permitted arrival/service-start time.
        if (
            latest_arrival_col
            and pd.notna(window[latest_arrival_col])
            and str(window[latest_arrival_col]).strip()
        ):
            latest_start_ts = _parse_local_datetime(
                window[latest_arrival_col],
                date_hint=session_date,
            )

            latest_start_seconds = (
                latest_start_ts - midnight
            ).total_seconds()

            latest_service_start_min = int(
                math.floor(latest_start_seconds / 60 + 1e-9)
            )

        else:
            # Backward-compatible fallback:
            # latest service start = latest finish - service duration.
            latest_service_start_min = finish_min - service

        # Validate that the complete service can finish inside the window.
        if latest_service_start_min < earliest_min:
            raise Phase14GError(
                f"Time window STOP {stop_id} tidak feasible: "
                "latest service start lebih awal daripada earliest start."
            )

        if latest_service_start_min + service > finish_min:
            raise Phase14GError(
                f"Time window STOP {stop_id} tidak konsisten: "
                "service duration membuat layanan melewati "
                "latest service finish."
            )

        output.append(
            {
                "stop_id": stop_id,
                "window_start_min": earliest_min,
                "window_end_min": finish_min,
                "latest_service_start_min": latest_service_start_min,
                "service_duration_min": service,
                "report_label": SIMULATION_LABEL,
            }
        )

    result = pd.DataFrame(output)

    if result["stop_id"].duplicated().any():
        raise Phase14GError(
            "Terdapat duplikasi stop_id pada hasil pemetaan time window."
        )

    return result


def load_phase14g_data(input_dir: Path) -> Phase14GData:
    input_dir = Path(input_dir)

    stops = _normalize_session_ids(
        _read_csv(input_dir / "delivery_stops.csv")
    )
    windows = _read_csv(input_dir / "time_windows.csv")
    availability = _read_csv(
        input_dir / "vehicle_shift_availability_template.csv"
    )

    sensitivity_path = input_dir / "phase14g_cost_sensitivity.csv"
    sensitivity = (
        _read_csv(sensitivity_path)
        if sensitivity_path.exists()
        else pd.DataFrame()
    )

    metadata_path = input_dir / "phase14g_metadata.json"
    metadata = (
        json.loads(metadata_path.read_text(encoding="utf-8"))
        if metadata_path.exists()
        else {}
    )

    required_stop_cols = (
        "stop_id",
        "session_id",
        "location_id",
        "weight_kg",
        "volume_m3",
        "service_duration_min",
    )
    for column in required_stop_cols:
        if column not in stops.columns:
            raise Phase14GError(
                f"Kolom {column!r} tidak ditemukan pada delivery_stops.csv."
            )

    required_availability_cols = (
        "session_id",
        "delivery_date",
        "vehicle_id",
        "vehicle_type",
        "capacity_kg",
        "capacity_m3",
        "base_location_id",
        "cost_per_km_idr",
        "shift_id",
        "shift_label",
        "fixed_cost_idr",
        "available_from",
        "available_until",
        "availability_confirmation",
        "report_label",
    )
    for column in required_availability_cols:
        if column not in availability.columns:
            raise Phase14GError(
                f"Kolom {column!r} tidak ditemukan pada "
                "vehicle_shift_availability_template.csv."
            )

    availability = availability.copy()
    availability["session_id"] = availability["session_id"].astype(str)
    availability["vehicle_id"] = availability["vehicle_id"].astype(str)
    availability["vehicle_type"] = availability["vehicle_type"].astype(str)

    if availability["availability_confirmation"].astype(str).ne(
        "SIMULATION_ASSUMPTION_APPROVED"
    ).any():
        raise Phase14GError(
            "Seluruh baris availability harus menggunakan status "
            "SIMULATION_ASSUMPTION_APPROVED."
        )

    if availability["report_label"].astype(str).ne(
        SIMULATION_LABEL
    ).any():
        raise Phase14GError(
            "Semua baris availability wajib berlabel SIMULATION ONLY."
        )

    if availability.duplicated(
        ["session_id", "vehicle_id", "shift_id"]
    ).any():
        raise Phase14GError(
            "Ditemukan kombinasi session_id + vehicle_id + shift_id duplikat."
        )

    # Setiap sesi harus memiliki empat kendaraan dan dua shift per kendaraan.
    for session_id, group in availability.groupby("session_id"):
        if group["vehicle_id"].nunique() != 4:
            raise Phase14GError(
                f"{session_id} tidak memiliki tepat empat kandidat kendaraan."
            )
        counts = group.groupby("vehicle_id")["shift_id"].nunique()
        if not counts.eq(2).all():
            raise Phase14GError(
                f"{session_id} harus memiliki dua shift untuk setiap kendaraan."
            )

    # Siapkan waktu availability dalam menit relatif ke tengah malam sesi.
    session_dates: dict[str, str] = {}

    for session_id, group in availability.groupby("session_id"):
        dates = group["delivery_date"].astype(str).unique()
        if len(dates) != 1:
            raise Phase14GError(
                f"{session_id} memiliki lebih dari satu delivery_date."
            )
        session_dates[str(session_id)] = str(pd.Timestamp(dates[0]).date())

    availability["start_min"] = 0
    availability["end_min"] = 0
    availability["start_timestamp"] = ""
    availability["end_timestamp"] = ""

    for index, row in availability.iterrows():
        session_date = session_dates[str(row["session_id"])]

        start_ts = _parse_local_datetime(
            row["available_from"], session_date
        )
        end_ts = _parse_local_datetime(
            row["available_until"], session_date
        )

        if end_ts <= start_ts:
            raise Phase14GError(
                f"Shift {row['shift_id']} mempunyai akhir sebelum atau sama "
                "dengan awal shift."
            )

        midnight = pd.Timestamp(session_date).tz_localize(TIMEZONE)
        availability.at[index, "start_min"] = int(
            round((start_ts - midnight).total_seconds() / 60)
        )
        availability.at[index, "end_min"] = int(
            round((end_ts - midnight).total_seconds() / 60)
        )
        availability.at[index, "start_timestamp"] = start_ts.isoformat()
        availability.at[index, "end_timestamp"] = end_ts.isoformat()

    # Kendaraan yang sama tidak boleh memiliki dua shift bertumpang tindih.
    for (session_id, vehicle_id), group in availability.groupby(
        ["session_id", "vehicle_id"]
    ):
        ordered = group.sort_values("start_min")
        previous_end = None

        for _, row in ordered.iterrows():
            if previous_end is not None and int(row["start_min"]) < previous_end:
                raise Phase14GError(
                    f"Shift bertabrakan untuk {session_id}/{vehicle_id}."
                )
            previous_end = int(row["end_min"])

    stops["session_id"] = stops["session_id"].astype(str)
    session_ids = set(availability["session_id"])
    unknown_sessions = set(stops["session_id"]) - session_ids

    if unknown_sessions:
        raise Phase14GError(
            f"Delivery stops memiliki session_id tanpa availability: "
            f"{sorted(unknown_sessions)}"
        )

    distance, duration, duration_by_type = _load_matrix(
        input_dir, availability
    )

    window_lookup = _build_window_lookup(
        stops, windows, session_dates
    )

    if len(window_lookup) != len(stops):
        raise Phase14GError(
            "Jumlah time window hasil pemetaan tidak sama dengan jumlah stop."
        )

    if len(set(window_lookup["stop_id"])) != len(window_lookup):
        raise Phase14GError(
            "Satu atau lebih stop mempunyai time window duplikat."
        )

    if "report_label" in stops.columns:
        labels = stops["report_label"].astype(str)
        if not labels.eq(SIMULATION_LABEL).all():
            raise Phase14GError(
                "Delivery stops harus berlabel SIMULATION ONLY."
            )

    return Phase14GData(
        stops=stops,
        windows=window_lookup,
        availability=availability,
        distance=distance,
        duration=duration,
        duration_by_type=duration_by_type,
        sensitivity=sensitivity,
        metadata=metadata,
    )


def _apply_cost_scenario(
    availability: pd.DataFrame,
    sensitivity: pd.DataFrame,
    scenario_id: str,
) -> pd.DataFrame:
    result = availability.copy()

    if scenario_id in ("baseline", "template"):
        return result

    if sensitivity.empty:
        raise Phase14GError(
            "phase14g_cost_sensitivity.csv tidak ditemukan."
        )

    required = {"scenario_id", "vehicle_id", "fixed_cost_idr"}
    if not required.issubset(sensitivity.columns):
        raise Phase14GError(
            "Kolom phase14g_cost_sensitivity.csv tidak lengkap."
        )

    selected = sensitivity[
        sensitivity["scenario_id"].astype(str) == scenario_id
    ]

    if selected.empty:
        raise Phase14GError(
            f"Skenario biaya {scenario_id!r} tidak ditemukan."
        )

    costs = {
        str(row["vehicle_id"]): float(row["fixed_cost_idr"])
        for _, row in selected.iterrows()
    }

    missing = set(result["vehicle_id"]) - set(costs)
    if missing:
        raise Phase14GError(
            f"Skenario biaya tidak memiliki fixed cost untuk: {sorted(missing)}"
        )

    result["fixed_cost_idr"] = result["vehicle_id"].map(costs)
    return result


def _solve_session(
    data: Phase14GData,
    session_id: str,
    availability: pd.DataFrame,
    time_limit_seconds: int,
    waiting_cost_per_min: int = 150,
) -> tuple[list[dict[str, Any]], list[dict[str, Any]], dict[str, Any]]:
    stops = (
        data.stops[data.stops["session_id"] == session_id]
        .copy()
        .sort_values("stop_id")
        .reset_index(drop=True)
    )
    shifts = (
        availability[availability["session_id"] == session_id]
        .copy()
        .sort_values(["start_min", "vehicle_id"])
        .reset_index(drop=True)
    )

    if stops.empty:
        raise Phase14GError(f"Tidak ada delivery stops untuk {session_id}.")

    origin_ids = shifts["base_location_id"].astype(str).unique()
    if len(origin_ids) != 1:
        raise Phase14GError(
            f"{session_id} harus menggunakan satu depot yang sama."
        )
    origin = str(origin_ids[0])

    node_locations = [origin] + stops["location_id"].astype(str).tolist()
    service_by_node = [0] + [
        int(math.ceil(float(value)))
        for value in stops["service_duration_min"]
    ]

    session_date = str(
        pd.Timestamp(shifts.iloc[0]["delivery_date"]).date()
    )
    window_by_stop = data.windows.set_index("stop_id")

    # Satu node OR-Tools untuk setiap delivery stop.
    number_of_vehicles = len(shifts)
    starts = [0] * number_of_vehicles
    ends = [0] * number_of_vehicles

    manager = pywrapcp.RoutingIndexManager(
        len(node_locations), number_of_vehicles, starts, ends
    )
    routing = pywrapcp.RoutingModel(manager)

    distance_callback_ids = []
    time_callback_ids = []

    for vehicle_index, vehicle in shifts.iterrows():
        vehicle_type = str(vehicle["vehicle_type"])
        rate = float(vehicle["cost_per_km_idr"])

        def distance_cost_callback(
            from_index: int,
            to_index: int,
            rate_per_km: float = rate,
        ) -> int:
            from_node = manager.IndexToNode(from_index)
            to_node = manager.IndexToNode(to_index)
            from_location = node_locations[from_node]
            to_location = node_locations[to_node]

            km = data.distance.get(
                (from_location, to_location),
                0.0 if from_location == to_location else None,
            )
            if km is None:
                raise Phase14GError(
                    f"Jarak OD hilang: {from_location} -> {to_location}"
                )
            return int(round(float(km) * rate_per_km))

        def time_callback(
            from_index: int,
            to_index: int,
            vtype: str = vehicle_type,
        ) -> int:
            from_node = manager.IndexToNode(from_index)
            to_node = manager.IndexToNode(to_index)
            from_location = node_locations[from_node]
            to_location = node_locations[to_node]

            drive = data.duration_by_type.get(
                (vtype, from_location, to_location)
            )
            if drive is None:
                drive = data.duration.get(
                    (from_location, to_location),
                    0 if from_location == to_location else None,
                )
            if drive is None:
                raise Phase14GError(
                    f"Durasi OD hilang untuk {vtype}: "
                    f"{from_location} -> {to_location}"
                )

            service = service_by_node[from_node]
            return int(service + drive)

        distance_callback_ids.append(
            routing.RegisterTransitCallback(distance_cost_callback)
        )
        time_callback_ids.append(
            routing.RegisterTransitCallback(time_callback)
        )

        routing.SetArcCostEvaluatorOfVehicle(
            distance_callback_ids[-1], vehicle_index
        )
        routing.SetFixedCostOfVehicle(
            int(round(float(vehicle["fixed_cost_idr"]))),
            vehicle_index,
        )

    # Hard constraint: kapasitas berat.
    def weight_demand(from_index: int) -> int:
        node = manager.IndexToNode(from_index)
        if node == 0:
            return 0
        return int(round(float(stops.iloc[node - 1]["weight_kg"]) * 1000))

    weight_callback_id = routing.RegisterUnaryTransitCallback(weight_demand)
    weight_capacities = [
        int(round(float(row["capacity_kg"]) * 1000))
        for _, row in shifts.iterrows()
    ]
    routing.AddDimensionWithVehicleCapacity(
        weight_callback_id,
        0,
        weight_capacities,
        True,
        "Weight",
    )

    # Hard constraint: kapasitas volume.
    def volume_demand(from_index: int) -> int:
        node = manager.IndexToNode(from_index)
        if node == 0:
            return 0
        return int(round(float(stops.iloc[node - 1]["volume_m3"]) * 1000))

    volume_callback_id = routing.RegisterUnaryTransitCallback(volume_demand)
    volume_capacities = [
        int(round(float(row["capacity_m3"]) * 1000))
        for _, row in shifts.iterrows()
    ]
    routing.AddDimensionWithVehicleCapacity(
        volume_callback_id,
        0,
        volume_capacities,
        True,
        "Volume",
    )

    # Time dimension memakai timestamp relatif terhadap tengah malam sesi.
    time_horizons = [
        max(1, int(row["end_min"]) + 1)
        for _, row in shifts.iterrows()
    ]
    routing.AddDimensionWithVehicleTransits(
        time_callback_ids,
        24 * 60 * 2,
        int(max(time_horizons)),
        False,
        "Time",
    )
    time_dimension = routing.GetDimensionOrDie("Time")

    if waiting_cost_per_min < 0:
        raise Phase14GError(
            "waiting_cost_per_min tidak boleh negatif."
        )

    for vehicle_index in range(number_of_vehicles):
        time_dimension.SetSlackCostCoefficientForVehicle(
            int(waiting_cost_per_min),
            vehicle_index,
        )

    # Setiap resource hanya boleh mulai dan selesai di dalam shift-nya.
    for vehicle_index, vehicle in shifts.iterrows():
        start_index = routing.Start(vehicle_index)
        end_index = routing.End(vehicle_index)

        time_dimension.CumulVar(start_index).SetRange(
            int(vehicle["start_min"]), int(vehicle["end_min"])
        )
        time_dimension.CumulVar(end_index).SetRange(
            int(vehicle["start_min"]), int(vehicle["end_min"])
        )

        routing.AddVariableMinimizedByFinalizer(
            time_dimension.CumulVar(end_index)
        )

    # Semua stop wajib diselesaikan. Service harus selesai sebelum akhir window.
    for node in range(1, len(node_locations)):
        stop_id = str(stops.iloc[node - 1]["stop_id"])
        window = window_by_stop.loc[stop_id]

        earliest = int(window["window_start_min"])
        latest = int(window["latest_service_start_min"])

        if latest < earliest:
            raise Phase14GError(
                f"Time window tidak feasible untuk stop {stop_id}."
            )

        index = manager.NodeToIndex(node)
        time_dimension.CumulVar(index).SetRange(earliest, latest)

        routing.AddVariableMinimizedByFinalizer(
            time_dimension.CumulVar(index)
        )

    search = pywrapcp.DefaultRoutingSearchParameters()
    search.first_solution_strategy = (
        routing_enums_pb2.FirstSolutionStrategy.PARALLEL_CHEAPEST_INSERTION
    )
    search.local_search_metaheuristic = (
        routing_enums_pb2.LocalSearchMetaheuristic.GUIDED_LOCAL_SEARCH
    )
    search.time_limit.seconds = max(1, int(time_limit_seconds))

    solution = routing.SolveWithParameters(search)

    if solution is None:
        summary = {
            "session_id": session_id,
            "status": "NO_SOLUTION_WITHIN_TIME_LIMIT_OR_INFEASIBLE",
            "feasible": False,
            "stops_total": len(stops),
            "stops_served": 0,
            "vehicles_used": 0,
            "vehicle_shifts_used": 0,
            "total_distance_km": 0.0,
            "distance_cost_idr": 0,
            "fixed_cost_idr": 0,
            "estimated_total_cost_idr": 0,
            "total_wait_min": 0,
            "waiting_cost_per_min": int(waiting_cost_per_min),
            "waiting_cost_idr": 0,
            "objective_cost_idr_equivalent": 0,
            "latest_vehicle_finish_time": "",
            "report_label": SIMULATION_LABEL,
        }
        return [], [], summary

    route_rows: list[dict[str, Any]] = []
    vehicle_rows: list[dict[str, Any]] = []

    for vehicle_index, vehicle in shifts.iterrows():
        index = routing.Start(vehicle_index)
        start_index = index

        if routing.IsEnd(solution.Value(routing.NextVar(index))):
            continue

        vehicle_id = str(vehicle["vehicle_id"])
        vehicle_type = str(vehicle["vehicle_type"])
        shift_id = str(vehicle["shift_id"])
        shift_label = str(vehicle["shift_label"])
        rate = float(vehicle["cost_per_km_idr"])

        start_min = int(solution.Value(time_dimension.CumulVar(start_index)))
        previous_departure = start_min
        previous_location = origin

        route_distance = 0.0
        route_distance_cost = 0
        route_wait = 0
        sequence = 0

        while not routing.IsEnd(index):
            next_index = solution.Value(routing.NextVar(index))
            next_node = manager.IndexToNode(next_index)

            next_location = node_locations[next_node]
            leg_distance = (
                0.0
                if previous_location == next_location
                else float(data.distance[(previous_location, next_location)])
            )
            if previous_location == next_location:
                leg_duration = 0
            else:
                duration_key = (
                    vehicle_type,
                    previous_location,
                    next_location,
                )
                leg_duration = data.duration_by_type.get(duration_key)

                if leg_duration is None:
                    leg_duration = data.duration.get(
                        (previous_location, next_location)
                    )

                if leg_duration is None:
                    raise Phase14GError(
                        f"Durasi perjalanan hilang: {previous_location} -> "
                        f"{next_location} ({vehicle_type})"
                    )

                leg_duration = int(leg_duration)

            route_distance += leg_distance
            route_distance_cost += int(round(leg_distance * rate))

            if routing.IsEnd(next_index):
                finish_min = int(
                    solution.Value(time_dimension.CumulVar(next_index))
                )
                break

            stop = stops.iloc[next_node - 1]
            stop_id = str(stop["stop_id"])
            service = int(math.ceil(float(stop["service_duration_min"])))

            raw_arrival = previous_departure + leg_duration
            service_start = int(
                solution.Value(time_dimension.CumulVar(next_index))
            )
            wait_min = max(0, service_start - raw_arrival)

            route_wait += wait_min
            sequence += 1

            route_rows.append(
                {
                    "session_id": session_id,
                    "batch_id": stop.get("batch_id", ""),
                    "shift_id": shift_id,
                    "shift_label": shift_label,
                    "vehicle_id": vehicle_id,
                    "vehicle_type": vehicle_type,
                    "stop_sequence": sequence,
                    "stop_id": stop_id,
                    "location_id": next_location,
                    "predicted_arrival_datetime": _minute_to_iso(
                        raw_arrival, session_date
                    ),
                    "planned_service_start_datetime": _minute_to_iso(
                        service_start, session_date
                    ),
                    "planned_service_end_datetime": _minute_to_iso(
                        service_start + service, session_date
                    ),
                    "waiting_for_window_min": wait_min,
                    "service_duration_min": service,
                    "report_label": SIMULATION_LABEL,
                }
            )

            previous_departure = service_start + service
            previous_location = next_location
            index = next_index

        fixed_cost = int(round(float(vehicle["fixed_cost_idr"])))
        vehicle_rows.append(
            {
                "session_id": session_id,
                "shift_id": shift_id,
                "shift_label": shift_label,
                "vehicle_id": vehicle_id,
                "vehicle_type": vehicle_type,
                "stops_served": sequence,
                "route_start_datetime": _minute_to_iso(
                    start_min, session_date
                ),
                "route_finish_datetime": _minute_to_iso(
                    finish_min, session_date
                ),
                "total_distance_km": round(route_distance, 3),
                "distance_cost_idr": route_distance_cost,
                "fixed_cost_idr": fixed_cost,
                "estimated_total_cost_idr": (
                    route_distance_cost + fixed_cost
                ),
                "total_wait_min": route_wait,
                "report_label": SIMULATION_LABEL,
            }
        )

    vehicle_summary = pd.DataFrame(vehicle_rows)

    if vehicle_summary.empty:
        raise Phase14GError(
            f"Solver menyatakan feasible tetapi tidak menggunakan kendaraan "
            f"untuk {session_id}."
        )

    total_distance = float(vehicle_summary["total_distance_km"].sum())
    distance_cost = int(vehicle_summary["distance_cost_idr"].sum())
    fixed_cost = int(vehicle_summary["fixed_cost_idr"].sum())
    total_wait = int(vehicle_summary["total_wait_min"].sum())
    waiting_cost_idr = int(total_wait * waiting_cost_per_min)
    objective_cost_idr_equivalent = (
        distance_cost + fixed_cost + waiting_cost_idr
    )

    summary = {
        "session_id": session_id,
        "status": "FEASIBLE",
        "feasible": True,
        "stops_total": len(stops),
        "stops_served": int(vehicle_summary["stops_served"].sum()),
        "vehicles_used": int(vehicle_summary["vehicle_id"].nunique()),
        "vehicle_shifts_used": len(vehicle_summary),
        "vehicle_ids_used": ";".join(
            sorted(vehicle_summary["vehicle_id"].astype(str).unique())
        ),
        "total_distance_km": round(total_distance, 3),
        "distance_cost_idr": distance_cost,
        "fixed_cost_idr": fixed_cost,
        "estimated_total_cost_idr": distance_cost + fixed_cost,
        "total_wait_min": total_wait,
        "waiting_cost_per_min": int(waiting_cost_per_min),
        "waiting_cost_idr": waiting_cost_idr,
        "objective_cost_idr_equivalent": objective_cost_idr_equivalent,
        "latest_vehicle_finish_time": vehicle_summary[
            "route_finish_datetime"
        ].max(),
        "report_label": SIMULATION_LABEL,
    }

    return route_rows, vehicle_rows, summary


def run_phase14g(
    project_dir: Path | str = Path("."),
    input_dir: Path | str | None = None,
    output_dir: Path | str | None = None,
    session_id: str | None = None,
    time_limit_seconds: int = 15,
    cost_scenario: str = "medium_100pct",
    waiting_cost_per_min: int = 150,
) -> dict[str, Any]:
    project_dir = Path(project_dir).resolve()
    input_dir = (
        Path(input_dir)
        if input_dir
        else project_dir / DEFAULT_INPUT_DIR
    )
    output_dir = (
        Path(output_dir)
        if output_dir
        else project_dir / DEFAULT_OUTPUT_DIR
    )

    if not input_dir.is_absolute():
        input_dir = project_dir / input_dir
    if not output_dir.is_absolute():
        output_dir = project_dir / output_dir

    data = load_phase14g_data(input_dir)

    availability = _apply_cost_scenario(
        data.availability,
        data.sensitivity,
        cost_scenario,
    )

    selected_sessions = sorted(data.stops["session_id"].unique())
    if session_id:
        if session_id not in selected_sessions:
            raise Phase14GError(
                f"Session {session_id!r} tidak ditemukan dalam delivery_stops."
            )
        selected_sessions = [session_id]

    all_routes = []
    all_vehicles = []
    all_summaries = []

    for current_session in selected_sessions:
        route_rows, vehicle_rows, summary = _solve_session(
            data=data,
            session_id=current_session,
            availability=availability,
            time_limit_seconds=time_limit_seconds,
            waiting_cost_per_min=waiting_cost_per_min,
        )
        all_routes.extend(route_rows)
        all_vehicles.extend(vehicle_rows)
        all_summaries.append(summary)

    route_plan = pd.DataFrame(all_routes)
    vehicle_summary = pd.DataFrame(all_vehicles)
    session_summary = pd.DataFrame(all_summaries)

    output_dir.mkdir(parents=True, exist_ok=True)

    route_plan.to_csv(
        output_dir / "phase14g_route_plan.csv",
        index=False,
        encoding="utf-8-sig",
    )
    vehicle_summary.to_csv(
        output_dir / "phase14g_vehicle_shift_summary.csv",
        index=False,
        encoding="utf-8-sig",
    )
    session_summary.to_csv(
        output_dir / "phase14g_session_summary.csv",
        index=False,
        encoding="utf-8-sig",
    )

    metadata = {
        "phase": "14G.2",
        "report_label": SIMULATION_LABEL,
        "input_dir": str(input_dir),
        "output_dir": str(output_dir),
        "cost_scenario": cost_scenario,
        "time_limit_seconds": int(time_limit_seconds),
        "waiting_cost_per_min": int(waiting_cost_per_min),
        "waiting_cost_idr": int(session_summary["waiting_cost_idr"].sum()),
        "objective_cost_idr_equivalent": int(
            session_summary["objective_cost_idr_equivalent"].sum()
        ),
        "sessions_requested": selected_sessions,
        "sessions_feasible": int(session_summary["feasible"].sum()),
        "sessions_total": len(session_summary),
        "stops_total": int(session_summary["stops_total"].sum()),
        "stops_served": int(session_summary["stops_served"].sum()),
        "optimizer": "Google OR-Tools RoutingModel",
        "objective": "vehicle-shift fixed cost + distance cost + waiting_cost_per_min * wait_min",
        "return_to_depot": True,
        "travel_time_source": "estimated synthetic OD matrix",
        "automatic_dispatch_enabled": False,
    }

    (output_dir / "phase14g_run_metadata.json").write_text(
        json.dumps(metadata, indent=2, ensure_ascii=False),
        encoding="utf-8",
    )

    feasible_sessions = int(session_summary["feasible"].sum())
    overall_status = (
        "PASS"
        if feasible_sessions == len(session_summary)
        else "PARTIAL_OR_INFEASIBLE"
    )

    report_lines = [
        "# Phase 14G.2 — Multi-Shift VRPTW",
        "",
        f"**Status: {overall_status}**",
        "",
        f"**{SIMULATION_LABEL} — not company operational data.**",
        "",
        f"- Cost scenario: `{cost_scenario}`",
        f"- Sessions solved: {len(session_summary)}",
        f"- Feasible sessions: {feasible_sessions}",
        f"- Stops: {int(session_summary['stops_total'].sum())}",
        f"- Stops served: {int(session_summary['stops_served'].sum())}",
        "",
        "## Session summary",
        "",
        session_summary.to_markdown(index=False),
        "",
        "## Modeling rules",
        "",
        "- Every delivery stop is mandatory.",
        "- Each vehicle-shift row is modeled as a separate OR-Tools resource.",
        "- The same physical vehicle may be used in both shifts only because "
        "its configured intervals do not overlap.",
        "- Weight and volume capacities are hard constraints.",
        "- Service must finish before the end of each receiving time window.",
        "- Each route returns to its configured base location.",
        "- Fixed shift cost is charged only when that vehicle-shift is used.",
        "- Waiting time is reported but is not currently part of the objective.",
        "",
        "## Limitations",
        "",
        "- All records and costs are simulation assumptions.",
        "- Estimated OD distances and durations are not verified road routing data.",
        "- The model is a static VRPTW and does not model live traffic changes.",
        "- A feasible solution is not evidence of real-world performance.",
        "- Results are advisory and do not enable automatic dispatch.",
        "",
    ]

    report_path = output_dir / "phase14g_optimization_report.md"
    report_path.write_text("\n".join(report_lines), encoding="utf-8")

    return {
        "status": overall_status,
        "session_summary": session_summary,
        "vehicle_summary": vehicle_summary,
        "route_plan": route_plan,
        "output_dir": output_dir,
        "report_path": report_path,
        "metadata": metadata,
    }