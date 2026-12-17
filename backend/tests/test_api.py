"""End-to-end API and business-rule tests for Phase 2 backend."""

from __future__ import annotations

import os
from datetime import datetime, timedelta, timezone

import pytest
from fastapi.testclient import TestClient

# Configure isolated test DB before importing app modules
TEST_DB_PATH = "test_nectar_api.db"
os.environ["DATABASE_URL"] = f"sqlite:///./{TEST_DB_PATH}"
os.environ["GROQ_API_KEY"] = ""

from backend.app.core.database import Base, engine  # noqa: E402
from backend.app.main import app  # noqa: E402
from backend.app.services import llm as llm_service  # noqa: E402


@pytest.fixture(scope="module")
def client():
    if os.path.exists(TEST_DB_PATH):
        os.remove(TEST_DB_PATH)

    Base.metadata.create_all(bind=engine)
    with TestClient(app) as c:
        yield c

    engine.dispose()
    if os.path.exists(TEST_DB_PATH):
        os.remove(TEST_DB_PATH)


def _auth_header(client: TestClient, email: str, password: str) -> dict[str, str]:
    resp = client.post("/api/auth/login", json={"email": email, "password": password})
    assert resp.status_code == 200, resp.text
    token = resp.json()["access_token"]
    return {"Authorization": f"Bearer {token}"}


def test_health_and_seeded_dashboard(client: TestClient):
    assert client.get("/health").status_code == 200
    mgr_headers = _auth_header(client, "manager@nectar.io", "Manager@123")
    dash = client.get("/api/dashboard/summary", headers=mgr_headers)
    assert dash.status_code == 200
    data = dash.json()
    assert data["total_assets"] >= 9
    assert data["health_bands"]["Good"] >= 1
    assert data["health_bands"]["Watch"] >= 1
    assert data["health_bands"]["Critical"] >= 1
    assert data["delayed_assets"] >= 1
    assert data["llm_mode"] == "fallback"
    assert data["model_metrics"] is not None


def test_signup_and_rbac_enforcement(client: TestClient):
    signup = client.post(
        "/api/auth/signup",
        json={"email": "newtech@nectar.io", "password": "Password123", "full_name": "New Tech"},
    )
    assert signup.status_code == 201
    tech_token = signup.json()["access_token"]
    assert signup.json()["user"]["role"] == "technician"

    # Technician cannot create assets (403)
    forbidden = client.post(
        "/api/assets",
        headers={"Authorization": f"Bearer {tech_token}"},
        json={
            "id": "CH-99",
            "name": "Blocked Chiller",
            "asset_type": "chiller",
            "location": "Roof",
            "make": "MakeA",
            "model": "WC-350",
        },
    )
    assert forbidden.status_code == 403


def test_edge_case_invalid_negative_reading_quarantined(client: TestClient):
    mgr_headers = _auth_header(client, "manager@nectar.io", "Manager@123")
    resp = client.post(
        "/api/readings",
        headers=mgr_headers,
        json={
            "asset_id": "CH-01",
            "metrics": {
                "ambient_temp_c": 29.0,
                "load_pct": 70.0,
                "chw_supply_temp_c": -12.5,
                "chw_return_temp_c": 10.5,
                "cw_in_temp_c": 28.0,
                "cw_out_temp_c": 32.0,
                "cw_flow_m3h": -200.0,
                "evap_pressure_bar": 3.4,
                "cond_pressure_bar": 8.2,
                "evap_approach_c": 2.0,
                "cond_approach_c": 1.5,
                "superheat_c": 5.0,
                "oil_temp_c": 53.0,
                "vibration_mm_s": 2.0,
                "power_kw": 130.0,
            },
        },
    )
    assert resp.status_code == 201
    body = resp.json()
    assert body["data_issue"] == "invalid"
    assert body["scored"] is False
    assert body["prediction"] is None
    assert len(body["validation_notes"]) >= 2


