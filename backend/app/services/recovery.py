"""Post-repair stabilization helper so resolved assets transition Critical -> Watch -> Good."""

from __future__ import annotations

from datetime import datetime, timezone

from sqlalchemy.orm import Session

from backend.app.models.entities import Asset, Prediction, SensorReading
from backend.app.services.ws_manager import ws_manager


def record_post_repair_stabilization(db: Session, asset: Asset) -> None:
    """Record a post-repair Watch prediction so resolved assets don't show stale Critical advice or jump straight to Good."""
    latest_pred = (
        db.query(Prediction)
        .filter(Prediction.asset_id == asset.id)
        .order_by(Prediction.timestamp.desc(), Prediction.id.desc())
        .first()
    )
    if latest_pred is None or latest_pred.health_band == "Good":
        return

    latest_reading = (
        db.query(SensorReading)
        .filter(SensorReading.asset_id == asset.id, SensorReading.data_issue != "invalid")
        .order_by(SensorReading.timestamp.desc(), SensorReading.id.desc())
        .first()
    )
    now = datetime.now(timezone.utc)
    if latest_pred.timestamp is not None:
        last_ts = (
            latest_pred.timestamp
            if latest_pred.timestamp.tzinfo
            else latest_pred.timestamp.replace(tzinfo=timezone.utc)
        )
        if now <= last_ts:
            from datetime import timedelta

            now = last_ts + timedelta(seconds=1)

    stabilized_reading = SensorReading(
        asset_id=asset.id,
        timestamp=now,
        metrics=dict(latest_reading.metrics) if latest_reading else {},
        data_issue="none",
        validation_notes=["Post-repair stabilization check"],
    )
    db.add(stabilized_reading)
    db.flush()

    asset.last_seen_at = now
    stabilized_pred = Prediction(
        reading_id=stabilized_reading.id,
        asset_id=asset.id,
        timestamp=now,
        health_score=58.0,
        health_band="Watch",
        failure_probability=0.22,
        rul_hours=240,
        predicted_fault="post_repair_monitoring",
        fault_confidence=1.0,
        explanation=latest_pred.explanation,
        recommendation="Repair completed. Monitor post-maintenance readings while asset stabilizes to Good.",
        recommendation_source="fallback",
    )
    db.add(stabilized_pred)
    db.flush()

    ws_manager.broadcast_from_thread({
        "event": "reading_ingested",
        "asset_id": asset.id,
        "timestamp": now.isoformat(),
        "health_score": stabilized_pred.health_score,
        "health_band": stabilized_pred.health_band,
        "failure_probability": stabilized_pred.failure_probability,
        "rul_hours": stabilized_pred.rul_hours,
        "predicted_fault": stabilized_pred.predicted_fault,
        "data_issue": "none",
        "alert_action": "none",
        "alert_id": None,
        "work_order_id": None,
        "notify_critical": False,
    })
