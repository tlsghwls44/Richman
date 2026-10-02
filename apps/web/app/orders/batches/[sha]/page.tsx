import Link from "next/link";
import { AppShell } from "../../../../components/app-shell";
import { MetadataList, PageHeader, SectionHeading } from "../../../../components/dashboard-components";
import { Provenance, ShaIdentifier } from "../../../../components/design-system";
import { PortfolioPagination, PortfolioTable } from "../../../../components/portfolio-components";
import { formatPublishedAt } from "../../../../components/research-components";
import { StatusBadge } from "../../../../components/status-badge";
import { BatchBadge, ExactInteger, PageSize, TradingFailure, TradingScope, batchMeaning, readQuery } from "../../../../components/trading-components";
import { fetchBatchDetail, fetchBatchItems } from "../../../../lib/trading";
import { runtimeIdentity } from "../../../../lib/runtime";

export const dynamic = "force-dynamic";
type Query = Record<string,string|string[]|undefined>;
export default async function BatchPage({ params, searchParams }: { params:Promise<{sha:string}>; searchParams:Promise<Query> }) {
  const [{sha},query] = await Promise.all([params,searchParams]);
  const options = readQuery(query,["market","short_code","side","risk_disposition","limit","cursor"]);
  const [result,items] = await Promise.all([fetchBatchDetail(process.env.API_BASE_URL,sha),fetchBatchItems(process.env.API_BASE_URL,sha,options)]);
  if (result.state !== "loaded") return <AppShell active="orders" environment={runtimeIdentity().environment}><PageHeader eyebrow="Exact immutable identity" title="Trading Batch" description="Complete verified Batch authority is required." /><TradingScope /><TradingFailure state={result.state} title="Exact Batch unavailable" /></AppShell>;
  const b = result.data, def = b.definition;
  return <AppShell active="orders" environment={runtimeIdentity().environment}>
    <PageHeader eyebrow="Exact immutable Batch" title="Trading Batch" description="Inspect joined internal Intents, actual bounded Risk decisions and optional immutable OMS identities." />
    <TradingScope /><ShaIdentifier value={b.batch_sha256} />
    <section className="content-section"><SectionHeading title="Batch status" /><BatchBadge status={b.status} /><p className="section-description">{batchMeaning[b.status]}</p>
      <MetadataList items={[{label:"Created (UTC)",value:formatPublishedAt(b.created_at)},{label:"As-of date",value:b.as_of_date},{label:"Result grade",value:b.result_grade},{label:"Exact Portfolio parent",value:<Link href={`/portfolio/${b.portfolio_snapshot_sha256}`}><code className="sha-value">{b.portfolio_snapshot_sha256}</code></Link>},{label:"Intent / Risk / Order counts",value:<span><ExactInteger value={b.intent_count} /> / <ExactInteger value={b.risk_decision_count} /> / <ExactInteger value={b.oms_order_count} /></span>},{label:"Actual PASS / BLOCKED counts",value:<span><ExactInteger value={b.passed_risk_count} /> / <ExactInteger value={b.blocked_risk_count} /></span>},{label:"Batch reference notional KRW",value:<ExactInteger value={b.batch_reference_notional_krw} />}]} />
    </section>
    <section className="content-section"><SectionHeading title="TradingCoreDefinition and bounded Risk" /><p className="section-description">Reference CLOSE and notional are Portfolio research construction values. PASS is bounded reference-notional policy evidence and does not establish broker pre-trade, compliance, human or LIVE approval.</p>
      <MetadataList items={[{label:"Definition",value:`${def.trading_core_id} / ${def.trading_core_version}`},{label:"Definition SHA",value:<ShaIdentifier value={def.definition_sha256} />},{label:"Intent policy",value:def.intent_policy_version},{label:"Risk policy",value:def.risk_policy_version},{label:"Batch Risk policy",value:def.batch_risk_policy},{label:"OMS state machine",value:def.oms_state_machine_version},{label:"Reconciliation policy",value:def.reconciliation_policy_version},{label:"Allowed markets",value:def.allowed_markets.join(", ")},{label:"Max Intent count",value:<ExactInteger value={def.max_intent_count} />},{label:"Max Order quantity",value:<ExactInteger value={def.max_order_quantity} />},{label:"Max Order reference notional KRW",value:<ExactInteger value={def.max_order_reference_notional_krw} />},{label:"Max Batch reference notional KRW",value:<ExactInteger value={def.max_batch_reference_notional_krw} />}]} />
    </section>
    <section className="content-section"><SectionHeading title="Joined Batch items" /><p className="section-description">Complete Batch membership is verified before this page is returned. Display order: market, exact short code, Intent SHA.</p>
      <form action={`/orders/batches/${sha}`} method="get" className="research-filter-form portfolio-filter">
        <label>Market<select name="market" defaultValue={String(options.market ?? "")}><option value="">All markets</option><option>KOSPI</option><option>KOSDAQ</option></select></label>
        <label>Exact short code<input name="short_code" maxLength={32} defaultValue={String(options.short_code ?? "")} /></label>
        <label>Internal side<select name="side" defaultValue={String(options.side ?? "")}><option value="">All internal sides</option><option>BUY</option><option>SELL</option></select></label>
        <label>Risk disposition<select name="risk_disposition" defaultValue={String(options.risk_disposition ?? "")}><option value="">All dispositions</option><option>PASS</option><option>BLOCKED</option></select></label>
        <PageSize value={options.limit} /><button type="submit">Apply item filters</button>
      </form>
      {items.state !== "loaded" ? <TradingFailure state={items.state} title="Batch items unavailable" /> : <>
        <PortfolioTable caption="Joined Intent / RiskDecision / optional OMSOrder" columns={["Security / internal side","Exact target transition","Reference CLOSE / notional KRW","Actual RiskDecision","Internal OMS identity","Intent provenance"]} rows={items.data.items.map((i) => ({id:i.intent.intent_sha256,cells:[
          <span key="security">{i.intent.market} / {i.intent.short_code}<br />{i.intent.side} internal Intent</span>,
          <span key="quantity">Current <ExactInteger value={i.intent.current_quantity} /><br />Target <ExactInteger value={i.intent.target_quantity} /><br />Delta <ExactInteger value={i.intent.quantity_delta} /><br />Quantity <ExactInteger value={i.intent.quantity} /></span>,
          <span key="reference"><ExactInteger value={i.intent.reference_close_krw} /> / <ExactInteger value={i.intent.reference_notional_krw} /></span>,
          <span key="risk"><StatusBadge tone={i.risk_decision.disposition === "PASS" ? "success" : "notice"}>{i.risk_decision.disposition}</StatusBadge><br />{i.risk_decision.reason_codes.length ? i.risk_decision.reason_codes.join(", ") : "No Risk reason codes"}<br />Checked <ExactInteger value={i.risk_decision.checked_reference_notional_krw} /></span>,
          i.order ? <Link key="order" className="lineage-sha-link" href={`/orders/${i.order.order_sha256}`}>Open exact internal Order <code>{i.order.order_sha256.slice(0,8)}…</code></Link> : "No OMSOrder created",
          <span key="provenance"><code className="sha-value">{i.intent.intent_sha256}</code><details><summary>Delta / Risk identity</summary><code className="sha-value">{i.intent.portfolio_delta_sha256}</code><code className="sha-value">{i.risk_decision.decision_sha256}</code></details></span> ]}))} />
        <PortfolioPagination cursor={items.data.next_cursor} path={`/orders/batches/${sha}`} query={{...options,cursor:items.data.next_cursor ?? undefined}} label="Batch items" />
      </>}
    </section>
    <Provenance sha={b.batch_sha256} items={[{label:"Definition SHA",value:b.definition_sha256},{label:"Dataset",value:`${b.dataset_id} / ${b.dataset_version}`},{label:"Manifest SHA",value:b.manifest_sha256},{label:"Materialization SHA",value:b.materialization_sha256},{label:"Ranking SHA",value:b.ranking_snapshot_sha256},{label:"Sector / Regime SHA",value:b.sector_regime_snapshot_sha256}]} />
    <p className="research-back-link"><Link href="/orders">Back to Batch history</Link></p>
  </AppShell>;
}
