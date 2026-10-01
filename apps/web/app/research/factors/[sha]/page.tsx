import { SnapshotMetadata } from "../../../../components/design-system";
import Link from "next/link";

import { AppShell } from "../../../../components/app-shell";
import { PageHeader, SectionHeading } from "../../../../components/dashboard-components";
import {
  ExactSha,
  ResearchFailure,
  formatPublishedAt,
} from "../../../../components/research-components";
import {
  fetchFactorDetail,
  fetchFactorObservations,
} from "../../../../lib/backend";
import type { FactorObservationValue } from "../../../../lib/backend";
import { runtimeIdentity } from "../../../../lib/runtime";

export const dynamic = "force-dynamic";

type QueryValue = string | string[] | undefined;
type PageProps = {
  params: Promise<{ sha: string }>;
  searchParams: Promise<Record<string, QueryValue>>;
};

const FACTORS = [
  "SIZE_MARKET_CAP_RAW",
  "LIQUIDITY_TRADING_VALUE_RAW",
  "ACTIVITY_VOLUME_RAW",
] as const;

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

function RawFactorTable({ items }: { items: FactorObservationValue[] }) {
  return (
    <>
      <div className="research-table-wrap desktop-only">
        <table className="research-table factor-table">
          <caption>Raw research factor observations from this exact published FactorSnapshot</caption>
          <thead>
            <tr>
              <th scope="col">Market</th>
              <th scope="col">Short code</th>
              <th scope="col">Factor ID</th>
              <th scope="col">Raw exact value</th>
              <th scope="col">Unit</th>
            </tr>
          </thead>
          <tbody>
            {items.map((item) => (
              <tr key={`${item.market}:${item.short_code}:${item.factor_id}:${item.factor_version}`}>
                <th scope="row">{item.market}</th>
                <td><strong>{item.short_code}</strong></td>
                <td><code>{item.factor_id}</code></td>
                <td><code className="raw-integer" title={item.raw_value}>{formatExactInteger(item.raw_value)}</code></td>
                <td>{item.unit}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      <div className="factor-observation-cards mobile-only">
        {items.map((item) => (
          <article className="factor-observation-card" key={`${item.market}:${item.short_code}:${item.factor_id}:${item.factor_version}`}>
            <div className="factor-card-identity">
              <span className="market-label">{item.market}</span>
              <strong>{item.short_code}</strong>
            </div>
            <dl>
              <div><dt>Factor ID</dt><dd><code>{item.factor_id}</code></dd></div>
              <div><dt>Raw exact value</dt><dd><code className="raw-integer" title={item.raw_value}>{formatExactInteger(item.raw_value)}</code></dd></div>
              <div><dt>Unit</dt><dd>{item.unit}</dd></div>
            </dl>
          </article>
        ))}
      </div>
    </>
  );
}

export default async function FactorPage({ params, searchParams }: PageProps) {
  const [{ sha }, query, web] = await Promise.all([
    params,
    searchParams,
    Promise.resolve(runtimeIdentity()),
  ]);
  const path = `/research/factors/${encodeURIComponent(sha)}`;
  const market = first(query.market);
  const shortCode = first(query.short_code);
  const factorId = first(query.factor_id);
  const limit = boundedLimit(first(query.limit));
  const cursor = first(query.cursor);
  const [detail, observations] = await Promise.all([
    fetchFactorDetail(process.env.API_BASE_URL, sha),
    fetchFactorObservations(process.env.API_BASE_URL, sha, {
      limit,
      ...(cursor ? { cursor } : {}),
      ...(market ? { market } : {}),
      ...(shortCode ? { short_code: shortCode } : {}),
      ...(factorId ? { factor_id: factorId } : {}),
    }),
  ]);

  return (
    <AppShell active="research" environment={web.environment}>
      {detail.state !== "loaded" ? (
        <>
          <PageHeader eyebrow="Exact FactorSnapshot" title="Factors" description="This route opens one exact published raw research factor snapshot by SHA-256." />
          <ResearchFailure state={detail.state} title="Factor result unavailable" />
        </>
      ) : (
        <>
          <PageHeader
            eyebrow="Raw research factors · bounded research"
            title="Factors"
            description="Persisted raw inputs for the exact published FactorSnapshot. Values keep their exact integer representation and source unit."
          />
          <section className="content-section" aria-labelledby="factor-snapshot-title">
            <SectionHeading eyebrow="Immutable snapshot" title={`${detail.data.factor_set_id} · ${detail.data.factor_set_version}`} titleId="factor-snapshot-title" />
            <div className="snapshot-header-card">
              <div className="snapshot-grade-row"><span className="status-badge" data-tone="grade">{detail.data.bounded_grade}</span><span>Bounded grade</span></div>
              <SnapshotMetadata items={[
                { label: "Exact FactorSnapshot SHA-256", value: <ExactSha value={detail.data.snapshot_sha256} /> },
                { label: "FactorSet", value: `${detail.data.factor_set_id} · ${detail.data.factor_set_version}` },
                { label: "As-of date", value: detail.data.as_of_date },
                { label: "Published at", value: formatPublishedAt(detail.data.published_at) },
                { label: "Universe parent", value: <span><Link className="lineage-sha-link" href={`/research/universes/${detail.data.universe_snapshot_sha256}`}><code className="sha-value">{detail.data.universe_snapshot_sha256.slice(0, 8)}{String.fromCharCode(8230)}{detail.data.universe_snapshot_sha256.slice(-4)}</code></Link><ExactSha value={detail.data.universe_snapshot_sha256} /></span> },
                { label: "Dataset pin", value: `${detail.data.dataset_id} · ${detail.data.dataset_version}` },
                { label: "Manifest SHA-256", value: <ExactSha value={detail.data.manifest_sha256} /> },
              ]} />
            </div>
          </section>

          <section className="content-section" aria-labelledby="factor-observations-title">
            <SectionHeading
              eyebrow="Market · code · factor · version order"
              title="Raw research factor observations"
              titleId="factor-observations-title"
              aside={<span className="section-caption">Company-name authority is unavailable. Observations contain persisted market and short code only.</span>}
            />
            <form className="research-filter-form factor-filter-form" method="get" action={path} aria-label="Filter raw factor observations">
              <label>Market
                <select name="market" defaultValue={market ?? ""}>
                  <option value="">All markets</option><option value="KOSPI">KOSPI</option><option value="KOSDAQ">KOSDAQ</option>
                </select>
              </label>
              <label>Short code
                <input name="short_code" defaultValue={shortCode ?? ""} maxLength={32} autoComplete="off" />
              </label>
              <label>Factor ID
                <select name="factor_id" defaultValue={factorId ?? ""}>
                  <option value="">All factors</option>
                  {FACTORS.map((value) => <option value={value} key={value}>{value}</option>)}
                </select>
              </label>
              <label>Rows per page
                <select name="limit" defaultValue={String(limit)}><option value="25">25</option><option value="50">50</option><option value="100">100</option></select>
              </label>
              <button type="submit">Apply filters</button>
            </form>
            {observations.state === "loaded" ? (
              observations.data.items.length === 0 ? (
                <p className="empty-state" role="status">{"\uc870\uac74\uc5d0 \ub9de\ub294 \uacb0\uacfc \uc5c6\uc74c"}</p>
              ) : (
                <>
                  <p className="research-result-count" role="status">{observations.data.items.length} observations on this page</p>
                  <RawFactorTable items={observations.data.items} />
                  <nav className="research-pagination" aria-label="Factor observation pages">
                    <span>{cursor ? "Filtered page" : "First page"}</span>
                    {observations.data.next_cursor ? (
                      <Link className="pagination-link" href={queryHref(path, {
                        market,
                        short_code: shortCode,
                        factor_id: factorId,
                        limit: String(limit),
                        cursor: observations.data.next_cursor,
                      })} aria-label="Open next Factor observation page">Next results <span aria-hidden="true">{"\u2192"}</span></Link>
                    ) : <span className="pagination-end">End of results</span>}
                  </nav>
                </>
              )
            ) : <ResearchFailure state={observations.state} title="Factor observations unavailable" />}
          </section>
          <p className="research-boundary-note">These are raw research inputs: SIZE_MARKET_CAP_RAW v1 in KRW, LIQUIDITY_TRADING_VALUE_RAW v1 in KRW, and ACTIVITY_VOLUME_RAW v1 in SHARES. They carry no direction, preference, ranking meaning, or investment interpretation.</p>
          <p className="research-back-link"><Link href="/research">← Back to Research</Link></p>
        </>
      )}
    </AppShell>
  );
}
