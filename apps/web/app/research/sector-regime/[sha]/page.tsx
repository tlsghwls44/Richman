import { SnapshotMetadata } from "../../../../components/design-system";
import Link from "next/link";
import type { ComponentProps } from "react";

import { AppShell } from "../../../../components/app-shell";
import { PageHeader, SectionHeading } from "../../../../components/dashboard-components";
import { StatusBadge } from "../../../../components/status-badge";
import {
  ExactRational,
  ExactSha,
  ResearchFailure,
  SignedExactRational,
  formatPublishedAt,
} from "../../../../components/research-components";
import {
  fetchSectorRegimeAssignments,
  fetchSectorRegimeDetail,
  fetchSectorRegimeExposures,
} from "../../../../lib/backend";
import type {
  SectorAssignmentValue,
  SectorExposureValue,
} from "../../../../lib/backend";
import { runtimeIdentity } from "../../../../lib/runtime";

export const dynamic = "force-dynamic";

type QueryValue = string | string[] | undefined;
type PageProps = {
  params: Promise<{ sha: string }>;
  searchParams: Promise<Record<string, QueryValue>>;
};

function first(value: QueryValue): string | undefined {
  return Array.isArray(value) ? value[0] : value;
}

function boundedLimit(value: string | undefined): number {
  return value === "50" || value === "100" ? Number(value) : 25;
}

function queryHref(path: string, values: Record<string, string | undefined>): string {
  const query = new URLSearchParams();
  for (const [key, value] of Object.entries(values)) {
    if (value) query.set(key, value);
  }
  return query.size ? `${path}?${query.toString()}` : path;
}

function formatExactInteger(value: string): string {
  return BigInt(value).toString().replace(/\B(?=(\d{3})+(?!\d))/g, ",");
}

const BREADTH_LABELS = {
  POSITIVE_BREADTH: "Positive source breadth",
  MIXED_BREADTH: "Mixed source breadth",
  NEGATIVE_BREADTH: "Negative source breadth",
} as const;

function BreadthSummary({
  advancing,
  unchanged,
  declining,
  net,
  positive,
  negative,
  classification,
}: {
  advancing: string;
  unchanged: string;
  declining: string;
  net: ComponentProps<typeof SignedExactRational>["value"];
  positive: ComponentProps<typeof ExactRational>["value"];
  negative: ComponentProps<typeof SignedExactRational>["value"];
  classification: keyof typeof BREADTH_LABELS;
}) {
  return (
    <>
      <div className="research-table-wrap desktop-only">
        <table className="research-table breadth-table">
          <caption>Verified persisted source breadth summary for the exact Ranking membership</caption>
          <thead><tr><th scope="col">Advancing</th><th scope="col">Unchanged</th><th scope="col">Declining</th><th scope="col">Net breadth</th><th scope="col">Positive threshold</th><th scope="col">Negative threshold</th><th scope="col">Persisted classification</th></tr></thead>
          <tbody><tr>
            <td>{formatExactInteger(advancing)}</td>
            <td>{formatExactInteger(unchanged)}</td>
            <td>{formatExactInteger(declining)}</td>
            <td><SignedExactRational value={net} /></td>
            <td><ExactRational value={positive} /></td>
            <td><SignedExactRational value={negative} /></td>
            <td><StatusBadge tone="info">{BREADTH_LABELS[classification]}</StatusBadge></td>
          </tr></tbody>
        </table>
      </div>
      <dl className="breadth-cards mobile-only">
        <div><dt>Advancing</dt><dd>{formatExactInteger(advancing)}</dd></div>
        <div><dt>Unchanged</dt><dd>{formatExactInteger(unchanged)}</dd></div>
        <div><dt>Declining</dt><dd>{formatExactInteger(declining)}</dd></div>
        <div><dt>Net breadth</dt><dd><SignedExactRational value={net} /></dd></div>
        <div><dt>Positive threshold</dt><dd><ExactRational value={positive} /></dd></div>
        <div><dt>Negative threshold</dt><dd><SignedExactRational value={negative} /></dd></div>
        <div><dt>Persisted classification</dt><dd><StatusBadge tone="info">{BREADTH_LABELS[classification]}</StatusBadge></dd></div>
      </dl>
    </>
  );
}

