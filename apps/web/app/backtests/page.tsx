import Link from "next/link";

import { AppShell } from "../../components/app-shell";
import { ErrorState, PageHeader, SectionHeading } from "../../components/dashboard-components";
import { BacktestGradeWarning } from "../../components/backtest-components";
import { StatusBadge } from "../../components/status-badge";
import { fetchBacktestHistory } from "../../lib/backend";
import type { BacktestHistoryItem, HistoryOptions } from "../../lib/backend";
import { runtimeIdentity } from "../../lib/runtime";

export const dynamic = "force-dynamic";

type QueryValue = string | string[] | undefined;
type PageProps = { searchParams: Promise<Record<string, QueryValue>> };

function first(value: QueryValue): string | undefined {
  return Array.isArray(value) ? value[0] : value;
}

function displayTimestamp(value: string): string {
  return value.replace("T", " ").replace(/\.\d+Z$/, " UTC").replace(/Z$/, " UTC");
}

function historyHref(options: HistoryOptions): string {
  const query = new URLSearchParams();
  for (const [key, value] of Object.entries(options)) {
    if (value !== undefined && value !== "") query.set(key, String(value));
  }
  return query.size ? `/backtests?${query.toString()}` : "/backtests";
}

function HistoryCard({ item }: { item: BacktestHistoryItem }) {
  return (
    <article className="backtest-history-card">
      <div className="backtest-history-card-heading">
        <div>
          <span className="metadata-label">Backtest ID / version</span>
          <h3>{item.backtest_id} / {item.backtest_version}</h3>
        </div>
        <StatusBadge tone="grade">{item.result_grade}</StatusBadge>
      </div>
      <dl>
        <div><dt>Published</dt><dd>{displayTimestamp(item.published_at)}</dd></div>
        <div><dt>Steps</dt><dd>{item.step_count}</dd></div>
        <div><dt>Result SHA</dt><dd><code>{item.result_sha256.slice(0, 12)}…</code></dd></div>
      </dl>
      <Link className="pagination-link" href={`/backtests/${item.result_sha256}`}>
        Open exact Backtest
      </Link>
    </article>
  );
}

export default async function BacktestsPage({ searchParams }: PageProps) {
  const [query, web] = await Promise.all([searchParams, Promise.resolve(runtimeIdentity())]);
  const filters: HistoryOptions = {
    ...(first(query.backtest_id) ? { backtest_id: first(query.backtest_id) } : {}),
    ...(first(query.backtest_version) ? { backtest_version: first(query.backtest_version) } : {}),
    ...(first(query.result_grade) ? { result_grade: first(query.result_grade) } : {}),
    ...(first(query.published_from) ? { published_from: first(query.published_from) } : {}),
    ...(first(query.published_to) ? { published_to: first(query.published_to) } : {}),
  };
  const cursor = first(query.cursor);
  const history = await fetchBacktestHistory(process.env.API_BASE_URL, {
    limit: 25,
    ...filters,
    ...(cursor ? { cursor } : {}),
  });

  return (
    <AppShell active="backtests" environment={web.environment}>
      <PageHeader
        eyebrow="Immutable research output"
        title="Published Backtests"
        description="Review published Backtest records by publication date and exact result identity. History does not rank results by return."
      />
      <BacktestGradeWarning />

      <section className="content-section" aria-labelledby="backtest-history-title">
        <SectionHeading
          eyebrow="Exact published history"
          title="Recent published Backtests"
          titleId="backtest-history-title"
        />
        <form className="research-filter-form backtest-history-filter" action="/backtests" method="get">
          <label>Backtest ID<input name="backtest_id" defaultValue={filters.backtest_id} maxLength={120} /></label>
          <label>Version<input name="backtest_version" defaultValue={filters.backtest_version} maxLength={80} /></label>
          <label>Result grade
            <select name="result_grade" defaultValue={filters.result_grade ?? ""}>
              <option value="">All accepted grades</option>
              <option value="BOUNDED_SYNTHETIC_BACKTEST">BOUNDED_SYNTHETIC_BACKTEST</option>
            </select>
          </label>
          <label>Published from<input type="date" name="published_from" defaultValue={filters.published_from} /></label>
          <label>Published through<input type="date" name="published_to" defaultValue={filters.published_to} /></label>
          <button type="submit">Apply filters</button>
        </form>

        {history.state !== "loaded" ? (
          <ErrorState
            title="Published Backtests unavailable"
            message={history.state === "database_unavailable"
              ? "The local research database is unavailable."
              : "Published Backtest history could not be loaded."}
          />
        ) : history.data.items.length === 0 ? (
          <div className="empty-state">
            <p>{history.data.next_cursor
              ? "No currently eligible published Backtests were found on this page."
              : "No published Backtests match this request."}</p>
            {history.data.next_cursor
              ? <Link className="pagination-link" href={historyHref({ ...filters, limit: 25, cursor: history.data.next_cursor })}>Open next Backtest history page</Link>
              : null}
          </div>
        ) : (
          <>
            <div className="research-table-wrap desktop-only">
              <table className="research-table backtest-history-table">
                <caption>Published Backtests, ordered by publication time and exact SHA</caption>
                <thead><tr>
                  <th scope="col">Backtest ID / version</th>
                  <th scope="col">Published</th>
                  <th scope="col">Grade</th>
                  <th scope="col">Steps</th>
                  <th scope="col">Result SHA</th>
                  <th scope="col">Detail</th>
                </tr></thead>
                <tbody>
                  {history.data.items.map((item) => (
                    <tr key={item.result_sha256}>
                      <th scope="row">{item.backtest_id} / {item.backtest_version}</th>
                      <td>{displayTimestamp(item.published_at)}</td>
                      <td><StatusBadge tone="grade">{item.result_grade}</StatusBadge></td>
                      <td>{item.step_count}</td>
                      <td><code className="sha-value">{item.result_sha256.slice(0, 12)}…</code></td>
                      <td><Link className="lineage-sha-link" href={`/backtests/${item.result_sha256}`}>Open exact result</Link></td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
            <div className="backtest-history-cards mobile-only">
              {history.data.items.map((item) => <HistoryCard key={item.result_sha256} item={item} />)}
            </div>
            <nav className="research-pagination" aria-label="Backtest history pagination">
              <span>Showing {history.data.items.length} published records</span>
              {history.data.next_cursor
                ? <Link className="pagination-link" href={historyHref({ ...filters, limit: 25, cursor: history.data.next_cursor })}>Open next Backtest history page</Link>
                : <span className="pagination-end">End of published history</span>}
            </nav>
          </>
        )}
      </section>
    </AppShell>
  );
}
