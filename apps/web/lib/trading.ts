import { requestResearch } from "./backend";
import type { ResearchFetchResult } from "./backend";

export const tradingGrade = "BOUNDED_TRADING_CORE_SIMULATION" as const;
export const batchStatuses = ["NO_ACTION", "RISK_BLOCKED", "READY"] as const;
export const omsStates = ["READY", "SUBMITTING", "ACKNOWLEDGED", "PARTIALLY_FILLED", "FILLED", "CANCEL_PENDING", "CANCELLED", "REJECTED", "UNKNOWN"] as const;
export const eventTypes = ["SUBMISSION_STARTED", "ACKNOWLEDGED", "FILL_UPDATE", "CANCEL_REQUESTED", "CANCELLED", "REJECTED", "SUBMISSION_UNKNOWN", "RECONCILIATION_RESOLVED"] as const;
export const findingTypes = ["MATCHED", "EXTERNAL_MISSING", "EXTERNAL_ORPHAN", "STATE_MISMATCH", "QUANTITY_MISMATCH", "FILL_MISMATCH", "UNKNOWN_UNRESOLVED", "UNKNOWN_RESOLVED"] as const;
export const riskReasons = ["MARKET_NOT_ALLOWED", "QUANTITY_LIMIT", "ORDER_NOTIONAL_LIMIT", "BATCH_NOTIONAL_LIMIT", "INTENT_COUNT_LIMIT", "SHORT_CREATION_FORBIDDEN", "PORTFOLIO_AUTHORITY_INVALID"] as const;
export type OMSState = typeof omsStates[number];
export type BatchStatus = typeof batchStatuses[number];
export type TradingOptions = Record<string, string | number | undefined>;
export interface TradingPage<T> { items: T[]; next_cursor: string | null }
export interface TradingDefinition {
  definition_sha256: string; trading_core_id: string; trading_core_version: string;
  intent_policy_version: "NONZERO_PORTFOLIO_DELTA_V1";
  risk_policy_version: "BOUNDED_REFERENCE_NOTIONAL_RISK_V1";
  batch_risk_policy: "ALL_OR_NOTHING_BATCH_RISK_V1";
  oms_state_machine_version: "OMS_STATE_MACHINE_V1";
  reconciliation_policy_version: "ORDER_RECONCILIATION_V1";
  max_intent_count: string; max_order_quantity: string; max_order_reference_notional_krw: string;
  max_batch_reference_notional_krw: string; allowed_markets: string[];
}
export interface BatchHistoryItem {
  batch_sha256: string; portfolio_snapshot_sha256: string; definition_sha256: string;
  status: BatchStatus; as_of_date: string; created_at: string; result_grade: typeof tradingGrade;
  intent_count: string; risk_decision_count: string; oms_order_count: string;
}
export interface BatchDetail extends BatchHistoryItem {
  definition: TradingDefinition; batch_reference_notional_krw: string; passed_risk_count: string;
  blocked_risk_count: string; dataset_id: string; dataset_version: string; manifest_sha256: string;
  materialization_sha256: string; ranking_snapshot_sha256: string; sector_regime_snapshot_sha256: string;
}
export interface TradingIntent {
  intent_sha256: string; portfolio_delta_sha256: string; market: string; short_code: string;
  current_quantity: string; target_quantity: string; quantity_delta: string; side: "BUY" | "SELL";
  quantity: string; reference_close_krw: string; reference_notional_krw: string;
}
export interface RiskDecision {
  decision_sha256: string; disposition: "PASS" | "BLOCKED"; reason_codes: typeof riskReasons[number][];
  risk_policy_version: "BOUNDED_REFERENCE_NOTIONAL_RISK_V1"; checked_reference_notional_krw: string;
  batch_reference_notional_krw: string; batch_intent_count: string;
}
export interface BatchItem { intent: TradingIntent; risk_decision: RiskDecision; order: { order_sha256: string; requested_quantity: string } | null }
export interface ReconciliationReference { reconciliation_run_sha256: string; created_at: string }
export interface OrderDetail {
  order_sha256: string; batch_sha256: string; intent_sha256: string; portfolio_snapshot_sha256: string;
  market: string; short_code: string; side: "BUY" | "SELL"; requested_quantity: string;
  reference_close_krw: string; reference_notional_krw: string; result_grade: typeof tradingGrade;
  current_state: OMSState; cumulative_filled_quantity: string; cumulative_fill_notional_krw: string;
  remaining_quantity: string; event_count: string; auto_resubmit: "FORBIDDEN";
  reconciliation_runs: ReconciliationReference[];
}
export interface OrderEvent {
  event_sha256: string; event_index: string; source_system: string; source_event_id: string;
  event_type: typeof eventTypes[number]; external_order_id: string | null; resulting_state: OMSState;
  cumulative_filled_quantity: string; cumulative_fill_notional_krw: string;
}
export interface ReconciliationHistoryItem {
  reconciliation_run_sha256: string; reconciliation_input_sha256: string;
  reconciliation_policy_version: "ORDER_RECONCILIATION_V1"; created_at: string;
  finding_count: string; local_order_count: string; resolved_unknown_count: string;
}
export interface ReconciliationDetail extends ReconciliationHistoryItem {
  local_order_sha256s: string[]; batch_sha256s: string[]; resolved_unknown_order_sha256s: string[];
}
export interface ReconciliationFinding {
  finding_index: string; finding_type: typeof findingTypes[number]; order_sha256: string | null;
  external_order_id: string | null; historical_local_state: OMSState | null; external_state: OMSState | null;
  requested_quantity: string | null; external_requested_quantity: string | null;
  local_filled_quantity: string | null; external_filled_quantity: string | null;
  local_fill_notional_krw: string | null; external_fill_notional_krw: string | null;
  historical_event_count: string | null; resolution_event_sha256: string | null;
}

