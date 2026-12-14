"""Shared response schemas: health, metadata, and structured errors."""

from datetime import datetime
from typing import Any, Literal

from pydantic import BaseModel, Field


class ErrorDetail(BaseModel):
    """Structured error payload returned for all API error responses."""

    code: str = Field(..., description="Machine-readable error identifier.")
    message: str = Field(..., description="Human-readable summary of the error.")
    request_id: str | None = Field(
        default=None, description="Correlation ID for the failing HTTP request."
    )
    details: Any | None = Field(
        default=None, description="Optional validation or diagnostic details."
    )


class ErrorResponse(BaseModel):
    """Top-level error envelope."""

    error: ErrorDetail


class DatabaseHealth(BaseModel):
    """SQLite database health status."""

    status: Literal["connected", "error"]
    engine: Literal["sqlite"] = "sqlite"
    path: str
    schema_version: int | None = None
    detail: str | None = None


class HealthResponse(BaseModel):
    """Response schema for GET /api/health."""

    status: Literal["ok", "degraded"]
    service: str
    version: str
    operating_mode: str
    environment: str
    timestamp: datetime
    database: DatabaseHealth


class ModuleStatus(BaseModel):
    """Implementation status of a planned core module."""

    key: str
    name: str
    status: Literal["implemented", "foundation_only", "planned"]
    summary: str


class MetadataResponse(BaseModel):
    """Response schema for GET /api/meta."""

    app_name: str
    version: str
    phase: str
    environment: str
    operating_mode: str
    persistence: str
    implemented_endpoints: list[str]
    modules: list[ModuleStatus]
