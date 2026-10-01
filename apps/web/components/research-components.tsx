import Link from "next/link";
import type { ReactNode } from "react";

import type {
  ExactRationalValue,
  PublicationMetadata,
  ResearchFetchResult,
  SignedExactRationalValue,
} from "../lib/backend";
import { Button, ShaIdentifier } from "./design-system";
import { StatusBadge } from "./status-badge";

export function formatPublishedAt(value: string): string {
  return value.replace("T", " ").replace(/\.\d+Z$/, " UTC").replace(/Z$/, " UTC");
}

export function ExactSha({ value }: { value: string }) {
  return <ShaIdentifier value={value} />;
}

export function ExactRational({ value }: { value: ExactRationalValue }) {
  return (
    <code className="exact-rational" aria-label={`Exact fraction ${value.numerator} over ${value.denominator}`}>
      {value.numerator}/{value.denominator}
    </code>
  );
}

export function SignedExactRational({ value }: { value: SignedExactRationalValue }) {
  return (
    <code className="exact-rational" aria-label={`Exact signed fraction ${value.numerator} over ${value.denominator}`}>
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
    ? "The published research result is missing or restricted."
    : state === "database_unavailable"
      ? "The research database is unavailable. Try again when the connection returns."
      : state === "not_configured"
        ? "Configure the local API connection to read published research."
        : state === "request_rejected"
          ? "The filter or page cursor is invalid. Review the values and try again."
          : state === "invalid_response"
            ? "The research response did not pass validation."
            : "The research API is unavailable. Try again shortly.";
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
    ? "Available"
    : state === "RESTRICTED"
      ? "Restricted"
      : state === "AMBIGUOUS"
        ? "Ambiguous"
        : "No published research result";
  const content = (
    <>
      <div className="research-stage-heading">
        <span className="research-stage-number" aria-hidden="true">
          {title === "Universe" ? "01" : title === "Factors" ? "02" : title === "Ranking" ? "03" : "04"}
        </span>
        <div><h3>{title === "Universe" ? "01" : title === "Factors" ? "02" : title === "Ranking" ? "03" : "04"} {title}</h3><p>{detail}</p></div>
      </div>
      <StatusBadge tone={state === "AVAILABLE" ? "success" : "notice"}>{statusLabel}</StatusBadge>
      {state === "AVAILABLE" && publication ? (
        <>
          {publication.result_grade ? (
            <p className="research-grade"><span>Bounded grade</span><StatusBadge tone="grade">{publication.result_grade}</StatusBadge></p>
          ) : null}
          {publication.as_of_date ? <p className="research-stage-date">As of {publication.as_of_date}</p> : null}
          {publication.logical_id && publication.logical_version ? (
            <p className="research-stage-date">{publication.logical_id} · {publication.logical_version}</p>
          ) : null}
          {publication.exact_sha256 ? <code className="sha-value">{publication.exact_sha256.slice(0, 8)}{String.fromCharCode(8230)}{publication.exact_sha256.slice(-4)}</code> : null}
        </>
      ) : (
        <p className="research-stage-date">
          {state === "RESTRICTED" ? "Published metadata is not available." : "No exact published snapshot is available."}
        </p>
      )}

    </>
  );
  return <article className="research-stage">{content}{href && state === "AVAILABLE" ? <Button href={href}>Inspect {title} publication {"\u2192"}</Button> : null}</article>;
}

export function ResearchHistoryList<T extends {
  snapshot_sha256: string;
  as_of_date: string;
  bounded_grade?: string;
  result_grade?: string;
}>(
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
              <Link href={`${basePath}/${item.snapshot_sha256}`} aria-label={`Open exact ${title} detail ${item.snapshot_sha256}`}>
                <span className="research-history-date">{item.as_of_date}</span>
                <code className="sha-value">{item.snapshot_sha256.slice(0, 8)}{String.fromCharCode(8230)}{item.snapshot_sha256.slice(-4)}</code>
                <StatusBadge tone="grade">{item.bounded_grade ?? item.result_grade ?? "Published research"}</StatusBadge>
                {children?.(item)}
                <span className="research-history-action" aria-hidden="true">Open detail {"\u2192"}</span>
              </Link>
            </li>
          ))}
        </ul>
      )}
    </section>
  );
}