type Check = (v: unknown) => boolean;
type Shape = Record<string, Check>;
const text: Check = (v) => typeof v === "string" && v.trim().length > 0;
const uint: Check = (v) => typeof v === "string" && /^(0|[1-9][0-9]*)$/.test(v);
const sint: Check = (v) => typeof v === "string" && /^(0|-?[1-9][0-9]*)$/.test(v);
const sha: Check = (v) => typeof v === "string" && /^[0-9a-f]{64}$/.test(v);
const date: Check = (v) => typeof v === "string" && /^\d{4}-\d{2}-\d{2}$/.test(v) && Number.isFinite(Date.parse(v));
const timestamp: Check = (v) => typeof v === "string" && /(?:Z|[+-]\d{2}:\d{2})$/.test(v) && Number.isFinite(Date.parse(v));
const oneOf = (values: readonly string[]): Check => (v) => typeof v === "string" && values.includes(v);
const nullable = (check: Check): Check => (v) => v === null || check(v);
const array = (check: Check, max: number): Check => (v) => Array.isArray(v) && v.length <= max && v.every(check);
function object(v: unknown): v is Record<string, unknown> { return v !== null && typeof v === "object" && !Array.isArray(v); }
function matches(v: unknown, shape: Shape): boolean { return object(v) && Object.entries(shape).every(([k, check]) => check(v[k])); }
function project<T>(v: unknown, shape: Shape): T | null {
  return matches(v, shape) && object(v) ? Object.fromEntries(Object.keys(shape).map((k) => [k, v[k]])) as T : null;
}
export function exactInteger(v: unknown, signed = false): bigint | null {
  return (signed ? sint(v) : uint(v)) ? BigInt(v as string) : null;
}
const grade = oneOf([tradingGrade]);
const state = oneOf(omsStates), market = oneOf(["KOSPI", "KOSDAQ"]), side = oneOf(["BUY", "SELL"]);
const definitionShape: Shape = {
  definition_sha256: sha, trading_core_id: text, trading_core_version: text,
  intent_policy_version: oneOf(["NONZERO_PORTFOLIO_DELTA_V1"]), risk_policy_version: oneOf(["BOUNDED_REFERENCE_NOTIONAL_RISK_V1"]),
  batch_risk_policy: oneOf(["ALL_OR_NOTHING_BATCH_RISK_V1"]), oms_state_machine_version: oneOf(["OMS_STATE_MACHINE_V1"]),
  reconciliation_policy_version: oneOf(["ORDER_RECONCILIATION_V1"]), max_intent_count: uint,
  max_order_quantity: uint, max_order_reference_notional_krw: uint, max_batch_reference_notional_krw: uint,
  allowed_markets: (v) => array(market, 2)(v) && (v as string[]).length > 0 && new Set(v as string[]).size === (v as string[]).length,
};
const batchShape: Shape = { batch_sha256: sha, portfolio_snapshot_sha256: sha, definition_sha256: sha,
  status: oneOf(batchStatuses), as_of_date: date, created_at: timestamp, result_grade: grade,
  intent_count: uint, risk_decision_count: uint, oms_order_count: uint };
