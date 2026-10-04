"""Test memory adapter and bounded idempotent local-file sink, without network I/O."""

from __future__ import annotations

from pathlib import Path
from typing import Literal, Self

from pydantic import Field, model_validator

from core.notifications.contracts import AlertEvent, DeliveryCode, DeliveryRequest, DeliveryResult
from core.observability.contracts import Record, canonical
from core.observability.files import FileCode, LocalFileError, SecureDirectory

NOTIFICATION_MAX_RECORDS = 64
NOTIFICATION_MAX_BYTES = 256 * 1024


class InMemoryNotificationAdapter:
    def __init__(self, fail_attempts: int = 0) -> None:
        self.fail_attempts = fail_attempts
        self.requests: list[DeliveryRequest] = []

    def deliver(self, request: DeliveryRequest) -> DeliveryResult:
        request.event.to_bytes()
        self.requests.append(request)
        return DeliveryResult(
            code=DeliveryCode.RETRYABLE_FAILURE
            if len(self.requests) <= self.fail_attempts
            else DeliveryCode.DELIVERED
        )


class NotificationLog(Record):
    schema_version: Literal[1] = 1
    events: tuple[AlertEvent, ...] = Field(default=(), max_length=NOTIFICATION_MAX_RECORDS)

    @model_validator(mode="after")
    def unique_events(self) -> Self:
        if len({event.event_id for event in self.events}) != len(self.events):
            raise ValueError("DUPLICATE_EVENT_ID")
        for event in self.events:
            event.to_bytes()
        return self


class LocalFileNotificationAdapter:
    def __init__(self, directory: Path) -> None:
        self.directory = directory

    def deliver(self, request: DeliveryRequest) -> DeliveryResult:
        try:
            payload = request.event.to_bytes()
            with (
                SecureDirectory(self.directory, 0o700) as directory,
                directory.lock("notifications.lock"),
            ):
                existing = directory.read("notifications.json", NOTIFICATION_MAX_BYTES, 0o600)
                log = (
                    NotificationLog.model_validate_json(existing)
                    if existing is not None
                    else NotificationLog()
                )
                if existing is not None and canonical(log, NOTIFICATION_MAX_BYTES) != existing:
                    raise ValueError("NONCANONICAL_NOTIFICATION_LOG")
                for event in log.events:
                    if event.event_id == request.event.event_id:
                        return DeliveryResult(
                            code=DeliveryCode.DELIVERED
                            if event.to_bytes() == payload
                            else DeliveryCode.REJECTED
                        )
                if len(log.events) >= NOTIFICATION_MAX_RECORDS:
                    raise LocalFileError(FileCode.CAPACITY_EXCEEDED)
                updated = NotificationLog(events=(*log.events, request.event))
                directory.publish(
                    "notifications.json",
                    canonical(updated, NOTIFICATION_MAX_BYTES),
                    NOTIFICATION_MAX_BYTES,
                    0o600,
                )
            return DeliveryResult(code=DeliveryCode.DELIVERED)
        except (LocalFileError, ValueError):
            return DeliveryResult(code=DeliveryCode.REJECTED)
