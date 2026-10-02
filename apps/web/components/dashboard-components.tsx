import type { ReactNode } from "react";
import Link from "next/link";

import type {
  DatabaseStatus,
  FetchResult,
  PublicationMetadata,
  SystemStatus,
} from "../lib/backend";
import { StatusBadge } from "./status-badge";

const PUBLICATION_LABELS: Record<PublicationMetadata["domain"], string> = {
  UNIVERSE: "Universe",
  FACTORS: "Factors",
  RANKING: "Ranking",
  SECTOR_REGIME: "Sector / Regime",
  BACKTEST: "Backtest",
  PORTFOLIO: "Portfolio",
  TRADING_CORE: "Trading Core",
};

const STATUS_LABELS: Record<PublicationMetadata["status"], string> = {
  AVAILABLE: "Available",
  NO_DATA: "발행된 데이터 없음",
  RESTRICTED: "Restricted / unavailable",
  AMBIGUOUS: "Ambiguous authority",
};

export function PageHeader({
  eyebrow,
  title,
  description,
}: {
  eyebrow: string;
  title: string;
  description: string;
}) {
  return (
    <div className="page-heading">
      <p className="eyebrow">{eyebrow}</p>
      <h1>{title}</h1>
      <p className="page-description">{description}</p>
    </div>
  );
}

export function SectionHeading({
  eyebrow,
  title,
  aside,
  titleId,
}: {
  eyebrow?: string;
  title: string;
  aside?: ReactNode;
  titleId?: string;
}) {
  return (
    <div className="section-heading">
      <div>
        {eyebrow ? <p className="section-eyebrow">{eyebrow}</p> : null}
        <h2 id={titleId}>{title}</h2>
      </div>
      {aside}
    </div>
  );
}

export function MetadataList({
  items,
}: {
  items: { label: string; value: ReactNode; className?: string }[];
}) {
  return (
    <dl className="metadata-list">
      {items.map((item) => (
        <div className="metadata-row" key={item.label}>
          <dt>{item.label}</dt>
          <dd className={item.className}>{item.value}</dd>
        </div>
      ))}
    </dl>
  );
}

export function ReadinessGrid() {
  const items = [
    { label: "PIT Dataset", value: "NO", note: "Point-in-time gate" },
    { label: "Backtest Grade", value: "NO", note: "Backtest-grade data" },
    { label: "PAPER", value: "NO", note: "Execution readiness" },
    { label: "LIVE", value: "NO", note: "Execution readiness" },
    { label: "KIS connectivity", value: "NOT VERIFIED", note: "인증 연결 미검증" },
  ];
  return <>
    <div className="research-table-wrap desktop-only"><table className="research-table readiness-table"><caption>Capability / State / Meaning</caption><thead><tr><th scope="col">Capability</th><th scope="col">State</th><th scope="col">Meaning</th></tr></thead><tbody>{items.map((item) => <tr key={item.label}><th scope="row">{item.label}</th><td>{item.value}</td><td>{item.note}</td></tr>)}</tbody></table></div>
    <div className="readiness-grid mobile-only">{items.map((item) => <article className="readiness-tile" key={item.label}><h3>{item.label}</h3><StatusBadge tone="notice">{item.value}</StatusBadge><p>{item.note}</p></article>)}</div>
  </>;
}

function displayTimestamp(value: string): string {
  return value.replace("T", " ").replace(/\.\d+Z$/, " UTC").replace(/Z$/, " UTC");
}

