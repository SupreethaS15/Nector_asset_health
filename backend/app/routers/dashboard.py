"""Dashboard summary, ML model accuracy metrics, and Admin retrain endpoint."""

from __future__ import annotations

import json
import random
from datetime import datetime, timezone

from fastapi import APIRouter, Depends, Query
from sqlalchemy.orm import Session

from backend.app.auth.security import get_current_user, require_roles
from backend.app.core.config import get_settings
from backend.app.core.database import get_db
from backend.app.models.entities import Alert, Asset, Prediction, User, WorkOrder
from backend.app.routers.assets import _compute_telemetry_status
from backend.app.services.ingestion import ingest_single_reading
from ml.config import ARTIFACTS_DIR
from ml.inference import _load_shap_explainer, load_bundle
from ml.train import train_all
from simulator.simulate import generate_synthetic_metrics, inject_edge_case

router = APIRouter(prefix="/api", tags=["Dashboard & ML"])
_sim_state: dict[str, int] = {"step": 0}
_asset_severity: dict[str, float] = {}
_recovering_assets: set[str] = set()

# Staggered drift across at most 3 assets (1 chiller, 1 pump, 1 AHU): Good -> Watch -> Critical
DEFAULT_DRIFT_RATES: dict[str, float] = {
    "CH-01": 0.06,
    "CH-02": 0.0,
    "CH-03": 0.0,
    "PU-01": 0.05,
    "PU-02": 0.0,
    "PU-03": 0.0,
    "AH-01": 0.0,
    "AH-02": 0.0,
    "AH-03": 0.045,
}

# Assets that experience temporary load/ambient spikes (Good -> Watch -> Good) without turning Critical
TRANSIENT_WATCH_PHASES: dict[str, float] = {
    "CH-02": 0.0,
    "PU-02": 2.2,
}


@router.get("/dashboard/summary")
def dashboard_summary(
    db: Session = Depends(get_db),
    _: User = Depends(get_current_user),
):
    settings = get_settings()
    assets = db.query(Asset).order_by(Asset.id.asc()).all()

    bands = {"Good": 0, "Watch": 0, "Critical": 0, "No Data": 0}
    delayed_assets = 0
    upcoming_failures = []

    for asset in assets:
        t_status = _compute_telemetry_status(asset.last_seen_at, settings.STALE_READING_HOURS)
        if t_status == "delayed":
            delayed_assets += 1

        pred = (
            db.query(Prediction)
            .filter(Prediction.asset_id == asset.id)
            .order_by(Prediction.timestamp.desc(), Prediction.id.desc())
            .first()
        )
        if pred is None:
            bands["No Data"] += 1
            continue

        bands[pred.health_band] = bands.get(pred.health_band, 0) + 1
        if pred.health_band in ("Watch", "Critical") or pred.failure_probability >= 0.4:
            upcoming_failures.append({
                "asset_id": asset.id,
                "name": asset.name,
                "asset_type": asset.asset_type,
                "location": asset.location,
                "health_score": pred.health_score,
                "health_band": pred.health_band,
                "failure_probability": pred.failure_probability,
                "rul_hours": pred.rul_hours,
                "predicted_fault": pred.predicted_fault,
                "recommendation": pred.recommendation,
                "recommendation_source": pred.recommendation_source,
            })

    upcoming_failures.sort(key=lambda item: (item["rul_hours"], -item["failure_probability"]))

    open_alerts_count = (
        db.query(Alert).filter(Alert.status.in_(["open", "acknowledged"])).count()
    )
    open_work_orders_count = (
        db.query(WorkOrder).filter(WorkOrder.status.in_(["open", "in_progress"])).count()
    )

    metrics_path = ARTIFACTS_DIR / "metrics.json"
    model_metrics = json.loads(metrics_path.read_text(encoding="utf-8")) if metrics_path.exists() else None

    return {
        "total_assets": len(assets),
        "health_bands": bands,
        "delayed_assets": delayed_assets,
        "open_alerts_count": open_alerts_count,
        "open_work_orders_count": open_work_orders_count,
        "upcoming_failures": upcoming_failures,
        "llm_mode": "groq" if settings.GROQ_API_KEY.strip() else "fallback",
        "model_metrics": model_metrics,
    }


