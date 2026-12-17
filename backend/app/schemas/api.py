"""Pydantic request and response schemas."""

from __future__ import annotations

from datetime import date, datetime
from typing import Any, Literal

from pydantic import BaseModel, Field, field_validator

RoleType = Literal["admin", "maintenance_manager", "technician"]
AssetType = Literal["chiller", "pump", "ahu", "generator", "elevator"]
AssetStatus = Literal["operational", "maintenance", "offline"]
WorkOrderStatus = Literal["open", "in_progress", "closed"]
PriorityType = Literal["low", "medium", "high", "critical"]


class ErrorResponse(BaseModel):
    detail: str
    code: str | None = None


class UserOut(BaseModel):
    id: int
    email: str
    full_name: str
    role: str
    is_active: bool
    created_at: datetime

    model_config = {"from_attributes": True}


class SignupRequest(BaseModel):
    email: str = Field(..., min_length=4, max_length=255)
    password: str = Field(..., min_length=6, max_length=128)
    full_name: str = Field(..., min_length=2, max_length=120)

    @field_validator("email")
    @classmethod
    def normalize_email(cls, v: str) -> str:
        v = v.strip().lower()
        if "@" not in v or "." not in v.split("@")[-1]:
            raise ValueError("Invalid email address")
        return v


class AdminCreateUserRequest(SignupRequest):
    role: RoleType = "technician"


class LoginRequest(BaseModel):
    email: str
    password: str


class TokenResponse(BaseModel):
    access_token: str
    token_type: str = "bearer"
    user: UserOut


class AssetCreate(BaseModel):
    id: str = Field(..., min_length=2, max_length=32, pattern=r"^[A-Za-z0-9_-]+$")
    name: str = Field(..., min_length=2, max_length=120)
    asset_type: AssetType
    location: str = Field(..., min_length=2, max_length=160)
    make: str = Field(..., min_length=1, max_length=80)
    model: str = Field(..., min_length=1, max_length=80)
    install_date: date | None = None
    capacity: str = Field(default="N/A", max_length=64)


class AssetUpdate(BaseModel):
    name: str | None = Field(default=None, min_length=2, max_length=120)
    location: str | None = Field(default=None, min_length=2, max_length=160)
    make: str | None = Field(default=None, min_length=1, max_length=80)
    model: str | None = Field(default=None, min_length=1, max_length=80)
    install_date: date | None = None
    capacity: str | None = Field(default=None, max_length=64)
    status: AssetStatus | None = None


class PredictionOut(BaseModel):
    id: int
    asset_id: str
    timestamp: datetime
    health_score: float
    health_band: str
    failure_probability: float
    rul_hours: int
    predicted_fault: str
    fault_confidence: float
    explanation: list[dict[str, Any]]
    recommendation: str
    recommendation_source: str

    model_config = {"from_attributes": True}


class AssetSummaryOut(BaseModel):
    id: str
    name: str
    asset_type: str
    location: str
    make: str
    model: str
    install_date: date | None
    capacity: str
    status: str
    last_seen_at: datetime | None
    telemetry_status: str
    health_score: float | None = None
    health_band: str = "No Data"
    failure_probability: float | None = None
    rul_hours: int | None = None
    predicted_fault: str | None = None
    open_alerts_count: int = 0
    open_work_orders_count: int = 0


class ReadingIngestRequest(BaseModel):
    asset_id: str
    timestamp: datetime | None = None
    metrics: dict[str, float | int | None]


class BatchReadingIngestRequest(BaseModel):
    readings: list[ReadingIngestRequest] = Field(..., min_length=1, max_length=500)


class ReadingIngestResult(BaseModel):
    reading_id: int
    asset_id: str
    timestamp: datetime
    data_issue: str
    validation_notes: list[str]
    scored: bool
    prediction: PredictionOut | None = None
    alert_action: str | None = None  # created | grouped | none
    alert_id: int | None = None
    work_order_id: int | None = None


class CsvUploadSummary(BaseModel):
    total_rows: int
    processed: int
    clean: int
    missing_imputed: int
    invalid_quarantined: int
    skipped_unknown_asset: int
    alerts_created: int
    alerts_grouped: int
    work_orders_created: int
    sample_errors: list[str] = Field(default_factory=list)


class AlertOut(BaseModel):
    id: int
    asset_id: str
    issue_key: str
    severity: str
    status: str
    occurrence_count: int
    first_seen_at: datetime
    last_seen_at: datetime
    latest_health_score: float
    message: str

    model_config = {"from_attributes": True}


class WorkOrderCreate(BaseModel):
    asset_id: str
    title: str = Field(..., min_length=3, max_length=180)
    description: str = Field(..., min_length=3)
    priority: PriorityType = "medium"
    assigned_to_id: int | None = None
    alert_id: int | None = None


class WorkOrderAssignRequest(BaseModel):
    assigned_to_id: int


class WorkOrderStatusUpdate(BaseModel):
    status: WorkOrderStatus
    work_done: str | None = None
    resolution_notes: str | None = None


class WorkOrderOut(BaseModel):
    id: int
    asset_id: str
    alert_id: int | None
    assigned_to_id: int | None
    assigned_to_name: str | None = None
    created_by_id: int | None
    title: str
    description: str
    priority: str
    status: str
    work_done: str | None
    resolution_notes: str | None
    manager_acknowledged: bool = True
    created_at: datetime
    updated_at: datetime
    closed_at: datetime | None


class MaintenanceHistoryOut(BaseModel):
    id: int
    asset_id: str
    work_order_id: int | None
    date: datetime
    maintenance_type: str
    issue: str
    action: str
    performed_by: str | None

    model_config = {"from_attributes": True}
