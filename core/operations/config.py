"""Foundation configuration rejects unsafe input instead of disabling it silently."""

from typing import Literal, Self

from pydantic import UUID4, Field, field_validator, model_validator
from sqlalchemy.engine import make_url

from core.config import AppEnvironment, Settings
from core.operations.contracts import SCOPE, RuntimeIdentity
from core.release.identity import embedded, require_release_identity, runtime_identity


class WorkerSettings(Settings):
    worker_scope: Literal["DISABLED_SYNTHETIC_FOUNDATION"] = SCOPE
    worker_runtime_scope: UUID4 | None = None
    worker_host_reference: UUID4 | None = None
    worker_database_name: str | None = Field(default=None, repr=False)
    worker_database_scope: Literal["DISABLED_SYNTHETIC_FOUNDATION"] = SCOPE
    worker_expected_git_sha: str | None = Field(default=None, repr=False)
    worker_transport: Literal["UNAVAILABLE"] = "UNAVAILABLE"
    kis_execution_transport_enabled: bool = False
    kis_live_transport_enabled: bool = False
    heartbeat_interval: float = Field(default=5, ge=0.01, le=60, allow_inf_nan=False)
    heartbeat_stale_threshold: float = Field(default=15, ge=0.02, le=180, allow_inf_nan=False)
    lease_ttl: float = Field(default=30, ge=0.03, le=360, allow_inf_nan=False)

    @field_validator("kis_execution_transport_enabled", "kis_live_transport_enabled", mode="before")
    @classmethod
    def explicit_transport_boolean(cls, value: object) -> bool:
        return cls.explicit_boolean(value)

    @model_validator(mode="after")
    def worker_invariants(self) -> Self:
        release_sha = require_release_identity(self.git_sha, self.worker_expected_git_sha)
        if embedded() is not None:
            object.__setattr__(self, "git_sha", release_sha)
            if self.worker_expected_git_sha is None:
                object.__setattr__(self, "worker_expected_git_sha", release_sha)
        if self.app_env not in {AppEnvironment.LOCAL, AppEnvironment.DEVELOPMENT}:
            raise ValueError("Worker foundation requires a local/development synthetic database")
        if (
            self.kis_execution_transport_enabled
            or self.kis_live_transport_enabled
            or self.kis_paper_transport_enabled
        ) or any(
            value is not None
            for value in (
                self.kis_paper_app_key,
                self.kis_paper_app_secret,
                self.kis_paper_account_number,
                self.kis_paper_account_product_code,
            )
        ):
            raise ValueError("Broker transport and credentials are unavailable to this Worker")
        if not self.heartbeat_interval < self.heartbeat_stale_threshold < self.lease_ttl:
            raise ValueError("Worker timing requires heartbeat < stale < lease TTL")
        if self.worker_expected_git_sha is not None and (
            self.git_sha == "unknown-local" or self.worker_expected_git_sha != self.git_sha
        ):
            raise ValueError("Worker deployment identity mismatch")
        return self

    def require_runtime(self) -> None:
        # Frozen models still permit unchecked model_copy updates. Revalidate
        # the complete configuration at the operational boundary.
        WorkerSettings.model_validate(self.model_dump(mode="python", warnings=False))
        require_release_identity(self.git_sha, self.worker_expected_git_sha, runtime=True)
        if (
            self.git_sha == "unknown-local"
            or self.worker_expected_git_sha != self.git_sha
            or self.worker_runtime_scope is None
            or self.worker_host_reference is None
            or self.database_url is None
            or self.worker_database_name is None
            or make_url(self.database_url.get_secret_value()).database != self.worker_database_name
        ):
            raise ValueError("Exact deployment and explicit synthetic database binding required")

    def identity(self) -> RuntimeIdentity:
        return RuntimeIdentity.model_validate(
            {
                "deployment_sha": self.git_sha if self.git_sha != "unknown-local" else "UNKNOWN",
                "environment": self.app_env.value,
                **runtime_identity(),
            }
        )