export function PublicationCard({ publication }: { publication: PublicationMetadata }) {
  const label = PUBLICATION_LABELS[publication.domain];
  const exactBacktestHref = ["BACKTEST", "PORTFOLIO", "TRADING_CORE"].includes(publication.domain) &&
    publication.status === "AVAILABLE" && publication.exact_sha256 && /^[0-9a-f]{64}$/.test(publication.exact_sha256)
    ? `/${publication.domain === "TRADING_CORE" ? "orders/batches" : publication.domain === "PORTFOLIO" ? "portfolio" : "backtests"}/${publication.exact_sha256}`
    : undefined;
  return (
    <article className="publication-card">
      <div className="publication-heading">
        <div>
          <p className="section-eyebrow">{publication.domain === "TRADING_CORE" ? "Recent record" : "Recent publication"}</p>
          <h3>{exactBacktestHref
            ? <Link className="publication-exact-link" href={exactBacktestHref}>{label}</Link>
            : label}</h3>
        </div>
        <StatusBadge tone={publication.status === "AVAILABLE" ? "success" : "notice"}>
          {STATUS_LABELS[publication.status]}
        </StatusBadge>
      </div>
      {publication.status === "AVAILABLE" ? (
        <>
          {publication.result_grade ? (
            <div className="grade-line">
              <span className="metadata-label">Result grade</span>
              <StatusBadge tone="grade">{publication.result_grade}</StatusBadge>
            </div>
          ) : null}
          <MetadataList
            items={[
              ...(publication.as_of_date ? [{ label: "As of date", value: publication.as_of_date }] : []),
              ...(publication.published_at
                ? [{ label: "Published at", value: displayTimestamp(publication.published_at) }]
                : []),
              ...(publication.recorded_at
                ? [{ label: "Recorded at", value: displayTimestamp(publication.recorded_at) }]
                : []),
              ...(publication.logical_id ? [{ label: "Logical ID", value: publication.logical_id }] : []),
              ...(publication.logical_version
                ? [{ label: "Version", value: publication.logical_version }]
                : []),
              ...(publication.exact_sha256
                ? [{
                    label: "Exact SHA-256",
                    value: <code className="sha-value">{publication.exact_sha256}</code>,
                  }]
                : []),
            ]}
          />
        </>
      ) : publication.status === "NO_DATA" ? (
        <p className="empty-state">이 영역에는 아직 발행된 데이터가 없습니다.</p>
      ) : publication.status === "RESTRICTED" ? (
        <p className="empty-state">현재 표시 권한을 확인할 수 없어 메타데이터를 숨겼습니다.</p>
      ) : (
        <p className="empty-state">여러 종료 계보가 있어 단일 포트폴리오를 선택할 수 없습니다.</p>
      )}
    </article>
  );
}

export function ErrorState({
  title,
  message,
}: {
  title: string;
  message: string;
}) {
  return (
    <div className="error-state" role="status">
      <span className="error-symbol" aria-hidden="true">!</span>
      <div><h3>{title}</h3><p>{message}</p></div>
    </div>
  );
}

export function apiStateLabel<T>(result: FetchResult<T>): string {
  if (result.state === "loaded") return "Available";
  if (result.state === "not_configured") return "Not configured";
  if (result.state === "database_unavailable") return "Database unavailable";
  if (result.state === "invalid_response") return "Invalid response";
  return "Unavailable";
}

export function databaseLabel(status: DatabaseStatus | undefined): string {
  if (status === "connected") return "Connected";
  if (status === "not_configured") return "Not configured";
  if (status === "unavailable") return "Unavailable";
  return "Unknown";
}

export function systemIdentityItems(
  web: { application_version: string; git_sha: string; environment: string },
  result: FetchResult<SystemStatus>,
) {
  const api = result.state === "loaded" ? result.data : undefined;
  return [
    { label: "API", value: apiStateLabel(result) },
    { label: "Database", value: databaseLabel(api?.database_status) },
    { label: "Environment", value: web.environment },
    { label: "API environment", value: api?.environment ?? "Unavailable" },
    { label: "Trading mode", value: api?.trading_mode ?? "Unavailable" },
    { label: "Web version", value: web.application_version },
    { label: "Web Git SHA", value: <code className="sha-value">{web.git_sha}</code> },
    { label: "API version", value: api?.application_version ?? "Unavailable" },
    {
      label: "API Git SHA",
      value: api ? <code className="sha-value">{api.git_sha}</code> : "Unavailable",
    },
  ];
}
