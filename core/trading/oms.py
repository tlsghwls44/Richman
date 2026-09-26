"""Event-sourced OMS state machine with deterministic replay."""

from __future__ import annotations

from dataclasses import dataclass

from core.market_data.canonical import canonical_sha256
from core.trading.contracts import (
    NormalizedExecutionObservation,
    OMSEvent,
    OMSEventType,
    OMSOrder,
    OMSState,
)


class OMSStateError(ValueError):
    """An observation is invalid for the exact current OMS state."""


class OMSDuplicateConflictError(OMSStateError):
    """A source event ID was reused with different canonical semantics."""


@dataclass(frozen=True, slots=True)
class OMSProjection:
    state: OMSState
    cumulative_filled_quantity: int
    cumulative_fill_notional_krw: int
    events: tuple[OMSEvent, ...]


def _next_state(
    *,
    previous: OMSState,
    event_type: OMSEventType,
    old_filled: int,
    filled: int,
    requested: int,
) -> OMSState:
    if event_type == OMSEventType.SUBMISSION_STARTED and previous == OMSState.READY:
        if filled != old_filled:
            raise OMSStateError("submission start cannot change fills")
        return OMSState.SUBMITTING
    if event_type == OMSEventType.ACKNOWLEDGED and previous == OMSState.SUBMITTING:
        if filled != old_filled:
            raise OMSStateError("acknowledgement cannot change fills")
        return OMSState.ACKNOWLEDGED
    if event_type == OMSEventType.ACKNOWLEDGED and previous in {
        OMSState.ACKNOWLEDGED,
        OMSState.PARTIALLY_FILLED,
        OMSState.CANCEL_PENDING,
    }:
        if filled != old_filled:
            raise OMSStateError("acknowledgement cannot change fills")
        return previous
    if event_type == OMSEventType.FILL_UPDATE and previous in {
        OMSState.ACKNOWLEDGED,
        OMSState.PARTIALLY_FILLED,
        OMSState.CANCEL_PENDING,
    }:
        if filled == 0:
            raise OMSStateError("zero fill cannot create a fill-state transition")
        return OMSState.FILLED if filled == requested else OMSState.PARTIALLY_FILLED
    if event_type == OMSEventType.CANCEL_REQUESTED and previous in {
        OMSState.ACKNOWLEDGED,
        OMSState.PARTIALLY_FILLED,
    }:
        if filled != old_filled:
            raise OMSStateError("cancel request cannot change fills")
        return OMSState.CANCEL_PENDING
    if event_type == OMSEventType.CANCELLED and previous == OMSState.CANCEL_PENDING:
        if filled != old_filled:
            raise OMSStateError("cancel confirmation cannot change fills")
        return OMSState.CANCELLED
    if event_type == OMSEventType.REJECTED and previous == OMSState.SUBMITTING:
        if filled != old_filled:
            raise OMSStateError("submission rejection cannot change fills")
        return OMSState.REJECTED
    if event_type == OMSEventType.SUBMISSION_UNKNOWN and previous == OMSState.SUBMITTING:
        if filled != old_filled:
            raise OMSStateError("ambiguous submission cannot change fills")
        return OMSState.UNKNOWN
    if event_type == OMSEventType.RECONCILIATION_RESOLVED and previous == OMSState.UNKNOWN:
        if filled == requested:
            return OMSState.FILLED
        if filled > 0:
            return OMSState.PARTIALLY_FILLED
        raise OMSStateError("UNKNOWN resolution requires positive external order evidence")
    raise OMSStateError(f"invalid OMS transition {previous} -> {event_type}")


