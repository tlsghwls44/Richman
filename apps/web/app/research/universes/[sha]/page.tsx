import { SnapshotMetadata } from "../../../../components/design-system";
import Link from "next/link";

import { AppShell } from "../../../../components/app-shell";
import { PageHeader, SectionHeading } from "../../../../components/dashboard-components";
import { StatusBadge } from "../../../../components/status-badge";
import {
  ExactSha,
  ResearchFailure,
  formatPublishedAt,
} from "../../../../components/research-components";
import {
  fetchUniverseDetail,
  fetchUniverseMemberships,
} from "../../../../lib/backend";
import type { UniverseMembership } from "../../../../lib/backend";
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
  return `${path}?${query.toString()}`;
}

function MembershipReasons({ codes }: { codes: string[] }) {
  return <ul className="reason-list">{codes.map((code) => <li key={code}>{code}</li>)}</ul>;
}

function MembershipCard({ item }: { item: UniverseMembership }) {
  return (
    <article className="membership-card">
      <div className="membership-card-identity">
        <span className="market-label">{item.market}</span>
        <strong>{item.short_code}</strong>
        {item.standard_code ? <span className="standard-code">Standard code {item.standard_code}</span> : null}
      </div>
      <div className="membership-card-status">
        <StatusBadge tone={item.status === "INCLUDED" ? "info" : "notice"}>{item.status}</StatusBadge>
        <MembershipReasons codes={item.reason_codes} />
      </div>
    </article>
  );
}

function MembershipTable({ items }: { items: UniverseMembership[] }) {
  return (
    <>
      <div className="research-table-wrap desktop-only">
        <table className="research-table membership-table">
          <caption>Universe membership decisions for this exact published snapshot</caption>
          <thead><tr><th scope="col">Market</th><th scope="col">Short code</th><th scope="col">Standard code</th><th scope="col">Status</th><th scope="col">Reason codes</th></tr></thead>
          <tbody>
            {items.map((item) => (
              <tr key={`${item.market}:${item.short_code}`}>
                <th scope="row">{item.market}</th>
                <td><strong>{item.short_code}</strong></td>
                <td>{item.standard_code ?? "—"}</td>
                <td><StatusBadge tone={item.status === "INCLUDED" ? "info" : "notice"}>{item.status}</StatusBadge></td>
                <td><MembershipReasons codes={item.reason_codes} /></td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      <div className="membership-card-list mobile-only">
        {items.map((item) => <MembershipCard key={`${item.market}:${item.short_code}`} item={item} />)}
      </div>
    </>
  );
}

export default async function UniversePage({ params, searchParams }: PageProps) {
  const [{ sha }, query, web] = await Promise.all([params, searchParams, Promise.resolve(runtimeIdentity())]);
  const path = `/research/universes/${encodeURIComponent(sha)}`;
  const market = first(query.market);
  const shortCode = first(query.short_code);
  const status = first(query.status);
  const rawLimit = first(query.limit);
  const limit = boundedLimit(rawLimit);
  const cursor = first(query.cursor);
  const [detail, memberships] = await Promise.all([
    fetchUniverseDetail(process.env.API_BASE_URL, sha),
    fetchUniverseMemberships(process.env.API_BASE_URL, sha, {
      limit,
      ...(cursor ? { cursor } : {}),
      ...(market ? { market } : {}),
      ...(shortCode ? { short_code: shortCode } : {}),
      ...(status ? { status } : {}),
    }),
  ]);

  return (
    <AppShell active="research" environment={web.environment}>
      {detail.state !== "loaded" ? (
        <>
          <PageHeader eyebrow="Exact published Universe" title="Universe" description="요청한 게시 결과를 확인할 수 없습니다." />
          <ResearchFailure state={detail.state} title="Universe 결과를 표시할 수 없습니다" />
        </>
      ) : (
        <>
          <PageHeader
            eyebrow="Recent publication · bounded research"
            title="Universe"
            description="이 화면은 정확히 지정한 게시 Universe의 포함·제외 판정과 저장된 근거 코드를 읽기 전용으로 보여 줍니다."
          />
          <section className="content-section" aria-labelledby="universe-snapshot-title">
            <SectionHeading eyebrow="Immutable snapshot" title={`${detail.data.universe_id} · ${detail.data.universe_version}`} titleId="universe-snapshot-title" />
            <div className="snapshot-header-card">
              <div className="snapshot-grade-row"><StatusBadge tone="grade">{detail.data.bounded_grade}</StatusBadge><span>Bounded grade</span></div>
              <SnapshotMetadata items={[
                { label: "Exact snapshot SHA-256", value: <ExactSha value={detail.data.snapshot_sha256} /> },
                { label: "As-of date", value: detail.data.as_of_date },
                { label: "Published at", value: formatPublishedAt(detail.data.published_at) },
                { label: "Market scope", value: detail.data.market_scope.join(", ") },
                { label: "Included decisions", value: detail.data.included_count },
                { label: "Excluded decisions", value: detail.data.excluded_count },
                { label: "Source dataset", value: `${detail.data.source_dataset_id} · ${detail.data.source_dataset_version}` },
                { label: "Source manifest SHA-256", value: <ExactSha value={detail.data.source_manifest_sha256} /> },
              ]} />
            </div>
          </section>

          <section className="content-section" aria-labelledby="membership-title">
            <SectionHeading
              eyebrow="Persisted membership decisions"
              title="Membership"
              titleId="membership-title"
              aside={<span className="section-caption">Market and short code are the persisted security identity. No issuer names are available.</span>}
            />
            <form className="research-filter-form" method="get" action={path} aria-label="Filter Universe memberships">
              <label>Market
                <input name="market" defaultValue={market ?? ""} maxLength={32} autoComplete="off" />
              </label>
              <label>Short code
                <input name="short_code" defaultValue={shortCode ?? ""} maxLength={32} autoComplete="off" />
              </label>
              <label>Status
                <select name="status" defaultValue={status ?? ""}>
                  <option value="">All decisions</option><option value="INCLUDED">Included</option><option value="EXCLUDED">Excluded</option>
                </select>
              </label>
              <label>Rows per page
                <select name="limit" defaultValue={String(limit)}>
                  <option value="25">25</option><option value="50">50</option><option value="100">100</option>
                </select>
              </label>
              <button type="submit">Apply filters</button>
            </form>
            {memberships.state === "loaded" ? (
              memberships.data.items.length === 0 ? (
                <p className="empty-state" role="status">조건에 맞는 결과 없음</p>
              ) : (
                <>
                  <p className="research-result-count" role="status">{memberships.data.items.length} membership decisions on this page</p>
                  <MembershipTable items={memberships.data.items} />
                  <nav className="research-pagination" aria-label="Universe membership pages">
                    <span>{cursor ? "Filtered page" : "First page"}</span>
                    {memberships.data.next_cursor ? (
                      <Link className="pagination-link" href={queryHref(path, {
                        market,
                        short_code: shortCode,
                        status,
                        limit: String(limit),
                        cursor: memberships.data.next_cursor,
                      })} aria-label="Open next membership page">Next results <span aria-hidden="true">→</span></Link>
                    ) : <span className="pagination-end">End of results</span>}
                  </nav>
                </>
              )
            ) : <ResearchFailure state={memberships.state} title="Membership decisions unavailable" />}
          </section>
          <p className="research-boundary-note">This bounded research record is informational. It does not imply an investment recommendation, alpha, live market state, or broker authority.</p>
          <p className="research-back-link"><Link href="/research">← Back to Research</Link></p>
        </>
      )}
    </AppShell>
  );
}
