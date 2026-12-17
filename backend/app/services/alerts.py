"""Grouped alert management, single critical escalation, and automatic work order creation."""

from __future__ import annotations

from datetime import datetime

from sqlalchemy.orm import Session

from backend.app.models.entities import Alert, Asset, Prediction, WorkOrder


def evaluate_alerts_and_work_order(
    db: Session,
    *,
    asset: Asset,
    timestamp: datetime,
    health_score: float,
    health_band: str,
    rul_hours: int,
    predicted_fault: str,
    recommendation: str,
) -> tuple[str, int | None, int | None, bool]:
    """Create or group alerts; emit notify_critical=True only once per Critical incident.

    Returns:
        (alert_action, alert_id, created_work_order_id, notify_critical)
        alert_action in {"none", "created", "escalated", "grouped"}
    """
    if health_band == "Good" and predicted_fault == "none":
        # Non-critical Watch warnings clear automatically if operating conditions return to Good
        open_watches = (
            db.query(Alert)
            .filter(
                Alert.asset_id == asset.id,
                Alert.severity == "watch",
                Alert.status.in_(["open", "acknowledged"]),
            )
            .all()
        )
        for w_alert in open_watches:
            w_alert.status = "resolved"
        if open_watches:
            db.flush()
        return "none", None, None, False

    # Do not re-open a new Watch alert while an asset is recovering post-repair toward Good
    if health_band == "Watch":
        recent_preds = (
            db.query(Prediction)
            .filter(Prediction.asset_id == asset.id)
            .order_by(Prediction.timestamp.desc(), Prediction.id.desc())
            .offset(1)
            .limit(5)
            .all()
        )
        for p in recent_preds:
            if p.health_band == "Good":
                break
            if p.predicted_fault == "post_repair_monitoring" and health_score >= 52.0:
                return "none", None, None, False

    severity = "critical" if health_band == "Critical" else "watch"
    issue_key = predicted_fault if predicted_fault != "none" else f"health_{severity}"
    message = (
        f"{asset.id} ({asset.asset_type}) is in {health_band} band "
        f"(score {health_score:.1f}/100, RUL {rul_hours}h, condition={predicted_fault})."
    )

    # Check for an existing active critical alert first (latch/group under same critical incident)
    active_critical = (
        db.query(Alert)
        .filter(
            Alert.asset_id == asset.id,
            Alert.severity == "critical",
            Alert.status.in_(["open", "acknowledged"]),
        )
        .first()
    )
    if severity == "critical" and active_critical is not None:
        active_critical.occurrence_count += 1
        active_critical.last_seen_at = timestamp
        active_critical.latest_health_score = health_score
        active_critical.message = message
        db.flush()
        return "grouped", active_critical.id, None, False

    # Otherwise group by (asset_id, issue_key) across open/acknowledged alerts
    existing_alert = (
        db.query(Alert)
        .filter(
            Alert.asset_id == asset.id,
            Alert.issue_key == issue_key,
            Alert.status.in_(["open", "acknowledged"]),
        )
        .first()
    )

    if existing_alert is not None:
        was_critical = existing_alert.severity == "critical"
        existing_alert.occurrence_count += 1
        existing_alert.last_seen_at = timestamp
        existing_alert.latest_health_score = health_score
        existing_alert.message = message

        action = "grouped"
        notify_critical = False
        if severity == "critical" and not was_critical:
            existing_alert.severity = "critical"
            action = "escalated"
            notify_critical = True
        db.flush()

        existing_wo = (
            db.query(WorkOrder)
            .filter(
                WorkOrder.asset_id == asset.id,
                WorkOrder.alert_id == existing_alert.id,
                WorkOrder.status.in_(["open", "in_progress"]),
            )
            .first()
        )
        created_wo_id: int | None = None
        if existing_wo is not None and severity == "critical" and existing_wo.priority != "critical":
            existing_wo.priority = "critical"
        elif existing_wo is None and (severity == "critical" or health_score < 65.0):
            wo = _create_auto_work_order(
                db,
                asset=asset,
                alert=existing_alert,
                severity=severity,
                issue_key=issue_key,
                recommendation=recommendation,
            )
            created_wo_id = wo.id

        return action, existing_alert.id, created_wo_id, notify_critical

    alert = Alert(
        asset_id=asset.id,
        issue_key=issue_key,
        severity=severity,
        status="open",
        occurrence_count=1,
        first_seen_at=timestamp,
        last_seen_at=timestamp,
        latest_health_score=health_score,
        message=message,
    )
    db.add(alert)
    db.flush()

    wo = _create_auto_work_order(
        db,
        asset=asset,
        alert=alert,
        severity=severity,
        issue_key=issue_key,
        recommendation=recommendation,
    )
    return "created", alert.id, wo.id, (severity == "critical")


def _create_auto_work_order(
    db: Session,
    *,
    asset: Asset,
    alert: Alert,
    severity: str,
    issue_key: str,
    recommendation: str,
) -> WorkOrder:
    title = f"[{severity.upper()}] {asset.id}: {issue_key.replace('_', ' ').title()}"
    existing_open = (
        db.query(WorkOrder)
        .filter(
            WorkOrder.asset_id == asset.id,
            WorkOrder.title == title,
            WorkOrder.status.in_(["open", "in_progress"]),
        )
        .first()
    )
    if existing_open is not None:
        if existing_open.alert_id is None:
            existing_open.alert_id = alert.id
        return existing_open

    wo = WorkOrder(
        asset_id=asset.id,
        alert_id=alert.id,
        title=title,
        description=f"{alert.message}\n\nRecommended Action: {recommendation}",
        priority="critical" if severity == "critical" else "high",
        status="open",
    )
    db.add(wo)
    db.flush()
    return wo
