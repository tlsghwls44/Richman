import Link from "next/link";
import { AppShell } from "../../components/app-shell";
import { MetadataList, PageHeader, SectionHeading } from "../../components/dashboard-components";
import { Provenance, ScopeBanner } from "../../components/design-system";
import { PortfolioPagination, PortfolioTable, portfolioHref } from "../../components/portfolio-components";
import { formatPublishedAt } from "../../components/research-components";
import { BatchBadge, ExactInteger, ExternalReference, PageSize, StateBadge, TradingFailure, TradingScope, TradingViews, readQuery } from "../../components/trading-components";
import { batchStatuses, fetchBatchHistory, fetchReconciliationDetail, fetchReconciliationFindings, fetchReconciliationHistory, findingTypes } from "../../lib/trading";
import { runtimeIdentity } from "../../lib/runtime";

export const dynamic = "force-dynamic";
type Query = Record<string, string | string[] | undefined>;
export default async function OrdersPage({ searchParams }: { searchParams: Promise<Query> }) {
  const query = await searchParams;
  return <AppShell active="orders" environment={runtimeIdentity().environment}>
    <PageHeader eyebrow="Bounded Trading Core evidence" title="Orders / OMS" description="Inspect immutable internal OMS identities, complete replayed event state and historical reconciliation evidence. Every surface is read only." />
    <TradingScope /><TradingViews reconciliation={query.view === "reconciliation"} />
    {query.view === "reconciliation" ? await ReconciliationView({ query }) : await BatchHistory({ query })}
  </AppShell>;
}
async function BatchHistory({ query }: { query: Query }) {
  const options = readQuery(query, ["portfolio_snapshot_sha256","definition_sha256","status","as_of_date","result_grade","created_from","created_to","limit","cursor"]);
  const result = await fetchBatchHistory(process.env.API_BASE_URL, options);
  return <section className="content-section" aria-labelledby="batch-history-title"><SectionHeading title="Batch history" titleId="batch-history-title" />
    <p className="section-description">Created time descending, then exact Batch SHA ascending. A recent record does not identify a globally current or active execution Batch.</p>
    <form action="/orders" method="get" className="research-filter-form portfolio-filter">
      <label>Portfolio SHA<input name="portfolio_snapshot_sha256" maxLength={64} defaultValue={String(options.portfolio_snapshot_sha256 ?? "")} /></label>
      <label>Definition SHA<input name="definition_sha256" maxLength={64} defaultValue={String(options.definition_sha256 ?? "")} /></label>
      <label>Batch status<select name="status" defaultValue={String(options.status ?? "")}><option value="">All Batch statuses</option>{batchStatuses.map((s) => <option key={s}>{s}</option>)}</select></label>
      <label>As-of date<input type="date" name="as_of_date" defaultValue={String(options.as_of_date ?? "")} /></label>
      <label>Result grade<select name="result_grade" defaultValue={String(options.result_grade ?? "")}><option value="">Accepted bounded grade</option><option>BOUNDED_TRADING_CORE_SIMULATION</option></select></label>
      <label>Created from (UTC)<input name="created_from" placeholder="2026-09-28T00:00:00Z" defaultValue={String(options.created_from ?? "")} /></label>
      <label>Created through (UTC)<input name="created_to" placeholder="2026-09-28T23:59:59Z" defaultValue={String(options.created_to ?? "")} /></label>
      <PageSize value={options.limit} history /><button type="submit">Apply Batch filters</button>
    </form>
    {result.state !== "loaded" ? <TradingFailure state={result.state} title="Batch history unavailable" /> : <>
      <PortfolioTable caption="Trading Batch history" columns={["Batch identity","Status","Portfolio parent","Created (UTC)","Counts · Intent / Risk / Order","Scope"]} rows={result.data.items.map((b) => ({ id: b.batch_sha256, cells: [
        <Link key="batch" className="lineage-sha-link" href={`/orders/batches/${b.batch_sha256}`}>Open exact Batch <code>{b.batch_sha256.slice(0,8)}…</code></Link>,
        <BatchBadge key="state" status={b.status} />, <Link key="portfolio" href={`/portfolio/${b.portfolio_snapshot_sha256}`}>Exact Portfolio <code>{b.portfolio_snapshot_sha256.slice(0,8)}…</code></Link>,
        formatPublishedAt(b.created_at), <span key="counts"><ExactInteger value={b.intent_count} /> / <ExactInteger value={b.risk_decision_count} /> / <ExactInteger value={b.oms_order_count} /></span>, b.result_grade ] }))} />
      <PortfolioPagination cursor={result.data.next_cursor} path="/orders" query={{ ...options, cursor: result.data.next_cursor ?? undefined }} label="Batch history" />
    </>}
  </section>;
}
async function ReconciliationView({ query }: { query: Query }) {
  const options = readQuery(query, ["batch_sha256","order_sha256","finding_type","created_from","created_to","limit","cursor"]);
  const selected = typeof query.run_sha256 === "string" ? query.run_sha256 : undefined;
  const findingOptions = readQuery(query, ["finding_type","order_sha256","limit","cursor"], "run_");
  const [history, detail, findings] = await Promise.all([
    fetchReconciliationHistory(process.env.API_BASE_URL, options),
    selected ? fetchReconciliationDetail(process.env.API_BASE_URL, selected) : Promise.resolve(null),
    selected ? fetchReconciliationFindings(process.env.API_BASE_URL, selected, findingOptions) : Promise.resolve(null),
  ]);
  return <>
    <section className="content-section" aria-labelledby="reconciliation-history-title"><SectionHeading title="Reconciliation history" titleId="reconciliation-history-title" />
      <ScopeBanner title="Historical comparison evidence">Findings describe the normalized input and each declared local event prefix at the time of this run. Later events do not rewrite these findings. EXTERNAL_MISSING means no correlated snapshot in this input; it does not prove account-wide absence. EXTERNAL_ORPHAN does not create or adopt a local OMSOrder.</ScopeBanner>
      <form action="/orders" method="get" className="research-filter-form portfolio-filter"><input type="hidden" name="view" value="reconciliation" />
        <label>Batch SHA<input name="batch_sha256" maxLength={64} defaultValue={String(options.batch_sha256 ?? "")} /></label>
        <label>Local Order SHA<input name="order_sha256" maxLength={64} defaultValue={String(options.order_sha256 ?? "")} /></label>
        <label>Finding type<select name="finding_type" defaultValue={String(options.finding_type ?? "")}><option value="">All finding types</option>{findingTypes.map((f) => <option key={f}>{f}</option>)}</select></label>
        <label>Created from (UTC)<input name="created_from" placeholder="2026-09-28T00:00:00Z" defaultValue={String(options.created_from ?? "")} /></label>
        <label>Created through (UTC)<input name="created_to" placeholder="2026-09-28T23:59:59Z" defaultValue={String(options.created_to ?? "")} /></label>
        <PageSize value={options.limit} history /><button type="submit">Apply reconciliation filters</button>
      </form>
      {history.state !== "loaded" ? <TradingFailure state={history.state} title="Reconciliation history unavailable" /> : <>
        <PortfolioTable caption="Historical reconciliation runs" columns={["Exact run","Created (UTC)","Findings","Local Orders","Resolved UNKNOWN"]} rows={history.data.items.map((r) => ({ id:r.reconciliation_run_sha256, cells:[
          <Link key="run" className="lineage-sha-link" href={portfolioHref("/orders",{...options,view:"reconciliation",run_sha256:r.reconciliation_run_sha256})}>Select exact run <code>{r.reconciliation_run_sha256.slice(0,8)}…</code></Link>, formatPublishedAt(r.created_at),
          <ExactInteger key="findings" value={r.finding_count} />, <ExactInteger key="local" value={r.local_order_count} />, <ExactInteger key="resolved" value={r.resolved_unknown_count} /> ] }))} />
        <PortfolioPagination cursor={history.data.next_cursor} path="/orders" query={{...options,view:"reconciliation",run_sha256:selected,cursor:history.data.next_cursor ?? undefined}} label="reconciliation history" />
      </>}
    </section>
    {selected && detail ? detail.state !== "loaded" ? <TradingFailure state={detail.state} title="Exact reconciliation run unavailable" /> : <section className="content-section" aria-labelledby="reconciliation-detail-title">
      <SectionHeading title="Historical reconciliation run" titleId="reconciliation-detail-title" />
      <MetadataList items={[{label:"Run identity",value:<code className="sha-value">{detail.data.reconciliation_run_sha256}</code>},{label:"Created (UTC)",value:formatPublishedAt(detail.data.created_at)},{label:"Policy",value:detail.data.reconciliation_policy_version},{label:"Finding count",value:<ExactInteger value={detail.data.finding_count} />},{label:"Verified local Orders",value:<ExactInteger value={detail.data.local_order_count} />},{label:"Resolved UNKNOWN count",value:<ExactInteger value={detail.data.resolved_unknown_count} />}]} />
      <nav className="portfolio-lineage" aria-label="Verified reconciliation scope">{detail.data.batch_sha256s.map((sha) => <Link key={sha} href={`/orders/batches/${sha}`}>Exact Batch <code>{sha.slice(0,8)}…</code></Link>)}</nav>
      {detail.data.resolved_unknown_order_sha256s.length ? <p>Persisted UNKNOWN resolution membership: {detail.data.resolved_unknown_order_sha256s.map((sha) => <Link key={sha} href={`/orders/${sha}`}>Exact resolved Order <code>{sha.slice(0,8)}…</code></Link>)}</p> : null}
      <SectionHeading title="Historical findings" />
      <form action="/orders" method="get" className="research-filter-form portfolio-filter"><input type="hidden" name="view" value="reconciliation" /><input type="hidden" name="run_sha256" value={selected} />
        <label>Finding type<select name="run_finding_type" defaultValue={String(findingOptions.finding_type ?? "")}><option value="">All finding types</option>{findingTypes.map((f) => <option key={f}>{f}</option>)}</select></label>
        <label>Exact local Order SHA<input name="run_order_sha256" maxLength={64} defaultValue={String(findingOptions.order_sha256 ?? "")} /></label>
        <PageSize name="run_limit" value={findingOptions.limit} /><button type="submit">Apply finding filters</button>
      </form>
      {findings?.state !== "loaded" ? <TradingFailure state={findings?.state ?? "unavailable"} title="Historical findings unavailable" /> : <>
        <PortfolioTable caption="Exact historical reconciliation findings" columns={["Index / finding","Local Order","External reference","Local / external state","Fill comparison","Prefix / resolution"]} rows={findings.data.items.map((f) => ({id:f.finding_index,cells:[
          <span key="finding"><ExactInteger value={f.finding_index} /> · {f.finding_type}</span>, f.order_sha256 ? <Link key="order" href={`/orders/${f.order_sha256}`}>Exact Order <code>{f.order_sha256.slice(0,8)}…</code></Link> : "No local Order · orphan input only",
          <ExternalReference key="external" value={f.external_order_id} />, <span key="states">{f.historical_local_state ? <StateBadge state={f.historical_local_state} /> : "No local state"} / {f.external_state ? <StateBadge state={f.external_state} /> : "No correlated snapshot"}</span>,
          <span key="fills">Requested: {f.requested_quantity ?? "—"} / {f.external_requested_quantity ?? "—"}<br />Filled: {f.local_filled_quantity ?? "—"} / {f.external_filled_quantity ?? "—"}<br />Notional KRW: {f.local_fill_notional_krw ?? "—"} / {f.external_fill_notional_krw ?? "—"}</span>,
          <span key="prefix">Prefix events: {f.historical_event_count ?? "—"}{f.resolution_event_sha256 ? <><br />Resolution event <code className="sha-value">{f.resolution_event_sha256}</code></> : null}</span> ]}))} />
        <PortfolioPagination cursor={findings.data.next_cursor} path="/orders" query={{...options,view:"reconciliation",run_sha256:selected,run_finding_type:findingOptions.finding_type,run_order_sha256:findingOptions.order_sha256,run_limit:findingOptions.limit,run_cursor:findings.data.next_cursor ?? undefined}} label="reconciliation findings" />
      </>}
      <Provenance sha={detail.data.reconciliation_run_sha256} items={[{label:"Input SHA",value:detail.data.reconciliation_input_sha256},{label:"Authority",value:"Exact declared historical event prefixes and normalized external snapshots; no raw adapter payloads"}]} />
    </section> : <p className="empty-state">Select an exact run to inspect its historical evidence.</p>}
  </>;
}