def test_edge_case_new_asset_cold_start_and_missing_sensors(client: TestClient):
    mgr_headers = _auth_header(client, "manager@nectar.io", "Manager@123")

    # Create brand new pump with zero history
    create_resp = client.post(
        "/api/assets",
        headers=mgr_headers,
        json={
            "id": "PU-99",
            "name": "New Booster Pump",
            "asset_type": "pump",
            "location": "Block D basement",
            "make": "MakeC",
            "model": "CP-120",
            "capacity": "120 m3/h",
        },
    )
    assert create_resp.status_code == 201
    created = create_resp.json()
    assert created["health_band"] == "No Data"
    assert created["telemetry_status"] == "no_data"

    # Send first reading with missing vibration_mm_s and bearing_temp_c
    ingest_resp = client.post(
        "/api/readings",
        headers=mgr_headers,
        json={
            "asset_id": "PU-99",
            "metrics": {
                "ambient_temp_c": 28.0,
                "load_pct": 65.0,
                "suction_pressure_bar": 1.65,
                "discharge_pressure_bar": 6.2,
                "flow_m3h": 106.0,
                "motor_current_a": 28.0,
                "power_kw": 17.0,
                "vibration_mm_s": None,
                "bearing_temp_c": None,
                "seal_leak_ml_h": 2.5,
            },
        },
    )
    assert ingest_resp.status_code == 201
    body = ingest_resp.json()
    assert body["data_issue"] == "missing"
    assert body["scored"] is True
    assert body["prediction"]["health_score"] > 70


