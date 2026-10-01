import { AppShell } from "../../components/app-shell";
import { ErrorState, MetadataList, PageHeader, PublicationCard, ReadinessGrid, SectionHeading, systemIdentityItems } from "../../components/dashboard-components";
import { Button, Card, Provenance, PublicationLineage, ScopeBanner } from "../../components/design-system";
import { StatusBadge } from "../../components/status-badge";
import { fetchDashboardSummary, fetchSystemStatus } from "../../lib/backend";
import { isSyntheticDemo } from "../../lib/demo";
import { runtimeIdentity } from "../../lib/runtime";

export const dynamic = "force-dynamic";
export default async function Dashboard() {
  const web = runtimeIdentity();
  const demo = isSyntheticDemo();
  const [system, summary] = await Promise.all([fetchSystemStatus(process.env.API_BASE_URL), fetchDashboardSummary(process.env.API_BASE_URL)]);
  const publications = summary.state === "loaded" ? summary.data.publications : [];
  const backtest = publications.find((p) => p.domain === "BACKTEST" && p.status === "AVAILABLE");
  const ranking = publications.find((p) => p.domain === "RANKING" && p.status === "AVAILABLE");
  return <AppShell active="dashboard" environment={web.environment}>
    <PageHeader eyebrow="Workspace overview" title="Your research workspace" description="Accepted views are available. Trading readiness remains closed." />
    <ScopeBanner title="Research + bounded Backtests are complete">Phase 11A, 11B and 11C are accepted. Portfolio and Orders remain future work; Phase 11 is still incomplete.</ScopeBanner>
    <section className="content-section" aria-labelledby="next-title"><SectionHeading title="What to examine next" titleId="next-title" /><p className="section-description">Published evidence, ordered by workflow rather than performance.</p><div className="two-column"><Card title="Continue through Research" description="Universe → Factors → Ranking → Sector / Regime"><StatusBadge tone={ranking ? "success" : "notice"}>{ranking ? "Available" : "No published research result"}</StatusBadge><Button href="/research">Open Research →</Button></Card><Card title="Inspect latest Backtest" description={backtest ? `${backtest.logical_id} · ${backtest.logical_version} · ${backtest.as_of_date ?? backtest.published_at}` : "Published bounded synthetic evidence"}>{backtest?.exact_sha256 ? <><StatusBadge tone="grade">{backtest.result_grade}</StatusBadge><Button href={`/backtests/${backtest.exact_sha256}`}>View Backtest →</Button></> : <Button href="/backtests">View Backtests →</Button>}</Card></div></section>
    <PublicationLineage publications={publications} />
    <section className="content-section" aria-labelledby="readiness-title"><SectionHeading title="Readiness gates" titleId="readiness-title" /><p className="section-description">Capability states. Available UI does not change these gates.</p><ReadinessGrid /></section>
    <div className="content-section"><Card title="Next stage: Portfolio concepts" description="Phase 11D target composition and Phase 11E Orders / OMS remain future. This workspace has no trading controls." /></div>
    {!demo && system.state !== "loaded" ? <ErrorState title={system.state === "not_configured" ? "API endpoint not configured" : "API status unavailable"} message="The local API status is unavailable. The workspace remains read only." /> : null}
    {summary.state !== "loaded" ? <ErrorState title={summary.state === "database_unavailable" ? "Database unavailable" : "Publication metadata unavailable"} message={summary.state === "not_configured" ? "Configure the local API connection to read published metadata." : "Published metadata could not be safely loaded."} /> : null}
    {ranking?.exact_sha256 ? <Provenance sha={ranking.exact_sha256} items={[{label:"Authority",value:demo ? "Static synthetic UI fixture" : "Current display rights are checked by each API read"}]} /> : null}
    <details className="provenance"><summary>Product &amp; system</summary>{demo ? <ScopeBanner title="Frontend synthetic provider">API / database: not connected. Static invented fixtures only.</ScopeBanner> : null}<MetadataList items={systemIdentityItems(web,system)} /><SectionHeading title="Latest published metadata" /><p>Recent does not indicate current authority</p><div className="publication-grid">{publications.map((p)=><PublicationCard key={p.domain} publication={p} />)}</div></details>
  </AppShell>;
}
