"""Realistic HVAC building asset sensor simulator.

Streams readings (healthy, degrading, missing, and invalid edge-case payloads)
to the FastAPI ingestion API so reviewers can observe live health-score updates,
grouped alerts, work order creation, and WebSocket broadcasts.
"""

from __future__ import annotations

import argparse
import math
import random
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import httpx
import pandas as pd

from ml.config import DATA_DIR, SENSOR_COLUMNS

# Healthy operating center points and fault degradation deltas per asset type
SYNTHETIC_PROFILES: dict[str, dict[str, Any]] = {
    "chiller": {
        "healthy": {
            "ambient_temp_c": 28.5,
            "load_pct": 65.0,
            "chw_supply_temp_c": 6.5,
            "chw_return_temp_c": 10.2,
            "cw_in_temp_c": 27.5,
            "cw_out_temp_c": 31.2,
            "cw_flow_m3h": 240.0,
            "evap_pressure_bar": 3.45,
            "cond_pressure_bar": 8.2,
            "evap_approach_c": 1.9,
            "cond_approach_c": 1.3,
            "superheat_c": 4.9,
            "oil_temp_c": 53.5,
            "vibration_mm_s": 2.05,
            "power_kw": 128.0,
        },
        # Simulates condenser fouling ramp (0.0 -> 1.0 severity)
        "degrade_delta": {
            "cw_out_temp_c": 4.5,
            "cond_pressure_bar": 2.1,
            "cond_approach_c": 4.5,
            "power_kw": 55.0,
            "oil_temp_c": 4.8,
            "vibration_mm_s": 0.9,
            "chw_supply_temp_c": 1.2,
        },
    },
    "pump": {
        "healthy": {
            "ambient_temp_c": 28.5,
            "load_pct": 66.0,
            "suction_pressure_bar": 1.66,
            "discharge_pressure_bar": 6.22,
            "flow_m3h": 106.5,
            "motor_current_a": 28.3,
            "power_kw": 17.3,
            "vibration_mm_s": 2.45,
            "bearing_temp_c": 53.3,
            "seal_leak_ml_h": 2.8,
        },
        # Simulates bearing wear ramp
        "degrade_delta": {
            "vibration_mm_s": 7.2,
            "bearing_temp_c": 29.0,
            "motor_current_a": 4.4,
            "power_kw": 3.1,
            "flow_m3h": -9.0,
        },
    },
    "ahu": {
        "healthy": {
            "ambient_temp_c": 28.5,
            "load_pct": 65.0,
            "supply_air_temp_c": 12.6,
            "return_air_temp_c": 23.6,
            "airflow_m3h": 17200.0,
            "filter_dp_pa": 115.0,
            "chw_valve_pct": 54.0,
            "fan_power_kw": 7.4,
            "vibration_mm_s": 1.9,
            "bearing_temp_c": 45.5,
        },
        # Simulates clogged filter + fan strain ramp
        "degrade_delta": {
            "filter_dp_pa": 215.0,
            "airflow_m3h": -4200.0,
            "fan_power_kw": 3.8,
            "supply_air_temp_c": 2.6,
            "chw_valve_pct": 28.0,
            "vibration_mm_s": 1.8,
        },
    },
}


def generate_synthetic_metrics(
    asset_type: str,
    step: int,
    severity: float = 0.0,
    rng: random.Random | None = None,
) -> dict[str, float | None]:
    """Generate one realistic sensor reading with diurnal load wave + optional degradation."""
    if asset_type not in SYNTHETIC_PROFILES:
        # Fallback for generator / elevator
        base_vib = 2.1 + severity * 5.8
        return {
            "load_pct": round(60.0 + 15.0 * math.sin(step * 0.3), 2),
            "vibration_mm_s": round(base_vib, 3),
            "temp_c": round(56.0 + severity * 28.0, 2),
            "power_kw": round(85.0 + severity * 18.0, 2),
        }

    r = rng or random
    profile = SYNTHETIC_PROFILES[asset_type]
    diurnal = math.sin(step * 0.25)
    metrics: dict[str, float | None] = {}

    for col, base_val in profile["healthy"].items():
        noise_scale = max(abs(base_val) * 0.015, 0.05)
        val = base_val + r.gauss(0.0, noise_scale)
        if col == "load_pct":
            val += 15.0 * diurnal
        elif col == "ambient_temp_c":
            val += 3.0 * diurnal
        delta = profile["degrade_delta"].get(col, 0.0)
        val += delta * max(0.0, min(1.0, severity))
        if col == "chw_valve_pct":
            val = min(100.0, max(0.0, val))
        elif col == "load_pct":
            val = min(100.0, max(20.0, val))
        metrics[col] = round(val, 3)

    return metrics


