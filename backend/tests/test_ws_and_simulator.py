"""Tests for live WebSocket broadcasts and the sensor simulator."""

from __future__ import annotations

import os

import pytest
from fastapi.testclient import TestClient

TEST_DB_PATH = "test_nectar_ws.db"
os.environ["DATABASE_URL"] = f"sqlite:///./{TEST_DB_PATH}"
os.environ["GROQ_API_KEY"] = ""

from backend.app.core.database import Base, engine  # noqa: E402
from backend.app.main import app  # noqa: E402
from simulator.simulate import (  # noqa: E402
    CsvReplayStream,
    generate_synthetic_metrics,
    inject_edge_case,
)


@pytest.fixture(scope="module")
def ws_client():
    if os.path.exists(TEST_DB_PATH):
        os.remove(TEST_DB_PATH)

    Base.metadata.create_all(bind=engine)
    with TestClient(app) as c:
        yield c

    engine.dispose()
    if os.path.exists(TEST_DB_PATH):
        os.remove(TEST_DB_PATH)


def test_websocket_receives_live_reading_broadcast(ws_client: TestClient):
    login = ws_client.post("/api/auth/login", json={"email": "manager@nectar.io", "password": "Manager@123"})
    assert login.status_code == 200
    headers = {"Authorization": f"Bearer {login.json()['access_token']}"}

    degraded_chiller = generate_synthetic_metrics("chiller", step=4, severity=0.95)
    with ws_client.websocket_connect("/ws/live") as ws:
        post_resp = ws_client.post(
            "/api/readings",
            headers=headers,
            json={"asset_id": "CH-01", "metrics": degraded_chiller},
        )
        assert post_resp.status_code == 201
        event = ws.receive_json()
        assert event["event"] == "reading_ingested"
        assert event["asset_id"] == "CH-01"
        assert event["health_band"] in ("Watch", "Critical")
        assert event["alert_action"] in ("created", "grouped")


def test_simulator_generators_and_replay():
    healthy = generate_synthetic_metrics("pump", step=1, severity=0.0)
    degraded = generate_synthetic_metrics("pump", step=10, severity=1.0)
    assert degraded["vibration_mm_s"] > healthy["vibration_mm_s"]

    missing_payload = inject_edge_case("pump", healthy, "missing")
    assert any(v is None for v in missing_payload.values())

    invalid_payload = inject_edge_case("chiller", generate_synthetic_metrics("chiller", step=1), "invalid")
    assert invalid_payload["chw_supply_temp_c"] < 0

    replay = CsvReplayStream()
    row = replay.next_metrics("CH-01", "chiller")
    assert "chw_supply_temp_c" in row and "power_kw" in row


def test_simulator_tick_endpoint_broadcasts_live(ws_client: TestClient):
    login = ws_client.post("/api/auth/login", json={"email": "manager@nectar.io", "password": "Manager@123"})
    assert login.status_code == 200
    headers = {"Authorization": f"Bearer {login.json()['access_token']}"}

    with ws_client.websocket_connect("/ws/live") as ws:
        resp = ws_client.post("/api/simulator/tick?inject_issues=false", headers=headers)
        assert resp.status_code == 200
        body = resp.json()
        assert body["step"] >= 1
        assert len(body["events"]) >= 9
        ws_event = ws.receive_json()
        assert ws_event["event"] == "reading_ingested"
