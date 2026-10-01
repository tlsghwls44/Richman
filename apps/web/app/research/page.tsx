import { Button, PublicationLineage } from "../../components/design-system";
import { Tabs } from "../../components/tabs";
import { AppShell } from "../../components/app-shell";
import { ErrorState, PageHeader, SectionHeading } from "../../components/dashboard-components";
import {
  ResearchFailure,
  ResearchHistoryList,
  ResearchStage,
} from "../../components/research-components";
import {
  fetchDashboardSummary,
  fetchFactorHistory,
  fetchRankingHistory,
  fetchSectorRegimeHistory,
  fetchUniverseHistory,
} from "../../lib/backend";
import type { PublicationDomain } from "../../lib/backend";
import { runtimeIdentity } from "../../lib/runtime";

export const dynamic = "force-dynamic";

const EMPTY_PUBLICATION = "\uac8c\uc2dc\ub41c \uc5f0\uad6c \uacb0\uacfc \uc5c6\uc74c";

export default async function ResearchPage() {
  const web = runtimeIdentity();
  const [summary, universes, factors, rankings, sectorRegimes] = await Promise.all([
    fetchDashboardSummary(process.env.API_BASE_URL),
    fetchUniverseHistory(process.env.API_BASE_URL, { limit: 5 }),
    fetchFactorHistory(process.env.API_BASE_URL, { limit: 5 }),
    fetchRankingHistory(process.env.API_BASE_URL, { limit: 5 }),
    fetchSectorRegimeHistory(process.env.API_BASE_URL, { limit: 5 }),
  ]);
  const publications = summary.state === "loaded" ? summary.data.publications : [];
  const byDomain = new Map<PublicationDomain, (typeof publications)[number]>(
    publications.map((item) => [item.domain, item]),
  );
  const universe = byDomain.get("UNIVERSE");
  const factor = byDomain.get("FACTORS");
  const ranking = byDomain.get("RANKING");
  const sectorRegime = byDomain.get("SECTOR_REGIME");

  return (
    <AppShell active="research" environment={web.environment}>
      <PageHeader
        eyebrow="Published research lineage"
        title="Published research"
        description="Review the exact persisted path from Universe membership through raw research factors and Ranking to Sector / Regime composition and source breadth."
      />

      <PublicationLineage publications={publications} />
      <section className="content-section" aria-labelledby="research-lineage-title">
        <SectionHeading
          eyebrow="Exact persisted lineage"
          title="Four stages, one evidence chain"
          titleId="research-lineage-title"
          aside={<span className="section-caption">Recent publication metadata · no live market state</span>}
        />
        {summary.state === "loaded" ? (
          <ol className="research-lineage">
            <li><ResearchStage
              title="Universe"
              detail="Membership and eligibility decisions"
              publication={universe}
              href={universe?.status === "AVAILABLE" && universe.exact_sha256
                ? `/research/universes/${universe.exact_sha256}` : undefined}
            /></li>
            <li><ResearchStage
              title="Factors"
              detail="Raw research factor inputs"
              publication={factor}
              href={factor?.status === "AVAILABLE" && factor.exact_sha256
                ? `/research/factors/${factor.exact_sha256}` : undefined}
            /></li>
            <li><ResearchStage
              title="Ranking"
              detail="Persisted competition ranks and exact contributions"
              publication={ranking}
              href={ranking?.status === "AVAILABLE" && ranking.exact_sha256
                ? `/research/rankings/${ranking.exact_sha256}` : undefined}
            /></li>
            <li><ResearchStage
              title="Sector / Regime"
              detail="Ranking composition and bounded source breadth"
              publication={sectorRegime}
              href={sectorRegime?.status === "AVAILABLE" && sectorRegime.exact_sha256
                ? `/research/sector-regime/${sectorRegime.exact_sha256}` : undefined}
            /></li>
          </ol>
        ) : (
          <ErrorState
            title="Research summary unavailable"
            message={summary.state === "database_unavailable"
              ? "The research database is unavailable."
              : "Recent publication metadata could not be loaded."}
          />
        )}
        <p className="research-boundary-note">Raw factors are research inputs. Rankings, source breadth, and composition are descriptive persisted research records.</p>
      </section>

      <Button href="/backtests">Explore bounded Backtests {"\u2192"}</Button>
      <details className="provenance"><summary>Recent published history</summary>
      <section className="content-section" aria-labelledby="research-history-title">
        <SectionHeading eyebrow="Exact snapshots" title="Recent published history" titleId="research-history-title" />
        <Tabs label="Recent publication histories" items={[
          { label: "Universe", content: universes.state === "loaded" ? (
          <ResearchHistoryList title="Universe history" basePath="/research/universes" items={universes.data.items} emptyMessage={EMPTY_PUBLICATION} />
        ) : <ResearchFailure state={universes.state} title="Universe history unavailable" /> },
          { label: "Factors", content: factors.state === "loaded" ? (
          <ResearchHistoryList title="Factor history" basePath="/research/factors" items={factors.data.items} emptyMessage={EMPTY_PUBLICATION} />
        ) : <ResearchFailure state={factors.state} title="Factor history unavailable" /> },
          { label: "Ranking", content: rankings.state === "loaded" ? (
          <ResearchHistoryList title="Ranking history" basePath="/research/rankings" items={rankings.data.items} emptyMessage={EMPTY_PUBLICATION} />
        ) : <ResearchFailure state={rankings.state} title="Ranking history unavailable" /> },
          { label: "Sector / Regime", content: sectorRegimes.state === "loaded" ? (
          <ResearchHistoryList title="Sector / Regime history" basePath="/research/sector-regime" items={sectorRegimes.data.items} emptyMessage={EMPTY_PUBLICATION} />
        ) : <ResearchFailure state={sectorRegimes.state} title="Sector / Regime history unavailable" /> },
        ]} />
      </section></details>
    </AppShell>
  );
}
