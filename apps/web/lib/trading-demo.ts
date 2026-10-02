// Invented, deterministic display fixtures only. No transport or private payloads.
import { portfolioDemo, portfolioSha, portfolioGenesisSha } from "./portfolio-demo";
import type { BatchDetail, BatchItem, OMSState, OrderDetail, OrderEvent, ReconciliationDetail, ReconciliationFinding, TradingDefinition } from "./trading";
import type { PortfolioDelta } from "./portfolio";

export const tradingBatchSha = "1".repeat(64);
export const riskBlockedBatchSha = "2".repeat(64);
export const noActionBatchSha = "0".repeat(64);
export const demoOrderSha = "a1".padEnd(64, "0");
export const demoResolvedOrderSha = "a3".padEnd(64, "0");
export const demoRunSha = "d1".padEnd(64, "0");
const id = (prefix: string) => prefix.padEnd(64, "0");
const grade = "BOUNDED_TRADING_CORE_SIMULATION" as const;
const created = "2026-09-28T10:00:00Z";
const latest = portfolioDemo[0], genesis = portfolioDemo[1];
// An unchanged successor of the accepted synthetic Portfolio: every delta is zero.
// It is detail-addressable for NO_ACTION lineage without changing prior history examples.
export const noActionPortfolioSha = id("04");
export const noActionPortfolioDemo = {
  detail: { ...latest.detail, portfolio_snapshot_sha256: noActionPortfolioSha, as_of_date: "2026-09-27",
    published_at: "2026-09-27T09:00:00Z", previous_portfolio_snapshot_sha256: portfolioSha,
    previous_cash_krw: latest.detail.ending_cash_krw, gross_trade_notional_krw: "0", turnover: { numerator: "0", denominator: "1" },
    delta_count: String(latest.holdings.length), constraint_summary: { ...latest.detail.constraint_summary, delta_count: String(latest.holdings.length) } },
  holdings: latest.holdings.map((h) => ({ ...h, reference_date: "2026-09-27" })),
  sectors: latest.sectors,
  deltas: latest.holdings.map((h): PortfolioDelta => ({ market: h.market, short_code: h.short_code,
    current_quantity: h.target_quantity, target_quantity: h.target_quantity, quantity_delta: "0",
    absolute_delta_notional_krw: "0", reference_close_krw: h.reference_close_krw,
    reference_date: "2026-09-27", daily_evidence_sha256: h.daily_evidence_sha256,
    reference_price_policy: h.reference_price_policy, delta_sha256: h.holding_sha256 })),
};
function definition(prefix: string, orderCap = "100000000000000000"): TradingDefinition {
  return { definition_sha256: id(`${prefix}d`), trading_core_id: `trading.synthetic.${prefix}`, trading_core_version: "v1",
    intent_policy_version: "NONZERO_PORTFOLIO_DELTA_V1", risk_policy_version: "BOUNDED_REFERENCE_NOTIONAL_RISK_V1",
    batch_risk_policy: "ALL_OR_NOTHING_BATCH_RISK_V1", oms_state_machine_version: "OMS_STATE_MACHINE_V1",
    reconciliation_policy_version: "ORDER_RECONCILIATION_V1", max_intent_count: "20", max_order_quantity: "100000000000000",
    max_order_reference_notional_krw: orderCap, max_batch_reference_notional_krw: "100000000000000000",
    allowed_markets: ["KOSPI", "KOSDAQ"] };
}
function batch(identity: string, prefix: string, previous: boolean, status: BatchDetail["status"], timestamp: string, orderCap?: string) {
  const p = status === "NO_ACTION" ? noActionPortfolioDemo : previous ? genesis : latest;
  const def = definition(prefix, orderCap), deltas = p.deltas.filter((d) => d.quantity_delta !== "0");
  const total = deltas.reduce((sum,d) => sum + BigInt(d.absolute_delta_notional_krw), BigInt(0));
  const items: BatchItem[] = deltas.map((d,index) => {
    const signed = BigInt(d.quantity_delta), quantity = signed < BigInt(0) ? -signed : signed;
    const blocked = BigInt(d.absolute_delta_notional_krw) > BigInt(def.max_order_reference_notional_krw);
    return { intent: { intent_sha256: id(`${prefix}${index + 1}1`), portfolio_delta_sha256: d.delta_sha256,
      market: d.market, short_code: d.short_code, current_quantity: d.current_quantity, target_quantity: d.target_quantity,
      quantity_delta: d.quantity_delta, side: signed > BigInt(0) ? "BUY" : "SELL", quantity: String(quantity),
      reference_close_krw: d.reference_close_krw, reference_notional_krw: d.absolute_delta_notional_krw },
    risk_decision: { decision_sha256: id(`${prefix}${index + 1}2`), disposition: blocked ? "BLOCKED" : "PASS",
      reason_codes: blocked ? ["ORDER_NOTIONAL_LIMIT"] : [], risk_policy_version: "BOUNDED_REFERENCE_NOTIONAL_RISK_V1",
      checked_reference_notional_krw: d.absolute_delta_notional_krw, batch_reference_notional_krw: String(total), batch_intent_count: String(deltas.length) },
    order: status === "READY" ? { order_sha256: id(`${prefix}${index + 1}`), requested_quantity: String(quantity) } : null };
  });
  const detail: BatchDetail = { batch_sha256: identity, portfolio_snapshot_sha256: p.detail.portfolio_snapshot_sha256,
    definition_sha256: def.definition_sha256, definition: def, status, as_of_date: p.detail.as_of_date, created_at: timestamp,
    result_grade: grade, intent_count: String(items.length), risk_decision_count: String(items.length),
    oms_order_count: status === "READY" ? String(items.length) : "0", batch_reference_notional_krw: String(total),
    passed_risk_count: String(items.filter((i) => i.risk_decision.disposition === "PASS").length),
    blocked_risk_count: String(items.filter((i) => i.risk_decision.disposition === "BLOCKED").length),
    dataset_id: p.detail.dataset_id, dataset_version: p.detail.dataset_version, manifest_sha256: p.detail.manifest_sha256,
    materialization_sha256: p.detail.materialization_sha256, ranking_snapshot_sha256: p.detail.ranking_snapshot_sha256,
    sector_regime_snapshot_sha256: p.detail.sector_regime_snapshot_sha256 };
  return { detail, items };
}
export const tradingDemo = [
  batch(tradingBatchSha, "a", false, "READY", created),
  batch(riskBlockedBatchSha, "e", false, "RISK_BLOCKED", "2026-09-28T09:00:00Z", "3000000000000000"),
  batch(noActionBatchSha, "f", false, "NO_ACTION", "2026-09-28T08:00:00Z"),
  batch(id("b"), "b", true, "READY", "2026-09-27T10:00:00Z"),
  batch(id("c"), "c", false, "READY", "2026-09-27T09:00:00Z"),
  batch(id("9"), "9", true, "READY", "2026-09-26T10:00:00Z"),
];
function order(parent: typeof tradingDemo[number], index: number, plan: [OrderEvent["event_type"], OMSState, bigint?][]) {
  const item = parent.items[index], intent = item.intent, identity = item.order!.order_sha256;
  const quantity = BigInt(intent.quantity), close = BigInt(intent.reference_close_krw);
  const events: OrderEvent[] = plan.map(([event_type,resulting_state,fill = BigInt(0)],index) => ({
    event_sha256: id(`${identity.slice(0,2)}${index + 1}e`), event_index: String(index + 1),
    source_system: event_type === "RECONCILIATION_RESOLVED" ? "RECONCILIATION" : "KIS_PAPER_FAKE",
    source_event_id: event_type === "RECONCILIATION_RESOLVED" ? `resolve:${demoRunSha}` : `DEMO-EVENT-${identity.slice(0,2)}-${index + 1}`,
    event_type, resulting_state, external_order_id: event_type === "SUBMISSION_STARTED" || event_type === "SUBMISSION_UNKNOWN" ? null : `DEMO-EXT-${identity.slice(0,2).toUpperCase()}-INVENTED-REFERENCE`,
    cumulative_filled_quantity: String(fill), cumulative_fill_notional_krw: String(fill * close) }));
  const last = events.at(-1), filled = BigInt(last?.cumulative_filled_quantity ?? "0");
  const detail: OrderDetail = { order_sha256: identity, batch_sha256: parent.detail.batch_sha256,
    intent_sha256: intent.intent_sha256, portfolio_snapshot_sha256: parent.detail.portfolio_snapshot_sha256,
    market: intent.market, short_code: intent.short_code, side: intent.side, requested_quantity: intent.quantity,
    reference_close_krw: intent.reference_close_krw, reference_notional_krw: intent.reference_notional_krw,
    result_grade: grade, current_state: last?.resulting_state ?? "READY", cumulative_filled_quantity: String(filled),
    cumulative_fill_notional_krw: String(filled * close), remaining_quantity: String(quantity - filled),
    event_count: String(events.length), auto_resubmit: "FORBIDDEN", reconciliation_runs: [] };
  return { detail, events };
}
const a = tradingDemo[0], b = tradingDemo[3], c = tradingDemo[4], r = tradingDemo[5];
const start: [OrderEvent["event_type"], OMSState] = ["SUBMISSION_STARTED", "SUBMITTING"];
const ack: [OrderEvent["event_type"], OMSState] = ["ACKNOWLEDGED", "ACKNOWLEDGED"];
const half = (parent: typeof a, index: number) => BigInt(parent.items[index].intent.quantity) / BigInt(2);
export const ordersDemo = [
  order(a, 0, [start, ["SUBMISSION_UNKNOWN", "UNKNOWN"]]),
  order(a, 1, [start, ack, ["FILL_UPDATE", "PARTIALLY_FILLED", half(a,1)], ["CANCEL_REQUESTED", "CANCEL_PENDING", half(a,1)], ["CANCELLED", "CANCELLED", half(a,1)]]),
  order(a, 2, [start, ["SUBMISSION_UNKNOWN", "UNKNOWN"], ["RECONCILIATION_RESOLVED", "FILLED", BigInt(a.items[2].intent.quantity)]]),
  order(b, 0, []), order(b, 1, [start]), order(b, 2, [start, ack]),
  // The partial fill after CANCEL_PENDING intentionally projects PARTIALLY_FILLED.
  order(c, 0, [start, ack, ["CANCEL_REQUESTED", "CANCEL_PENDING"], ["FILL_UPDATE", "PARTIALLY_FILLED", half(c,0)]]),
  order(c, 1, [start, ack, ["FILL_UPDATE", "FILLED", BigInt(c.items[1].intent.quantity)]]),
  order(c, 2, [start, ack, ["CANCEL_REQUESTED", "CANCEL_PENDING"]]),
  order(r, 0, [start, ["REJECTED", "REJECTED"]]), order(r, 1, []), order(r, 2, [start, ack]),
];
function finding(index: number, kind: ReconciliationFinding["finding_type"], local: typeof ordersDemo[number] | null,
  externalState: OMSState | null, externalQty?: bigint, externalFill?: bigint): ReconciliationFinding {
  const historical = kind === "UNKNOWN_RESOLVED" ? local!.events.slice(0,2).at(-1) : local?.events.at(-1);
  const requested = local ? BigInt(local.detail.requested_quantity) : BigInt(10);
  const fill = externalFill ?? BigInt(historical?.cumulative_filled_quantity ?? "0");
  return { finding_index: String(index), finding_type: kind, order_sha256: local?.detail.order_sha256 ?? null,
    external_order_id: externalState === null ? null : `DEMO-EXT-RECON-${index}-INVENTED-REFERENCE`,
    historical_local_state: local ? historical?.resulting_state ?? "READY" : null, external_state: externalState,
    requested_quantity: local?.detail.requested_quantity ?? null, external_requested_quantity: externalState === null ? null : String(externalQty ?? requested),
    local_filled_quantity: local ? historical?.cumulative_filled_quantity ?? "0" : null,
    external_filled_quantity: externalState === null ? null : String(fill),
    local_fill_notional_krw: local ? historical?.cumulative_fill_notional_krw ?? "0" : null,
    external_fill_notional_krw: externalState === null ? null : String(fill * BigInt(local?.detail.reference_close_krw ?? "100")),
    historical_event_count: local ? kind === "UNKNOWN_RESOLVED" ? "2" : local.detail.event_count : null,
    resolution_event_sha256: kind === "UNKNOWN_RESOLVED" ? local!.events[2].event_sha256 : null };
}
const findings = [
  finding(1, "MATCHED", ordersDemo[3], "READY"),
  finding(2, "EXTERNAL_MISSING", ordersDemo[5], null),
  finding(3, "EXTERNAL_ORPHAN", null, "ACKNOWLEDGED"),
  finding(4, "STATE_MISMATCH", ordersDemo[8], "ACKNOWLEDGED"),
  finding(5, "QUANTITY_MISMATCH", ordersDemo[4], "SUBMITTING", BigInt(ordersDemo[4].detail.requested_quantity) + BigInt(1)),
  finding(6, "FILL_MISMATCH", ordersDemo[6], "PARTIALLY_FILLED", undefined, half(c,0) / BigInt(2)),
  finding(7, "UNKNOWN_UNRESOLVED", ordersDemo[0], null),
  finding(8, "UNKNOWN_RESOLVED", ordersDemo[2], "FILLED", undefined, BigInt(ordersDemo[2].detail.requested_quantity)),
];
// Resolution must bind the same normalized external identity recorded in the run.
ordersDemo[2].events[2].external_order_id = findings.find((f) => f.finding_type === "UNKNOWN_RESOLVED")!.external_order_id;
findings.sort((left,right) => {
  const a = [left.order_sha256 ?? "", left.finding_type, left.external_order_id ?? ""].join("\0");
  const b = [right.order_sha256 ?? "", right.finding_type, right.external_order_id ?? ""].join("\0");
  return a < b ? -1 : a > b ? 1 : 0;
});
findings.forEach((f,index) => { f.finding_index = String(index + 1); });
const localIds = findings.flatMap((f) => f.order_sha256 ? [f.order_sha256] : []).sort();
export const reconciliationDemo: { detail: ReconciliationDetail; findings: ReconciliationFinding[] }[] = [{
  detail: { reconciliation_run_sha256: demoRunSha, reconciliation_input_sha256: id("d2"),
    reconciliation_policy_version: "ORDER_RECONCILIATION_V1", created_at: "2026-09-28T11:00:00Z",
    finding_count: String(findings.length), local_order_count: String(localIds.length), resolved_unknown_count: "1",
    local_order_sha256s: localIds, batch_sha256s: [a.detail.batch_sha256,b.detail.batch_sha256,c.detail.batch_sha256].sort(),
    resolved_unknown_order_sha256s: [demoResolvedOrderSha] }, findings,
}];
ordersDemo.forEach((o) => { if (localIds.includes(o.detail.order_sha256)) o.detail.reconciliation_runs = [{ reconciliation_run_sha256: demoRunSha, created_at: reconciliationDemo[0].detail.created_at }]; });