const batchDetailShape: Shape = { ...batchShape, definition: (v) => matches(v, definitionShape),
  batch_reference_notional_krw: uint, passed_risk_count: uint, blocked_risk_count: uint,
  dataset_id: text, dataset_version: text, manifest_sha256: sha, materialization_sha256: sha,
  ranking_snapshot_sha256: sha, sector_regime_snapshot_sha256: sha };
export function parseBatchDetail(v: unknown): BatchDetail | null {
  const result = project<BatchDetail>(v, batchDetailShape);
  if (!result) return null;
  result.definition = project<TradingDefinition>(result.definition, definitionShape)!;
  if (result.definition_sha256 !== result.definition.definition_sha256 ||
      BigInt(result.passed_risk_count) + BigInt(result.blocked_risk_count) !== BigInt(result.risk_decision_count)) return null;
  if (result.intent_count !== result.risk_decision_count ||
      (result.status === "NO_ACTION" && [result.intent_count,result.oms_order_count,result.batch_reference_notional_krw].some((s) => s !== "0")) ||
      (result.status === "RISK_BLOCKED" && (result.oms_order_count !== "0" || result.blocked_risk_count === "0")) ||
      (result.status === "READY" && (result.intent_count === "0" || result.oms_order_count !== result.intent_count || result.blocked_risk_count !== "0"))) return null;
  return result;
}
const intentShape: Shape = { intent_sha256: sha, portfolio_delta_sha256: sha, market, short_code: text,
  current_quantity: uint, target_quantity: uint, quantity_delta: sint, side, quantity: uint,
  reference_close_krw: uint, reference_notional_krw: uint };
const decisionShape: Shape = { decision_sha256: sha, disposition: oneOf(["PASS", "BLOCKED"]),
  reason_codes: array(oneOf(riskReasons), riskReasons.length), risk_policy_version: oneOf(["BOUNDED_REFERENCE_NOTIONAL_RISK_V1"]),
  checked_reference_notional_krw: uint, batch_reference_notional_krw: uint, batch_intent_count: uint };
const orderReferenceShape: Shape = { order_sha256: sha, requested_quantity: uint };
function parseBatchItem(v: unknown): BatchItem | null {
  if (!object(v)) return null;
  const intent = project<TradingIntent>(v.intent, intentShape), decision = project<RiskDecision>(v.risk_decision, decisionShape);
  const order = v.order === null ? null : project<BatchItem["order"]>(v.order, orderReferenceShape);
  if (!intent || !decision || (v.order !== null && !order)) return null;
  const delta = BigInt(intent.quantity_delta), quantity = BigInt(intent.quantity);
  if (delta === BigInt(0) || delta !== BigInt(intent.target_quantity) - BigInt(intent.current_quantity) ||
      quantity !== (delta < BigInt(0) ? -delta : delta) || intent.side !== (delta > BigInt(0) ? "BUY" : "SELL") ||
      BigInt(intent.reference_close_krw) <= BigInt(0) ||
      BigInt(intent.reference_notional_krw) !== quantity * BigInt(intent.reference_close_krw) ||
      decision.checked_reference_notional_krw !== intent.reference_notional_krw ||
      (decision.disposition === "PASS") !== (decision.reason_codes.length === 0) ||
      (order && (decision.disposition !== "PASS" || order.requested_quantity !== intent.quantity))) return null;
  return { intent, risk_decision: decision, order };
}
const referenceShape: Shape = { reconciliation_run_sha256: sha, created_at: timestamp };
const orderShape: Shape = { order_sha256: sha, batch_sha256: sha, intent_sha256: sha, portfolio_snapshot_sha256: sha,
  market, short_code: text, side, requested_quantity: uint, reference_close_krw: uint, reference_notional_krw: uint,
  result_grade: grade, current_state: state, cumulative_filled_quantity: uint, cumulative_fill_notional_krw: uint,
  remaining_quantity: uint, event_count: uint, auto_resubmit: oneOf(["FORBIDDEN"]),
  reconciliation_runs: array((v) => matches(v, referenceShape), 64) };
