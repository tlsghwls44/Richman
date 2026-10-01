import { Provenance, ShaIdentifier, ScopeBanner } from "../../../components/design-system";
import Link from "next/link";

import { AppShell } from "../../../components/app-shell";
import {
  ErrorState,
  PageHeader,
  SectionHeading,
} from "../../../components/dashboard-components";
import {
  BacktestChart,
  BacktestGradeWarning,
  ExactChartDataTable,
  ExactFraction,
  displayPercent,
} from "../../../components/backtest-components";
import { StatusBadge } from "../../../components/status-badge";
import {
  fetchBacktestDetail,
  fetchBacktestEquity,
  fetchBacktestFills,
  fetchBacktestSteps,
} from "../../../lib/backend";
import type { BacktestMetricsDto, BacktestStepValue, ResearchFetchOptions } from "../../../lib/backend";
import { runtimeIdentity } from "../../../lib/runtime";

export const dynamic = "force-dynamic";

type QueryValue = string | string[] | undefined;
type PageProps = {
  params: Promise<{ sha: string }>;
  searchParams: Promise<Record<string, QueryValue>>;
};

function first(value: QueryValue): string | undefined {
  return Array.isArray(value) ? value[0] : value;
}

function numericLimit(value: string | undefined, allowed: string[]): number {
  return value && allowed.includes(value) ? Number(value) : 25;
}

function href(path: string, values: Record<string, string | undefined>): string {
  const query = new URLSearchParams();
  for (const [key, value] of Object.entries(values)) {
    if (value !== undefined && value !== "") query.set(key, value);
  }
  const serialized = query.toString();
  return serialized ? `${path}?${serialized}` : path;
}

function MetricCard({ title, metrics }: { title: string; metrics: BacktestMetricsDto }) {
  const rationalItems = [
    ["Gross return", metrics.gross_return],
    ["Cost total", metrics.cost_total],
    ["Net return", metrics.net_return],
    ["Max drawdown", metrics.max_drawdown],
  ] as const;
  return (
    <article className="backtest-metric-card">
      <h3>{title}</h3>
      <dl>
        <div><dt>Steps</dt><dd>{metrics.step_count}</dd></div>
        <div><dt>Selected</dt><dd>{metrics.selected_count}</dd></div>
        <div><dt>Simulated fills</dt><dd>{metrics.fill_count}</dd></div>
        {rationalItems.map(([label, value]) => (
          <div className="backtest-rational-metric" key={label}>
            <dt>{label}</dt>
            <dd><ExactFraction value={value} /><span className="metric-approximation">{displayPercent(value)} (display only)</span></dd>
          </div>
        ))}
      </dl>
    </article>
  );
}

function splitClass(split: BacktestStepValue["split"]): string {
  return split === "IN_SAMPLE" ? "split-in-sample" : "split-out-of-sample";
}

function splitLabel(split: BacktestStepValue["split"]): string {
  return split === "IN_SAMPLE" ? "IN_SAMPLE · circle" : "OUT_OF_SAMPLE · square";
}

function StepCard({
  step,
  path,
  query,
  selected,
}: {
  step: BacktestStepValue;
  path: string;
  query: Record<string, string | undefined>;
  selected: boolean;
}) {
  return (
    <article className={`backtest-step-card ${splitClass(step.split)}${selected ? " is-selected" : ""}`}>
      <div className="backtest-step-card-heading">
        <h3>Step {step.step_index}</h3>
        <StatusBadge tone="info">{splitLabel(step.split)}</StatusBadge>
      </div>
      <dl>
        <div><dt>Signal date</dt><dd>{step.signal_date}</dd></div>
        <div><dt>Execution date</dt><dd>{step.execution_date}</dd></div>
        <div><dt>Selected / fills</dt><dd>{step.selected_count} / {step.fill_count}</dd></div>
        <div><dt>Net return</dt><dd><ExactFraction value={step.net_return} /></dd></div>
        <div><dt>Drawdown</dt><dd><ExactFraction value={step.drawdown} /></dd></div>
      </dl>
      <Link
        className="pagination-link"
        aria-current={selected ? "step" : undefined}
        href={href(path, { ...query, selected_step: String(step.step_index), fill_cursor: undefined })}
      >
        {selected ? "Selected step fills" : "Select step fills"}
      </Link>
    </article>
  );
}

