import Link from "next/link";
import { AppShell } from "../../components/app-shell";
import { PageHeader, SectionHeading } from "../../components/dashboard-components";
import { PortfolioPagination, PortfolioScope, PortfolioTable } from "../../components/portfolio-components";
import { ResearchFailure, formatPublishedAt } from "../../components/research-components";
import { StatusBadge } from "../../components/status-badge";
import { fetchPortfolioHistory } from "../../lib/portfolio";
import type { PortfolioOptions } from "../../lib/portfolio";
import { runtimeIdentity } from "../../lib/runtime";

export const dynamic = "force-dynamic";
type Query = Record<string,string|string[]|undefined>;
export default async function PortfolioHistoryPage({searchParams}: {searchParams:Promise<Query>}) {
  const query = await searchParams;
  const options: PortfolioOptions = {};
  for (const name of ["portfolio_id","portfolio_version","as_of_date","result_grade","published_from","published_to","limit","cursor"]) {
    const value = query[name];
    if (value) options[name] = Array.isArray(value) ? value[0] : value;
  }
  options.limit ??= 25;
  const history = await fetchPortfolioHistory(process.env.API_BASE_URL,options);
  return <AppShell active="portfolio" environment={runtimeIdentity().environment}>
    <PageHeader eyebrow="Immutable research targets" title="Published Portfolios" description="Review Portfolio publications by publication time and exact identity. Every publication is an independent research record; branches do not imply a global current Portfolio." />
    <PortfolioScope />
    <section className="content-section" aria-labelledby="portfolio-history-title">
      <SectionHeading title="Portfolio publication history" titleId="portfolio-history-title" />
      <form action="/portfolio" method="get" className="research-filter-form portfolio-filter">
        <label>Portfolio ID<input name="portfolio_id" defaultValue={String(options.portfolio_id ?? "")} maxLength={120} /></label>
        <label>Version<input name="portfolio_version" defaultValue={String(options.portfolio_version ?? "")} maxLength={80} /></label>
        <label>As-of date<input type="date" name="as_of_date" defaultValue={String(options.as_of_date ?? "")} /></label>
        <label>Result grade<select name="result_grade" defaultValue={String(options.result_grade ?? "")}><option value="">All accepted grades</option><option value="BOUNDED_RESEARCH_PORTFOLIO">BOUNDED_RESEARCH_PORTFOLIO</option></select></label>
        <label>Published from (UTC)<input type="date" name="published_from" defaultValue={String(options.published_from ?? "")} /></label>
        <label>Published through (UTC)<input type="date" name="published_to" defaultValue={String(options.published_to ?? "")} /></label>
        <label>Page size<select name="limit" defaultValue={String(options.limit)}><option value="1">1</option><option value="25">25</option><option value="50">50</option></select></label>
        <button type="submit">Apply history filters</button>
      </form>
      {history.state !== "loaded" ? <ResearchFailure state={history.state} title="Portfolio history unavailable" /> : <>
        {history.data.items[0] ? <p className="section-description"><Link className="pagination-link" href={`/portfolio/${history.data.items[0].portfolio_snapshot_sha256}`}>Open most recent available publication in this history</Link></p> : null}
        <PortfolioTable caption="Published Portfolios — published_at descending, SHA ascending" columns={["Portfolio / version","As of","Published (UTC)","Scope","Detail"]} rows={history.data.items.map((item) => ({id:item.portfolio_snapshot_sha256,cells:[`${item.portfolio_id} / ${item.portfolio_version}`,item.as_of_date,formatPublishedAt(item.published_at),<StatusBadge tone="grade" key="grade">{item.result_grade}</StatusBadge>,<Link className="lineage-sha-link" key="link" href={`/portfolio/${item.portfolio_snapshot_sha256}`}>Open exact Portfolio</Link>]}))} />
        <PortfolioPagination cursor={history.data.next_cursor} path="/portfolio" query={{...options,cursor:history.data.next_cursor ?? undefined}} label="Portfolio history" />
      </>}
    </section>
  </AppShell>;
}