export function parseOrderDetail(v: unknown): OrderDetail | null {
  const result = project<OrderDetail>(v, orderShape);
  if (!result || BigInt(result.requested_quantity) <= BigInt(0) ||
      BigInt(result.requested_quantity) - BigInt(result.cumulative_filled_quantity) !== BigInt(result.remaining_quantity) ||
      BigInt(result.reference_notional_krw) !== BigInt(result.requested_quantity) * BigInt(result.reference_close_krw) ||
      BigInt(result.reference_close_krw) <= BigInt(0) ||
      BigInt(result.cumulative_fill_notional_krw) < BigInt(result.cumulative_filled_quantity) ||
      (result.cumulative_filled_quantity === "0") !== (result.cumulative_fill_notional_krw === "0") ||
      (result.event_count === "0") !== (result.current_state === "READY") ||
      (["READY","SUBMITTING","ACKNOWLEDGED","REJECTED","UNKNOWN"].includes(result.current_state) && result.cumulative_filled_quantity !== "0") ||
      (result.current_state === "PARTIALLY_FILLED" && (result.cumulative_filled_quantity === "0" || result.remaining_quantity === "0")) ||
      (result.current_state === "FILLED" && result.remaining_quantity !== "0")) return null;
  result.reconciliation_runs = result.reconciliation_runs.map((r) => project<ReconciliationReference>(r, referenceShape)!);
  return result;
}
const eventShape: Shape = { event_sha256: sha, event_index: (v) => uint(v) && v !== "0", source_system: text,
  source_event_id: text, event_type: oneOf(eventTypes), external_order_id: nullable(text), resulting_state: state,
  cumulative_filled_quantity: uint, cumulative_fill_notional_krw: uint };
const runShape: Shape = { reconciliation_run_sha256: sha, reconciliation_input_sha256: sha,
  reconciliation_policy_version: oneOf(["ORDER_RECONCILIATION_V1"]), created_at: timestamp,
  finding_count: uint, local_order_count: uint, resolved_unknown_count: uint };
const runDetailShape: Shape = { ...runShape, local_order_sha256s: array(sha, 256), batch_sha256s: array(sha, 64),
  resolved_unknown_order_sha256s: array(sha, 256) };
export function parseReconciliationDetail(v: unknown): ReconciliationDetail | null {
  const result = project<ReconciliationDetail>(v, runDetailShape);
  if (!result || result.local_order_sha256s.length === 0 || result.batch_sha256s.length === 0 ||
      new Set(result.local_order_sha256s).size !== result.local_order_sha256s.length ||
      new Set(result.batch_sha256s).size !== result.batch_sha256s.length ||
      new Set(result.resolved_unknown_order_sha256s).size !== result.resolved_unknown_order_sha256s.length ||
      BigInt(result.local_order_count) !== BigInt(result.local_order_sha256s.length) ||
      BigInt(result.resolved_unknown_count) !== BigInt(result.resolved_unknown_order_sha256s.length) ||
      result.resolved_unknown_order_sha256s.some((s) => !result.local_order_sha256s.includes(s))) return null;
  return result;
}
const findingShape: Shape = { finding_index: (v) => uint(v) && v !== "0", finding_type: oneOf(findingTypes),
  order_sha256: nullable(sha), external_order_id: nullable(text), historical_local_state: nullable(state),
  external_state: nullable(state), requested_quantity: nullable(uint), external_requested_quantity: nullable(uint),
  local_filled_quantity: nullable(uint), external_filled_quantity: nullable(uint), local_fill_notional_krw: nullable(uint),
  external_fill_notional_krw: nullable(uint), historical_event_count: nullable(uint), resolution_event_sha256: nullable(sha) };