function ExposureCards({ items }: { items: SectorExposureValue[] }) {
  return (
    <>
      <div className="research-table-wrap desktop-only">
        <table className="research-table composition-table">
          <caption>Ranking composition by the exact persisted source sector label</caption>
          <thead><tr><th scope="col">Source sector<br />Provider/source label</th><th scope="col">Members</th><th scope="col">Member share</th><th scope="col">Threshold</th><th scope="col">Threshold status</th></tr></thead>
          <tbody>
            {items.map((item) => (
              <tr key={item.source_sector_label}>
                <th scope="row" className="opaque-sector-label">{item.source_sector_label}</th>
                <td>{formatExactInteger(item.member_count)}</td>
                <td><ExactRational value={item.member_share} /></td>
                <td><ExactRational value={item.threshold} /></td>
                <td>{item.threshold_status === "ABOVE_THRESHOLD" ? "Above threshold" : "At or below threshold"}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      <div className="sector-exposure-cards mobile-only">
        {items.map((item) => (
          <article className="sector-exposure-card" key={item.source_sector_label}>
            <h3>Source sector <span>Provider/source label</span></h3>
            <p className="opaque-sector-label">{item.source_sector_label}</p>
            <dl>
              <div><dt>Members</dt><dd>{formatExactInteger(item.member_count)}</dd></div>
              <div><dt>Member share</dt><dd><ExactRational value={item.member_share} /></dd></div>
              <div><dt>Threshold</dt><dd><ExactRational value={item.threshold} /></dd></div>
              <div><dt>Threshold status</dt><dd>{item.threshold_status === "ABOVE_THRESHOLD" ? "Above threshold" : "At or below threshold"}</dd></div>
            </dl>
          </article>
        ))}
      </div>
    </>
  );
}

function AssignmentCards({ items }: { items: SectorAssignmentValue[] }) {
  return (
    <>
      <div className="research-table-wrap desktop-only">
        <table className="research-table assignment-table">
          <caption>Assignments for exact Ranking members</caption>
          <thead><tr><th scope="col">Market</th><th scope="col">Short code</th><th scope="col">Standard code</th><th scope="col">Source sector<br />Provider/source label</th><th scope="col">Ranking entry SHA-256</th></tr></thead>
          <tbody>
            {items.map((item) => (
              <tr key={`${item.market}:${item.short_code}`}>
                <th scope="row">{item.market}</th>
                <td><strong>{item.short_code}</strong></td>
                <td>{item.standard_code}</td>
                <td className="opaque-sector-label">{item.source_sector_label}</td>
                <td><ExactSha value={item.ranking_entry_sha256} /></td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      <div className="sector-assignment-cards mobile-only">
        {items.map((item) => (
          <article className="sector-assignment-card" key={`${item.market}:${item.short_code}`}>
            <div className="factor-card-identity"><span className="market-label">{item.market}</span><strong>{item.short_code}</strong></div>
            <dl>
              <div><dt>Standard code</dt><dd>{item.standard_code}</dd></div>
              <div><dt>Source sector · Provider/source label</dt><dd className="opaque-sector-label">{item.source_sector_label}</dd></div>
              <div><dt>Ranking entry SHA-256</dt><dd><ExactSha value={item.ranking_entry_sha256} /></dd></div>
            </dl>
          </article>
        ))}
      </div>
    </>
  );
}

export default async function SectorRegimePage({ params, searchParams }: PageProps) {
  const [{ sha }, query, web] = await Promise.all([
    params,
    searchParams,
    Promise.resolve(runtimeIdentity()),
  ]);
  const path = `/research/sector-regime/${encodeURIComponent(sha)}`;
  const assignmentMarket = first(query.assignment_market);
  const assignmentShortCode = first(query.assignment_short_code);
  const assignmentLabel = first(query.assignment_sector_label);
  const assignmentLimit = boundedLimit(first(query.assignment_limit));
  const assignmentCursor = first(query.assignment_cursor);
  const exposureLabel = first(query.exposure_sector_label);
  const exposureLimit = boundedLimit(first(query.exposure_limit));
  const exposureCursor = first(query.exposure_cursor);
  const [detail, assignments, exposures] = await Promise.all([
    fetchSectorRegimeDetail(process.env.API_BASE_URL, sha),
    fetchSectorRegimeAssignments(process.env.API_BASE_URL, sha, {
      limit: assignmentLimit,
      ...(assignmentCursor ? { cursor: assignmentCursor } : {}),
      ...(assignmentMarket ? { market: assignmentMarket } : {}),
      ...(assignmentShortCode ? { short_code: assignmentShortCode } : {}),
      ...(assignmentLabel ? { source_sector_label: assignmentLabel } : {}),
    }),
    fetchSectorRegimeExposures(process.env.API_BASE_URL, sha, {
      limit: exposureLimit,
      ...(exposureCursor ? { cursor: exposureCursor } : {}),
      ...(exposureLabel ? { source_sector_label: exposureLabel } : {}),
    }),
  ]);
  const urlState = {
    assignment_market: assignmentMarket,
    assignment_short_code: assignmentShortCode,
    assignment_sector_label: assignmentLabel,
    assignment_limit: String(assignmentLimit),
    assignment_cursor: assignmentCursor,
    exposure_sector_label: exposureLabel,
    exposure_limit: String(exposureLimit),
    exposure_cursor: exposureCursor,
  };

  return (
    <AppShell active="research" environment={web.environment}>
      {detail.state !== "loaded" ? (
        <>
          <PageHeader eyebrow="Exact Sector / Regime snapshot" title="Sector / Regime" description="This route opens one exact published Sector / Regime result by SHA-256." />
          <ResearchFailure state={detail.state} title="Sector / Regime result unavailable" />
        </>
      ) : (
        <>
          <PageHeader
            eyebrow="Bounded source breadth research"
            title="Sector / Regime"
            description="Verified Ranking composition and persisted source-breadth summary for the exact parent Ranking snapshot."
          />
          <section className="content-section" aria-labelledby="sector-snapshot-title">
            <SectionHeading eyebrow="Immutable snapshot" title={`${detail.data.definition_id} · ${detail.data.definition_version}`} titleId="sector-snapshot-title" />
            <div className="snapshot-header-card">
              <div className="snapshot-grade-row"><StatusBadge tone="grade">{detail.data.result_grade}</StatusBadge><span>Bounded grade</span></div>
              <SnapshotMetadata items={[
                { label: "Exact Sector / Regime SHA-256", value: <ExactSha value={detail.data.sector_regime_snapshot_sha256} /> },
                { label: "Exact Ranking parent", value: <span><Link className="lineage-sha-link" href={`/research/rankings/${detail.data.ranking_snapshot_sha256}`}><code className="sha-value">{detail.data.ranking_snapshot_sha256.slice(0, 8)}{String.fromCharCode(8230)}{detail.data.ranking_snapshot_sha256.slice(-4)}</code></Link><ExactSha value={detail.data.ranking_snapshot_sha256} /></span> },
                { label: "Definition", value: `${detail.data.definition_id} · ${detail.data.definition_version}` },
                { label: "Definition SHA-256", value: <ExactSha value={detail.data.definition_sha256} /> },
                { label: "As-of date", value: detail.data.as_of_date },
                { label: "Published at", value: formatPublishedAt(detail.data.published_at) },
                { label: "Dataset pin", value: `${detail.data.dataset_id} · ${detail.data.dataset_version}` },
                { label: "Manifest SHA-256", value: <ExactSha value={detail.data.manifest_sha256} /> },
              ]} />
            </div>
          </section>

          <section className="content-section" aria-labelledby="breadth-title">
            <SectionHeading eyebrow="Persisted values · verified against exact Ranking membership" title="Source breadth summary" titleId="breadth-title" />
            <BreadthSummary
              advancing={detail.data.breadth.advancing_count}
              unchanged={detail.data.breadth.unchanged_count}
              declining={detail.data.breadth.declining_count}
              net={detail.data.breadth.net_breadth}
              positive={detail.data.breadth.positive_threshold}
              negative={detail.data.breadth.negative_threshold}
              classification={detail.data.breadth.regime_classification}
            />
            <p className="research-boundary-note">Classification is shown exactly as persisted. This bounded source-breadth summary is informational and does not recommend an investment action.</p>
          </section>

          <section className="content-section" aria-labelledby="composition-title">
            <SectionHeading eyebrow="Exact ratios · shares sum to 1/1" title="Ranking composition" titleId="composition-title" aside={<span className="section-caption">Source sector labels are preserved exactly as stored.</span>} />
            <form className="research-filter-form sector-exposure-filter" method="get" action={path} aria-label="Filter Ranking composition">
              <label>Exact source sector label
                <input name="exposure_sector_label" defaultValue={exposureLabel ?? ""} maxLength={1000} autoComplete="off" />
              </label>
              <label>Rows per page
                <select name="exposure_limit" defaultValue={String(exposureLimit)}><option value="25">25</option><option value="50">50</option><option value="100">100</option></select>
              </label>
              {urlState.assignment_market ? <input type="hidden" name="assignment_market" value={urlState.assignment_market} /> : null}
              {urlState.assignment_short_code ? <input type="hidden" name="assignment_short_code" value={urlState.assignment_short_code} /> : null}
              {urlState.assignment_sector_label ? <input type="hidden" name="assignment_sector_label" value={urlState.assignment_sector_label} /> : null}
              <input type="hidden" name="assignment_limit" value={urlState.assignment_limit} />
              {assignmentCursor ? <input type="hidden" name="assignment_cursor" value={assignmentCursor} /> : null}
              <button type="submit">Apply filters</button>
            </form>
            {exposures.state === "loaded" ? (
              exposures.data.items.length === 0 ? <p className="empty-state" role="status">조건에 맞는 결과 없음</p> : (
                <>
                  <p className="research-result-count" role="status">{exposures.data.items.length} source labels on this page</p>
                  <ExposureCards items={exposures.data.items} />
                  <nav className="research-pagination" aria-label="Ranking composition pages">
                    <span>{exposureCursor ? "Filtered page" : "First page"}</span>
                    {exposures.data.next_cursor ? (
                      <Link className="pagination-link" href={queryHref(path, {
                        ...urlState,
                        exposure_cursor: exposures.data.next_cursor,
                      })} aria-label="Open next Ranking composition page">Next results <span aria-hidden="true">{"\u2192"}</span></Link>
                    ) : <span className="pagination-end">End of results</span>}
                  </nav>
                </>
              )
            ) : <ResearchFailure state={exposures.state} title="Ranking composition unavailable" />}
          </section>

          <section className="content-section" aria-labelledby="assignments-title">
            <SectionHeading eyebrow="Market · short code order" title="Sector assignments" titleId="assignments-title" aside={<span className="section-caption">Company-name authority is unavailable.</span>} />
            <form className="research-filter-form sector-assignment-filter" method="get" action={path} aria-label="Filter Sector / Regime assignments">
              <label>Market
                <select name="assignment_market" defaultValue={assignmentMarket ?? ""}><option value="">All markets</option><option value="KOSPI">KOSPI</option><option value="KOSDAQ">KOSDAQ</option></select>
              </label>
              <label>Short code
                <input name="assignment_short_code" defaultValue={assignmentShortCode ?? ""} maxLength={32} autoComplete="off" />
              </label>
              <label>Exact source sector label
                <input name="assignment_sector_label" defaultValue={assignmentLabel ?? ""} maxLength={1000} autoComplete="off" />
              </label>
              <label>Rows per page
                <select name="assignment_limit" defaultValue={String(assignmentLimit)}><option value="25">25</option><option value="50">50</option><option value="100">100</option></select>
              </label>
              {urlState.exposure_sector_label ? <input type="hidden" name="exposure_sector_label" value={urlState.exposure_sector_label} /> : null}
              <input type="hidden" name="exposure_limit" value={urlState.exposure_limit} />
              {exposureCursor ? <input type="hidden" name="exposure_cursor" value={exposureCursor} /> : null}
              <button type="submit">Apply filters</button>
            </form>
            {assignments.state === "loaded" ? (
              assignments.data.items.length === 0 ? <p className="empty-state" role="status">조건에 맞는 결과 없음</p> : (
                <>
                  <p className="research-result-count" role="status">{assignments.data.items.length} assignments on this page</p>
                  <AssignmentCards items={assignments.data.items} />
                  <nav className="research-pagination" aria-label="Sector assignment pages">
                    <span>{assignmentCursor ? "Filtered page" : "First page"}</span>
                    {assignments.data.next_cursor ? (
                      <Link className="pagination-link" href={queryHref(path, {
                        ...urlState,
                        assignment_cursor: assignments.data.next_cursor,
                      })} aria-label="Open next Sector assignment page">Next results <span aria-hidden="true">{"\u2192"}</span></Link>
                    ) : <span className="pagination-end">End of results</span>}
                  </nav>
                </>
              )
            ) : <ResearchFailure state={assignments.state} title="Sector assignments unavailable" />}
          </section>

          <p className="research-boundary-note">This page presents verified source labels, exact Ranking composition, and bounded source breadth. Labels are not normalized, translated, or mapped to a sector taxonomy.</p>
          <p className="research-back-link"><Link href="/research">← Back to Research</Link></p>
        </>
      )}
    </AppShell>
  );
}