type Response = { status: number; body: unknown };
type Row = Record<string, unknown>;
function page(rows: Row[], url: URL, allowed: string[], history: boolean): Response {
  const q = url.searchParams;
  if ([...q.keys()].some((key) => ![...allowed,"limit","cursor"].includes(key))) return {status:422,body:null};
  const limitRaw = q.get("limit") ?? "25", limit = Number(limitRaw);
  if (!/^[1-9][0-9]*$/.test(limitRaw) || !Number.isInteger(limit) || limit > (history ? 50 : 100)) return {status:422,body:null};
  const enumFilters: Record<string,readonly string[]> = { status:["NO_ACTION","RISK_BLOCKED","READY"], market:["KOSPI","KOSDAQ"], side:["BUY","SELL"], risk_disposition:["PASS","BLOCKED"], event_type:["SUBMISSION_STARTED","ACKNOWLEDGED","FILL_UPDATE","CANCEL_REQUESTED","CANCELLED","REJECTED","SUBMISSION_UNKNOWN","RECONCILIATION_RESOLVED"], resulting_state:["READY","SUBMITTING","ACKNOWLEDGED","PARTIALLY_FILLED","FILLED","CANCEL_PENDING","CANCELLED","REJECTED","UNKNOWN"], finding_type:["MATCHED","EXTERNAL_MISSING","EXTERNAL_ORPHAN","STATE_MISMATCH","QUANTITY_MISMATCH","FILL_MISMATCH","UNKNOWN_UNRESOLVED","UNKNOWN_RESOLVED"], result_grade:[grade] };
  for (const [key,value] of q) {
    if (enumFilters[key] && !enumFilters[key].includes(value)) return {status:422,body:null};
    if (key.endsWith("sha256") && !/^[0-9a-f]{64}$/.test(value)) return {status:422,body:null};
    if (key === "as_of_date" && !/^\d{4}-\d{2}-\d{2}$/.test(value)) return {status:422,body:null};
    if (["created_from","created_to"].includes(key) && !Number.isFinite(Date.parse(value))) return {status:422,body:null};
  }
  const normalized = new URLSearchParams(q); normalized.delete("cursor"); normalized.set("limit",String(limit)); normalized.sort();
  const signature = Buffer.from(`${url.pathname}?${normalized}`).toString("base64url");
  let offset = 0;
  if (q.has("cursor")) {
    const match = /^demo-trading\.([A-Za-z0-9_-]+)\.([1-9][0-9]*)$/.exec(q.get("cursor")!);
    if (!match || match[1] !== signature || !Number.isSafeInteger(Number(match[2]))) return {status:422,body:null};
    offset = Number(match[2]);
  }
  const filtered = rows.filter((row) => [...q].every(([key,value]) => {
    if (["limit","cursor"].includes(key)) return true;
    if (key === "created_from") return Date.parse(String(row.created_at)) >= Date.parse(value);
    if (key === "created_to") return Date.parse(String(row.created_at)) <= Date.parse(value);
    if (key === "batch_sha256") return Array.isArray(row.batch_sha256s) && row.batch_sha256s.includes(value);
    if (key === "order_sha256" && Array.isArray(row.local_order_sha256s)) return row.local_order_sha256s.includes(value);
    if (key === "finding_type" && Array.isArray(row.finding_types)) return row.finding_types.includes(value);
    if (object(row.intent)) return key === "risk_disposition" ? object(row.risk_decision) && row.risk_decision.disposition === value : row.intent[key] === value;
    return row[key] === value;
  }));
  if (offset > filtered.length) return {status:422,body:null};
  return {status:200,body:{items:filtered.slice(offset,offset+limit),next_cursor:offset + limit < filtered.length ? `demo-trading.${signature}.${offset+limit}` : null}};
}
function object(v: unknown): v is Row { return v !== null && typeof v === "object" && !Array.isArray(v); }
export function tradingSyntheticResponse(url: URL): Response | null {
  const [,api,v1,collection,identity,child,...extra] = url.pathname.split("/");
  if (api !== "api" || v1 !== "v1" || !["trading-batches","orders","reconciliation-runs"].includes(collection)) return null;
  if (extra.length || (identity && !/^[0-9a-f]{64}$/.test(identity))) return {status:422,body:null};
  if (collection === "trading-batches") {
    if (!identity) return page(tradingDemo.map(({detail}) => ({...detail})),url,["portfolio_snapshot_sha256","definition_sha256","status","as_of_date","result_grade","created_from","created_to"],true);
    const fixture = tradingDemo.find(({detail}) => detail.batch_sha256 === identity);
    if (!fixture) return {status:404,body:null};
    if (!child) return url.searchParams.size ? {status:422,body:null} : {status:200,body:fixture.detail};
    if (child === "items") return page(fixture.items.map((i) => ({...i})),url,["market","short_code","side","risk_disposition"],false);
  }
  if (collection === "orders") {
    const fixture = ordersDemo.find(({detail}) => detail.order_sha256 === identity);
    if (!fixture) return {status:404,body:null};
    if (!child) return url.searchParams.size ? {status:422,body:null} : {status:200,body:fixture.detail};
    if (child === "events") return page(fixture.events.map((e) => ({...e})),url,["event_type","resulting_state"],false);
  }
  if (collection === "reconciliation-runs") {
    if (!identity) return page(reconciliationDemo.map(({detail,findings}) => ({...detail,finding_types:findings.map((f) => f.finding_type)})),url,["batch_sha256","order_sha256","finding_type","created_from","created_to"],true);
    const fixture = reconciliationDemo.find(({detail}) => detail.reconciliation_run_sha256 === identity);
    if (!fixture) return {status:404,body:null};
    if (!child) return url.searchParams.size ? {status:422,body:null} : {status:200,body:fixture.detail};
    if (child === "findings") return page(fixture.findings.map((f) => ({...f})),url,["finding_type","order_sha256"],false);
  }
  return {status:404,body:null};
}
export const tradingDemoPortfolioParents = { current: portfolioSha, genesis: portfolioGenesisSha, noAction: noActionPortfolioSha };
