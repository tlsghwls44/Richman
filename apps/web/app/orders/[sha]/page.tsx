import Link from "next/link";
import { AppShell } from "../../../components/app-shell";
import { MetadataList, PageHeader, SectionHeading } from "../../../components/dashboard-components";
import { Provenance, ScopeBanner, ShaIdentifier } from "../../../components/design-system";
import { PortfolioPagination, PortfolioTable } from "../../../components/portfolio-components";
import { formatPublishedAt } from "../../../components/research-components";
import { ExactInteger, ExternalReference, PageSize, StateBadge, TradingFailure, TradingScope, readQuery, stateMeaning } from "../../../components/trading-components";
import { eventTypes, fetchOrderDetail, fetchOrderEvents, omsStates } from "../../../lib/trading";
import { runtimeIdentity } from "../../../lib/runtime";

export const dynamic = "force-dynamic";
type Query = Record<string,string|string[]|undefined>;
export default async function OrderPage({params,searchParams}: {params:Promise<{sha:string}>;searchParams:Promise<Query>}) {
  const [{sha},query] = await Promise.all([params,searchParams]);
  const options = readQuery(query,["event_type","resulting_state","limit","cursor"]);
  const [result,events] = await Promise.all([fetchOrderDetail(process.env.API_BASE_URL,sha),fetchOrderEvents(process.env.API_BASE_URL,sha,options)]);
  if (result.state !== "loaded") return <AppShell active="orders" environment={runtimeIdentity().environment}><PageHeader eyebrow="Exact internal identity" title="Internal OMS Order" description="Complete replayed event authority is required." /><TradingScope /><TradingFailure state={result.state} title="Exact internal Order unavailable" /></AppShell>;
  const o = result.data;
  return <AppShell active="orders" environment={runtimeIdentity().environment}>
    <PageHeader eyebrow="Immutable Richman OMS identity" title="Internal OMS Order" description="An Order SHA identifies the internal canonical Richman OMSOrder. External adapter references and source observation identities are separate evidence." />
    <TradingScope /><ShaIdentifier value={o.order_sha256} />
    <section className="content-section" aria-labelledby="oms-state-title"><SectionHeading title="Verified current OMS state" titleId="oms-state-title" /><div className="trading-current-state"><StateBadge state={o.current_state} /><p>{stateMeaning[o.current_state]}</p></div>
      {o.current_state === "UNKNOWN" ? <ScopeBanner title="UNKNOWN · submission outcome is ambiguous" tone="restricted">Submission outcome is ambiguous. AUTO_RESUBMIT=FORBIDDEN. Only explicit accepted reconciliation evidence and its persisted resolution event can resolve this ambiguity.</ScopeBanner> : null}
      <p className="section-description">Current state comes from complete verified event replay, including admitted KIS_PAPER_FAKE events. Fake / synthetic simulation evidence does not establish actual KIS PAPER execution or real account activity.</p>
      <MetadataList items={[{label:"Security / internal side",value:`${o.market} / ${o.short_code} / ${o.side}`},{label:"Requested quantity",value:<ExactInteger value={o.requested_quantity} />},{label:"Cumulative filled quantity",value:<ExactInteger value={o.cumulative_filled_quantity} />},{label:"Remaining requested quantity",value:<ExactInteger value={o.remaining_quantity} />},{label:"Cumulative fill notional KRW",value:<ExactInteger value={o.cumulative_fill_notional_krw} />},{label:"Reference CLOSE KRW",value:<ExactInteger value={o.reference_close_krw} />},{label:"Reference notional KRW",value:<ExactInteger value={o.reference_notional_krw} />},{label:"Complete event count",value:<ExactInteger value={o.event_count} />},{label:"Automatic resubmission",value:`AUTO_RESUBMIT=${o.auto_resubmit}`},{label:"Result grade",value:o.result_grade}]} />
      <p className="section-description">Reference CLOSE is a Portfolio construction value. It is not an average fill price. Quantities and remaining quantity use exact integer arithmetic.</p>
    </section>
    <section className="content-section" aria-labelledby="events-title"><SectionHeading title="Ordered OMS event timeline" titleId="events-title" /><p className="section-description">Event index ascending. No event timestamps exist in the accepted authority. Filters and pagination apply only after the complete admitted chain is verified and replayed.</p>
      <form action={`/orders/${sha}`} method="get" className="research-filter-form portfolio-filter">
        <label>Event type<select name="event_type" defaultValue={String(options.event_type ?? "")}><option value="">All event types</option>{eventTypes.map((e) => <option key={e}>{e}</option>)}</select></label>
        <label>Resulting state<select name="resulting_state" defaultValue={String(options.resulting_state ?? "")}><option value="">All resulting states</option>{omsStates.map((s) => <option key={s}>{s}</option>)}</select></label>
        <PageSize value={options.limit} /><button type="submit">Apply event filters</button>
      </form>
      {events.state !== "loaded" ? <TradingFailure state={events.state} title="Order events unavailable" /> : <>
        {o.event_count === "0" ? <p className="empty-state">Zero events · READY. No submission event is recorded.</p> : null}
        <PortfolioTable caption="Verified events in event_index order" columns={["Event index / type","Resulting state","Cumulative fills","External reference","Normalized source identity","Event provenance"]} rows={events.data.items.map((e) => ({id:e.event_sha256,cells:[
          <span key="index"><ExactInteger value={e.event_index} /> · {e.event_type}</span>, <StateBadge key="state" state={e.resulting_state} />,
          <span key="fill">Quantity <ExactInteger value={e.cumulative_filled_quantity} /><br />Notional KRW <ExactInteger value={e.cumulative_fill_notional_krw} /></span>, <ExternalReference key="external" value={e.external_order_id} />,
          <span key="source"><code>{e.source_system}</code>{e.source_system === "KIS_PAPER_FAKE" ? <><br />Fake / synthetic simulation evidence</> : null}<br /><code className="sha-value">{e.source_event_id}</code></span>, <ShaIdentifier key="sha" value={e.event_sha256} /> ]}))} />
        <PortfolioPagination cursor={events.data.next_cursor} path={`/orders/${sha}`} query={{...options,cursor:events.data.next_cursor ?? undefined}} label="Order events" />
      </>}
    </section>
    <section className="content-section"><SectionHeading title="Linked historical reconciliation runs" />{o.reconciliation_runs.length ? <ul className="trading-run-links">{o.reconciliation_runs.map((r) => <li key={r.reconciliation_run_sha256}><Link href={`/orders?view=reconciliation&run_sha256=${r.reconciliation_run_sha256}`}>Exact historical run <code>{r.reconciliation_run_sha256.slice(0,8)}…</code></Link><span>{formatPublishedAt(r.created_at)}</span></li>)}</ul> : <p className="empty-state">No authorized linked historical reconciliation run.</p>}</section>
    <section className="content-section"><SectionHeading title="Exact parent lineage" /><nav className="portfolio-lineage" aria-label="Order parent lineage"><Link href={`/orders/batches/${o.batch_sha256}`}>Exact Batch <code>{o.batch_sha256.slice(0,8)}…</code></Link><Link href={`/portfolio/${o.portfolio_snapshot_sha256}`}>Exact Portfolio <code>{o.portfolio_snapshot_sha256.slice(0,8)}…</code></Link></nav><MetadataList items={[{label:"Exact approved Intent SHA",value:<ShaIdentifier value={o.intent_sha256} />}]} /></section>
    <Provenance sha={o.order_sha256} items={[{label:"Batch SHA",value:o.batch_sha256},{label:"Intent SHA",value:o.intent_sha256},{label:"Portfolio SHA",value:o.portfolio_snapshot_sha256},{label:"Authority",value:"Immutable internal identity and complete admitted OMS event replay"}]} />
    <p className="research-back-link"><Link href={`/orders/batches/${o.batch_sha256}`}>Back to exact Batch</Link></p>
  </AppShell>;
}
