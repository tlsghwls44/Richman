import { AppShell } from "../components/app-shell";
import {
  ErrorState,
  MetadataList,
  PageHeader,
  PublicationCard,
  ReadinessGrid,
  SectionHeading,
  apiStateLabel,
  databaseLabel,
} from "../components/dashboard-components";
import { StatusBadge } from "../components/status-badge";
import { fetchDashboardSummary, fetchSystemStatus } from "../lib/backend";
import { runtimeIdentity } from "../lib/runtime";

export const dynamic = "force-dynamic";

export default async function Home() {
  const web = runtimeIdentity();
  const [system, summary] = await Promise.all([
    fetchSystemStatus(process.env.API_BASE_URL),
    fetchDashboardSummary(process.env.API_BASE_URL),
  ]);
  const api = system.state === "loaded" ? system.data : undefined;

  return (
    <AppShell active="dashboard" environment={web.environment}>
      <PageHeader
        eyebrow="Workspace overview"
        title="Dashboard"
        description="발행된 결과의 최근 메타데이터와 시스템 준비 상태를 확인합니다."
      />

      <section className="content-section" aria-labelledby="system-summary-title">
        <SectionHeading
          eyebrow="Runtime context"
          title="Product & system"
          titleId="system-summary-title"
          aside={<StatusBadge tone="notice">READ ONLY</StatusBadge>}
        />
        <div className="summary-card">
          <MetadataList
            items={[
              { label: "API", value: apiStateLabel(system) },
              { label: "Database", value: databaseLabel(api?.database_status) },
              { label: "Environment", value: web.environment },
              { label: "API environment", value: api?.environment ?? "Unavailable" },
              { label: "Web Git SHA", value: <code className="sha-value">{web.git_sha}</code> },
              {
                label: "API Git SHA",
                value: api ? <code className="sha-value">{api.git_sha}</code> : "Unavailable",
              },
            ]}
          />
          {system.state !== "loaded" ? (
            <ErrorState
              title={system.state === "not_configured" ? "API endpoint not configured" : "API status unavailable"}
              message={
                system.state === "not_configured"
                  ? "로컬 API_BASE_URL을 설정하면 시스템 정보를 표시합니다."
                  : "API 상태를 안전하게 확인할 수 없습니다. 나머지 화면은 계속 사용할 수 있습니다."
              }
            />
          ) : null}
        </div>
      </section>

      <section className="content-section" aria-labelledby="readiness-title">
        <SectionHeading
          eyebrow="Capability gates"
          title="Readiness"
          titleId="readiness-title"
          aside={<span className="section-caption">NO = 해당 준비 조건이 충족되지 않음</span>}
        />
        <ReadinessGrid />
      </section>

      <section className="content-section" aria-labelledby="publication-title">
        <SectionHeading
          eyebrow="Published metadata"
          title="Latest published metadata"
          titleId="publication-title"
          aside={<span className="section-caption">Recent does not indicate current authority</span>}
        />
        {summary.state === "loaded" ? (
          <div className="publication-grid">
            {summary.data.publications.map((publication) => (
              <PublicationCard key={publication.domain} publication={publication} />
            ))}
          </div>
        ) : (
          <ErrorState
            title={summary.state === "database_unavailable" ? "Database unavailable" : "Publication metadata unavailable"}
            message={
              summary.state === "database_unavailable"
                ? "데이터베이스를 확인할 수 없습니다. 연결이 복구되면 최근 발행 메타데이터를 불러옵니다."
                : summary.state === "not_configured"
                  ? "로컬 API_BASE_URL을 설정하면 발행 메타데이터를 불러옵니다."
                  : "메타데이터를 안전하게 읽지 못했습니다. 잠시 후 다시 확인해 주세요."
            }
          />
        )}
      </section>
    </AppShell>
  );
}
