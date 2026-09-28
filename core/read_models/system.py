"""Code-level readiness and safe runtime identity for the local product UI."""

from typing import Literal

from pydantic import BaseModel, ConfigDict

from core.config import Settings

DatabaseStatus = Literal["connected", "not_configured", "unavailable"]


class CapabilityReadiness(BaseModel):
    model_config = ConfigDict(frozen=True)

    pit_dataset_ready: Literal["NO"] = "NO"
    backtest_grade_ready: Literal["NO"] = "NO"
    paper_ready: Literal["NO"] = "NO"
    live_ready: Literal["NO"] = "NO"
    real_kis_connectivity_verified: Literal["NO"] = "NO"


class SystemStatus(BaseModel):
    model_config = ConfigDict(frozen=True)

    application_name: str
    application_version: str
    git_sha: str
    environment: str
    trading_mode: str
    database_status: DatabaseStatus
    readiness: CapabilityReadiness = CapabilityReadiness()


def build_system_status(settings: Settings, database_status: DatabaseStatus) -> SystemStatus:
    """Expose allowlisted product metadata and fixed, conservative capability gates."""

    return SystemStatus(
        application_name=settings.application_name,
        application_version=settings.application_version,
        git_sha=settings.git_sha,
        environment=settings.app_env.value,
        trading_mode=settings.trading_mode.value,
        database_status=database_status,
    )


__all__ = ["CapabilityReadiness", "DatabaseStatus", "SystemStatus", "build_system_status"]
