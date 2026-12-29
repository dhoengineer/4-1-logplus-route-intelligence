from fastapi.testclient import TestClient

from app.web_api import app

client = TestClient(app)


def test_health_and_session_endpoints():
    health = client.get("/api/health")
    assert health.status_code == 200
    assert health.json()["dataset_available"] is True

    sessions = client.get("/api/sessions")
    assert sessions.status_code == 200
    assert len(sessions.json()["items"]) == 6

    detail = client.get("/api/sessions/SHD-BKS-006")
    assert detail.status_code == 200
    assert len(detail.json()["stops"]) == 4
    assert len(detail.json()["vehicles"]) == 4


def test_dashboard_static_and_stop_template():
    root = client.get("/")
    assert root.status_code == 200
    assert "Run Optimization" in root.text

    template = client.get("/api/sessions/SHD-BKS-006/stops/template.csv")
    assert template.status_code == 200
    assert template.text.startswith("stop_id,location_id")
    assert "STOP-602" in template.text


def test_csv_upload_validation():
    valid_csv = (
        "stop_id,location_id,weight_kg,volume_m3,service_duration_min,deadline_type,"
        "service_date,earliest_service_start_datetime,latest_service_finish_datetime\n"
        "STOP-602,LOC008,145,0.85,25,time_window,2026-12-21,"
        "2026-12-21T08:30:00,2026-12-21T09:00:00\n"
    )
    response = client.post(
        "/api/sessions/SHD-BKS-006/stops/upload",
        files={"file": ("stops.csv", valid_csv, "text/csv")},
    )
    assert response.status_code == 200
    assert response.json()["rows"] == 1
    assert response.json()["stops"][0]["stop_id"] == "STOP-602"

    invalid_csv = "stop_id,location_id,weight_kg,volume_m3,service_duration_min,deadline_type\nS1,UNKNOWN,1,1,10,date_only\n"
    invalid = client.post(
        "/api/sessions/SHD-BKS-006/stops/upload",
        files={"file": ("stops.csv", invalid_csv, "text/csv")},
    )
    assert invalid.status_code == 422
    assert invalid.json()["detail"]["type"] == "csv_validation"
