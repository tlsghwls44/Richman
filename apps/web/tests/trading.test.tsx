import { renderToStaticMarkup } from "react-dom/server";
import { afterEach, expect, it, vi } from "vitest";
import OrdersPage from "../app/orders/page";
import BatchPage from "../app/orders/batches/[sha]/page";
import OrderPage from "../app/orders/[sha]/page";
import { PublicationCard } from "../components/dashboard-components";
import { batchMeaning, stateMeaning, TradingFailure } from "../components/trading-components";
import { portfolioDemo } from "../lib/portfolio-demo";
import { parsePortfolioDetail } from "../lib/portfolio";
import { demoOrderSha, demoResolvedOrderSha, demoRunSha, noActionPortfolioDemo, ordersDemo, reconciliationDemo, riskBlockedBatchSha, tradingBatchSha, tradingDemo, tradingDemoPortfolioParents } from "../lib/trading-demo";
import { batchStatuses, exactInteger, fetchBatchDetail, fetchBatchHistory, fetchBatchItems, fetchOrderDetail, fetchOrderEvents, fetchReconciliationDetail, fetchReconciliationFindings, fetchReconciliationHistory, findingTypes, omsStates, parseBatchDetail, parseOrderDetail, parseReconciliationDetail } from "../lib/trading";
import type { OMSState } from "../lib/trading";

