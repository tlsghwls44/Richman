"""Deterministic order-level reconciliation over normalized snapshots."""

from __future__ import annotations

from collections.abc import Mapping, Sequence

from core.market_data.canonical import canonical_sha256
from core.trading.contracts import (
    NormalizedExternalOrderSnapshot,
    OMSOrder,
    OMSState,
    ReconciliationFinding,
    ReconciliationFindingType,
    ReconciliationRun,
)
from core.trading.oms import OMSProjection


def reconcile_orders(
    *,
    orders: Mapping[str, OMSOrder],
    projections: Mapping[str, OMSProjection],
    external_snapshots: Sequence[NormalizedExternalOrderSnapshot],
) -> ReconciliationRun:
    """Compare exact local event projections; return findings without silent correction."""

    external_by_key: dict[str, NormalizedExternalOrderSnapshot] = {}
    for snapshot in external_snapshots:
        if snapshot.order_correlation_key in external_by_key:
            raise ValueError("duplicate external order correlation key")
        external_by_key[snapshot.order_correlation_key] = snapshot

    findings: list[ReconciliationFinding] = []
    resolved: list[str] = []
    for order_sha in sorted(orders):
        if order_sha not in projections:
            raise ValueError("every local OMS order requires a replayed event projection")
        order = orders[order_sha]
        local = projections[order_sha]
        external = external_by_key.pop(order_sha, None)
        if external is None:
            kind = (
                ReconciliationFindingType.UNKNOWN_UNRESOLVED
                if local.state == OMSState.UNKNOWN
                else ReconciliationFindingType.EXTERNAL_MISSING
            )
            findings.append(ReconciliationFinding(finding_type=kind, order_sha256=order_sha))
            continue

        mismatch_codes: list[str] = []
        if external.requested_quantity != order.requested_quantity:
            findings.append(
                ReconciliationFinding(
                    finding_type=ReconciliationFindingType.QUANTITY_MISMATCH,
                    order_sha256=order_sha,
                    external_order_id=external.external_order_id,
                )
            )
            mismatch_codes.append("QUANTITY_MISMATCH")

        if local.state == OMSState.UNKNOWN:
            if not mismatch_codes and external.state in {
                OMSState.ACKNOWLEDGED,
                OMSState.PARTIALLY_FILLED,
                OMSState.FILLED,
                OMSState.CANCEL_PENDING,
                OMSState.CANCELLED,
                OMSState.REJECTED,
            }:
                findings.append(
                    ReconciliationFinding(
                        finding_type=ReconciliationFindingType.UNKNOWN_RESOLVED,
                        order_sha256=order_sha,
                        external_order_id=external.external_order_id,
                    )
                )
                resolved.append(order_sha)
            else:
                findings.append(
                    ReconciliationFinding(
                        finding_type=ReconciliationFindingType.UNKNOWN_UNRESOLVED,
                        order_sha256=order_sha,
                        external_order_id=external.external_order_id,
                    )
                )
            continue

        if (
            external.cumulative_filled_quantity != local.cumulative_filled_quantity
            or external.cumulative_fill_notional_krw != local.cumulative_fill_notional_krw
        ):
            findings.append(
                ReconciliationFinding(
                    finding_type=ReconciliationFindingType.FILL_MISMATCH,
                    order_sha256=order_sha,
                    external_order_id=external.external_order_id,
                )
            )
            mismatch_codes.append("FILL_MISMATCH")

        if external.state != local.state:
            findings.append(
                ReconciliationFinding(
                    finding_type=ReconciliationFindingType.STATE_MISMATCH,
                    order_sha256=order_sha,
                    external_order_id=external.external_order_id,
                )
            )
            mismatch_codes.append("STATE_MISMATCH")
        if not mismatch_codes:
            findings.append(
                ReconciliationFinding(
                    finding_type=ReconciliationFindingType.MATCHED,
                    order_sha256=order_sha,
                    external_order_id=external.external_order_id,
                )
            )

    for key, snapshot in sorted(external_by_key.items()):
        findings.append(
            ReconciliationFinding(
                finding_type=ReconciliationFindingType.EXTERNAL_ORPHAN,
                order_sha256=None,
                external_order_id=snapshot.external_order_id,
                detail_codes=(key,),
            )
        )
    findings.sort(
        key=lambda item: (
            item.order_sha256 or "",
            item.finding_type.value,
            item.external_order_id or "",
            item.detail_codes,
        )
    )
    input_identity = {
        "local_order_states": tuple(
            (
                key,
                projections[key].state,
                projections[key].cumulative_filled_quantity,
                projections[key].cumulative_fill_notional_krw,
                tuple(event.event_sha256 for event in projections[key].events),
            )
            for key in sorted(orders)
        ),
        "external_snapshots": tuple(
            sorted(external_snapshots, key=lambda item: item.order_correlation_key)
        ),
    }
    input_sha = canonical_sha256(input_identity)
    identity = {
        "reconciliation_input_sha256": input_sha,
        "reconciliation_policy_version": "ORDER_RECONCILIATION_V1",
        "findings": tuple(findings),
        "resolved_unknown_order_sha256s": tuple(sorted(resolved)),
    }
    return ReconciliationRun(
        reconciliation_input_sha256=input_sha,
        reconciliation_policy_version="ORDER_RECONCILIATION_V1",
        findings=tuple(findings),
        resolved_unknown_order_sha256s=tuple(sorted(resolved)),
        reconciliation_run_sha256=canonical_sha256(identity),
    )