function pageParser<T>(parser: (v: unknown) => T | null, max = 100) {
  return (v: unknown): TradingPage<T> | null => {
    if (!object(v) || !Array.isArray(v.items) || v.items.length > max || !nullable(text)(v.next_cursor)) return null;
    const items = v.items.map(parser);
    return items.some((item) => item === null) ? null : { items: items as T[], next_cursor: v.next_cursor as string | null };
  };
}
function parseEventPage(v: unknown) {
  const page = pageParser((v) => project<OrderEvent>(v, eventShape))(v);
  if (!page || page.items.some((event,index) => index > 0 && BigInt(page.items[index-1].event_index) >= BigInt(event.event_index))) return null;
  return page;
}
function parseFindingPage(v: unknown) {
  const page = pageParser((v) => project<ReconciliationFinding>(v, findingShape))(v);
  if (!page || page.items.some((finding,index) => index > 0 && BigInt(page.items[index-1].finding_index) >= BigInt(finding.finding_index))) return null;
  return page;
}
function query(options: TradingOptions) {
  const params = new URLSearchParams();
  Object.entries(options).forEach(([k,v]) => { if (v !== undefined && v !== "") params.set(k, String(v)); });
  return params.size ? `?${params}` : "";
}
function request<T>(base: string | undefined, path: string, parser: (v: unknown) => T | null, fetcher: typeof fetch) {
  return requestResearch(base, path, parser, fetcher);
}
export function fetchBatchHistory(base: string | undefined, options: TradingOptions = {}, fetcher: typeof fetch = fetch): Promise<ResearchFetchResult<TradingPage<BatchHistoryItem>>> {
  return request(base, `/api/v1/trading-batches${query(options)}`, pageParser((v) => project<BatchHistoryItem>(v, batchShape), 50), fetcher);
}
export function fetchBatchDetail(base: string | undefined, identity: string, fetcher: typeof fetch = fetch) {
  return request(base, `/api/v1/trading-batches/${encodeURIComponent(identity)}`, parseBatchDetail, fetcher);
}
export function fetchBatchItems(base: string | undefined, identity: string, options: TradingOptions = {}, fetcher: typeof fetch = fetch) {
  return request(base, `/api/v1/trading-batches/${encodeURIComponent(identity)}/items${query(options)}`, pageParser(parseBatchItem), fetcher);
}
export function fetchOrderDetail(base: string | undefined, identity: string, fetcher: typeof fetch = fetch) {
  return request(base, `/api/v1/orders/${encodeURIComponent(identity)}`, parseOrderDetail, fetcher);
}
export function fetchOrderEvents(base: string | undefined, identity: string, options: TradingOptions = {}, fetcher: typeof fetch = fetch) {
  return request(base, `/api/v1/orders/${encodeURIComponent(identity)}/events${query(options)}`, parseEventPage, fetcher);
}
export function fetchReconciliationHistory(base: string | undefined, options: TradingOptions = {}, fetcher: typeof fetch = fetch) {
  return request(base, `/api/v1/reconciliation-runs${query(options)}`, pageParser((v) => project<ReconciliationHistoryItem>(v, runShape), 50), fetcher);
}
export function fetchReconciliationDetail(base: string | undefined, identity: string, fetcher: typeof fetch = fetch) {
  return request(base, `/api/v1/reconciliation-runs/${encodeURIComponent(identity)}`, parseReconciliationDetail, fetcher);
}
export function fetchReconciliationFindings(base: string | undefined, identity: string, options: TradingOptions = {}, fetcher: typeof fetch = fetch) {
  return request(base, `/api/v1/reconciliation-runs/${encodeURIComponent(identity)}/findings${query(options)}`, parseFindingPage, fetcher);
}
