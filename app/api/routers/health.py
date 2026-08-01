from __future__ import annotations

from datetime import UTC, datetime
from typing import Annotated, Literal

from fastapi import APIRouter, Depends
from pydantic import BaseModel, ConfigDict

from app.api.dependencies import get_health_service
from app.services.health import HealthService

router = APIRouter(prefix="/api/health", tags=["health"])


class HealthResponse(BaseModel):
    model_config = ConfigDict(extra="forbid")
    status: Literal["ok"]
    checked_at: datetime


class ComponentResponse(BaseModel):
    model_config = ConfigDict(extra="forbid")
    component: str
    status: Literal["ok", "degraded", "error"]
    heartbeat_at: datetime
    last_success_at: datetime | None
    last_error_at: datetime | None
    error_code: str | None
    details: dict[str, int | float | str | bool]


@router.get("", response_model=HealthResponse)
def health() -> HealthResponse:
    return HealthResponse(status="ok", checked_at=datetime.now(UTC))


@router.get("/components", response_model=list[ComponentResponse])
def components(
    service: Annotated[HealthService, Depends(get_health_service)],
) -> list[ComponentResponse]:
    return [
        ComponentResponse(
            component=value.component,
            status=value.status,
            heartbeat_at=value.heartbeat_at,
            last_success_at=value.last_success_at,
            last_error_at=value.last_error_at,
            error_code=value.error_code,
            details=dict(value.details),
        )
        for value in service.components()
    ]
