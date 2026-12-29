from __future__ import annotations

import shutil
from pathlib import Path

import pandas as pd
import pytest

from app.services import optimizer_adapter as adapter


@pytest.fixture()
def workspace(tmp_path: Path) -> Path:
    target = tmp_path / "phase14g_inputs"
    shutil.copytree(adapter.INPUT_ROOT, target)
    return target


def test_session_catalog_and_detail_are_loaded_from_phase14g_inputs():
    sessions = adapter.get_sessions()
    assert len(sessions) == 6
    assert [item["session_id"] for item in sessions] == [
        "SHD-BKS-001", "SHD-BKS-002", "SHD-BKS-003",
        "SHD-BKS-004", "SHD-BKS-005", "SHD-BKS-006",
    ]
    detail = adapter.get_session("SHD-BKS-006")
    assert len(detail["stops"]) == 4
    assert len(detail["vehicles"]) == 4
    assert len(detail["locations"]) == 14
    stop_602 = next(row for row in detail["stops"] if row["stop_id"] == "STOP-602")
    assert stop_602["latest_service_finish_datetime"] == "2026-12-21T09:00:00"
    assert stop_602["latest_arrival_before_service_datetime"] == "2026-12-21T08:35:00"


def test_stop_edits_replace_only_the_selected_session(workspace: Path):
    before_other = pd.read_csv(workspace / "delivery_stops.csv", dtype=str)
    before_other = before_other[before_other.session_id != "SHD-BKS-006"].reset_index(drop=True)
    items = adapter.get_session("SHD-BKS-006")["stops"]
    items[0]["weight_kg"] = 123.5
    adapter._write_stop_edits(workspace, "SHD-BKS-006", items)
    after = pd.read_csv(workspace / "delivery_stops.csv", dtype=str)
    after_other = after[after.session_id != "SHD-BKS-006"].reset_index(drop=True)
    pd.testing.assert_frame_equal(before_other, after_other)
    updated = after[(after.session_id == "SHD-BKS-006") & (after.stop_id == "STOP-601")].iloc[0]
    assert float(updated.weight_kg) == 123.5


def test_new_stop_uses_an_existing_location_and_writes_consistent_window(workspace: Path):
    items = adapter.get_session("SHD-BKS-006")["stops"]
    items.append({
        "stop_id": "STOP-NEW-001", "location_id": "LOC002", "weight_kg": 50,
        "volume_m3": 0.25, "service_duration_min": 20, "deadline_type": "time_window",
        "service_date": "2026-12-21", "earliest_service_start_datetime": "2026-12-21T12:00:00",
        "latest_service_finish_datetime": "2026-12-21T13:00:00",
    })
    adapter._write_stop_edits(workspace, "SHD-BKS-006", items)
    stops = pd.read_csv(workspace / "delivery_stops.csv", dtype=str)
    windows = pd.read_csv(workspace / "time_windows.csv", dtype=str)
    new_stop = stops[stops.stop_id == "STOP-NEW-001"].iloc[0]
    new_window = windows[windows.stop_id == "STOP-NEW-001"].iloc[0]
    assert new_stop.location_id == "LOC002"
    assert new_window.latest_arrival_before_service_datetime == "2026-12-21T12:40:00"
    assert new_window.service_duration_min == "20"


def test_stress_transforms_only_apply_to_requested_session_and_preserve_date_only(workspace: Path):
    windows_before = pd.read_csv(workspace / "time_windows.csv", dtype=str, keep_default_na=False)
    date_only_before = windows_before[(windows_before.session_id == "SHD-BKS-006") & (windows_before.deadline_type == "date_only")].copy()
    adapter._apply_stress(
        workspace, "SHD-BKS-006", travel_multiplier=1.10, capacity_percent=80,
        deadline_reduction_min=15, enabled_vehicle_ids=["VEH001", "VEH002", "VEH003", "VEH004"],
    )
    matrix = pd.read_csv(workspace / "travel_matrix_estimated.csv")
    assert matrix.iloc[0].duration_min >= 1
    availability = pd.read_csv(workspace / "vehicle_shift_availability_template.csv", dtype=str)
    target = availability[availability.session_id == "SHD-BKS-006"]
    by_vehicle = target.groupby("vehicle_id").capacity_kg.first().astype(float).to_dict()
    assert by_vehicle["VEH001"] == 640.0
    assert by_vehicle["VEH004"] == 2800.0
    windows_after = pd.read_csv(workspace / "time_windows.csv", dtype=str, keep_default_na=False)
    date_only_after = windows_after[(windows_after.session_id == "SHD-BKS-006") & (windows_after.deadline_type == "date_only")].copy()
    pd.testing.assert_frame_equal(date_only_before.reset_index(drop=True), date_only_after.reset_index(drop=True))
    stop_602_before = windows_before[windows_before.stop_id == "STOP-602"].iloc[0]
    stop_602_after = windows_after[windows_after.stop_id == "STOP-602"].iloc[0]
    assert stop_602_after.latest_service_finish_datetime == "2026-12-21T08:55:00"
    assert stop_602_after.latest_arrival_before_service_datetime == "2026-12-21T08:30:00"
    assert stop_602_before.latest_service_finish_datetime == "2026-12-21T09:00:00"