@router.post("/ml/retrain")
def retrain_models(
    db: Session = Depends(get_db),
    _: User = Depends(require_roles("admin")),
):
    """Bonus feature: retrain ML models and clear inference caches."""
    closed_predictive_count = (
        db.query(WorkOrder)
        .filter(WorkOrder.status == "closed", WorkOrder.alert_id.is_not(None))
        .count()
    )
    summary = train_all()
    load_bundle.cache_clear()
    _load_shap_explainer.cache_clear()
    return {
        "status": "retrained",
        "closed_predictive_work_orders_logged": closed_predictive_count,
        "metrics": summary,
    }


@router.post("/simulator/tick")
def trigger_simulation_tick(
    focus_asset: str | None = Query(default=None),
    inject_issues: bool = Query(default=True),
    db: Session = Depends(get_db),
    _: User = Depends(require_roles("admin", "maintenance_manager")),
):
    """Stream one simulated cycle across ALL assets (with optional single-asset focus).

    Assets that reach confirmed Critical stay at critical fault levels until resolved.
    """
    _sim_state["step"] += 1
    step = _sim_state["step"]
    rng = random.Random(step * 101)
    now = datetime.now(timezone.utc)

    assets = db.query(Asset).order_by(Asset.id.asc()).all()
    events = []
    for asset in assets:
        has_open_critical = (
            db.query(Alert)
            .filter(
                Alert.asset_id == asset.id,
                Alert.severity == "critical",
                Alert.status.in_(["open", "acknowledged"]),
            )
            .first()
            is not None
        )

        if has_open_critical:
            sev = rng.uniform(0.84, 0.96)
            _asset_severity[asset.id] = sev
            _recovering_assets.discard(asset.id)
        else:
            latest_pred = (
                db.query(Prediction)
                .filter(Prediction.asset_id == asset.id)
                .order_by(Prediction.timestamp.desc(), Prediction.id.desc())
                .first()
            )
            prev_sev = _asset_severity.get(asset.id)
            if prev_sev is None:
                if latest_pred and latest_pred.predicted_fault == "post_repair_monitoring":
                    prev_sev = 0.55
                    _recovering_assets.add(asset.id)
                elif latest_pred and latest_pred.health_band == "Watch":
                    prev_sev = 0.50
                else:
                    prev_sev = 0.0
            elif prev_sev >= 0.85 or (latest_pred and latest_pred.predicted_fault == "post_repair_monitoring"):
                # Just resolved from Critical/Watch -> start recovery in Watch (~0.55), then step down to Good
                prev_sev = 0.55
                _recovering_assets.add(asset.id)

            if asset.id in _recovering_assets:
                sev = max(0.0, prev_sev - 0.14)
                if sev <= 0.05:
                    sev = 0.0
                    _recovering_assets.discard(asset.id)
            elif not focus_asset and asset.id in TRANSIENT_WATCH_PHASES:
                # Smoothly oscillate Good -> Watch (~0.52) -> Good over ~14 steps
                import math

                wave = 0.5 * (1.0 - math.cos(step * 0.45 + TRANSIENT_WATCH_PHASES[asset.id]))
                sev = round(0.52 * wave, 3)
            else:
                if focus_asset:
                    drift = 0.06 if asset.id == focus_asset else 0.0
                else:
                    drift = DEFAULT_DRIFT_RATES.get(asset.id, 0.0)
                sev = min(0.95, max(0.0, prev_sev + drift))
            _asset_severity[asset.id] = sev

        metrics = generate_synthetic_metrics(asset.asset_type, step=step, severity=sev, rng=rng)
        if inject_issues and step % 6 == 0 and asset.id == "PU-02" and not has_open_critical:
            metrics = inject_edge_case(asset.asset_type, metrics, "missing")
        elif inject_issues and step % 7 == 0 and asset.id == "AH-01" and not has_open_critical:
            metrics = inject_edge_case(asset.asset_type, metrics, "invalid")

        res = ingest_single_reading(
            db,
            asset=asset,
            raw_metrics=metrics,
            timestamp=now,
            allow_remote_llm=(sev >= 0.5),
            broadcast=True,
            compute_shap=(sev >= 0.45),
        )
        pred = res["prediction"]
        events.append({
            "asset_id": asset.id,
            "data_issue": res["data_issue"],
            "scored": res["scored"],
            "health_score": pred.health_score if pred else None,
            "health_band": pred.health_band if pred else None,
            "alert_action": res["alert_action"],
            "notify_critical": res.get("notify_critical", False) if "notify_critical" in res else False,
        })

    return {"step": step, "focus_asset": focus_asset, "events": events}