def test_edge_case_repeated_alerts_grouped_and_wo_closure_feeds_history(client: TestClient):
    mgr_headers = _auth_header(client, "manager@nectar.io", "Manager@123")
    tech_headers = _auth_header(client, "tech2@nectar.io", "Tech@123")

    # Create new pump PU-98 and send two consecutive critical bearing_wear readings
    client.post(
        "/api/assets",
        headers=mgr_headers,
        json={
            "id": "PU-98",
            "name": "Test Critical Pump",
            "asset_type": "pump",
            "location": "Block E",
            "make": "MakeC",
            "model": "CP-120",
        },
    )

    critical_metrics = {
        "ambient_temp_c": 31.0,
        "load_pct": 80.0,
        "suction_pressure_bar": 1.6,
        "discharge_pressure_bar": 5.9,
        "flow_m3h": 98.0,
        "motor_current_a": 32.0,
        "power_kw": 20.0,
        "vibration_mm_s": 9.1,
        "bearing_temp_c": 81.5,
        "seal_leak_ml_h": 3.0,
    }
    r1 = client.post("/api/readings", headers=mgr_headers, json={"asset_id": "PU-98", "metrics": critical_metrics})
    assert r1.status_code == 201
    # First reading < 40 stays Watch while verifying consecutive readings (1/3)
    assert r1.json()["prediction"]["health_band"] == "Watch"
    assert "Action required:" not in r1.json()["prediction"]["recommendation"]
    assert r1.json()["alert_action"] == "created"
    alert_id = r1.json()["alert_id"]
    wo_id = r1.json()["work_order_id"]
    assert wo_id is not None

    r2 = client.post(
        "/api/readings",
        headers=mgr_headers,
        json={
            "asset_id": "PU-98",
            "timestamp": (datetime.now(timezone.utc) + timedelta(minutes=5)).isoformat(),
            "metrics": critical_metrics,
        },
    )
    assert r2.status_code == 201
    assert r2.json()["prediction"]["health_band"] == "Watch"
    assert r2.json()["alert_action"] == "grouped"
    assert r2.json()["alert_id"] == alert_id
    assert r2.json()["work_order_id"] is None  # no duplicate work order created

    # Third consecutive reading < 40 confirms Critical and escalates the grouped alert
    r3 = client.post(
        "/api/readings",
        headers=mgr_headers,
        json={
            "asset_id": "PU-98",
            "timestamp": (datetime.now(timezone.utc) + timedelta(minutes=10)).isoformat(),
            "metrics": critical_metrics,
        },
    )
    assert r3.status_code == 201
    assert r3.json()["prediction"]["health_band"] == "Critical"
    assert "Action required:" in r3.json()["prediction"]["recommendation"]
    assert r3.json()["alert_action"] == "escalated"

    # Critical latching: even if a healthy reading arrives before repair, asset remains Critical
    healthy_metrics = {
        "ambient_temp_c": 27.0,
        "load_pct": 60.0,
        "suction_pressure_bar": 1.66,
        "discharge_pressure_bar": 6.22,
        "flow_m3h": 106.5,
        "motor_current_a": 28.0,
        "power_kw": 17.0,
        "vibration_mm_s": 2.2,
        "bearing_temp_c": 52.0,
        "seal_leak_ml_h": 2.0,
    }
    latched = client.post(
        "/api/readings",
        headers=mgr_headers,
        json={
            "asset_id": "PU-98",
            "timestamp": (datetime.now(timezone.utc) + timedelta(minutes=15)).isoformat(),
            "metrics": healthy_metrics,
        },
    )
    assert latched.status_code == 201
    assert latched.json()["prediction"]["health_band"] == "Critical"

    alerts = client.get("/api/alerts?asset_id=PU-98", headers=mgr_headers).json()
    assert len(alerts) == 1
    assert alerts[0]["occurrence_count"] == 4
    assert alerts[0]["severity"] == "critical"

    # Assign work order to tech2 and close it -> must feed into maintenance_history, resolve alert, and notify manager
    techs = client.get("/api/auth/technicians", headers=mgr_headers).json()
    tech2_id = next(t["id"] for t in techs if t["email"] == "tech2@nectar.io")
    assign_resp = client.patch(
        f"/api/work-orders/{wo_id}/assign",
        headers=mgr_headers,
        json={"assigned_to_id": tech2_id},
    )
    assert assign_resp.status_code == 200
    assert assign_resp.json()["status"] == "in_progress"

    # Closing without work_done must fail validation (400)
    bad_close = client.patch(
        f"/api/work-orders/{wo_id}/status",
        headers=tech_headers,
        json={"status": "closed", "work_done": ""},
    )
    assert bad_close.status_code == 400

    good_close = client.patch(
        f"/api/work-orders/{wo_id}/status",
        headers=tech_headers,
        json={"status": "closed", "work_done": "Replaced worn bearing and laser-aligned shaft"},
    )
    assert good_close.status_code == 200
    assert good_close.json()["status"] == "closed"
    assert good_close.json()["manager_acknowledged"] is False

    # Manager acknowledges completion notification
    ack_resp = client.patch(f"/api/work-orders/{wo_id}/acknowledge-completion", headers=mgr_headers)
    assert ack_resp.status_code == 200
    assert ack_resp.json()["manager_acknowledged"] is True

    detail = client.get("/api/assets/PU-98", headers=mgr_headers).json()
    assert len(detail["maintenance_history"]) == 1
    assert "Replaced worn bearing" in detail["maintenance_history"][0]["action"]
    assert detail["alerts"][0]["status"] == "resolved"
    # Immediately after closing work order, asset transitions Critical -> Watch (post-repair stabilization), not Good or Urgent
    assert detail["asset"]["health_band"] == "Watch"
    assert detail["latest_prediction"]["predicted_fault"] == "post_repair_monitoring"
    assert "Action required:" not in detail["latest_prediction"]["recommendation"]

    # Next healthy reading transitions Watch -> Good cleanly
    recovered = client.post(
        "/api/readings",
        headers=mgr_headers,
        json={
            "asset_id": "PU-98",
            "timestamp": (datetime.now(timezone.utc) + timedelta(minutes=20)).isoformat(),
            "metrics": healthy_metrics,
        },
    )
    assert recovered.status_code == 201
    assert recovered.json()["prediction"]["health_band"] == "Good"


