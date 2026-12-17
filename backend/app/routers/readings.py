"""Sensor reading ingestion endpoints (JSON API and CSV file upload)."""

from __future__ import annotations

import csv
import io
from datetime import datetime

from fastapi import APIRouter, Depends, File, HTTPException, UploadFile, status
from sqlalchemy.orm import Session

from backend.app.auth.security import require_roles
from backend.app.core.database import get_db
from backend.app.models.entities import Asset, User
from backend.app.schemas.api import (
    BatchReadingIngestRequest,
    CsvUploadSummary,
    PredictionOut,
    ReadingIngestRequest,
    ReadingIngestResult,
)
from backend.app.services.ingestion import ingest_single_reading

router = APIRouter(prefix="/api/readings", tags=["Readings"])

CSV_NON_SENSOR_COLS = {
    "timestamp",
    "asset_id",
    "data_issue",
    "is_fault",
    "fault_type",
    "health_score",
    "health_band",
    "rul_hours",
    "failure_within_7d",
}


def _to_ingest_result(res: dict) -> ReadingIngestResult:
    pred = res["prediction"]
    return ReadingIngestResult(
        reading_id=res["reading_id"],
        asset_id=res["asset_id"],
        timestamp=res["timestamp"],
        data_issue=res["data_issue"],
        validation_notes=res["validation_notes"],
        scored=res["scored"],
        prediction=PredictionOut.model_validate(pred) if pred is not None else None,
        alert_action=res["alert_action"],
        alert_id=res["alert_id"],
        work_order_id=res["work_order_id"],
    )


@router.post("", response_model=ReadingIngestResult, status_code=status.HTTP_201_CREATED)
def ingest_reading(
    payload: ReadingIngestRequest,
    db: Session = Depends(get_db),
    _: User = Depends(require_roles("admin", "maintenance_manager")),
):
    asset = db.get(Asset, payload.asset_id)
    if asset is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Asset '{payload.asset_id}' not found",
        )
    res = ingest_single_reading(
        db,
        asset=asset,
        raw_metrics=payload.metrics,
        timestamp=payload.timestamp,
        allow_remote_llm=True,
        broadcast=True,
    )
    return _to_ingest_result(res)


@router.post("/batch", response_model=list[ReadingIngestResult], status_code=status.HTTP_201_CREATED)
def ingest_batch(
    payload: BatchReadingIngestRequest,
    db: Session = Depends(get_db),
    _: User = Depends(require_roles("admin", "maintenance_manager")),
):
    results: list[ReadingIngestResult] = []
    total = len(payload.readings)
    for idx, item in enumerate(payload.readings):
        asset = db.get(Asset, item.asset_id)
        if asset is None:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail=f"Asset '{item.asset_id}' not found (item index {idx})",
            )
        res = ingest_single_reading(
            db,
            asset=asset,
            raw_metrics=item.metrics,
            timestamp=item.timestamp,
            allow_remote_llm=(idx == total - 1),
            broadcast=(idx == total - 1),
        )
        results.append(_to_ingest_result(res))
    return results


@router.post("/upload", response_model=CsvUploadSummary, status_code=status.HTTP_201_CREATED)
async def upload_csv(
    file: UploadFile = File(...),
    db: Session = Depends(get_db),
    _: User = Depends(require_roles("admin", "maintenance_manager")),
):
    if not file.filename or not file.filename.lower().endswith(".csv"):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Only .csv files are accepted",
        )

    raw_bytes = await file.read()
    if len(raw_bytes) > 10 * 1024 * 1024:
        raise HTTPException(
            status_code=status.HTTP_413_REQUEST_ENTITY_TOO_LARGE,
            detail="CSV file exceeds 10 MB limit",
        )

    try:
        text = raw_bytes.decode("utf-8-sig")
    except UnicodeDecodeError as exc:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="CSV must be UTF-8 encoded",
        ) from exc

    reader = csv.DictReader(io.StringIO(text))
    if not reader.fieldnames or "asset_id" not in reader.fieldnames:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="CSV header must contain 'asset_id' and sensor columns",
        )

    rows = list(reader)
    if len(rows) > 2000:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="CSV upload is capped at 2000 rows per batch",
        )

    summary = CsvUploadSummary(
        total_rows=len(rows),
        processed=0,
        clean=0,
        missing_imputed=0,
        invalid_quarantined=0,
        skipped_unknown_asset=0,
        alerts_created=0,
        alerts_grouped=0,
        work_orders_created=0,
    )

    asset_cache: dict[str, Asset | None] = {}
    for idx, row in enumerate(rows):
        asset_id = (row.get("asset_id") or "").strip()
        if asset_id not in asset_cache:
            asset_cache[asset_id] = db.get(Asset, asset_id)
        asset = asset_cache[asset_id]
        if asset is None:
            summary.skipped_unknown_asset += 1
            if len(summary.sample_errors) < 5:
                summary.sample_errors.append(f"Row {idx + 2}: unknown asset_id '{asset_id}'")
            continue

        ts: datetime | None = None
        raw_ts = (row.get("timestamp") or "").strip()
        if raw_ts:
            try:
                ts = datetime.fromisoformat(raw_ts.replace("Z", "+00:00"))
            except ValueError:
                summary.invalid_quarantined += 1
                if len(summary.sample_errors) < 5:
                    summary.sample_errors.append(f"Row {idx + 2}: invalid timestamp '{raw_ts}'")
                continue

        metrics: dict[str, float | None] = {}
        parse_error = False
        for col, val in row.items():
            if col in CSV_NON_SENSOR_COLS or col is None:
                continue
            sval = (val or "").strip()
            if sval == "" or sval.lower() in {"na", "nan", "null", "none"}:
                metrics[col] = None
            else:
                try:
                    metrics[col] = float(sval)
                except ValueError:
                    parse_error = True
                    if len(summary.sample_errors) < 5:
                        summary.sample_errors.append(f"Row {idx + 2}: non-numeric {col}='{sval}'")
                    break

        if parse_error:
            summary.invalid_quarantined += 1
            continue

        res = ingest_single_reading(
            db,
            asset=asset,
            raw_metrics=metrics,
            timestamp=ts,
            allow_remote_llm=False,
            broadcast=(idx == len(rows) - 1),
            compute_shap=(idx == len(rows) - 1),
        )
        summary.processed += 1
        if res["data_issue"] == "none":
            summary.clean += 1
        elif res["data_issue"] == "missing":
            summary.missing_imputed += 1
        elif res["data_issue"] == "invalid":
            summary.invalid_quarantined += 1
            if len(summary.sample_errors) < 5 and res["validation_notes"]:
                summary.sample_errors.append(
                    f"Row {idx + 2} ({asset_id}): {res['validation_notes'][0]}"
                )

        if res["alert_action"] == "created":
            summary.alerts_created += 1
        elif res["alert_action"] == "grouped":
            summary.alerts_grouped += 1
        if res["work_order_id"] is not None:
            summary.work_orders_created += 1

    return summary
