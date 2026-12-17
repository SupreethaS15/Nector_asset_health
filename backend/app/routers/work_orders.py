"""Work order lifecycle endpoints with technician assignment and history feedback."""

from __future__ import annotations

from datetime import datetime, timezone

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.orm import Session

from backend.app.auth.security import get_current_user, require_roles
from backend.app.core.database import get_db
from backend.app.models.entities import Alert, Asset, MaintenanceHistory, User, WorkOrder
from backend.app.schemas.api import (
    WorkOrderAssignRequest,
    WorkOrderCreate,
    WorkOrderOut,
    WorkOrderStatusUpdate,
)
from backend.app.services.recovery import record_post_repair_stabilization
from backend.app.services.ws_manager import ws_manager

router = APIRouter(prefix="/api/work-orders", tags=["Work Orders"])


def _to_wo_out(db: Session, wo: WorkOrder) -> WorkOrderOut:
    assignee_name = None
    if wo.assigned_to_id:
        u = db.get(User, wo.assigned_to_id)
        assignee_name = u.full_name if u else None
    return WorkOrderOut(
        id=wo.id,
        asset_id=wo.asset_id,
        alert_id=wo.alert_id,
        assigned_to_id=wo.assigned_to_id,
        assigned_to_name=assignee_name,
        created_by_id=wo.created_by_id,
        title=wo.title,
        description=wo.description,
        priority=wo.priority,
        status=wo.status,
        work_done=wo.work_done,
        resolution_notes=wo.resolution_notes,
        manager_acknowledged=wo.manager_acknowledged,
        created_at=wo.created_at,
        updated_at=wo.updated_at,
        closed_at=wo.closed_at,
    )


@router.get("", response_model=list[WorkOrderOut])
def list_work_orders(
    status_filter: str | None = None,
    assigned_to_me: bool = False,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    query = db.query(WorkOrder)
    if status_filter:
        query = query.filter(WorkOrder.status == status_filter)
    if assigned_to_me or (current_user.role == "technician" and assigned_to_me):
        query = query.filter(WorkOrder.assigned_to_id == current_user.id)
    orders = query.order_by(WorkOrder.created_at.desc()).all()
    return [_to_wo_out(db, o) for o in orders]


@router.post("", response_model=WorkOrderOut, status_code=status.HTTP_201_CREATED)
def create_work_order(
    payload: WorkOrderCreate,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_roles("admin", "maintenance_manager")),
):
    asset = db.get(Asset, payload.asset_id)
    if asset is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Asset not found")
    if payload.assigned_to_id is not None:
        tech = db.get(User, payload.assigned_to_id)
        if tech is None or tech.role != "technician":
            raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Invalid technician ID")

    wo = WorkOrder(
        asset_id=payload.asset_id,
        alert_id=payload.alert_id,
        assigned_to_id=payload.assigned_to_id,
        created_by_id=current_user.id,
        title=payload.title,
        description=payload.description,
        priority=payload.priority,
        status="open",
    )
    db.add(wo)
    db.commit()
    db.refresh(wo)
    return _to_wo_out(db, wo)


@router.patch("/{wo_id}/assign", response_model=WorkOrderOut)
def assign_work_order(
    wo_id: int,
    payload: WorkOrderAssignRequest,
    db: Session = Depends(get_db),
    _: User = Depends(require_roles("admin", "maintenance_manager")),
):
    wo = db.get(WorkOrder, wo_id)
    if wo is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Work order not found")
    tech = db.get(User, payload.assigned_to_id)
    if tech is None or tech.role != "technician":
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Assignee must be an active technician")
    wo.assigned_to_id = tech.id
    if wo.status == "open":
        wo.status = "in_progress"
    db.commit()
    db.refresh(wo)
    return _to_wo_out(db, wo)


@router.patch("/{wo_id}/status", response_model=WorkOrderOut)
def update_work_order_status(
    wo_id: int,
    payload: WorkOrderStatusUpdate,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    wo = db.get(WorkOrder, wo_id)
    if wo is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Work order not found")

    if current_user.role == "technician" and wo.assigned_to_id != current_user.id:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Technicians can only update work orders assigned to them",
        )

    if wo.status == "closed":
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Closed work orders cannot be reopened directly",
        )

    if payload.status == "closed":
        work_done = (payload.work_done or "").strip()
        if len(work_done) < 3:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Closing a work order requires describing the work done",
            )
        now = datetime.now(timezone.utc)
        wo.work_done = work_done
        wo.resolution_notes = (payload.resolution_notes or "").strip() or None
        wo.status = "closed"
        wo.closed_at = now
        wo.manager_acknowledged = current_user.role in ("admin", "maintenance_manager")

        # Resolve linked alert if present
        issue_label = wo.title
        mtype = "corrective"
        if wo.alert_id is not None:
            alert = db.get(Alert, wo.alert_id)
            if alert is not None:
                alert.status = "resolved"
                issue_label = alert.issue_key
                mtype = "predictive"

        # Feed closed work order back into asset maintenance history
        history_entry = MaintenanceHistory(
            asset_id=wo.asset_id,
            work_order_id=wo.id,
            date=now,
            maintenance_type=mtype,
            issue=issue_label,
            action=work_done,
            performed_by=current_user.full_name,
        )
        db.add(history_entry)

        asset = db.get(Asset, wo.asset_id)
        if asset is not None:
            record_post_repair_stabilization(db, asset)
    else:
        wo.status = payload.status
        if payload.work_done:
            wo.work_done = payload.work_done.strip()
        if payload.resolution_notes:
            wo.resolution_notes = payload.resolution_notes.strip()

    db.commit()
    db.refresh(wo)
    if wo.status == "closed":
        ws_manager.broadcast_from_thread({
            "event": "work_order_closed",
            "work_order_id": wo.id,
            "asset_id": wo.asset_id,
            "performed_by": current_user.full_name,
            "work_done": wo.work_done,
        })
    return _to_wo_out(db, wo)


@router.patch("/{wo_id}/acknowledge-completion", response_model=WorkOrderOut)
def acknowledge_work_order_completion(
    wo_id: int,
    db: Session = Depends(get_db),
    _: User = Depends(require_roles("admin", "maintenance_manager")),
):
    wo = db.get(WorkOrder, wo_id)
    if wo is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Work order not found")
    wo.manager_acknowledged = True
    db.commit()
    db.refresh(wo)
    return _to_wo_out(db, wo)
