import Link from "next/link";
import { ScopeBanner } from "./design-system";
import { StatusBadge } from "./status-badge";
import type { BatchStatus, OMSState, TradingOptions } from "../lib/trading";
import type { ResearchFetchResult } from "../lib/backend";

export function TradingScope() {
  return <ScopeBanner title="BOUNDED_TRADING_CORE_SIMULATION" tone="warning">Read-only Phase 9 internal Intent, bounded reference-notional Risk, immutable OMS identities and historical comparison evidence. READY means internal OMS identities exist. It does not mean submitted, broker accepted, PAPER active or LIVE active. No authenticated KIS connection or execution capability is enabled.</ScopeBanner>;
}
export const stateMeaning: Record<OMSState, string> = {
  READY: "Internal OMS identity exists. No submission event is recorded.",
  SUBMITTING: "The admitted event chain records a submission start. It does not establish broker acceptance.",
  ACKNOWLEDGED: "The admitted normalized event chain records acknowledgement within bounded simulation authority.",
  PARTIALLY_FILLED: "The admitted event chain records positive partial cumulative fills. A partial fill after CANCEL_PENDING also projects this state.",
  FILLED: "The admitted event chain records the full requested quantity within bounded simulation authority.",
  CANCEL_PENDING: "The admitted event chain records a cancellation request. Cancellation is not yet established.",
  CANCELLED: "The admitted event chain records cancellation. Previously recorded partial fills remain part of the evidence.",
  REJECTED: "The admitted event chain records rejection within bounded simulation authority.",
  UNKNOWN: "Submission outcome is ambiguous. UNKNOWN is not proof of no submission, no external order or a safe retry.",
};
export const batchMeaning: Record<BatchStatus, string> = {
  NO_ACTION: "This valid Portfolio transition has no nonzero deltas: zero Intents, RiskDecisions and OMSOrders.",
  RISK_BLOCKED: "At least one actual RiskDecision is BLOCKED. All Intents have decisions; all-or-nothing Batch Risk creates zero OMSOrders. Individual PASS decisions retain their actual disposition.",
  READY: "Every bounded RiskDecision is PASS. One internal OMS identity exists per Intent; no broker submission is implied.",
};
export function StateBadge({ state }: { state: OMSState }) {
  return <StatusBadge tone={state === "UNKNOWN" ? "notice" : state === "FILLED" ? "success" : "info"}>{state}</StatusBadge>;
}
export function BatchBadge({ status }: { status: BatchStatus }) {
  return <StatusBadge tone={status === "RISK_BLOCKED" ? "notice" : "info"}>{status}</StatusBadge>;
}
export function ExactInteger({ value, label }: { value: string; label?: string }) {
  return <code className="exact-integer" aria-label={label ? `${label}: ${value}` : undefined}>{value}</code>;
}
export function TradingFailure({ state, title }: { state: ResearchFetchResult<unknown>["state"]; title: string }) {
  const message = state === "not_found" ? "The exact record is missing, restricted or outside authorized local scope."
    : state === "request_rejected" ? "The identity, filter or page cursor is invalid. Review the values."
    : state === "not_configured" ? "Configure the local API connection to read verified Trading Core evidence."
    : state === "database_unavailable" ? "The local database is unavailable."
    : state === "invalid_response" ? "The response did not pass the bounded display contract."
    : "Complete authorized Trading Core evidence could not be safely loaded.";
  return <div className="error-state" role="status"><span className="error-symbol" aria-hidden="true">!</span><div><h3>{title}</h3><p>{message}</p></div></div>;
}
export function readQuery(query: Record<string, string | string[] | undefined>, names: string[], prefix = ""): TradingOptions {
  const options: TradingOptions = {};
  for (const name of names) {
    const value = query[`${prefix}${name}`];
    if (value) options[name] = Array.isArray(value) ? value[0] : value;
  }
  options.limit ??= 25;
  return options;
}
export function TradingViews({ reconciliation = false }: { reconciliation?: boolean }) {
  return <nav className="trading-views" aria-label="Orders views"><Link className="pagination-link" href="/orders" aria-current={reconciliation ? undefined : "page"}>Batch history</Link><Link className="pagination-link" href="/orders?view=reconciliation" aria-current={reconciliation ? "page" : undefined}>Reconciliation history</Link></nav>;
}
export function PageSize({ value, name = "limit", history = false }: { value: string | number | undefined; name?: string; history?: boolean }) {
  return <label>Page size<select name={name} defaultValue={String(value ?? "25")}><option value="1">1</option><option value="25">25</option><option value={history ? "50" : "100"}>{history ? "50" : "100"}</option></select></label>;
}
export function ExternalReference({ value }: { value: string | null }) {
  return value ? <span className="trading-external"><span>Adapter / simulation reference</span><code className="sha-value">{value}</code></span> : <span>No recorded external reference</span>;
}
