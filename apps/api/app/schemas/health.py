from typing import Literal

from pydantic import BaseModel


class HealthResponse(BaseModel):
    status: Literal["ok", "degraded"]
    service: str
    version: str
    environment: str


class Check(BaseModel):
    ok: bool
    detail: str | None = None


class ReadinessResponse(HealthResponse):
    checks: dict[str, Check]
