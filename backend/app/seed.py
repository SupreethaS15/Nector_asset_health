"""Idempotent database seed: demo users, assets, maintenance history, and 48h telemetry."""

from __future__ import annotations

import csv
from datetime import datetime, timedelta, timezone

import pandas as pd
from sqlalchemy.orm import Session

from backend.app.auth.security import hash_password
from backend.app.core.database import SessionLocal
from backend.app.models.entities import Asset, MaintenanceHistory, User, WorkOrder
from backend.app.services.ingestion import ingest_single_reading
from ml.config import DATA_DIR, SENSOR_COLUMNS

DEMO_USERS = [
    ("admin@nectar.io", "Admin@123", "Aarav Mehta (Admin)", "admin"),
    ("manager@nectar.io", "Manager@123", "Priya Nair (Manager)", "maintenance_manager"),
    ("tech1@nectar.io", "Tech@123", "Rohan Das (Technician)", "technician"),
    ("tech2@nectar.io", "Tech@123", "Sneha Iyer (Technician)", "technician"),
]

ASSET_NAMES = {
    "CH-01": "Chiller 01 (Block A)",
    "CH-02": "Chiller 02 (Block B)",
    "CH-03": "Chiller 03 (Block C)",
    "PU-01": "Chilled Water Pump 01",
    "PU-02": "Chilled Water Pump 02",
    "PU-03": "Condenser Pump 03",
    "AH-01": "AHU 01 (Terrace)",
    "AH-02": "AHU 02 (Floor 2)",
    "AH-03": "AHU 03 (Floor 4)",
}


def _select_window(df: pd.DataFrame, asset_id: str, target_band: str, hours: int = 36) -> pd.DataFrame:
    sub = df[(df["asset_id"] == asset_id) & (df["data_issue"] == "none")].reset_index(drop=True)
    if target_band == "Good":
        return sub.tail(hours)
    band_rows = sub[sub["health_band"] == target_band]
    if band_rows.empty:
        return sub.tail(hours)
    if target_band == "Critical":
        # Ensure at least 4 consecutive Critical rows at the end so 3-reading confirmation triggers
        crit_indices = band_rows.index.tolist()
        end_idx = crit_indices[-1]
        for idx in crit_indices[3:]:
            if all(sub.loc[idx - k, "health_score"] < 35.0 for k in range(4)):
                end_idx = int(idx)
                break
    else:
        end_idx = int((band_rows["health_score"] - 55.0).abs().idxmin())
    start_idx = max(0, end_idx - hours + 1)
    return sub.iloc[start_idx : end_idx + 1]


def seed_database(db: Session | None = None) -> dict[str, int]:
    own_session = db is None
    if db is None:
        db = SessionLocal()

    try:
        created_users = 0
        for email, pw, name, role in DEMO_USERS:
            if db.query(User).filter(User.email == email).first() is None:
                db.add(User(email=email, password_hash=hash_password(pw), full_name=name, role=role))
                created_users += 1
        db.commit()

        # Skip heavy telemetry re-seed if assets already exist
        if db.query(Asset).count() > 0:
            return {"users_created": created_users, "assets_created": 0}

        assets_created = 0
        with open(DATA_DIR / "assets.csv", encoding="utf-8") as f:
            for row in csv.DictReader(f):
                aid = row["asset_id"].strip()
                db.add(
                    Asset(
                        id=aid,
                        name=ASSET_NAMES.get(aid, aid),
                        asset_type=row["asset_type"].strip(),
                        location=row["location"].strip(),
                        make=row["make"].strip(),
                        model=row["model"].strip(),
                        install_date=datetime.strptime(row["install_date"].strip(), "%Y-%m-%d").date(),
                        capacity=row["capacity"].strip(),
                        status="operational",
                    )
                )
                assets_created += 1
        db.commit()

        with open(DATA_DIR / "maintenance_history.csv", encoding="utf-8") as f:
            for row in csv.DictReader(f):
                dt = datetime.strptime(row["date"].strip(), "%Y-%m-%d %H:%M:%S").replace(tzinfo=timezone.utc)
                db.add(
                    MaintenanceHistory(
                        asset_id=row["asset_id"].strip(),
                        date=dt,
                        maintenance_type=row["type"].strip(),
                        issue=row["issue"].strip(),
                        action=row["action"].strip(),
                        performed_by="Historical Log",
                    )
                )
        db.commit()

        # Start CH-01 Good (will progress Good -> Watch -> Critical live), AH-03 Watch, PU-01 Critical; rest Good
        target_plan = {
            "CH-01": ("Good", 0),
            "CH-02": ("Good", 0),
            "CH-03": ("Good", 0),
            "PU-01": ("Critical", 0),
            "PU-02": ("Good", 0),
            "PU-03": ("Good", 0),
            "AH-01": ("Good", 0),
            "AH-02": ("Good", 4),  # 4 hours stale -> shows "Delayed" telemetry badge
            "AH-03": ("Watch", 0),
        }

        dfs = {
            "chiller": pd.read_csv(DATA_DIR / "chiller_readings.csv"),
            "pump": pd.read_csv(DATA_DIR / "pump_readings.csv"),
            "ahu": pd.read_csv(DATA_DIR / "ahu_readings.csv"),
        }

        now = datetime.now(timezone.utc).replace(minute=0, second=0, microsecond=0)
        for asset in db.query(Asset).order_by(Asset.id.asc()).all():
            band, stale_offset_h = target_plan.get(asset.id, ("Good", 0))
            window = _select_window(dfs[asset.asset_type], asset.id, band, hours=36)
            cols = SENSOR_COLUMNS[asset.asset_type]
            n = len(window)
            for i, (_, row) in enumerate(window.iterrows()):
                ts = now - timedelta(hours=(n - 1 - i) + stale_offset_h)
                metrics = {c: float(row[c]) for c in cols}
                ingest_single_reading(
                    db,
                    asset=asset,
                    raw_metrics=metrics,
                    timestamp=ts,
                    allow_remote_llm=False,
                    broadcast=False,
                    compute_shap=(i == n - 1),
                )

        # Assign the first open work order to tech1 so Technician demo login has immediate work
        tech1 = db.query(User).filter(User.email == "tech1@nectar.io").first()
        first_wo = db.query(WorkOrder).filter(WorkOrder.status == "open").first()
        if tech1 and first_wo:
            first_wo.assigned_to_id = tech1.id
            first_wo.status = "in_progress"
            db.commit()

        return {"users_created": created_users, "assets_created": assets_created}
    finally:
        if own_session:
            db.close()


if __name__ == "__main__":
    result = seed_database()
    print("Seed complete:", result)
