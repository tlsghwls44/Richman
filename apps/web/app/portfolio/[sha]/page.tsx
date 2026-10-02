import Link from "next/link";
import { AppShell } from "../../../components/app-shell";
import { PageHeader, SectionHeading } from "../../../components/dashboard-components";
import { Provenance, ShaIdentifier } from "../../../components/design-system";
import { PortfolioMetric, PortfolioPagination, PortfolioScope, PortfolioTable, TargetChange } from "../../../components/portfolio-components";
import { ExactRational, ResearchFailure, formatPublishedAt } from "../../../components/research-components";
import { fetchPortfolioDetail, fetchPortfolioHoldings, fetchPortfolioSectors, fetchPortfolioDeltas } from "../../../lib/portfolio";
import type { PortfolioOptions } from "../../../lib/portfolio";
import { runtimeIdentity } from "../../../lib/runtime";

export const dynamic = "force-dynamic";
type Query = Record<string,string|string[]|undefined>;
export default async function PortfolioPage({params,searchParams}: {params:Promise<{sha:string}>;searchParams:Promise<Query>}) {
  const [{sha},raw] = await Promise.all([params,searchParams]);
  const query: PortfolioOptions = Object.fromEntries(Object.entries(raw).map(([k,v]) => [k,Array.isArray(v) ? v[0] : v]));
  const path = `/portfolio/${sha}`;
  const detail = await fetchPortfolioDetail(process.env.API_BASE_URL,sha);
  if (detail.state !== "loaded") return <AppShell active="portfolio" environment={runtimeIdentity().environment}><PageHeader eyebrow="Exact research publication" title="Portfolio" description="Published Portfolio detail by exact SHA." /><ResearchFailure state={detail.state} title="Portfolio unavailable" /></AppShell>;
  const p = detail.data;
  const [holdings,sectors,deltas] = await Promise.all([
    fetchPortfolioHoldings(process.env.API_BASE_URL,sha,{market:query.market,short_code:query.short_code,limit:query.child_limit ?? 25,cursor:query.holding_cursor}),
    fetchPortfolioSectors(process.env.API_BASE_URL,sha,{source_sector_label:query.source_sector_label,limit:query.child_limit ?? 25,cursor:query.sector_cursor}),
    fetchPortfolioDeltas(process.env.API_BASE_URL,sha,{market:query.market,short_code:query.short_code,limit:query.child_limit ?? 25,cursor:query.delta_cursor}),
  ]);
  return <AppShell active="portfolio" environment={runtimeIdentity().environment}>
    <PageHeader eyebrow="Exact immutable Portfolio" title={`${p.portfolio_id} / ${p.portfolio_version}`} description={`As of ${p.as_of_date} · Published ${formatPublishedAt(p.published_at)}`} />
    <PortfolioScope />
    <section className="content-section" aria-labelledby="portfolio-capital-title"><SectionHeading title="Research capital / cash construction" titleId="portfolio-capital-title" />
      <p className="section-description">Exact construction values in KRW. These are research values, not broker cash, buying power, settlement cash or margin availability.</p>
      <div className="portfolio-metrics">{[
        ["Initial cash (KRW)",p.definition.initial_cash_krw],["Previous Portfolio cash (KRW)",p.previous_cash_krw],
        ["Pretrade equity (KRW)",p.pretrade_equity_krw],["Minimum cash reserve (KRW)",p.definition.minimum_cash_reserve_krw],
        ["Investable budget (KRW)",p.investable_budget_krw],["Ideal target notional (KRW)",p.ideal_target_notional_krw],
        ["Ending research cash (KRW)",p.ending_cash_krw],["Cash weight",p.cash_weight],
      ].map(([label,value]) => <PortfolioMetric key={String(label)} label={String(label)} value={value} />)}</div>
    </section>
    <section className="content-section" aria-labelledby="portfolio-holdings-title"><SectionHeading title="Holdings — research target allocations" titleId="portfolio-holdings-title" />
      <p>Target quantity is the research Portfolio integer target allocation. It is not an actual account, PAPER, LIVE or executed quantity. {p.holding_count} target holdings.</p>
      <form action={path} method="get" className="research-filter-form portfolio-filter">
        <label>Market<select name="market" defaultValue={String(query.market ?? "")}><option value="">All markets</option><option>KOSPI</option><option>KOSDAQ</option></select></label>
        <label>Short code<input name="short_code" defaultValue={String(query.short_code ?? "")} maxLength={100} /></label>
        <label>Child page size<select name="child_limit" defaultValue={String(query.child_limit ?? 25)}><option value="1">1</option><option value="25">25</option><option value="50">50</option><option value="100">100</option></select></label>
        {query.source_sector_label ? <input type="hidden" name="source_sector_label" value={query.source_sector_label} /> : null}
        <button type="submit">Apply target filters</button>
      </form>
      {holdings.state !== "loaded" ? <ResearchFailure state={holdings.state} title="Holdings unavailable" /> : <>
        <PortfolioTable caption="Research targets at signal-date CLOSE" columns={["Market / code","Standard code / rank","Source sector label","Reference date / CLOSE (KRW)","Target quantity","Holding value (KRW)","Exact weight","Identity"]} rows={holdings.data.items.map((h) => ({id:h.holding_sha256,cells:[`${h.market} · ${h.short_code}`,`${h.standard_code} / ${h.signal_rank}`,h.source_sector_label,`${h.reference_date} / ${h.reference_close_krw}`,h.target_quantity,h.holding_value_krw,<ExactRational key="weight" value={h.realized_weight} />,<ShaIdentifier key="sha" value={h.holding_sha256} />]}))} />
        <PortfolioPagination cursor={holdings.data.next_cursor} path={path} query={{...query,holding_cursor:holdings.data.next_cursor ?? undefined}} label="holdings" />
      </>}
    </section>
    <section className="content-section" aria-labelledby="portfolio-sectors-title"><SectionHeading title="Portfolio target sector composition" titleId="portfolio-sectors-title" />
      <p>Composition uses target holding VALUE over pretrade equity. Phase 7 Ranking composition exposure uses member share. Source-sector labels remain exactly as persisted. {p.sector_count} sectors.</p>
      <form action={path} method="get" className="research-filter-form portfolio-filter">
        <label>Exact source-sector label<input name="source_sector_label" defaultValue={String(query.source_sector_label ?? "")} maxLength={1000} /></label>
        {Object.entries(query).filter(([k,v]) => !["source_sector_label","sector_cursor"].includes(k) && v !== undefined).map(([k,v]) => <input type="hidden" key={k} name={k} value={v} />)}
        <button type="submit">Apply sector filter</button>
      </form>
      {sectors.state !== "loaded" ? <ResearchFailure state={sectors.state} title="Sector composition unavailable" /> : <>
        <PortfolioTable caption="Portfolio target value composition" columns={["Exact source-sector label","Target value (KRW)","Exact value weight"]} rows={sectors.data.items.map((s) => ({id:s.source_sector_label,cells:[s.source_sector_label,s.holding_value_krw,<ExactRational key="weight" value={s.realized_weight} />]}))} />
        <PortfolioPagination cursor={sectors.data.next_cursor} path={path} query={{...query,sector_cursor:sectors.data.next_cursor ?? undefined}} label="sector composition" />
      </>}
    </section>
    <section className="content-section" aria-labelledby="portfolio-deltas-title"><SectionHeading title="Turnover / research target rebalance deltas" titleId="portfolio-deltas-title" />
      <p>Previous quantity means the previous Portfolio target quantity. Each delta is a research target transition, not an order, TradingIntent or execution. {p.delta_count} transitions.</p>
      <div className="portfolio-metrics"><PortfolioMetric label="Exact turnover" value={p.turnover} /><PortfolioMetric label="Absolute target-change notional (KRW)" value={p.gross_trade_notional_krw} /></div>
      {deltas.state !== "loaded" ? <ResearchFailure state={deltas.state} title="Target transitions unavailable" /> : <>
        <PortfolioTable caption="Research target quantity transitions" columns={["Market / code","Previous target quantity","New target quantity","Target change","Reference CLOSE (KRW)","Absolute change notional (KRW)","Identity"]} rows={deltas.data.items.map((d) => ({id:d.delta_sha256,cells:[`${d.market} · ${d.short_code}`,d.current_quantity,d.target_quantity,<TargetChange key="change" value={d.quantity_delta} />,d.reference_close_krw,d.absolute_delta_notional_krw,<ShaIdentifier key="sha" value={d.delta_sha256} />]}))} />
        <PortfolioPagination cursor={deltas.data.next_cursor} path={path} query={{...query,delta_cursor:deltas.data.next_cursor ?? undefined}} label="target transitions" />
      </>}
    </section>
    <section className="content-section" aria-labelledby="portfolio-definition-title"><SectionHeading title="Definition / constraints" titleId="portfolio-definition-title" />
      <dl className="metadata-list"><div className="metadata-row"><dt>Top K — include all Ranking ties</dt><dd>{p.definition.top_k}</dd></div>
        {(["max_single_name_weight","max_sector_weight","max_turnover"] as const).map((k) => <div className="metadata-row" key={k}><dt>{k.replaceAll("_"," ")}</dt><dd><ExactRational value={p.definition[k]} /></dd></div>)}
        {Object.entries(p.constraint_summary).map(([k,v]) => <div className="metadata-row" key={k}><dt>{k.replaceAll("_"," ")}</dt><dd>{v === true ? "PASS" : v}</dd></div>)}
      </dl>
      <details className="provenance"><summary>Construction policy versions</summary><dl className="metadata-list">{Object.entries(p.definition).filter(([k]) => k.endsWith("version") || k.endsWith("policy")).map(([k,v]) => <div className="metadata-row" key={k}><dt>{k.replaceAll("_"," ")}</dt><dd>{String(v)}</dd></div>)}</dl></details>
    </section>
    <section className="content-section" aria-labelledby="portfolio-lineage-title"><SectionHeading title="Exact publication lineage" titleId="portfolio-lineage-title" />
      <nav className="portfolio-lineage" aria-label="Portfolio source lineage"><Link href={`/research/rankings/${p.ranking_snapshot_sha256}`}>Exact Ranking <code>{p.ranking_snapshot_sha256.slice(0,8)}…</code></Link><Link href={`/research/sector-regime/${p.sector_regime_snapshot_sha256}`}>Exact Sector / Regime <code>{p.sector_regime_snapshot_sha256.slice(0,8)}…</code></Link>{p.previous_portfolio_snapshot_sha256 ? <Link href={`/portfolio/${p.previous_portfolio_snapshot_sha256}`}>Previous exact Portfolio <code>{p.previous_portfolio_snapshot_sha256.slice(0,8)}…</code></Link> : <span>Genesis · no previous Portfolio</span>}</nav>
    </section>
    <Provenance sha={p.portfolio_snapshot_sha256} items={[{label:"Definition SHA",value:p.definition.definition_sha256},{label:"Dataset",value:`${p.dataset_id} / ${p.dataset_version}`},{label:"Manifest SHA",value:p.manifest_sha256},{label:"Materialization SHA",value:p.materialization_sha256},{label:"Universe",value:`${p.universe_id} / ${p.universe_version}`}]} />
    <p className="research-back-link"><Link href="/portfolio">Back to Portfolio history</Link></p>
  </AppShell>;
}
