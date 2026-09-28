import { AppShell } from "../../components/app-shell";
import { ErrorState, PageHeader, SectionHeading } from "../../components/dashboard-components";
import {
  ResearchFailure,
  ResearchHistoryList,
  ResearchStage,
} from "../../components/research-components";
import { fetchDashboardSummary, fetchRankingHistory, fetchUniverseHistory } from "../../lib/backend";
import type { PublicationDomain } from "../../lib/backend";
import { runtimeIdentity } from "../../lib/runtime";

export const dynamic = "force-dynamic";

export default async function ResearchPage() {
  const web = runtimeIdentity();
  const [summary, universes, rankings] = await Promise.all([
    fetchDashboardSummary(process.env.API_BASE_URL),
    fetchUniverseHistory(process.env.API_BASE_URL, { limit: 5 }),
    fetchRankingHistory(process.env.API_BASE_URL, { limit: 5 }),
  ]);
  const publications = summary.state === "loaded" ? summary.data.publications : [];
  const byDomain = new Map<PublicationDomain, (typeof publications)[number]>(
    publications.map((item) => [item.domain, item]),
  );
  const universe = byDomain.get("UNIVERSE");
  const ranking = byDomain.get("RANKING");

  return (
    <AppShell active="research" environment={web.environment}>
      <PageHeader
        eyebrow="Published research lineage"
        title="Research"
        description="게시된 Universe에서 Factors와 Ranking으로 이어지는 정확한 연구 계보를 확인합니다. 모든 값은 제한된 연구 등급의 기록이며 투자 권유가 아닙니다."
      />

      <section className="content-section" aria-labelledby="research-lineage-title">
        <SectionHeading
          eyebrow="Lineage"
          title="Universe → Factors → Ranking → Sector / Regime"
          titleId="research-lineage-title"
          aside={<span className="section-caption">Recent publication metadata · no live market state</span>}
        />
        {summary.state === "loaded" ? (
          <ol className="research-lineage">
            <li><ResearchStage title="Universe" detail="Membership and eligibility decisions" publication={universe} href={universe?.status === "AVAILABLE" && universe.exact_sha256 ? `/research/universes/${universe.exact_sha256}` : undefined} /></li>
            <li><ResearchStage title="Factors" detail="Persisted raw factor snapshot" publication={byDomain.get("FACTORS")} /></li>
            <li><ResearchStage title="Ranking" detail="Exact composite and factor contributions" publication={ranking} href={ranking?.status === "AVAILABLE" && ranking.exact_sha256 ? `/research/rankings/${ranking.exact_sha256}` : undefined} /></li>
            <li><ResearchStage title="Sector / Regime" detail="Published sector and regime metadata" publication={byDomain.get("SECTOR_REGIME")} /></li>
          </ol>
        ) : (
          <ErrorState
            title="Research summary unavailable"
            message={summary.state === "database_unavailable" ? "데이터베이스를 확인할 수 없습니다." : "최근 게시 메타데이터를 안전하게 불러오지 못했습니다."}
          />
        )}
        <p className="research-boundary-note">Research records describe their published inputs and bounded grade. They do not represent a recommendation, alpha, live market state, or broker authority.</p>
      </section>

      <section className="content-section" aria-labelledby="research-history-title">
        <SectionHeading eyebrow="Exact snapshots" title="Published history" titleId="research-history-title" />
        {universes.state === "loaded" ? (
          <ResearchHistoryList
            title="Universe history"
            basePath="/research/universes"
            items={universes.data.items}
            emptyMessage="게시된 연구 결과 없음"
          />
        ) : <ResearchFailure state={universes.state} title="Universe history unavailable" />}
        {rankings.state === "loaded" ? (
          <ResearchHistoryList
            title="Ranking history"
            basePath="/research/rankings"
            items={rankings.data.items}
            emptyMessage="게시된 연구 결과 없음"
          />
        ) : <ResearchFailure state={rankings.state} title="Ranking history unavailable" />}
      </section>
    </AppShell>
  );
}
