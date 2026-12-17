"""Alert listing and status lifecycle endpoints."""

from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.orm import Session

from backend.app.auth.security import get_current_user, require_roles
from backend.app.core.database import get_db
from backend.app.models.entities import Alert, Asset, User
from backend.app.schemas.api import AlertOut
from backend.app.services.recovery import record_post_repair_stabilization

router = APIRouter(prefix="/api/alerts", tags=["Alerts"])


@router.get("", response_model=list[AlertOut])
def list_alerts(
    status_filter: str | None = None,
    asset_id: str | None = None,
    db: Session = Depends(get_db),
    _: User = Depends(get_current_user),
):
    query = db.query(Alert)
    if status_filter:
        query = query.filter(Alert.status == status_filter)
    if asset_id:
        query = query.filter(Alert.asset_id == asset_id)
    return query.order_by(Alert.last_seen_at.desc()).all()


@router.patch("/{alert_id}/acknowledge", response_model=AlertOut)
def acknowledge_alert(
    alert_id: int,
    db: Session = Depends(get_db),
    _: User = Depends(require_roles("admin", "maintenance_manager", "technician")),
):
    alert = db.get(Alert, alert_id)
    if alert is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Alert not found")
    if alert.status == "open":
        alert.status = "acknowledged"
        db.commit()
        db.refresh(alert)
    return alert


@router.patch("/{alert_id}/resolve", response_model=AlertOut)
def resolve_alert(
    alert_id: int,
    db: Session = Depends(get_db),
    _: User = Depends(require_roles("admin", "maintenance_manager")),
):
    alert = db.get(Alert, alert_id)
    if alert is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Alert not found")
    alert.status = "resolved"
    asset = db.get(Asset, alert.asset_id)
    if asset is not None:
        record_post_repair_stabilization(db, asset)
    db.commit()
    db.refresh(alert)
    return alert
