"""Sensor reading ingestion, edge-case handling, ML scoring, and alert dispatch."""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Any

from sqlalchemy.orm import Session

from backend.app.core.config import get_settings
from backend.app.models.entities import Alert, Asset, MaintenanceHistory, Prediction, SensorReading
from backend.app.services.alerts import evaluate_alerts_and_work_order
from backend.app.services.llm import generate_recommendation
from backend.app.services.ws_manager import ws_manager
from ml.config import ASSET_TYPES, score_to_health_band
from ml.inference import score_reading, validate_and_clean_reading


def _ensure_utc(ts: datetime | None) -> datetime:
    if ts is None:
        return datetime.now(timezone.utc)
    if ts.tzinfo is None:
        return ts.replace(tzinfo=timezone.utc)
    return ts.astimezone(timezone.utc)


def _fallback_non_ml_score(asset_type: str, metrics: dict[str, Any]) -> tuple[dict[str, Any] | None, str, list[str], dict[str, Any] | None]:
    """Basic physics/threshold scoring for asset types without a CSV training set (generator, elevator)."""
    notes: list[str] = []
    cleaned: dict[str, float] = {}
    for k, v in metrics.items():
        if v is None:
            continue
        fval = float(v)
        if fval < 0 and any(tok in k for tok in ("temp", "power", "vib", "current", "pressure", "hours", "load")):
            notes.append(f"{k}={fval:.2f} is negative/physically invalid")
        cleaned[k] = fval

    if notes:
        return None, "invalid", notes, None

    if not cleaned:
        return None, "invalid", ["No numeric sensor readings provided"], None

    vib = cleaned.get("vibration_mm_s", 2.0)
    temp = cleaned.get("temp_c", cleaned.get("oil_temp_c", cleaned.get("motor_temp_c", 55.0)))
    penalty = max(0.0, (vib - 3.5) * 12.0) + max(0.0, (temp - 75.0) * 1.5)
    score = float(max(5.0, min(98.0, 95.0 - penalty)))
    band = score_to_health_band(score)
    rul = int(max(12, min(500, round(score * 5))))
    fault = "mechanical_anomaly" if band != "Good" else "none"
    pred = {
        "health_score": round(score, 2),
        "health_band": band,
        "failure_probability": round(max(0.01, min(0.99, (100.0 - score) / 100.0)), 4),
        "rul_hours": rul,
        "predicted_fault": fault,
        "fault_confidence": 0.75,
        "explanation": [
            {
                "sensor": "vibration_mm_s",
                "label": "Vibration (mm/s)",
                "value": vib,
                "baseline_mean": 2.5,
                "z_score": round((vib - 2.5) / 1.0, 2),
                "shap_impact": round(-penalty / 10.0, 3),
                "direction": "above" if vib >= 2.5 else "below",
                "summary": f"Rule-based {asset_type} evaluation (vibration={vib:.2f} mm/s, temp={temp:.1f}°C)",
            }
        ],
    }
    return cleaned, "none", [], pred


