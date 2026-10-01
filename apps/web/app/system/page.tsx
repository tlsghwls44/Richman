import { ScopeBanner } from "../../components/design-system";
import { isSyntheticDemo } from "../../lib/demo";
import { AppShell } from "../../components/app-shell";
import {
  ErrorState,
  MetadataList,
  PageHeader,
  ReadinessGrid,
  SectionHeading,
  systemIdentityItems,
} from "../../components/dashboard-components";
import { StatusBadge } from "../../components/status-badge";
import { fetchSystemStatus } from "../../lib/backend";
import { runtimeIdentity } from "../../lib/runtime";

export const dynamic = "force-dynamic";

export default async function SystemPage() {
  const web = runtimeIdentity();
  const demo = isSyntheticDemo();
  const system = await fetchSystemStatus(process.env.API_BASE_URL);

  return (
    <AppShell active="system" environment={web.environment}>
      <PageHeader
        eyebrow="Platform status"
        title="System"
        description="실행 환경과 코드 식별자, 데이터베이스 상태 및 준비 게이트를 확인합니다."
      />

      <section className="content-section" aria-labelledby="identity-title">
        <SectionHeading
          title="Runtime identity"
          titleId="identity-title"
          aside={demo ? <StatusBadge tone="info">FRONTEND SYNTHETIC PROVIDER</StatusBadge> : system.state === "loaded" && system.data.database_status === "connected"
            ? <StatusBadge tone="info">DATABASE CONNECTED</StatusBadge>
            : <StatusBadge tone="notice">DATABASE NOT READY</StatusBadge>}
        />
        <div className="summary-card">
          {demo ? <ScopeBanner title="Static synthetic fixtures">API and database are not connected. No private product or broker calls are made.</ScopeBanner> : null}
          <MetadataList items={systemIdentityItems(web, system)} />
          {!demo && system.state !== "loaded" ? (
            <ErrorState
              title={system.state === "not_configured" ? "API endpoint not configured" : "API status unavailable"}
              message={
                system.state === "not_configured"
                  ? "로컬 API_BASE_URL을 설정하면 API 및 데이터베이스 상태를 표시합니다."
                  : "Web 식별자는 표시했으며 API 상태는 확인할 수 없습니다."
              }
            />
          ) : null}
        </div>
      </section>

      <section className="content-section" aria-labelledby="system-readiness-title">
        <SectionHeading
          title="Readiness gates"
          titleId="system-readiness-title"
          aside={<span className="section-caption">KIS 연결은 NOT VERIFIED</span>}
        />
        <ReadinessGrid />
        <p className="system-footnote">
          준비 게이트는 코드에 명시된 보수적 상태입니다. 환경 변수나 문서 내용을 읽어 추정하지 않습니다.
        </p>
      </section>
    </AppShell>
  );
}
