"""Asset register CRUD, telemetry status, trends, and maintenance history endpoints."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy.orm import Session

from backend.app.auth.security import get_current_user, require_roles
from backend.app.core.config import get_settings
from backend.app.core.database import get_db
from backend.app.models.entities import (
    Alert,
    Asset,
    MaintenanceHistory,
    Prediction,
    SensorReading,
    User,
    WorkOrder,
)
from backend.app.schemas.api import (
    AssetCreate,
    AssetSummaryOut,
    AssetUpdate,
    MaintenanceHistoryOut,
    PredictionOut,
)

router = APIRouter(prefix="/api/assets", tags=["Assets"])


def _compute_telemetry_status(last_seen_at: datetime | None, stale_hours: int) -> str:
    if last_seen_at is None:
        return "no_data"
    ts = last_seen_at if last_seen_at.tzinfo else last_seen_at.replace(tzinfo=timezone.utc)
    if datetime.now(timezone.utc) - ts > timedelta(hours=stale_hours):
        return "delayed"
    return "live"


def _build_asset_summary(db: Session, asset: Asset, stale_hours: int) -> AssetSummaryOut:
    latest_pred = (
        db.query(Prediction)
        .filter(Prediction.asset_id == asset.id)
        .order_by(Prediction.timestamp.desc(), Prediction.id.desc())
        .first()
    )
    open_alerts = (
        db.query(Alert)
        .filter(Alert.asset_id == asset.id, Alert.status.in_(["open", "acknowledged"]))
        .count()
    )
    open_wos = (
        db.query(WorkOrder)
        .filter(WorkOrder.asset_id == asset.id, WorkOrder.status.in_(["open", "in_progress"]))
        .count()
    )
    return AssetSummaryOut(
        id=asset.id,
        name=asset.name,
        asset_type=asset.asset_type,
        location=asset.location,
        make=asset.make,
        model=asset.model,
        install_date=asset.install_date,
        capacity=asset.capacity,
        status=asset.status,
        last_seen_at=asset.last_seen_at,
        telemetry_status=_compute_telemetry_status(asset.last_seen_at, stale_hours),
        health_score=latest_pred.health_score if latest_pred else None,
        health_band=latest_pred.health_band if latest_pred else "No Data",
        failure_probability=latest_pred.failure_probability if latest_pred else None,
        rul_hours=latest_pred.rul_hours if latest_pred else None,
        predicted_fault=latest_pred.predicted_fault if latest_pred else None,
        open_alerts_count=open_alerts,
        open_work_orders_count=open_wos,
    )


@router.get("", response_model=list[AssetSummaryOut])
def list_assets(
    asset_type: str | None = None,
    health_band: str | None = None,
    db: Session = Depends(get_db),
    _: User = Depends(get_current_user),
):
    settings = get_settings()
    query = db.query(Asset)
    if asset_type:
        query = query.filter(Asset.asset_type == asset_type)
    assets = query.order_by(Asset.id.asc()).all()
    summaries = [_build_asset_summary(db, a, settings.STALE_READING_HOURS) for a in assets]
    if health_band:
        summaries = [s for s in summaries if s.health_band.lower() == health_band.lower()]
    return summaries


@router.post("", response_model=AssetSummaryOut, status_code=status.HTTP_201_CREATED)
def create_asset(
    payload: AssetCreate,
    db: Session = Depends(get_db),
    _: User = Depends(require_roles("admin", "maintenance_manager")),
):
    existing = db.get(Asset, payload.id)
    if existing is not None:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=f"Asset '{payload.id}' already exists",
        )
    asset = Asset(**payload.model_dump())
    db.add(asset)
    db.commit()
    db.refresh(asset)
    return _build_asset_summary(db, asset, get_settings().STALE_READING_HOURS)


@router.get("/{asset_id}")
def get_asset_detail(
    asset_id: str,
    limit: int = Query(default=72, ge=1, le=500),
    db: Session = Depends(get_db),
    _: User = Depends(get_current_user),
):
    asset = db.get(Asset, asset_id)
    if asset is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=f"Asset '{asset_id}' not found")

    settings = get_settings()
    summary = _build_asset_summary(db, asset, settings.STALE_READING_HOURS)

    latest_pred = (
        db.query(Prediction)
        .filter(Prediction.asset_id == asset.id)
        .order_by(Prediction.timestamp.desc(), Prediction.id.desc())
        .first()
    )
    preds = (
        db.query(Prediction)
        .filter(Prediction.asset_id == asset.id)
        .order_by(Prediction.timestamp.desc(), Prediction.id.desc())
        .limit(limit)
        .all()
    )
    readings = (
        db.query(SensorReading)
        .filter(SensorReading.asset_id == asset.id)
        .order_by(SensorReading.timestamp.desc(), SensorReading.id.desc())
        .limit(limit)
        .all()
    )
    preds_by_reading = {p.reading_id: p for p in preds}

    trend = []
    for r in reversed(readings):
        p = preds_by_reading.get(r.id)
        trend.append({
            "reading_id": r.id,
            "timestamp": r.timestamp.isoformat(),
            "data_issue": r.data_issue,
            "validation_notes": r.validation_notes,
            "metrics": r.metrics,
            "health_score": p.health_score if p else None,
            "health_band": p.health_band if p else None,
            "failure_probability": p.failure_probability if p else None,
            "rul_hours": p.rul_hours if p else None,
            "predicted_fault": p.predicted_fault if p else None,
        })

    history = (
        db.query(MaintenanceHistory)
        .filter(MaintenanceHistory.asset_id == asset.id)
        .order_by(MaintenanceHistory.date.desc())
        .all()
    )
    alerts = (
        db.query(Alert)
        .filter(Alert.asset_id == asset.id)
        .order_by(Alert.last_seen_at.desc())
        .limit(20)
        .all()
    )

    return {
        "asset": summary,
        "latest_prediction": PredictionOut.model_validate(latest_pred) if latest_pred else None,
        "trend": trend,
        "maintenance_history": [MaintenanceHistoryOut.model_validate(h) for h in history],
        "alerts": alerts,
    }


@router.patch("/{asset_id}", response_model=AssetSummaryOut)
def update_asset(
    asset_id: str,
    payload: AssetUpdate,
    db: Session = Depends(get_db),
    _: User = Depends(require_roles("admin", "maintenance_manager")),
):
    asset = db.get(Asset, asset_id)
    if asset is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=f"Asset '{asset_id}' not found")
    for k, v in payload.model_dump(exclude_unset=True).items():
        setattr(asset, k, v)
    db.commit()
    db.refresh(asset)
    return _build_asset_summary(db, asset, get_settings().STALE_READING_HOURS)