export default async function BacktestPage({ params, searchParams }: PageProps) {
  const [{ sha }, query, web] = await Promise.all([
    params,
    searchParams,
    Promise.resolve(runtimeIdentity()),
  ]);
  const path = `/backtests/${encodeURIComponent(sha)}`;
  const stepFilters: ResearchFetchOptions = {
    limit: numericLimit(first(query.step_limit), ["50", "100"]),
    ...(first(query.step_cursor) ? { cursor: first(query.step_cursor) } : {}),
    ...(first(query.split) ? { split: first(query.split) } : {}),
    ...(first(query.signal_date_from) ? { signal_date_from: first(query.signal_date_from) } : {}),
    ...(first(query.signal_date_to) ? { signal_date_to: first(query.signal_date_to) } : {}),
  };
  const market = first(query.market);
  const shortCode = first(query.short_code);
  const fillCursor = first(query.fill_cursor);
  const [detail, steps, equity] = await Promise.all([
    fetchBacktestDetail(process.env.API_BASE_URL, sha),
    fetchBacktestSteps(process.env.API_BASE_URL, sha, stepFilters),
    fetchBacktestEquity(process.env.API_BASE_URL, sha),
  ]);
  const selectedParam = first(query.selected_step);
  const selectedStepIndex = selectedParam && /^[1-9][0-9]*$/.test(selectedParam)
    ? Number(selectedParam)
    : undefined;
  const visibleSteps = steps.state === "loaded" ? steps.data.items : [];
  const selectedStep = visibleSteps.find((step) => step.step_index === selectedStepIndex)
    ?? visibleSteps[0];
  const fills = selectedStep
    ? await fetchBacktestFills(process.env.API_BASE_URL, sha, selectedStep.step_index, {
        limit: numericLimit(first(query.fill_limit), ["50", "100"]),
        ...(fillCursor ? { cursor: fillCursor } : {}),
        ...(market ? { market } : {}),
        ...(shortCode ? { short_code: shortCode } : {}),
      })
    : undefined;

  return (
    <AppShell active="backtests" environment={web.environment}>
      {detail.state !== "loaded" ? (
        <>
          <PageHeader
            eyebrow="Exact published Backtest"
            title="Backtest unavailable"
            description="This exact published Backtest is unavailable."
          />
          <ErrorState title="Backtest unavailable" message="The exact published result is missing or restricted." />
          <p className="research-back-link"><Link href="/backtests">Back to Published Backtests</Link></p>
        </>
      ) : (
        <>
          <PageHeader
            eyebrow="Immutable research result"
            title={`Backtest \u00b7 ${detail.data.backtest_id} ${detail.data.backtest_version}`}
            description={`${detail.data.backtest_id} · ${detail.data.backtest_version} · exact published result`}
          />
          <div className="snapshot-identity" aria-label="Exact Backtest result identity"><ShaIdentifier value={detail.data.result_sha256} /></div>
          <BacktestGradeWarning />

          <section className="content-section" aria-labelledby="backtest-definition-title">
            <SectionHeading eyebrow="Pinned definition" title="Definition" titleId="backtest-definition-title" />
            <div className="summary-card backtest-definition-card">
              <dl className="metadata-list">
                <div className="metadata-row"><dt>Backtest ID / version</dt><dd>{detail.data.backtest_id} / {detail.data.backtest_version}</dd></div>
                <div className="metadata-row"><dt>Definition SHA-256</dt><dd><ShaIdentifier value={detail.data.definition_sha256} /></dd></div>
                <div className="metadata-row"><dt>Published at</dt><dd>{detail.data.published_at.replace("T", " ").replace(/Z$/, " UTC")}</dd></div>
                <div className="metadata-row"><dt>Selection</dt><dd>{detail.data.definition.selection_policy} · top_k {detail.data.definition.top_k}</dd></div>
                <div className="metadata-row"><dt>Fill policy</dt><dd>{detail.data.definition.fill_policy}</dd></div>
                <div className="metadata-row"><dt>Cost policy</dt><dd>{detail.data.definition.cost_policy}</dd></div>
                <div className="metadata-row"><dt>Entry / exit cost bps</dt><dd>{detail.data.definition.entry_cost_bps} / {detail.data.definition.exit_cost_bps}</dd></div>
                <div className="metadata-row"><dt>OOS signal-date boundary</dt><dd>{detail.data.definition.oos_start_signal_date}</dd></div>
              </dl>
              <p className="backtest-policy-note">
                Execution uses the next Ranking date in this pinned sequence. It is not asserted
                to be the next KRX trading session.
              </p>
              <p className="backtest-policy-note">
                FIXED_ENTRY_EXIT_BPS_V1 is a reproducible research assumption. It is not a verified
                exchange fee, Korean tax, or broker commission schedule.
              </p>
            </div>
          </section>

          <section className="content-section" aria-labelledby="backtest-metrics-title">
            <SectionHeading eyebrow="Accepted Phase 6 metrics" title="Overall / In sample / Out of sample" titleId="backtest-metrics-title" />
            <div className="backtest-metric-grid">
              <MetricCard title="Overall" metrics={detail.data.overall} />
              <MetricCard title="IN_SAMPLE" metrics={detail.data.in_sample} />
              <MetricCard title="OUT_OF_SAMPLE" metrics={detail.data.out_of_sample} />
            </div>
            <p className="backtest-policy-note">
              IN_SAMPLE uses signal_date &lt; oos_start_signal_date. OUT_OF_SAMPLE uses signal_date
              ≥ oos_start_signal_date. This bounded synthetic split is not independent external
              validation.
            </p>
          </section>

          {equity.state === "loaded" ? (
            <>
              <div className="backtest-chart-grid">
              <section className="content-section" aria-labelledby="backtest-equity-title">
                <SectionHeading eyebrow="Verified step endpoints" title="Equity curve" titleId="backtest-equity-title" />
                <BacktestChart points={equity.data.items} kind="equity" />
              </section>
              <section className="content-section" aria-labelledby="backtest-drawdown-title">
                <SectionHeading eyebrow="Persisted exact step.drawdown" title="Drawdown" titleId="backtest-drawdown-title" />
                <BacktestChart points={equity.data.items} kind="drawdown" />
              </section>
              </div>
              <section className="content-section" aria-labelledby="backtest-chart-data-title">
                <SectionHeading eyebrow="Accessible exact alternative" title="Exact chart data" titleId="backtest-chart-data-title" />
                <ExactChartDataTable points={equity.data.items} />
              </section>
            </>
          ) : (
            <ErrorState title="Chart data unavailable" message="Verified Backtest chart points could not be loaded." />
          )}

          <section className="content-section" aria-labelledby="backtest-steps-title">
            <SectionHeading eyebrow="Ordered persisted steps" title="Steps" titleId="backtest-steps-title" />
            <form className="research-filter-form backtest-step-filter" action={path} method="get">
              <label>Split
                <select name="split" defaultValue={first(query.split) ?? ""}>
                  <option value="">All steps</option>
                  <option value="IN_SAMPLE">IN_SAMPLE</option>
                  <option value="OUT_OF_SAMPLE">OUT_OF_SAMPLE</option>
                </select>
              </label>
              <label>Signal date from<input type="date" name="signal_date_from" defaultValue={first(query.signal_date_from)} /></label>
              <label>Signal date through<input type="date" name="signal_date_to" defaultValue={first(query.signal_date_to)} /></label>
              <label>Rows per page
                <select name="step_limit" defaultValue={first(query.step_limit) ?? "25"}>
                  <option value="25">25</option><option value="50">50</option><option value="100">100</option>
                </select>
              </label>
              <button type="submit">Apply step filters</button>
            </form>
            {steps.state !== "loaded" ? (
              <ErrorState title="Backtest steps unavailable" message="The verified ordered steps could not be loaded." />
            ) : steps.data.items.length === 0 ? (
              <p className="empty-state">No Backtest steps match these filters.</p>
            ) : (
              <>
                <div className="research-table-wrap desktop-only">
                  <table className="research-table backtest-step-table">
                    <caption>Ordered steps; split is based on each signal date</caption>
                    <thead><tr>
                      <th scope="col">Step</th><th scope="col">Signal date</th><th scope="col">Execution date</th>
                      <th scope="col">Split</th><th scope="col">Selected / fills</th><th scope="col">Gross</th>
                      <th scope="col">Cost</th><th scope="col">Net</th><th scope="col">Fills</th>
                    </tr></thead>
                    <tbody>
                      {steps.data.items.map((step) => (
                        <tr key={step.step_index} className={`${splitClass(step.split)}${selectedStep?.step_index === step.step_index ? " is-selected" : ""}`}>
                          <th scope="row">{step.step_index}</th>
                          <td>{step.signal_date}</td><td>{step.execution_date}</td>
                          <td><span className="split-text">{splitLabel(step.split)}</span></td>
                          <td>{step.selected_count} / {step.fill_count}</td>
                          <td><ExactFraction value={step.gross_return} /></td>
                          <td><ExactFraction value={step.cost} /></td>
                          <td><ExactFraction value={step.net_return} /></td>

                          <td><Link className="lineage-sha-link" href={href(path, {
                            split: first(query.split), signal_date_from: first(query.signal_date_from),
                            signal_date_to: first(query.signal_date_to), step_limit: first(query.step_limit),
                            step_cursor: first(query.step_cursor), selected_step: String(step.step_index),
                          })}>Select</Link></td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
                <div className="backtest-step-cards mobile-only">
                  {steps.data.items.map((step) => (
                    <StepCard
                      key={step.step_index}
                      step={step}
                      path={path}
                      query={{
                        split: first(query.split), signal_date_from: first(query.signal_date_from),
                        signal_date_to: first(query.signal_date_to), step_limit: first(query.step_limit),
                        step_cursor: first(query.step_cursor),
                      }}
                      selected={selectedStep?.step_index === step.step_index}
                    />
                  ))}
                </div>
                <nav className="research-pagination" aria-label="Backtest step pagination">
                  <span>Ordered by step index, ascending</span>
                  {steps.data.next_cursor
                    ? <Link className="pagination-link" href={href(path, {
                        split: first(query.split), signal_date_from: first(query.signal_date_from),
                        signal_date_to: first(query.signal_date_to), step_limit: first(query.step_limit),
                        step_cursor: steps.data.next_cursor,
                      })}>Open next step page</Link>
                    : <span className="pagination-end">End of matching steps</span>}
                </nav>
              </>
            )}
          </section>

          <section className="content-section" aria-labelledby="backtest-fills-title">
            <SectionHeading
              eyebrow="Selected step · simulated only"
              title={selectedStep ? `Step ${selectedStep.step_index} fills` : "Selected step fills"}
              titleId="backtest-fills-title"
            />
            <div className="backtest-fill-boundary" role="note">
              Simulated research fill under NEXT_PINNED_DATE_OPEN_CLOSE_V1. This is not broker
              execution, a PAPER fill, a LIVE fill, or an actual trade.
              <span>Security identity uses market + short_code. Company-name authority is not available.</span>
            </div>
            {selectedStep ? (
              <>
                <form className="research-filter-form backtest-fill-filter" action={path} method="get">
                  <input type="hidden" name="selected_step" value={selectedStep.step_index} />
                  {first(query.split) ? <input type="hidden" name="split" value={first(query.split)} /> : null}
                  {first(query.signal_date_from) ? <input type="hidden" name="signal_date_from" value={first(query.signal_date_from)} /> : null}
                  {first(query.signal_date_to) ? <input type="hidden" name="signal_date_to" value={first(query.signal_date_to)} /> : null}
                  <label>Market<input name="market" defaultValue={market} maxLength={32} /></label>
                  <label>Short code<input name="short_code" defaultValue={shortCode} maxLength={32} /></label>
                  <label>Rows per page
                    <select name="fill_limit" defaultValue={first(query.fill_limit) ?? "25"}>
                      <option value="25">25</option><option value="50">50</option><option value="100">100</option>
                    </select>
                  </label>
                  <button type="submit">Apply fill filters</button>
                </form>
                {fills?.state === "loaded" ? (
                  <>
                    <div className="research-table-wrap desktop-only">
                      <table className="research-table backtest-fill-table">
                        <caption>Simulated fills under the pinned research rule</caption>
                        <thead><tr>
                          <th scope="col">Market / code</th><th scope="col">Signal rank</th><th scope="col">Target weight</th>
                          <th scope="col">Entry open</th><th scope="col">Exit close</th><th scope="col">Entry / exit bps</th>
                          <th scope="col">Gross contribution</th><th scope="col">Cost contribution</th><th scope="col">Net contribution</th>
                        </tr></thead>
                        <tbody>
                          {fills.data.items.map((fill) => (
                            <tr key={`${fill.market}:${fill.short_code}`}>
                              <th scope="row">{fill.market} · {fill.short_code}</th>
                              <td>{fill.signal_rank}</td>
                              <td><code className="exact-rational">{fill.target_weight.numerator}/{fill.target_weight.denominator}</code></td>
                              <td>{fill.entry_open}</td><td>{fill.exit_close}</td>
                              <td>{fill.entry_cost_bps} / {fill.exit_cost_bps}</td>
                              <td><ExactFraction value={fill.gross_contribution} /></td>
                              <td><ExactFraction value={fill.cost_contribution} /></td>
                              <td><ExactFraction value={fill.net_contribution} /></td>
                            </tr>
                          ))}
                        </tbody>
                      </table>
                    </div>
                    <div className="backtest-fill-cards mobile-only">
                      {fills.data.items.map((fill) => (
                        <article className="backtest-fill-card" key={`${fill.market}:${fill.short_code}`}>
                          <h3>{fill.market} · {fill.short_code}</h3>
                          <dl>
                            <div><dt>Signal rank</dt><dd>{fill.signal_rank}</dd></div>
                            <div><dt>Target weight</dt><dd>{fill.target_weight.numerator}/{fill.target_weight.denominator}</dd></div>
                            <div><dt>Entry open</dt><dd>{fill.entry_open}</dd></div>
                            <div><dt>Exit close</dt><dd>{fill.exit_close}</dd></div>
                            <div><dt>Entry / exit bps</dt><dd>{fill.entry_cost_bps} / {fill.exit_cost_bps}</dd></div>
                            <div><dt>Gross contribution</dt><dd><ExactFraction value={fill.gross_contribution} /></dd></div>
                            <div><dt>Cost contribution</dt><dd><ExactFraction value={fill.cost_contribution} /></dd></div>
                            <div><dt>Net contribution</dt><dd><ExactFraction value={fill.net_contribution} /></dd></div>
                          </dl>
                        </article>
                      ))}
                    </div>
                    {fills.data.next_cursor
                      ? <nav className="research-pagination" aria-label="Simulated fill pagination">
                          <Link className="pagination-link" href={href(path, {
                            split: first(query.split), signal_date_from: first(query.signal_date_from),
                            signal_date_to: first(query.signal_date_to), step_limit: first(query.step_limit),
                            step_cursor: first(query.step_cursor), selected_step: String(selectedStep.step_index),
                            market, short_code: shortCode, fill_limit: first(query.fill_limit), fill_cursor: fills.data.next_cursor,
                          })}>Open next fill page</Link>
                        </nav>
                      : null}
                  </>
                ) : (
                  <ErrorState title="Simulated fills unavailable" message="The verified fills for this step could not be loaded." />
                )}
              </>
            ) : (
              <p className="empty-state">Select a verified step to review its simulated fills.</p>
            )}
          </section>

          <section className="content-section" aria-labelledby="backtest-lineage-title">
            <details className="backtest-lineage-details" open>
              <summary id="backtest-lineage-title">Exact Ranking sequence and provenance</summary>
              <p>Each Ranking link opens the exact immutable SHA shown in this definition.</p>
              <ol>
                {detail.data.definition.ranking_sequence.map((ranking, index) => (
                  <li key={ranking.ranking_sha256}>
                    <span>Sequence {index + 1} · {ranking.as_of_date}</span>
                    <Link href={`/research/rankings/${ranking.ranking_sha256}`}>
                      <code className="sha-value" title={ranking.ranking_sha256}>{ranking.ranking_sha256.slice(0, 8)}{"\u2026"}{ranking.ranking_sha256.slice(-4)}</code>
                    </Link>
                  </li>
                ))}
              </ol>
            </details>
          </section>
          <Provenance sha={detail.data.result_sha256} items={[{label:"Definition SHA",value:detail.data.definition_sha256}]} />
          <ScopeBanner title="Readiness remains closed" tone="warning">BACKTEST_GRADE_READY=NO &#183; PIT_DATASET_READY=NO &#183; P2_PIT_DATASET_READY=NO &#183; P2_BOUNDED_INGEST_READY=NO &#183; MARKET_DATA_GATE=NO_GO &#183; PAPER_READY=NO &#183; LIVE_READY=NO</ScopeBanner>
          <p className="research-back-link"><Link href="/backtests">Back to Backtests</Link></p>
        </>
      )}
    </AppShell>
  );
}