def test_csv_upload_handles_mixed_valid_missing_invalid(client: TestClient):
    mgr_headers = _auth_header(client, "manager@nectar.io", "Manager@123")
    csv_body = (
        "timestamp,asset_id,ambient_temp_c,load_pct,supply_air_temp_c,return_air_temp_c,airflow_m3h,filter_dp_pa,chw_valve_pct,fan_power_kw,vibration_mm_s,bearing_temp_c\n"
        "2026-12-16 10:00:00,AH-01,27.0,55.0,12.5,23.5,16500,110,50,6.5,1.8,44.0\n"
        "2026-12-16 11:00:00,AH-01,27.5,58.0,,23.6,16700,112,52,6.7,,44.5\n"
        "2026-12-16 12:00:00,AH-01,27.5,58.0,12.5,23.6,16700,112,52,-15.0,1.9,44.5\n"
    )
    resp = client.post(
        "/api/readings/upload",
        headers=mgr_headers,
        files={"file": ("ahu_sample.csv", csv_body.encode("utf-8"), "text/csv")},
    )
    assert resp.status_code == 201
    summary = resp.json()
    assert summary["total_rows"] == 3
    assert summary["clean"] == 1
    assert summary["missing_imputed"] == 1
    assert summary["invalid_quarantined"] == 1


def test_groq_llm_mode_when_key_configured(monkeypatch):
    monkeypatch.setenv("GROQ_API_KEY", "fake-groq-test-key")
    from backend.app.core.config import get_settings

    get_settings.cache_clear()
    monkeypatch.setattr(llm_service, "_call_groq", lambda **kwargs: "Inspect bearing housing and lubricate immediately.")
    text, source = llm_service.generate_recommendation(
        asset_id="PU-01",
        asset_type="pump",
        health_score=32.0,
        health_band="Critical",
        rul_hours=48,
        predicted_fault="bearing_wear",
        explanation=[{"summary": "Vibration high"}],
    )
    assert source == "groq"
    assert "Inspect bearing housing" in text
    get_settings.cache_clear()


def test_transient_watch_recovers_to_good_auto_resolves_alert(client: TestClient):
    mgr_headers = _auth_header(client, "manager@nectar.io", "Manager@123")
    client.post(
        "/api/assets",
        headers=mgr_headers,
        json={
            "id": "PU-97",
            "name": "Transient Load Pump",
            "asset_type": "pump",
            "location": "Block F",
            "make": "MakeC",
            "model": "CP-120",
        },
    )
    watch_metrics = {
        "ambient_temp_c": 32.0,
        "load_pct": 85.0,
        "suction_pressure_bar": 1.62,
        "discharge_pressure_bar": 6.0,
        "flow_m3h": 100.0,
        "motor_current_a": 30.8,
        "power_kw": 19.0,
        "vibration_mm_s": 6.2,
        "bearing_temp_c": 69.0,
        "seal_leak_ml_h": 3.0,
    }
    w_resp = client.post("/api/readings", headers=mgr_headers, json={"asset_id": "PU-97", "metrics": watch_metrics})
    assert w_resp.status_code == 201
    assert w_resp.json()["prediction"]["health_band"] == "Watch"
    assert w_resp.json()["alert_action"] == "created"

    healthy_metrics = {
        "ambient_temp_c": 27.0,
        "load_pct": 60.0,
        "suction_pressure_bar": 1.66,
        "discharge_pressure_bar": 6.22,
        "flow_m3h": 106.5,
        "motor_current_a": 28.0,
        "power_kw": 17.0,
        "vibration_mm_s": 2.2,
        "bearing_temp_c": 52.0,
        "seal_leak_ml_h": 2.0,
    }
    g_resp = client.post("/api/readings", headers=mgr_headers, json={"asset_id": "PU-97", "metrics": healthy_metrics})
    assert g_resp.status_code == 201
    assert g_resp.json()["prediction"]["health_band"] == "Good"

    alerts = client.get("/api/alerts?asset_id=PU-97", headers=mgr_headers).json()
    assert len(alerts) == 1
    assert alerts[0]["status"] == "resolved"