afterEach(() => vi.unstubAllEnvs());
it("dispatches all eight synthetic Orders / OMS reads before a throwing normal transport", async () => {
  vi.stubEnv("RICHMAN_DEMO_MODE", "synthetic");
  const fetcher = vi.fn(() => { throw new Error("Orders / OMS invoked network transport"); });
  const results = await Promise.all([
    fetchBatchHistory("https://private.invalid", {}, fetcher), fetchBatchDetail(undefined, tradingBatchSha, fetcher),
    fetchBatchItems(undefined, tradingBatchSha, {}, fetcher), fetchOrderDetail(undefined, demoOrderSha, fetcher),
    fetchOrderEvents(undefined, demoOrderSha, {}, fetcher), fetchReconciliationHistory(undefined, {}, fetcher),
    fetchReconciliationDetail(undefined, demoRunSha, fetcher), fetchReconciliationFindings(undefined, demoRunSha, {}, fetcher),
  ]);
  results.forEach((r) => expect(r.state).toBe("loaded"));
  expect(fetcher).not.toHaveBeenCalled();
});
it("preserves exact BigInt quantities and rejects noncanonical integer forms and arithmetic mismatch", () => {
  expect(exactInteger("9007199254740993123456789")).toBe(BigInt("9007199254740993123456789"));
  expect(exactInteger("-9007199254740993123456789", true)).toBe(-BigInt("9007199254740993123456789"));
  for (const bad of ["01", "+1", "-0", "1.0", "1e6", 9007199254740992]) expect(exactInteger(bad, true)).toBeNull();
  for (const fixture of tradingDemo) expect(parseBatchDetail(fixture.detail)).not.toBeNull();
  for (const fixture of ordersDemo) expect(parseOrderDetail(fixture.detail)).not.toBeNull();
  expect(parseOrderDetail({...ordersDemo[0].detail,remaining_quantity:"1"})).toBeNull();
  expect(parseOrderDetail({...ordersDemo[0].detail,requested_quantity:123})).toBeNull();
  expect(parseOrderDetail({...ordersDemo[0].detail,event_count:"0"})).toBeNull();
  expect(parseOrderDetail({...ordersDemo[0].detail,current_state:"PARTIALLY_FILLED"})).toBeNull();
  expect(parseOrderDetail({...ordersDemo[0].detail,reference_close_krw:"0",reference_notional_krw:"0"})).toBeNull();
  const huge = "9007199254740993123456789";
  expect(parseOrderDetail({...ordersDemo[0].detail,requested_quantity:huge,remaining_quantity:huge,reference_close_krw:"1",reference_notional_krw:huge})?.requested_quantity).toBe(huge);
  expect(parseBatchDetail({...tradingDemo[0].detail,blocked_risk_count:"1"})).toBeNull();
  expect(parseBatchDetail({...tradingDemo[0].detail,status:"ready"})).toBeNull();
  expect(parseReconciliationDetail({...reconciliationDemo[0].detail,local_order_count:"0"})).toBeNull();
  expect(parseReconciliationDetail({...reconciliationDemo[0].detail,local_order_count:"0",local_order_sha256s:[]})).toBeNull();
  expect(parseReconciliationDetail({...reconciliationDemo[0].detail,local_order_sha256s:[demoOrderSha,demoOrderSha],local_order_count:"2"})).toBeNull();
  const projected = parseOrderDetail({...ordersDemo[0].detail,account_identifier:"secret",canonical_order:"private"});
  expect(projected).not.toHaveProperty("account_identifier");
  expect(projected).not.toHaveProperty("canonical_order");
});
it("constructs valid complete Batch membership from exact nonzero Portfolio deltas and exact Risk predicates", () => {
  const parents = [...portfolioDemo,noActionPortfolioDemo];
  expect(parsePortfolioDetail(noActionPortfolioDemo.detail)).not.toBeNull();
  expect(noActionPortfolioDemo.detail.previous_portfolio_snapshot_sha256).toBe(tradingDemoPortfolioParents.current);
  expect(noActionPortfolioDemo.deltas.every((d) => d.quantity_delta === "0")).toBe(true);
  expect(new Set(tradingDemo.map((b) => b.detail.status))).toEqual(new Set(batchStatuses));
  for (const b of tradingDemo) {
    const p = parents.find((p) => p.detail.portfolio_snapshot_sha256 === b.detail.portfolio_snapshot_sha256)!;
    const nonzero = p.deltas.filter((d) => d.quantity_delta !== "0");
    expect(b.items.map((i) => i.intent.portfolio_delta_sha256)).toEqual(nonzero.map((d) => d.delta_sha256));
    expect(b.detail.intent_count).toBe(String(nonzero.length));
    const total = nonzero.reduce((sum,d) => sum + BigInt(d.absolute_delta_notional_krw), BigInt(0));
    expect(b.detail.batch_reference_notional_krw).toBe(String(total));
    for (const [index,i] of b.items.entries()) {
      const d = nonzero[index], change = BigInt(d.target_quantity) - BigInt(d.current_quantity);
      expect(i.intent.quantity_delta).toBe(String(change));
      expect(i.intent.side).toBe(change > BigInt(0) ? "BUY" : "SELL");
      expect(i.intent.quantity).toBe(String(change < BigInt(0) ? -change : change));
      expect(i.intent.reference_close_krw).toBe(d.reference_close_krw);
      expect(i.intent.reference_notional_krw).toBe(String(BigInt(i.intent.quantity) * BigInt(d.reference_close_krw)));
      const exceeds = BigInt(i.intent.reference_notional_krw) > BigInt(b.detail.definition.max_order_reference_notional_krw);
      expect(i.risk_decision.disposition).toBe(exceeds ? "BLOCKED" : "PASS");
      expect(i.risk_decision.reason_codes).toEqual(exceeds ? ["ORDER_NOTIONAL_LIMIT"] : []);
      expect(i.risk_decision.batch_reference_notional_krw).toBe(String(total));
      expect(BigInt(i.intent.quantity)).toBeLessThanOrEqual(BigInt(b.detail.definition.max_order_quantity));
      if (b.detail.status === "READY") {
        expect(i.order?.requested_quantity).toBe(i.intent.quantity);
        const o = ordersDemo.find((o) => o.detail.order_sha256 === i.order!.order_sha256)!.detail;
        expect(o.batch_sha256).toBe(b.detail.batch_sha256);
        expect(o.intent_sha256).toBe(i.intent.intent_sha256);
        expect(o.portfolio_snapshot_sha256).toBe(p.detail.portfolio_snapshot_sha256);
      } else expect(i.order).toBeNull();
    }
  }
  const blocked = tradingDemo.find((b) => b.detail.batch_sha256 === riskBlockedBatchSha)!;
  expect(blocked.items.map((i) => i.risk_decision.disposition)).toEqual(["PASS","BLOCKED","PASS"]);
});
it("covers all nine OMS states with legal ordered chains, monotonic fills and partial cancellation nuance", () => {
  expect(new Set(ordersDemo.map((o) => o.detail.current_state))).toEqual(new Set(omsStates));
  for (const {detail,events} of ordersDemo) {
    let state: OMSState = "READY", quantity = BigInt(0), notional = BigInt(0);
    for (const [index,e] of events.entries()) {
      expect(e.event_index).toBe(String(index + 1));
      expect(BigInt(e.cumulative_filled_quantity)).toBeGreaterThanOrEqual(quantity);
      expect(BigInt(e.cumulative_fill_notional_krw)).toBeGreaterThanOrEqual(notional);
      expect(BigInt(e.cumulative_filled_quantity)).toBeLessThanOrEqual(BigInt(detail.requested_quantity));
      if (BigInt(e.cumulative_filled_quantity) === quantity) expect(BigInt(e.cumulative_fill_notional_krw)).toBe(notional);
      if (e.event_type === "SUBMISSION_STARTED") { expect(state).toBe("READY"); expect(e.resulting_state).toBe("SUBMITTING"); }
      if (e.event_type === "SUBMISSION_UNKNOWN") { expect(state).toBe("SUBMITTING"); expect(e.resulting_state).toBe("UNKNOWN"); }
      if (e.event_type === "ACKNOWLEDGED") expect(state).toBe("SUBMITTING");
      if (e.event_type === "CANCEL_REQUESTED") expect(["ACKNOWLEDGED","PARTIALLY_FILLED"]).toContain(state);
      if (e.event_type === "CANCELLED") expect(state).toBe("CANCEL_PENDING");
      if (e.event_type === "FILL_UPDATE") expect(["ACKNOWLEDGED","PARTIALLY_FILLED","CANCEL_PENDING"]).toContain(state);
      if (e.event_type === "REJECTED") expect(state).toBe("SUBMITTING");
      if (e.event_type === "RECONCILIATION_RESOLVED") expect(state).toBe("UNKNOWN");
      if (e.external_order_id) expect(e.external_order_id).toMatch(/^DEMO-EXT-/);
      quantity = BigInt(e.cumulative_filled_quantity); notional = BigInt(e.cumulative_fill_notional_krw); state = e.resulting_state;
    }
    expect(state).toBe(detail.current_state);
    expect(detail.remaining_quantity).toBe(String(BigInt(detail.requested_quantity) - quantity));
    expect(detail.cumulative_fill_notional_krw).toBe(String(notional));
  }
  expect(ordersDemo.some((o) => o.events.some((e,i) => i > 0 && o.events[i-1].resulting_state === "CANCEL_PENDING" && e.event_type === "FILL_UPDATE" && e.resulting_state === "PARTIALLY_FILLED"))).toBe(true);
  expect(ordersDemo.some((o) => o.detail.current_state === "CANCELLED" && BigInt(o.detail.cumulative_filled_quantity) > BigInt(0) && BigInt(o.detail.remaining_quantity) > BigInt(0))).toBe(true);
});
it("keeps reconciliation historical prefixes, classifications, ordered findings and explicit resolution cross-links", () => {
  const run = reconciliationDemo[0];
  expect(new Set(run.findings.map((f) => f.finding_type))).toEqual(new Set(findingTypes));
  expect(run.detail.finding_count).toBe(String(run.findings.length));
  expect(run.findings[0].finding_type).toBe("EXTERNAL_ORPHAN");
  for (const [index,f] of run.findings.entries()) {
    expect(f.finding_index).toBe(String(index + 1));
    if (f.external_order_id) expect(f.external_order_id).toMatch(/^DEMO-EXT-/);
    if (!f.order_sha256) { expect(f.finding_type).toBe("EXTERNAL_ORPHAN"); continue; }
    const local = ordersDemo.find((o) => o.detail.order_sha256 === f.order_sha256)!;
    const prefix = local.events.slice(0,Number(BigInt(f.historical_event_count!)));
    expect(f.historical_local_state).toBe(prefix.at(-1)?.resulting_state ?? "READY");
    expect(f.local_filled_quantity).toBe(prefix.at(-1)?.cumulative_filled_quantity ?? "0");
    if (f.finding_type === "EXTERNAL_MISSING" || f.finding_type === "UNKNOWN_UNRESOLVED") expect(f.external_state).toBeNull();
    if (f.finding_type === "MATCHED") { expect(f.external_state).toBe(f.historical_local_state); expect(f.external_filled_quantity).toBe(f.local_filled_quantity); }
    if (f.finding_type === "STATE_MISMATCH") { expect(f.external_state).not.toBe(f.historical_local_state); expect(f.external_filled_quantity).toBe(f.local_filled_quantity); }
    if (f.finding_type === "QUANTITY_MISMATCH") { expect(f.external_requested_quantity).not.toBe(f.requested_quantity); expect(f.external_state).toBe(f.historical_local_state); }
    if (f.finding_type === "FILL_MISMATCH") expect(f.external_filled_quantity).not.toBe(f.local_filled_quantity);
    if (f.finding_type === "UNKNOWN_RESOLVED") {
      const resolution = local.events[prefix.length];
      expect(f.historical_local_state).toBe("UNKNOWN"); expect(local.detail.current_state).toBe("FILLED");
      expect(resolution.event_index).toBe(String(prefix.length + 1)); expect(resolution.event_sha256).toBe(f.resolution_event_sha256);
      expect(resolution.source_system).toBe("RECONCILIATION"); expect(resolution.source_event_id).toBe(`resolve:${demoRunSha}`);
      expect(resolution.external_order_id).toBe(f.external_order_id); expect(resolution.cumulative_filled_quantity).toBe(f.external_filled_quantity);
      expect(run.detail.resolved_unknown_order_sha256s).toContain(local.detail.order_sha256);
    }
  }
});
it("renders active routes, exact lineage, READY and UNKNOWN meanings, historical findings and read-only controls", async () => {
  vi.stubEnv("RICHMAN_DEMO_MODE", "synthetic");
  const history = renderToStaticMarkup(await OrdersPage({searchParams:Promise.resolve({limit:"1"})}));
  expect(history).toContain(`/orders/batches/${tradingBatchSha}`); expect(history).toContain("Next Batch history page");
  const blocked = renderToStaticMarkup(await BatchPage({params:Promise.resolve({sha:riskBlockedBatchSha}),searchParams:Promise.resolve({})}));
  expect(blocked).toContain(">PASS<"); expect(blocked).toContain(">BLOCKED<"); expect(blocked).toContain("No OMSOrder created");
  const batch = renderToStaticMarkup(await BatchPage({params:Promise.resolve({sha:tradingBatchSha}),searchParams:Promise.resolve({})}));
  expect(batch).toContain(`/portfolio/${tradingDemoPortfolioParents.current}`); expect(batch).toContain(`/orders/${demoOrderSha}`);
  const unknown = renderToStaticMarkup(await OrderPage({params:Promise.resolve({sha:demoOrderSha}),searchParams:Promise.resolve({limit:"1"})}));
  expect(unknown).toContain("Submission outcome is ambiguous"); expect(unknown).toContain("AUTO_RESUBMIT=FORBIDDEN");
  expect(unknown).toContain("Next Order events page"); expect(unknown).toContain("KIS_PAPER_FAKE");
  const ready = renderToStaticMarkup(await OrderPage({params:Promise.resolve({sha:ordersDemo[3].detail.order_sha256}),searchParams:Promise.resolve({})}));
  expect(ready).toContain("Internal OMS identity exists. No submission event is recorded.");
  const run = renderToStaticMarkup(await OrdersPage({searchParams:Promise.resolve({view:"reconciliation",run_sha256:demoRunSha})}));
  for (const f of findingTypes) expect(run).toContain(f);
  expect(run).toContain(`/orders/${demoResolvedOrderSha}`); expect(run).toContain("Historical reconciliation run");
  for (const html of [history,blocked,batch,unknown,ready,run]) {
    expect(html).toContain("DEMO · SYNTHETIC DATA"); expect(html).toContain("No real market or broker data");
    expect(html).not.toMatch(/<button[^>]*>\s*(Submit|Cancel|Replace|Retry|Resubmit|Approve|Reject|Resolve|Reconcile Now|Sync Broker|Trade Now)/);
    expect(html).not.toMatch(/method="(?:post|patch|put|delete)"/i);
  }
  expect(stateMeaning.READY).not.toMatch(/ready to submit|pending broker/i);
  expect(stateMeaning.UNKNOWN).toContain("ambiguous"); expect(batchMeaning.READY).toContain("no broker submission");
});
it("binds synthetic cursor collection, exact parent, filters and page size and preserves safe protected errors", async () => {
  vi.stubEnv("RICHMAN_DEMO_MODE", "synthetic");
  const first = await fetchBatchHistory(undefined,{limit:1});
  if (first.state !== "loaded") throw new Error("Missing synthetic Batch history");
  expect((await fetchBatchHistory(undefined,{limit:1,cursor:first.data.next_cursor!,status:"READY"})).state).toBe("request_rejected");
  expect((await fetchBatchHistory(undefined,{limit:25,cursor:first.data.next_cursor!})).state).toBe("request_rejected");
  expect((await fetchReconciliationHistory(undefined,{limit:1,cursor:first.data.next_cursor!})).state).toBe("request_rejected");
  const items = await fetchBatchItems(undefined,tradingBatchSha,{limit:1});
  if (items.state !== "loaded") throw new Error("Missing synthetic items");
  expect((await fetchBatchItems(undefined,riskBlockedBatchSha,{limit:1,cursor:items.data.next_cursor!})).state).toBe("request_rejected");
  expect((await fetchBatchDetail(undefined,"bad")).state).toBe("request_rejected");
  expect((await fetchOrderDetail(undefined,"ff".repeat(32))).state).toBe("not_found");
  expect((await fetchBatchItems(undefined,tradingBatchSha,{state:"READY"})).state).toBe("request_rejected");
  for (const state of ["not_found","request_rejected","not_configured","database_unavailable","invalid_response","unavailable"] as const) {
    const html = renderToStaticMarkup(<TradingFailure state={state} title="Safe error" />);
    expect(html).toContain('role="status"'); expect(html).not.toMatch(/postgresql:|DATABASE_URL|canonical_bytes|revocation|stack trace/);
  }
});
it("Dashboard links only verified AVAILABLE exact Trading Core metadata", () => {
  const base = {domain:"TRADING_CORE" as const,as_of_date:null,published_at:null,recorded_at:null,exact_sha256:tradingBatchSha,result_grade:"BOUNDED_TRADING_CORE_SIMULATION",logical_id:null,logical_version:null};
  expect(renderToStaticMarkup(<PublicationCard publication={{...base,status:"AVAILABLE"}} />)).toContain(`/orders/batches/${tradingBatchSha}`);
  for (const status of ["NO_DATA","RESTRICTED","AMBIGUOUS"] as const) expect(renderToStaticMarkup(<PublicationCard publication={{...base,status}} />)).not.toContain("href=");
});
it("rejects descending/duplicate timeline indexes and does not forward unexpected nested evidence", async () => {
  vi.stubEnv("RICHMAN_DEMO_MODE", ""); vi.stubEnv("VERCEL_ENV", "");
  const fetcher = vi.fn(async () => new Response(JSON.stringify({items:[ordersDemo[0].events[1],ordersDemo[0].events[0]],next_cursor:null}),{status:200}));
  expect((await fetchOrderEvents("http://127.0.0.1:8000",demoOrderSha,{},fetcher)).state).toBe("invalid_response");
  const badFindings = vi.fn(async () => new Response(JSON.stringify({items:[reconciliationDemo[0].findings[1],reconciliationDemo[0].findings[1]],next_cursor:null}),{status:200}));
  expect((await fetchReconciliationFindings("http://127.0.0.1:8000",demoRunSha,{},badFindings)).state).toBe("invalid_response");
  const source = {...tradingDemo[0].detail,definition:{...tradingDemo[0].detail.definition,private_adapter_payload:"secret"}};
  expect(parseBatchDetail(source)?.definition).not.toHaveProperty("private_adapter_payload");
});
it("keeps unavailable/integrity/read-limit HTTP responses protected and enforces local-only transport", async () => {
  vi.stubEnv("RICHMAN_DEMO_MODE", ""); vi.stubEnv("VERCEL_ENV", "");
  for (const [status,code,state] of [[404,"NOT_FOUND","not_found"],[422,"INVALID_REQUEST","request_rejected"],[503,"DATABASE_UNAVAILABLE","database_unavailable"],[500,"INTEGRITY_FAILURE","unavailable"],[500,"TRADING_CORE_READ_LIMIT_EXCEEDED","unavailable"]] as const) {
    const fetcher = vi.fn(async () => new Response(JSON.stringify({error:{code,message:"protected internal exception details"}}),{status}));
    expect(await fetchOrderDetail("http://127.0.0.1:8000",demoOrderSha,fetcher)).toEqual({state});
  }
  const remote = vi.fn(() => {throw new Error("Private remote request attempted");});
  expect(await fetchBatchHistory("https://private.invalid",{},remote)).toEqual({state:"invalid_response"});
  expect(remote).not.toHaveBeenCalled();
});
