import Link from "next/link";
import type { ReactNode } from "react";

import type {
  ExactRationalValue,
  PublicationMetadata,
  ResearchFetchResult,
} from "../lib/backend";
import { StatusBadge } from "./status-badge";

export function formatPublishedAt(value: string): string {
  return value.replace("T", " ").replace(/\.\d+Z$/, " UTC").replace(/Z$/, " UTC");
}

export function ExactSha({ value }: { value: string }) {
  return <code className="sha-value research-sha">{value}</code>;
}

export function ExactRational({ value }: { value: ExactRationalValue }) {
  return (
    <code className="exact-rational" aria-label={`Exact fraction ${value.numerator} over ${value.denominator}`}>
      {value.numerator}/{value.denominator}
    </code>
  );
}

export function ResearchFailure({
  state,
  title = "Research data unavailable",
}: {
  state: ResearchFetchResult<unknown>["state"];
  title?: string;
}) {
  const message = state === "not_found"
    ? "요청한 연구 결과를 찾을 수 없거나 표시할 수 없습니다."
    : state === "database_unavailable"
      ? "데이터베이스를 확인할 수 없습니다. 연결이 복구되면 다시 확인해 주세요."
      : state === "not_configured"
        ? "로컬 API_BASE_URL 설정 후 게시된 연구 결과를 표시합니다."
        : state === "request_rejected"
          ? "필터 또는 페이지 값이 유효하지 않습니다. 조건을 다시 확인해 주세요."
          : state === "invalid_response"
            ? "연구 데이터를 안전하게 확인할 수 없습니다."
            : "연구 API에 연결할 수 없습니다. 잠시 후 다시 확인해 주세요.";
  return (
    <div className="error-state research-error" role="status">
      <span className="error-symbol" aria-hidden="true">!</span>
      <div><h3>{title}</h3><p>{message}</p></div>
    </div>
  );
}

export function ResearchStage({
  title,
  detail,
  publication,
  href,
}: {
  title: string;
  detail: string;
  publication: PublicationMetadata | undefined;
  href?: string;
}) {
  const state = publication?.status ?? "NO_DATA";
  const statusLabel = state === "AVAILABLE"
    ? "게시됨"
    : state === "RESTRICTED"
      ? "표시할 수 없음"
      : state === "AMBIGUOUS"
        ? "모호한 게시 계보"
        : "게시된 연구 결과 없음";
  const content = (
    <>
      <div className="research-stage-heading">
        <span className="research-stage-number" aria-hidden="true">{title === "Universe" ? "01" : title === "Factors" ? "02" : title === "Ranking" ? "03" : "04"}</span>
        <div>
          <h3>{title}</h3>
          <p>{detail}</p>
        </div>
      </div>
      <StatusBadge tone={state === "AVAILABLE" ? "info" : "notice"}>{statusLabel}</StatusBadge>
      {state === "AVAILABLE" && publication ? (
        <>
          {publication.result_grade ? (
            <p className="research-grade"><span>Bounded grade</span><StatusBadge tone="grade">{publication.result_grade}</StatusBadge></p>
          ) : null}
          {publication.as_of_date ? <p className="research-stage-date">As of {publication.as_of_date}</p> : null}
          {publication.logical_id && publication.logical_version ? (
            <p className="research-stage-date">{publication.logical_id} · {publication.logical_version}</p>
          ) : null}
          {publication.exact_sha256 ? <ExactSha value={publication.exact_sha256} /> : null}
        </>
      ) : (
        <p className="research-stage-date">{state === "RESTRICTED" ? "게시 메타데이터를 숨겼습니다." : "이 단계의 세부 화면은 후속 범위입니다."}</p>
      )}
      {href && state === "AVAILABLE" ? <span className="research-stage-action">정확한 게시 결과 보기 <span aria-hidden="true">→</span></span> : null}
    </>
  );
  return href && state === "AVAILABLE" ? (
    <Link className="research-stage research-stage-link" href={href} aria-label={`${title} exact published detail`}>
      {content}
    </Link>
  ) : (
    <article className="research-stage">{content}</article>
  );
}

export function ResearchHistoryList<T extends { snapshot_sha256: string; as_of_date: string; bounded_grade: string }>(
  {
    title,
    basePath,
    items,
    emptyMessage,
    children,
  }: {
    title: string;
    basePath: string;
    items: T[];
    emptyMessage: string;
    children?: (item: T) => ReactNode;
  },
) {
  return (
    <section className="content-section" aria-label={title}>
      <div className="section-heading">
        <div><p className="section-eyebrow">Recent publication</p><h2>{title}</h2></div>
        <p className="section-caption">As-of date, publication time, then stable SHA order</p>
      </div>
      {items.length === 0 ? (
        <p className="empty-state">{emptyMessage}</p>
      ) : (
        <ul className="research-history-list">
          {items.map((item) => (
            <li key={item.snapshot_sha256}>
              <Link
                href={`${basePath}/${item.snapshot_sha256}`}
                aria-label={`Open exact ${title} detail ${item.snapshot_sha256}`}
              >
                <span className="research-history-date">{item.as_of_date}</span>
                <ExactSha value={`${item.snapshot_sha256.slice(0, 12)}…`} />
                <StatusBadge tone="grade">{item.bounded_grade}</StatusBadge>
                {children?.(item)}
                <span className="research-history-action" aria-hidden="true">열기 →</span>
              </Link>
            </li>
          ))}
        </ul>
      )}
    </section>
  );
}