def inject_edge_case(
    asset_type: str,
    metrics: dict[str, float | None],
    issue_kind: str,
) -> dict[str, float | None]:
    """Mutate a reading to simulate 'missing' or 'invalid' telemetry edge cases."""
    mutated = dict(metrics)
    cols = list(mutated.keys())
    if issue_kind == "missing":
        for col in cols[-2:]:
            mutated[col] = None
    elif issue_kind == "invalid":
        target = "chw_supply_temp_c" if asset_type == "chiller" else ("power_kw" if "power_kw" in mutated else cols[-1])
        mutated[target] = -18.5
    return mutated


class CsvReplayStream:
    """Replays real degradation windows from data/*_readings.csv with live timestamps."""

    def __init__(self, data_dir: Path = DATA_DIR) -> None:
        self._frames: dict[str, pd.DataFrame] = {}
        self._cursors: dict[str, int] = {}
        for asset_type in ("chiller", "pump", "ahu"):
            df = pd.read_csv(data_dir / f"{asset_type}_readings.csv")
            for asset_id, group in df.groupby("asset_id"):
                clean = group[group["data_issue"] == "none"].reset_index(drop=True)
                # Start near an interesting transition window if available
                fault_idx = clean.index[clean["is_fault"] == 1].tolist()
                start = max(0, fault_idx[0] - 8) if fault_idx else 0
                self._frames[str(asset_id)] = clean
                self._cursors[str(asset_id)] = start

    def next_metrics(self, asset_id: str, asset_type: str) -> dict[str, float | None]:
        frame = self._frames.get(asset_id)
        if frame is None or frame.empty:
            return generate_synthetic_metrics(asset_type, step=0, severity=0.0)
        idx = self._cursors[asset_id] % len(frame)
        self._cursors[asset_id] = idx + 1
        row = frame.iloc[idx]
        return {col: round(float(row[col]), 3) for col in SENSOR_COLUMNS[asset_type]}