def test_disabled_vehicle_is_zero_capacity_proxy_and_retains_all_candidates(workspace: Path):
    adapter._apply_stress(
        workspace, "SHD-BKS-001", travel_multiplier=1.0, capacity_percent=100,
        deadline_reduction_min=0, enabled_vehicle_ids=["VEH002", "VEH003", "VEH004"],
    )
    availability = pd.read_csv(workspace / "vehicle_shift_availability_template.csv", dtype=str)
    session = availability[availability.session_id == "SHD-BKS-001"]
    assert session.vehicle_id.nunique() == 4
    disabled = session[session.vehicle_id == "VEH001"]
    assert len(disabled) == 2
    assert set(disabled.capacity_kg.astype(float)) == {0.0}
    assert set(disabled.capacity_m3.astype(float)) == {0.0}
    assert set(disabled.availability_confirmation) == {"SIMULATION_ASSUMPTION_APPROVED"}


def test_response_formatter_adds_deadline_slack_and_capacity_utilization(workspace: Path):
    route = pd.DataFrame([{
        "session_id": "SHD-BKS-006", "batch_id": "BAT-BKS-006", "shift_id": "SHD-BKS-006-PAGI",
        "shift_label": "Shift Pagi", "vehicle_id": "VEH001", "vehicle_type": "Blind Van",
        "stop_sequence": 1, "stop_id": "STOP-602", "location_id": "LOC008",
        "predicted_arrival_datetime": "2026-12-21T08:30:00+07:00",
        "planned_service_start_datetime": "2026-12-21T08:30:00+07:00",
        "planned_service_end_datetime": "2026-12-21T08:55:00+07:00", "waiting_for_window_min": 0,
        "service_duration_min": 25, "report_label": "SIMULATION ONLY",
    }])
    vehicle = pd.DataFrame([{
        "session_id": "SHD-BKS-006", "shift_id": "SHD-BKS-006-PAGI", "shift_label": "Shift Pagi",
        "vehicle_id": "VEH001", "vehicle_type": "Blind Van", "stops_served": 1,
        "route_start_datetime": "2026-12-21T08:17:00+07:00", "route_finish_datetime": "2026-12-21T09:00:00+07:00",
        "total_distance_km": 5.0, "distance_cost_idr": 16000, "fixed_cost_idr": 75000,
        "estimated_total_cost_idr": 91000, "total_wait_min": 0,
    }])
    summary = pd.DataFrame([{
        "session_id": "SHD-BKS-006", "status": "FEASIBLE", "feasible": True,
        "stops_total": 4, "stops_served": 4, "vehicles_used": 1, "vehicle_shifts_used": 1,
        "total_distance_km": 5.0, "distance_cost_idr": 16000, "fixed_cost_idr": 75000,
        "estimated_total_cost_idr": 91000, "total_wait_min": 0, "waiting_cost_idr": 0,
    }])
    fake_result = {"route_plan": route, "vehicle_summary": vehicle, "session_summary": summary}
    result = adapter._build_response("0123456789ab", fake_result, workspace, "SHD-BKS-006")
    assert result["status"] == "FEASIBLE"
    assert result["route_plan"][0]["deadline_slack_min"] == 5
    assert result["capacity_utilization"][0]["used_kg"] == 145
    assert result["routes"][0]["points"][0]["kind"] == "depot"
    assert result["routes"][0]["points"][-1]["kind"] == "depot"


def test_validator_blocked_label_is_non_blocking_when_optimizer_ready(workspace: Path):
    warnings = adapter._check_validation_report(workspace)
    assert len(warnings) == 1
    assert "BLOCKED" in warnings[0]
    assert "optimizer_ready=true" in warnings[0]


def test_validator_not_ready_blocks_optimization(workspace: Path):
    import json

    report_path = workspace / "phase14g_validation_report.json"
    report = json.loads(report_path.read_text(encoding="utf-8"))
    report["optimizer_ready"] = False
    report_path.write_text(json.dumps(report), encoding="utf-8")

    with pytest.raises(adapter.DashboardInputError, match="optimizer_ready bukan true"):
        adapter._check_validation_report(workspace)