def ingest_single_reading(
    db: Session,
    *,
    asset: Asset,
    raw_metrics: dict[str, Any],
    timestamp: datetime | None = None,
    allow_remote_llm: bool = True,
    broadcast: bool = True,
    compute_shap: bool = True,
) -> dict[str, Any]:
    ts = _ensure_utc(timestamp)

    # Load last 24 valid readings for missing-value imputation (empty for new assets)
    recent_rows = (
        db.query(SensorReading)
        .filter(SensorReading.asset_id == asset.id, SensorReading.data_issue != "invalid")
        .order_by(SensorReading.timestamp.desc())
        .limit(24)
        .all()
    )
    recent_history = [r.metrics for r in recent_rows]

    if asset.asset_type in ASSET_TYPES:
        cleaned, data_issue, notes = validate_and_clean_reading(
            asset.asset_type, raw_metrics, recent_history=recent_history
        )
        if data_issue == "invalid" or cleaned is None:
            reading = SensorReading(
                asset_id=asset.id,
                timestamp=ts,
                metrics=raw_metrics,
                data_issue="invalid",
                validation_notes=notes,
            )
            db.add(reading)
            db.commit()
            db.refresh(reading)
            return {
                "reading_id": reading.id,
                "asset_id": asset.id,
                "timestamp": ts,
                "data_issue": "invalid",
                "validation_notes": notes,
                "scored": False,
                "prediction": None,
                "alert_action": "none",
                "alert_id": None,
                "work_order_id": None,
            }
        ml_result = score_reading(asset.asset_type, cleaned, compute_shap=compute_shap)
    else:
        cleaned, data_issue, notes, ml_result = _fallback_non_ml_score(asset.asset_type, raw_metrics)
        if data_issue == "invalid" or cleaned is None or ml_result is None:
            reading = SensorReading(
                asset_id=asset.id,
                timestamp=ts,
                metrics=raw_metrics,
                data_issue="invalid",
                validation_notes=notes,
            )
            db.add(reading)
            db.commit()
            db.refresh(reading)
            return {
                "reading_id": reading.id,
                "asset_id": asset.id,
                "timestamp": ts,
                "data_issue": "invalid",
                "validation_notes": notes,
                "scored": False,
                "prediction": None,
                "alert_action": "none",
                "alert_id": None,
                "work_order_id": None,
            }

    reading = SensorReading(
        asset_id=asset.id,
        timestamp=ts,
        metrics=cleaned,
        data_issue=data_issue,
        validation_notes=notes,
    )
    db.add(reading)
    db.flush()

    if asset.last_seen_at is None or ts > _ensure_utc(asset.last_seen_at):
        asset.last_seen_at = ts

    # Business rule 1: If asset has an unresolved Critical alert, keep it latched in Critical
    # until a technician/manager resolves or closes it (never silently revert to Good).
    active_critical_alert = (
        db.query(Alert)
        .filter(
            Alert.asset_id == asset.id,
            Alert.severity == "critical",
            Alert.status.in_(["open", "acknowledged"]),
        )
        .first()
    )

    # Business rule 2: Require N consecutive readings < 40 before concluding Critical.
    settings = get_settings()
    req_count = max(1, settings.CRITICAL_CONFIRMATION_COUNT)
    raw_band = ml_result["health_band"]
    effective_score = float(ml_result["health_score"])
    effective_fault = str(ml_result["predicted_fault"])
    effective_rul = int(ml_result["rul_hours"])

    if active_critical_alert is not None:
        confirmed_band = "Critical"
        effective_score = min(effective_score, 38.0)
        if effective_fault == "none" and active_critical_alert.issue_key != "health_critical":
            effective_fault = active_critical_alert.issue_key
        effective_rul = min(effective_rul, 48)
    else:
        confirmed_band = raw_band
        if raw_band == "Critical" and req_count > 1:
            prior_preds = (
                db.query(Prediction)
                .filter(Prediction.asset_id == asset.id)
                .order_by(Prediction.timestamp.desc(), Prediction.id.desc())
                .limit(req_count - 1)
                .all()
            )
            prior_critical_streak = 0
            for p in prior_preds:
                if p.health_score < 40.0:
                    prior_critical_streak += 1
                else:
                    break
            if prior_critical_streak + 1 < req_count:
                confirmed_band = "Watch"

    # Fetch recent maintenance history for LLM context
    hist_rows = (
        db.query(MaintenanceHistory)
        .filter(MaintenanceHistory.asset_id == asset.id)
        .order_by(MaintenanceHistory.date.desc())
        .limit(3)
        .all()
    )
    hist_ctx = [
        {"date": h.date.strftime("%Y-%m-%d"), "issue": h.issue, "action": h.action}
        for h in hist_rows
    ]

    rec_text, rec_source = generate_recommendation(
        asset_id=asset.id,
        asset_type=asset.asset_type,
        health_score=effective_score,
        health_band=confirmed_band,
        rul_hours=effective_rul,
        predicted_fault=effective_fault,
        explanation=ml_result["explanation"],
        recent_history=hist_ctx,
        allow_remote_llm=allow_remote_llm,
    )

    prediction = Prediction(
        reading_id=reading.id,
        asset_id=asset.id,
        timestamp=ts,
        health_score=round(effective_score, 2),
        health_band=confirmed_band,
        failure_probability=ml_result["failure_probability"],
        rul_hours=effective_rul,
        predicted_fault=effective_fault,
        fault_confidence=ml_result["fault_confidence"],
        explanation=ml_result["explanation"],
        recommendation=rec_text,
        recommendation_source=rec_source,
    )
    db.add(prediction)
    db.flush()

    alert_action, alert_id, wo_id, notify_critical = evaluate_alerts_and_work_order(
        db,
        asset=asset,
        timestamp=ts,
        health_score=prediction.health_score,
        health_band=prediction.health_band,
        rul_hours=prediction.rul_hours,
        predicted_fault=prediction.predicted_fault,
        recommendation=rec_text,
    )

    db.commit()
    db.refresh(prediction)

    if broadcast:
        ws_manager.broadcast_from_thread({
            "event": "reading_ingested",
            "asset_id": asset.id,
            "timestamp": ts.isoformat(),
            "health_score": prediction.health_score,
            "health_band": prediction.health_band,
            "failure_probability": prediction.failure_probability,
            "rul_hours": prediction.rul_hours,
            "predicted_fault": prediction.predicted_fault,
            "data_issue": data_issue,
            "alert_action": alert_action,
            "alert_id": alert_id,
            "work_order_id": wo_id,
            "notify_critical": notify_critical,
        })

    return {
        "reading_id": reading.id,
        "asset_id": asset.id,
        "timestamp": ts,
        "data_issue": data_issue,
        "validation_notes": notes,
        "scored": True,
        "prediction": prediction,
        "alert_action": alert_action,
        "alert_id": alert_id,
        "work_order_id": wo_id,
        "notify_critical": notify_critical,
    }