def run_simulator(
    *,
    base_url: str,
    email: str,
    password: str,
    mode: str = "synthetic",
    interval: float = 8.0,
    cycles: int = 0,
    degrade_asset: str | None = None,
    inject_issues: bool = True,
) -> None:
    base_url = base_url.rstrip("/")
    rng = random.Random(42)
    replay = CsvReplayStream() if mode == "replay" else None

    with httpx.Client(base_url=base_url, timeout=30.0) as client:
        login_resp = client.post("/api/auth/login", json={"email": email, "password": password})
        login_resp.raise_for_status()
        token = login_resp.json()["access_token"]
        headers = {"Authorization": f"Bearer {token}"}

        assets = client.get("/api/assets", headers=headers).json()
        print(
            f"[Simulator] Connected to {base_url} | mode={mode} | assets={len(assets)} | "
            f"focus={degrade_asset or 'ALL'} | interval={interval}s",
            flush=True,
        )

        step = 0
        # Staggered drift across at most 3 assets (1 per group); CH-02 & PU-02 oscillate Good -> Watch -> Good
        drift_rates = {"CH-01": 0.06, "PU-01": 0.05, "AH-03": 0.045}
        transient_phases = {"CH-02": 0.0, "PU-02": 2.2}
        asset_sev: dict[str, float] = {}
        recovering: set[str] = set()
        while cycles == 0 or step < cycles:
            step += 1
            now_iso = datetime.now(timezone.utc).isoformat()
            assets = client.get("/api/assets", headers=headers).json()

            for asset in assets:
                aid = asset["id"]
                atype = asset["asset_type"]
                if replay is not None:
                    metrics = replay.next_metrics(aid, atype)
                else:
                    if asset["health_band"] == "Critical":
                        sev = rng.uniform(0.84, 0.96)
                        recovering.discard(aid)
                    else:
                        prev = asset_sev.get(
                            aid,
                            0.55 if asset.get("predicted_fault") == "post_repair_monitoring" else (0.50 if asset["health_band"] == "Watch" else 0.0),
                        )
                        if prev >= 0.85 or asset.get("predicted_fault") == "post_repair_monitoring":
                            prev = 0.55
                            recovering.add(aid)

                        if aid in recovering:
                            sev = max(0.0, prev - 0.14)
                            if sev <= 0.05:
                                sev = 0.0
                                recovering.discard(aid)
                        elif not degrade_asset and aid in transient_phases:
                            wave = 0.5 * (1.0 - math.cos(step * 0.45 + transient_phases[aid]))
                            sev = round(0.52 * wave, 3)
                        else:
                            drift = (0.06 if aid == degrade_asset else 0.0) if degrade_asset else drift_rates.get(aid, 0.0)
                            sev = min(0.95, prev + drift)
                    asset_sev[aid] = sev
                    metrics = generate_synthetic_metrics(atype, step=step, severity=sev, rng=rng)

                # Periodically inject edge cases to exercise server validation
                if inject_issues and step % 6 == 0 and aid == "PU-02":
                    metrics = inject_edge_case(atype, metrics, "missing")
                elif inject_issues and step % 7 == 0 and aid == "AH-01":
                    metrics = inject_edge_case(atype, metrics, "invalid")

                resp = client.post(
                    "/api/readings",
                    headers=headers,
                    json={"asset_id": aid, "timestamp": now_iso, "metrics": metrics},
                )
                resp.raise_for_status()
                res = resp.json()
                if res["scored"]:
                    p = res["prediction"]
                    tag = f" [alert:{res['alert_action']}]" if res["alert_action"] != "none" else ""
                    issue_tag = f" [{res['data_issue']}]" if res["data_issue"] != "none" else ""
                    print(
                        f"  step={step:02d} {aid}: score={p['health_score']:5.1f} ({p['health_band']:8s}) "
                        f"rul={p['rul_hours']:3d}h fault={p['predicted_fault']}{issue_tag}{tag}",
                        flush=True,
                    )
                else:
                    print(
                        f"  step={step:02d} {aid}: QUARANTINED ({res['data_issue']}) -> {res['validation_notes'][0]}",
                        flush=True,
                    )

            if cycles == 0 or step < cycles:
                time.sleep(interval)


def main() -> None:
    parser = argparse.ArgumentParser(description="Nector Building Asset Sensor Simulator")
    parser.add_argument("--url", default="http://localhost:8000", help="Backend API base URL")
    parser.add_argument("--email", default="manager@nectar.io", help="Login email")
    parser.add_argument("--password", default="Manager@123", help="Login password")
    parser.add_argument("--mode", choices=["synthetic", "replay"], default="synthetic")
    parser.add_argument("--interval", type=float, default=8.0, help="Seconds between simulation cycles")
    parser.add_argument("--cycles", type=int, default=0, help="Number of cycles (0 = run continuously)")
    parser.add_argument("--degrade-asset", default=None, help="Optional single asset ID to focus degradation on (default: all assets)")
    parser.add_argument("--no-inject-issues", action="store_true", help="Disable missing/invalid edge-case injections")
    args = parser.parse_args()

    run_simulator(
        base_url=args.url,
        email=args.email,
        password=args.password,
        mode=args.mode,
        interval=args.interval,
        cycles=args.cycles,
        degrade_asset=args.degrade_asset,
        inject_issues=not args.no_inject_issues,
    )


if __name__ == "__main__":
    main()
