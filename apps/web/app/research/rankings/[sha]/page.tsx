import { SnapshotMetadata } from "../../../../components/design-system";
import Link from "next/link";

import { AppShell } from "../../../../components/app-shell";
import { PageHeader, SectionHeading } from "../../../../components/dashboard-components";
import { StatusBadge } from "../../../../components/status-badge";
import {
  ExactRational,
  ExactSha,
  ResearchFailure,
  formatPublishedAt,
} from "../../../../components/research-components";
import {
  fetchRankingDetail,
  fetchRankingEntries,
} from "../../../../lib/backend";
import type { RankingEntryValue } from "../../../../lib/backend";
import { runtimeIdentity } from "../../../../lib/runtime";

export const dynamic = "force-dynamic";

type QueryValue = string | string[] | undefined;
type PageProps = {
  params: Promise<{ sha: string }>;
  searchParams: Promise<Record<string, QueryValue>>;
};

const FACTOR_LABELS: Record<string, string> = {
  SIZE_MARKET_CAP_RAW: "Market capitalization",
  LIQUIDITY_TRADING_VALUE_RAW: "Trading value",
  ACTIVITY_VOLUME_RAW: "Volume",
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

function ContributionList({ entry }: { entry: RankingEntryValue }) {
  return (
    <details className="contribution-details">
      <summary>Factor contributions ({entry.factor_contributions.length})</summary>
      <div className="contribution-list">
        {entry.factor_contributions.map((item) => (
          <article className="contribution-item" key={`${item.factor_id}:${item.factor_version}`}>
            <h4><code>{item.factor_id}</code><span>{FACTOR_LABELS[item.factor_id]}</span></h4>
            <dl>
              <div><dt>Raw factor value</dt><dd>{item.raw_value_integer}</dd></div>
              <div><dt>Normalized score</dt><dd><ExactRational value={item.normalized_score} /></dd></div>
              <div><dt>Weight</dt><dd>{item.weight_integer}</dd></div>
              <div><dt>Contribution</dt><dd><ExactRational value={item.contribution} /></dd></div>
            </dl>
          </article>
        ))}
      </div>
      <p className="contribution-note">Raw value, normalized score, weight, and contribution retain their separate meanings. Values are exact; no rounded decimal is used as authority.</p>
    </details>
  );
}

function RankingCard({ entry }: { entry: RankingEntryValue }) {
  return (
    <article className="ranking-entry-card">
      <div className="ranking-entry-priority">
        <span className="ranking-rank-label">Persisted rank</span>
        <strong className="ranking-rank">{entry.rank}</strong>
      </div>
      <div className="ranking-entry-identity">
        <span className="market-label">{entry.market}</span>
        <strong>{entry.short_code}</strong>
        {entry.standard_code ? <span className="standard-code">Standard code {entry.standard_code}</span> : null}
      </div>
      <div className="ranking-entry-score">
        <span>Exact composite score</span>
        <ExactRational value={entry.composite_score} />
      </div>
      <ContributionList entry={entry} />
    </article>
  );
}

function RankingTable({ items, contributionHref }: { items: RankingEntryValue[]; contributionHref: (entry: RankingEntryValue) => string }) {
  return (
    <>
      <div className="research-table-wrap desktop-only">
        <table className="research-table ranking-table">
          <caption>Published Ranking entries in persisted competition-rank order</caption>
          <thead><tr><th scope="col">Rank</th><th scope="col">Market</th><th scope="col">Short code</th><th scope="col">Standard code</th><th scope="col">Exact composite</th><th scope="col">Factor contributions</th></tr></thead>
          <tbody>
            {items.map((entry) => (
              <tr key={`${entry.market}:${entry.short_code}`}>
                <th scope="row">{entry.rank}</th>
                <td>{entry.market}</td>
                <td><strong>{entry.short_code}</strong></td>
                <td>{entry.standard_code ?? "—"}</td>
                <td><ExactRational value={entry.composite_score} /></td>
                <td><Link href={contributionHref(entry)} aria-label={`Inspect factor contributions for ${entry.market} ${entry.short_code}`}>{entry.factor_contributions.length} raw factors <span aria-hidden="true">→</span></Link></td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      <div className="ranking-card-list mobile-only">
        {items.map((entry) => <RankingCard key={`${entry.market}:${entry.short_code}`} entry={entry} />)}
      </div>
    </>
  );
}

function ContributionTable({ entry }: { entry: RankingEntryValue }) {
  return <section className="content-section" id="ranking-contributions" aria-label="Selected entry factor contributions"><SectionHeading title="Selected entry · factor contributions" /><p className="section-description">{entry.market} · {entry.short_code}. Raw observation, normalized score, weight and contribution remain separate values.</p><div className="research-table-wrap desktop-only"><table className="research-table contribution-table"><caption>Exact persisted factor contributions</caption><thead><tr><th scope="col">Factor ID</th><th scope="col">Raw value</th><th scope="col">Normalized score</th><th scope="col">Weight</th><th scope="col">Contribution</th></tr></thead><tbody>{entry.factor_contributions.map((item) => <tr key={item.factor_id}><th scope="row">{item.factor_id}</th><td><code>{item.raw_value_integer}</code></td><td><ExactRational value={item.normalized_score} /></td><td>{item.weight_integer}</td><td><ExactRational value={item.contribution} /></td></tr>)}</tbody></table></div><div className="mobile-only"><ContributionList entry={entry} /></div></section>;
}

export default async function RankingPage({ params, searchParams }: PageProps) {
  const [{ sha }, query, web] = await Promise.all([params, searchParams, Promise.resolve(runtimeIdentity())]);
  const path = `/research/rankings/${encodeURIComponent(sha)}`;
  const market = first(query.market);
  const shortCode = first(query.short_code);
  const rankMin = first(query.rank_min);
  const rankMax = first(query.rank_max);
  const rawLimit = first(query.limit);
  const limit = boundedLimit(rawLimit);
  const cursor = first(query.cursor);
  const [detail, entries] = await Promise.all([
    fetchRankingDetail(process.env.API_BASE_URL, sha),
    fetchRankingEntries(process.env.API_BASE_URL, sha, {
      limit,
      ...(cursor ? { cursor } : {}),
      ...(market ? { market } : {}),
      ...(shortCode ? { short_code: shortCode } : {}),
      ...(rankMin ? { rank_min: rankMin } : {}),
      ...(rankMax ? { rank_max: rankMax } : {}),
    }),
  ]);

  return (
    <AppShell active="research" environment={web.environment}>
      {detail.state !== "loaded" ? (
        <>
          <PageHeader eyebrow="Exact published Ranking" title="Ranking" description="요청한 게시 결과를 확인할 수 없습니다." />
          <ResearchFailure state={detail.state} title="Ranking 결과를 표시할 수 없습니다" />
        </>
      ) : (
        <>
          <PageHeader
            eyebrow="Recent publication · bounded research"
            title="Ranking"
            description="게시된 정확한 composite 값과 저장된 factor contribution을 보여 줍니다. 순위는 저장된 competition rank를 그대로 유지합니다."
          />
          <section className="content-section" aria-labelledby="ranking-snapshot-title">
            <SectionHeading eyebrow="Immutable snapshot" title={`${detail.data.ranking_id} · ${detail.data.ranking_version}`} titleId="ranking-snapshot-title" />
            <div className="snapshot-header-card">
              <div className="snapshot-grade-row"><StatusBadge tone="grade">{detail.data.bounded_grade}</StatusBadge><span>Bounded grade · informational research record</span></div>
              <SnapshotMetadata items={[
                { label: "Exact Ranking SHA-256", value: <ExactSha value={detail.data.snapshot_sha256} /> },
                { label: "As-of date", value: detail.data.as_of_date },
                { label: "Published at", value: formatPublishedAt(detail.data.published_at) },
                { label: "Universe parent SHA-256", value: <span><Link className="lineage-sha-link" href={`/research/universes/${detail.data.universe_snapshot_sha256}`}><code className="sha-value">{detail.data.universe_snapshot_sha256.slice(0, 8)}{String.fromCharCode(8230)}{detail.data.universe_snapshot_sha256.slice(-4)}</code></Link><ExactSha value={detail.data.universe_snapshot_sha256} /></span> },
                { label: "FactorSnapshot SHA-256", value: <span><Link className="lineage-sha-link" href={`/research/factors/${detail.data.factor_snapshot_sha256}`}><code className="sha-value">{detail.data.factor_snapshot_sha256.slice(0,8)}{"\u2026"}{detail.data.factor_snapshot_sha256.slice(-4)}</code></Link><ExactSha value={detail.data.factor_snapshot_sha256} /></span> },
                { label: "Ranking definition", value: `${detail.data.ranking_id} · ${detail.data.ranking_version}` },
                { label: "Definition SHA-256", value: <ExactSha value={detail.data.ranking_definition_sha256} /> },
                { label: "Factor set", value: `${detail.data.factor_set_id} · ${detail.data.factor_set_version}` },
                { label: "Dataset pin", value: `${detail.data.dataset_id} · ${detail.data.dataset_version}` },
                { label: "Manifest SHA-256", value: <ExactSha value={detail.data.manifest_sha256} /> },
              ]} />
            </div>
          </section>

          <section className="content-section" aria-labelledby="ranking-entries-title">
            <SectionHeading
              eyebrow="Persisted entries · rank then market and code"
              title="Ranking entries"
              titleId="ranking-entries-title"
              aside={<span className="section-caption">Tied entries keep their stored rank, for example 1, 1, 3.</span>}
            />
            <form className="research-filter-form ranking-filter-form" method="get" action={path} aria-label="Filter Ranking entries">
              <label>Market
                <input name="market" defaultValue={market ?? ""} maxLength={32} autoComplete="off" />
              </label>
              <label>Short code
                <input name="short_code" defaultValue={shortCode ?? ""} maxLength={32} autoComplete="off" />
              </label>
              <label>Rank from
                <input name="rank_min" inputMode="numeric" pattern="[1-9][0-9]*" defaultValue={rankMin ?? ""} maxLength={19} />
              </label>
              <label>Rank to
                <input name="rank_max" inputMode="numeric" pattern="[1-9][0-9]*" defaultValue={rankMax ?? ""} maxLength={19} />
              </label>
              <label>Rows per page
                <select name="limit" defaultValue={String(limit)}><option value="25">25</option><option value="50">50</option><option value="100">100</option></select>
              </label>
              <button type="submit">Apply filters</button>
            </form>
            {entries.state === "loaded" ? (
              entries.data.items.length === 0 ? (
                <p className="empty-state" role="status">조건에 맞는 결과 없음</p>
              ) : (
                <>
                  <p className="research-result-count" role="status">{entries.data.items.length} ranking entries on this page</p>
                  <RankingTable items={entries.data.items} contributionHref={(entry) => `${queryHref(path, {
                    market, short_code: shortCode, rank_min: rankMin, rank_max: rankMax,
                    limit: String(limit), cursor, entry: `${entry.market}:${entry.short_code}`,
                  })}#ranking-contributions`} />
                  <ContributionTable entry={entries.data.items.find((entry) => `${entry.market}:${entry.short_code}` === first(query.entry)) ?? entries.data.items[0]} />
                  <nav className="research-pagination" aria-label="Ranking entry pages">
                    <span>{cursor ? "Filtered page" : "First page"}</span>
                    {entries.data.next_cursor ? (
                      <Link className="pagination-link" href={queryHref(path, {
                        market,
                        short_code: shortCode,
                        rank_min: rankMin,
                        rank_max: rankMax,
                        limit: String(limit),
                        cursor: entries.data.next_cursor,
                      })} aria-label="Open next Ranking entry page">Next results <span aria-hidden="true">→</span></Link>
                    ) : <span className="pagination-end">End of results</span>}
                  </nav>
                </>
              )
            ) : <ResearchFailure state={entries.state} title="Ranking entries unavailable" />}
          </section>
          <p className="research-boundary-note">Factor contributions are descriptive persisted values. They are not expected return, alpha, a buy score, or an investment recommendation.</p>
          <p className="research-back-link"><Link href="/research">← Back to Research</Link></p>
        </>
      )}
    </AppShell>
  );
}
