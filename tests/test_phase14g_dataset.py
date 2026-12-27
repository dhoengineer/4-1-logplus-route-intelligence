from pathlib import Path
import pandas as pd
import pytest

from src.phase14g_dataset import (
    build_phase14g_dataset, haversine_km, session_id_from_batch,
    validate_phase14g_dataset,
)


def make_source(path: Path):
    rows = [
        {
            "batch_id":"BAT-BKS-001","delivery_date":"2026-12-15","day_of_week":"Selasa",
            "leg_seq":"1","stop_id":"STOP-101","vehicle_id":"VEH003","vehicle_type":"Light Truck Box",
            "vehicle_capacity_kg":"1500","vehicle_capacity_m3":"8.0","planned_departure_batch":"06:30",
            "origin_location_id":"LOC001","origin_name":"Depot","origin_lat":"-6.256","origin_lon":"106.9905",
            "dest_location_id":"LOC002","dest_name":"Mall One","dest_lat":"-6.2261","dest_lon":"107.001",
            "weight_kg":"230","volume_m3":"1.55","deadline_type":"morning_hard_window",
            "deadline_date":"2026-12-15","window_start":"07:00","window_end":"09:30",
            "unloading_time_min":"35","actual_departure_time":"06:35","actual_arrival_time":"06:59",
            "actual_distance_km":"5.4","actual_drive_duration_min":"24","data_source":"bekasi_pilot_simulation",
        },
        {
            "batch_id":"BAT-BKS-001","delivery_date":"2026-12-15","day_of_week":"Selasa",
            "leg_seq":"2","stop_id":"RETURN-01","vehicle_id":"VEH003","vehicle_type":"Light Truck Box",
            "vehicle_capacity_kg":"1500","vehicle_capacity_m3":"8.0","planned_departure_batch":"06:30",
            "origin_location_id":"LOC002","origin_name":"Mall One","origin_lat":"-6.2261","origin_lon":"107.001",
            "dest_location_id":"LOC001","dest_name":"Depot","dest_lat":"-6.256","dest_lon":"106.9905",
            "weight_kg":"0","volume_m3":"0.0","deadline_type":"depot_return",
            "deadline_date":"2026-12-15","window_start":"","window_end":"",
            "unloading_time_min":"0","actual_departure_time":"09:00","actual_arrival_time":"09:24",
            "actual_distance_km":"5.5","actual_drive_duration_min":"24","data_source":"bekasi_pilot_simulation",
        },
    ]
    pd.DataFrame(rows).to_csv(path, index=False)


def test_session_id_mapping():
    assert session_id_from_batch("BAT-BKS-001") == "SHD-BKS-001"


def test_haversine_same_point_zero():
    assert haversine_km(-6.2, 106.9, -6.2, 106.9) == 0


def test_builder_creates_all_pairs_for_two_locations(tmp_path):
    source, out = tmp_path / "pilot.csv", tmp_path / "out"
    make_source(source)
    result = build_phase14g_dataset(source, out)
    matrix = pd.read_csv(out / "travel_matrix_estimated.csv")
    stops = pd.read_csv(out / "delivery_stops.csv")
    windows = pd.read_csv(out / "time_windows.csv")
    assert result["location_count"] == 2
    assert len(matrix) == 2
    assert len(stops) == 1
    assert windows.iloc[0]["deadline_type"] == "time_window"
    assert result["matrix_complete"] is True


def test_return_legs_are_not_delivery_stops(tmp_path):
    source, out = tmp_path / "pilot.csv", tmp_path / "out"
    make_source(source)
    build_phase14g_dataset(source, out)
    assert pd.read_csv(out / "delivery_stops.csv").stop_id.tolist() == ["STOP-101"]


def test_date_only_deadline_uses_full_day(tmp_path):
    source, out = tmp_path / "pilot.csv", tmp_path / "out"
    make_source(source)
    frame = pd.read_csv(source, dtype=str, keep_default_na=False)
    frame.loc[0, "deadline_type"] = "date_only"
    frame.loc[0, "window_start"] = ""
    frame.loc[0, "window_end"] = ""
    frame.to_csv(source, index=False)
    build_phase14g_dataset(source, out)
    windows = pd.read_csv(out / "time_windows.csv")
    assert "00:00:00" in windows.iloc[0]["earliest_service_start_datetime"]
    assert "23:59:59" in windows.iloc[0]["latest_service_finish_datetime"]


def test_validator_blocks_until_vehicle_availability_filled(tmp_path):
    source, out = tmp_path / "pilot.csv", tmp_path / "out"
    make_source(source)
    build_phase14g_dataset(source, out)
    result = validate_phase14g_dataset(out)
    assert result["status"] == "DATASET_PASS_PROFILE_REVIEW_REQUIRED"
    assert result["optimizer_ready"] is False
    assert result["unresolved_availability_rows"] >= 1


def test_builder_refuses_to_overwrite_nonempty_output(tmp_path):
    source, out = tmp_path / "pilot.csv", tmp_path / "out"
    make_source(source)
    out.mkdir()
    (out / "keep.txt").write_text("keep")
    with pytest.raises(FileExistsError):
        build_phase14g_dataset(source, out)