def replay_oms_events(order: OMSOrder, events: tuple[OMSEvent, ...]) -> OMSProjection:
    """Rebuild the sole authoritative OMS state from contiguous immutable events."""

    state = OMSState.READY
    filled = 0
    notional = 0
    source_event_ids: set[str] = set()
    for expected_index, event in enumerate(events, start=1):
        if event.order_sha256 != order.order_sha256 or event.event_index != expected_index:
            raise OMSStateError("OMS event order identity or contiguous index is invalid")
        if event.source_event_id in source_event_ids:
            raise OMSStateError("OMS source event ID must be unique within an order")
        source_event_ids.add(event.source_event_id)
        if event.cumulative_filled_quantity < filled:
            raise OMSStateError("cumulative fill quantity must be monotonic")
        if event.cumulative_fill_notional_krw < notional:
            raise OMSStateError("cumulative fill notional must be monotonic")
        if (
            event.cumulative_filled_quantity == filled
            and event.cumulative_fill_notional_krw != notional
        ):
            raise OMSStateError("fill notional cannot change without a quantity increase")
        if event.cumulative_filled_quantity > order.requested_quantity:
            raise OMSStateError("cumulative fill quantity exceeds requested quantity")
        if event.cumulative_fill_notional_krw < event.cumulative_filled_quantity:
            raise OMSStateError("cumulative fill notional is implausible for filled quantity")
        if event.event_type == OMSEventType.RECONCILIATION_RESOLVED:
            if state != OMSState.UNKNOWN:
                raise OMSStateError("reconciliation resolution is only valid for UNKNOWN")
            if event.cumulative_filled_quantity == order.requested_quantity:
                resulting = OMSState.FILLED
            elif event.cumulative_filled_quantity > 0 and event.resulting_state in {
                OMSState.PARTIALLY_FILLED,
                OMSState.CANCEL_PENDING,
                OMSState.CANCELLED,
            }:
                resulting = event.resulting_state
            elif event.cumulative_filled_quantity == 0 and event.resulting_state in {
                OMSState.ACKNOWLEDGED,
                OMSState.CANCEL_PENDING,
                OMSState.CANCELLED,
                OMSState.REJECTED,
            }:
                resulting = event.resulting_state
            else:
                raise OMSStateError("UNKNOWN resolution lacks authoritative external evidence")
        else:
            resulting = _next_state(
                previous=state,
                event_type=event.event_type,
                old_filled=filled,
                filled=event.cumulative_filled_quantity,
                requested=order.requested_quantity,
            )
        if resulting != event.resulting_state:
            raise OMSStateError("persisted event resulting state differs from transition policy")
        state = resulting
        filled = event.cumulative_filled_quantity
        notional = event.cumulative_fill_notional_krw
    return OMSProjection(state, filled, notional, events)


def make_event(
    *,
    order: OMSOrder,
    previous: OMSProjection,
    observation: NormalizedExecutionObservation,
    event_index: int,
    resolving_unknown_to: OMSState | None = None,
) -> OMSEvent:
    """Validate one normalized observation and create its canonical immutable event."""

    if observation.cumulative_filled_quantity < previous.cumulative_filled_quantity:
        raise OMSStateError("cumulative fill quantity must not decrease")
    if observation.cumulative_fill_notional_krw < previous.cumulative_fill_notional_krw:
        raise OMSStateError("cumulative fill notional must not decrease")
    if observation.cumulative_filled_quantity == previous.cumulative_filled_quantity:
        if observation.cumulative_fill_notional_krw != previous.cumulative_fill_notional_krw:
            raise OMSStateError("fill notional cannot change without a quantity increase")
    if observation.cumulative_filled_quantity > order.requested_quantity:
        raise OMSStateError("overfill exceeds requested OMS quantity")
    if observation.event_type == OMSEventType.RECONCILIATION_RESOLVED:
        if resolving_unknown_to not in {
            OMSState.ACKNOWLEDGED,
            OMSState.PARTIALLY_FILLED,
            OMSState.FILLED,
            OMSState.CANCEL_PENDING,
            OMSState.CANCELLED,
            OMSState.REJECTED,
        }:
            raise OMSStateError("UNKNOWN resolution requires explicit external state evidence")
        quantity = observation.cumulative_filled_quantity
        if quantity == order.requested_quantity:
            if resolving_unknown_to != OMSState.FILLED:
                raise OMSStateError("full external fill requires FILLED state")
            expected = OMSState.FILLED
        elif quantity > 0:
            if resolving_unknown_to not in {
                OMSState.PARTIALLY_FILLED,
                OMSState.CANCEL_PENDING,
                OMSState.CANCELLED,
            }:
                raise OMSStateError("external state conflicts with UNKNOWN resolution fill")
            expected = resolving_unknown_to
        else:
            if resolving_unknown_to not in {
                OMSState.ACKNOWLEDGED,
                OMSState.CANCEL_PENDING,
                OMSState.CANCELLED,
                OMSState.REJECTED,
            }:
                raise OMSStateError("external state conflicts with zero-fill UNKNOWN resolution")
            expected = resolving_unknown_to
    else:
        resolving_unknown_to = None
        expected = _next_state(
            previous=previous.state,
            event_type=observation.event_type,
            old_filled=previous.cumulative_filled_quantity,
            filled=observation.cumulative_filled_quantity,
            requested=order.requested_quantity,
        )
    values = {
        "order_sha256": order.order_sha256,
        "event_index": event_index,
        "source_system": observation.source_system,
        "source_event_id": observation.source_event_id,
        "event_type": observation.event_type,
        "external_order_id": observation.external_order_id,
        "reason_code": observation.reason_code,
        "cumulative_filled_quantity": observation.cumulative_filled_quantity,
        "cumulative_fill_notional_krw": observation.cumulative_fill_notional_krw,
        "resulting_state": expected,
    }
    return OMSEvent(**values, event_sha256=canonical_sha256(values))  # type: ignore[arg-type]
