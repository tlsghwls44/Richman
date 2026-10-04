"""Versioned journal with strict validation and a single-writer filesystem lock."""

from __future__ import annotations

from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path
from typing import Literal, Self
from uuid import UUID

from pydantic import Field, model_validator

from core.notifications.contracts import AlertEvent, AlertReason, DeliveryCode
from core.observability.contracts import Environment, Fingerprint, Record, Utc, canonical
from core.observability.files import FileCode, LocalFileError, SecureDirectory

JOURNAL_MAX_BYTES = 256 * 1024
REASON_CAPACITY = 16
PENDING_CAPACITY = 32


class ResolvedSummary(Record):
    lifecycle_id: UUID
    first_at: Utc
    resolved_at: Utc
    occurrence_count: int = Field(ge=1, le=2**63 - 1)


class Lifecycle(Record):
    reason: AlertReason
    lifecycle_id: UUID
    active: bool
    first_at: Utc
    latest_at: Utc
    occurrence_count: int = Field(ge=1, le=2**63 - 1)
    cooldown_until: Utc
    last_evidence_key: Fingerprint
    epoch_fingerprint: Fingerprint | None = None
    generation: int | None = Field(default=None, ge=1)
    last_resolved_at: Utc | None = None
    last_resolved: ResolvedSummary | None = None

    @model_validator(mode="after")
    def chronology(self) -> Self:
        if self.latest_at < self.first_at or (not self.active and self.last_resolved_at is None):
            raise ValueError("INVALID_LIFECYCLE")
        if (self.last_resolved_at is None) != (self.last_resolved is None):
            raise ValueError("INVALID_RESOLVED_SUMMARY")
        if self.last_resolved is not None and (
            self.last_resolved.resolved_at != self.last_resolved_at
            or self.last_resolved.first_at > self.last_resolved.resolved_at
        ):
            raise ValueError("INVALID_RESOLVED_SUMMARY")
        return self


class AttemptRecord(Record):
    number: int = Field(ge=1, le=3)
    attempted_at: Utc
    result: DeliveryCode


class PendingEvent(Record):
    event: AlertEvent
    due_at: Utc
    attempts: tuple[AttemptRecord, ...] = Field(default=(), max_length=3)
    terminal: bool = False

    @model_validator(mode="after")
    def ordered_attempts(self) -> Self:
        if tuple(a.number for a in self.attempts) != tuple(range(1, len(self.attempts) + 1)):
            raise ValueError("INVALID_ATTEMPT_SEQUENCE")
        if any(
            b.attempted_at < a.attempted_at
            for a, b in zip(self.attempts, self.attempts[1:], strict=False)
        ):
            raise ValueError("INVALID_ATTEMPT_TIME")
        if any(a.result == DeliveryCode.DELIVERED for a in self.attempts[:-1]):
            raise ValueError("ATTEMPT_AFTER_SUCCESS")
        if self.terminal and not (
            len(self.attempts) == 3
            or (self.attempts and self.attempts[-1].result == DeliveryCode.DELIVERED)
        ):
            raise ValueError("INVALID_TERMINAL_RESULT")
        self.event.to_bytes()
        return self


class JournalState(Record):
    schema_version: Literal[1] = 1
    environment: Environment
    scope_fingerprint: Fingerprint
    last_clock_at: Utc
    last_observed_at: Utc | None = None
    current_epoch: Fingerprint | None = None
    prior_epoch: Fingerprint | None = None
    generation: int | None = Field(default=None, ge=1)
    acquired_at: Utc | None = None
    lifecycles: tuple[Lifecycle, ...] = Field(default=(), max_length=REASON_CAPACITY)
    pending: tuple[PendingEvent, ...] = Field(default=(), max_length=PENDING_CAPACITY)
    # One terminal result per reason is retained, never an unbounded history.
    last_delivery: tuple[PendingEvent, ...] = Field(default=(), max_length=REASON_CAPACITY)

    @model_validator(mode="after")
    def coherent(self) -> Self:
        if len({s.reason for s in self.lifecycles}) != len(self.lifecycles):
            raise ValueError("DUPLICATE_REASON")
        if len({p.event.event_id for p in self.pending}) != len(self.pending):
            raise ValueError("DUPLICATE_PENDING_EVENT")
        if len({p.event.reason_code for p in self.last_delivery}) != len(self.last_delivery):
            raise ValueError("DUPLICATE_DELIVERY_RESULT")
        if any(
            p.event.environment != self.environment for p in (*self.pending, *self.last_delivery)
        ):
            raise ValueError("INVALID_ENVIRONMENT_BINDING")
        if self.last_observed_at is not None and self.last_observed_at > self.last_clock_at:
            raise ValueError("INVALID_JOURNAL_CLOCK")
        reasons = {s.reason for s in self.lifecycles}
        if any(p.event.reason_code not in reasons for p in (*self.pending, *self.last_delivery)):
            raise ValueError("ORPHAN_EVENT")
        if any(not p.terminal for p in self.last_delivery):
            raise ValueError("NONTERMINAL_DELIVERY_RESULT")
        return self


class JournalSession:
    def __init__(self, directory: SecureDirectory, state: JournalState) -> None:
        self.directory, self.state = directory, state

    def save(self, state: JournalState) -> None:
        try:
            data = canonical(state, JOURNAL_MAX_BYTES)
        except ValueError:
            raise LocalFileError(FileCode.INVALID_STATE) from None
        self.directory.publish("alerts.json", data, JOURNAL_MAX_BYTES, 0o600)
        self.state = state


class AlertJournal:
    def __init__(self, directory: Path) -> None:
        self.directory = directory

    @contextmanager
    def open(self, initial: JournalState) -> Iterator[JournalSession]:
        with SecureDirectory(self.directory, 0o700) as directory, directory.lock():
            raw = directory.read("alerts.json", JOURNAL_MAX_BYTES, 0o600)
            try:
                state = JournalState.model_validate_json(raw) if raw is not None else initial
                if raw is not None and canonical(state, JOURNAL_MAX_BYTES) != raw:
                    raise ValueError("NONCANONICAL_JOURNAL")
            except ValueError:
                raise LocalFileError(FileCode.INVALID_STATE) from None
            if (state.scope_fingerprint, state.environment) != (
                initial.scope_fingerprint,
                initial.environment,
            ):
                raise LocalFileError(FileCode.SCOPE_MISMATCH)
            yield JournalSession(directory, state)
