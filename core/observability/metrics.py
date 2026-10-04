"""Deterministic Prometheus Gauges from qualified snapshots only."""

from __future__ import annotations

from core.observability.contracts import Availability, ObservationSnapshot
from core.operations.contracts import WorkerState

PROMETHEUS_MAX_BYTES = 64 * 1024
FAMILIES = (
    ("observation_timestamp_seconds", "UTC time of this observation."),
    ("observation_available", "Qualified current Worker state evidence is available."),
    ("db_check_success", "The bounded database observation check succeeded."),
    ("db_check_duration_seconds", "Monotonic duration of the database observation attempt."),
    ("state", "Qualified Worker state, one hot; no trading readiness claim."),
    ("heartbeat_age_seconds", "DB time elapsed since exact-owner progress."),
    ("heartbeat_fresh", "Exact-owner progress is younger than the Worker threshold."),
    ("ownership_valid", "The durable lease is unreleased and unexpired."),
    ("lease_generation", "Generation of the qualified durable lease."),
    ("recovery_complete", "Persisted completion flag for current fresh progress."),
    ("recovery_summary_available", "Qualified completed recovery counts are available."),
    ("recovery_summary_timestamp_seconds", "UTC time of the qualified completed checkpoint."),
    ("recovery_order_count", "Orders in the qualified completed recovery summary."),
    ("recovery_event_count", "Events in the qualified completed recovery summary."),
    ("unknown_order_count", "UNKNOWN orders in the qualified completed recovery summary."),
    ("submitting_order_count", "SUBMITTING orders in the qualified completed recovery summary."),
    ("authority_error_count", "Authority errors in the qualified completed recovery summary."),
)


def _number(value: int | float | bool) -> str:
    if isinstance(value, bool):
        return "1" if value else "0"
    if isinstance(value, int):
        return str(value)
    return format(value, ".17g")


def render(snapshot: ObservationSnapshot) -> bytes:
    snapshot.to_bytes()
    available = snapshot.worker_availability == Availability.AVAILABLE
    counts = snapshot.counts
    values: dict[str, int | float | bool | None] = {
        "observation_timestamp_seconds": snapshot.observed_at.timestamp(),
        "observation_available": available,
        "db_check_success": snapshot.db_success,
        "db_check_duration_seconds": snapshot.db_duration_seconds,
        "heartbeat_age_seconds": snapshot.heartbeat_age_seconds
        if snapshot.progress_qualified
        else None,
        "heartbeat_fresh": snapshot.heartbeat_fresh if snapshot.progress_qualified else None,
        "ownership_valid": snapshot.ownership_valid if snapshot.binding_checked else None,
        "lease_generation": snapshot.generation if snapshot.binding_checked else None,
        "recovery_complete": snapshot.recovery_complete
        if snapshot.current_fresh_progress
        else None,
        "recovery_summary_available": snapshot.recovery_availability == Availability.AVAILABLE,
        "recovery_summary_timestamp_seconds": snapshot.completed_at.timestamp()
        if snapshot.completed_at
        else None,
        "recovery_order_count": counts.order_count if counts else None,
        "recovery_event_count": counts.event_count if counts else None,
        "unknown_order_count": counts.unknown_order_count if counts else None,
        "submitting_order_count": counts.submitting_order_count if counts else None,
        "authority_error_count": counts.authority_error_count if counts else None,
    }
    lines: list[str] = []
    for suffix, help_text in FAMILIES:
        samples: list[tuple[str, int | float | bool]] = []
        label = f'environment="{snapshot.environment}"'
        if suffix == "state":
            if available:
                samples = [
                    (label + f',state="{state.value}"', state == snapshot.state)
                    for state in WorkerState
                ]
        elif values[suffix] is not None:
            value = values[suffix]
            assert value is not None
            samples = [(label, value)]
        if samples:
            name = "richman_worker_" + suffix
            lines.extend((f"# HELP {name} {help_text}", f"# TYPE {name} gauge"))
            lines.extend(f"{name}{{{labels}}} {_number(value)}" for labels, value in samples)
    data = ("\n".join(lines) + "\n").encode("utf-8")
    if len(data) > PROMETHEUS_MAX_BYTES:
        raise ValueError("PROMETHEUS_SIZE_LIMIT")
    return data
