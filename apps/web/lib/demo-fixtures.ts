import { portfolioDemo, portfolioSha, portfolioGenesisSha, portfolioSectorSha } from "./portfolio-demo";
import { tradingSyntheticResponse, tradingBatchSha, noActionPortfolioDemo } from "./trading-demo";
// Static invented UI examples. No market, database, provider or broker records.
const universeSha = "a".repeat(64);
const rankingSha = "b".repeat(64);
const factorSha = "f".repeat(64);
const sectorSha = "d".repeat(64);
const mixedSectorSha = "e".repeat(64);
const positiveSectorSha = "9".repeat(64);
const backtestSha = "6".repeat(64);
const rankingSecondSha = "8".repeat(64);
const rankingThirdSha = "7".repeat(64);
const largeExactInteger = "9007199254740993123456789";
const domains = [
  "UNIVERSE",
  "FACTORS",
  "RANKING",
  "SECTOR_REGIME",
  "BACKTEST",
  "PORTFOLIO",
  "TRADING_CORE",
];
const summary = {
  publications: domains.map((domain, index) => ({
    domain,
    status: "AVAILABLE",
    as_of_date: index === 6 ? "2026-09-26" : index === 5 ? "2026-09-26" : [0, 1, 2, 3].includes(index) ? "2026-09-25" : null,
    published_at: index === 5 ? "2026-09-26T09:00:00Z" : index === 4 ? "2026-09-28T08:00:00Z" : [0, 1, 2, 3].includes(index) ? "2026-09-25T08:00:00Z" : null,
    recorded_at: index === 6 ? "2026-09-28T10:00:00Z" : null,
    exact_sha256: [universeSha, factorSha, rankingSha, sectorSha, backtestSha, portfolioSha, tradingBatchSha][index],
    result_grade: index === 6 ? "BOUNDED_TRADING_CORE_SIMULATION" : index === 5 ? "BOUNDED_RESEARCH_PORTFOLIO" : index === 4 ? "BOUNDED_SYNTHETIC_BACKTEST" : index === 3 ? "BOUNDED_SECTOR_REGIME_RESEARCH" : "BOUNDED_RESEARCH",
    logical_id: ["universe.synthetic", "raw-market-observations", "ranking.synthetic", "source-sector-breadth", "backtest.synthetic", "portfolio.synthetic", "trading.synthetic.a"][index],
    logical_version: "v1",
  })),
};

const universe = {
  snapshot_sha256: universeSha,
  universe_id: "universe.synthetic",
  universe_version: "v1",
  as_of_date: "2026-09-25",
  published_at: "2026-09-25T08:00:00Z",
  market_scope: ["KOSPI", "KOSDAQ"],
  bounded_grade: "BOUNDED_RESEARCH",
  included_count: "3",
  excluded_count: "0",
  source_dataset_id: "dataset.synthetic",
  source_dataset_version: "v1",
  source_manifest_sha256: "d".repeat(64),
};
const ranking = {
  snapshot_sha256: rankingSha,
  ranking_id: "ranking.synthetic",
  ranking_version: "v1",
  as_of_date: "2026-09-25",
  published_at: "2026-09-25T08:00:00Z",
  universe_snapshot_sha256: universeSha,
  factor_snapshot_sha256: factorSha,
  bounded_grade: "BOUNDED_RESEARCH",
  ranking_definition_sha256: "e".repeat(64),
  factor_set_id: "raw-market-observations",
  factor_set_version: "v1",
  dataset_id: "dataset.synthetic",
  dataset_version: "v1",
  manifest_sha256: "d".repeat(64),
  factor_dataset_id: "dataset.synthetic",
  factor_dataset_version: "v1",
  factor_manifest_sha256: "d".repeat(64),
  universe_dataset_id: "dataset.synthetic",
  universe_dataset_version: "v1",
  universe_manifest_sha256: "d".repeat(64),
};
const factor = {
  snapshot_sha256: factorSha,
  factor_set_id: "raw-market-observations",
  factor_set_version: "v1",
  as_of_date: "2026-09-25",
  published_at: "2026-09-25T08:00:00Z",
  universe_snapshot_sha256: universeSha,
  bounded_grade: "BOUNDED_RESEARCH",
  dataset_id: "dataset.synthetic",
  dataset_version: "v1",
  manifest_sha256: "d".repeat(64),
};
const factorObservations = {
  items: [
    ["SIZE_MARKET_CAP_RAW", "MARKET_CAP", "KRW"],
    ["LIQUIDITY_TRADING_VALUE_RAW", "TRADING_VALUE", "KRW"],
    ["ACTIVITY_VOLUME_RAW", "VOLUME", "SHARES"],
  ].map(([factor_id, source_metric, unit]) => ({
    market: "KOSPI",
    short_code: "000001",
    factor_id,
    factor_version: "v1",
    source_metric,
    raw_value: largeExactInteger,
    unit,
    factor_definition_sha256: "e".repeat(64),
    observation_sha256: "f".repeat(64),
  })),
  next_cursor: null,
};
factorObservations.items = ["000001", "000002", "000003"].flatMap((short_code) => factorObservations.items.map((item) => ({ ...item, short_code, raw_value: short_code === "000003" ? "10" : largeExactInteger })));

const sectorDetails = new Map([
  [sectorSha, {
    sector_regime_snapshot_sha256: sectorSha,
    ranking_snapshot_sha256: rankingSha,
    definition_id: "source-sector-breadth",
    definition_version: "v1",
    definition_sha256: "e".repeat(64),
    as_of_date: "2026-09-25",
    published_at: "2026-09-25T08:00:00Z",
    result_grade: "BOUNDED_SECTOR_REGIME_RESEARCH",
    dataset_id: "dataset.synthetic",
    dataset_version: "v1",
    manifest_sha256: "d".repeat(64),
    breadth: {
      advancing_count: "0", unchanged_count: "2", declining_count: "1",
      net_breadth: { numerator: "-1", denominator: "3" },
      positive_threshold: { numerator: "1", denominator: "3" },
      negative_threshold: { numerator: "-1", denominator: "3" },
      regime_classification: "NEGATIVE_BREADTH",
    },
  }],
  [mixedSectorSha, {
    sector_regime_snapshot_sha256: mixedSectorSha,
    ranking_snapshot_sha256: rankingSha,
    definition_id: "source-sector-breadth",
    definition_version: "v1",
    definition_sha256: "e".repeat(64),
    as_of_date: "2026-09-25",
    published_at: "2026-09-25T07:00:00Z",
    result_grade: "BOUNDED_SECTOR_REGIME_RESEARCH",
    dataset_id: "dataset.synthetic",
    dataset_version: "v1",
    manifest_sha256: "d".repeat(64),
    breadth: {
      advancing_count: "1", unchanged_count: "1", declining_count: "1",
      net_breadth: { numerator: "0", denominator: "1" },
      positive_threshold: { numerator: "1", denominator: "3" },
      negative_threshold: { numerator: "-1", denominator: "3" },
      regime_classification: "MIXED_BREADTH",
    },
  }],
  [positiveSectorSha, {
    sector_regime_snapshot_sha256: positiveSectorSha,
    ranking_snapshot_sha256: rankingSha,
    definition_id: "source-sector-breadth",
    definition_version: "v1",
    definition_sha256: "e".repeat(64),
    as_of_date: "2026-09-25",
    published_at: "2026-09-25T06:00:00Z",
    result_grade: "BOUNDED_SECTOR_REGIME_RESEARCH",
    dataset_id: "dataset.synthetic",
    dataset_version: "v1",
    manifest_sha256: "d".repeat(64),
    breadth: {
      advancing_count: "2", unchanged_count: "1", declining_count: "0",
      net_breadth: { numerator: "2", denominator: "3" },
      positive_threshold: { numerator: "1", denominator: "3" },
      negative_threshold: { numerator: "-1", denominator: "3" },
      regime_classification: "POSITIVE_BREADTH",
    },
  }],
]);
const sectorAssignments = {
  items: [
    { market: "KOSPI", short_code: "000001", standard_code: "KR7000000001", source_sector_label: "  Cloud / Infra  ", ranking_entry_sha256: "1".repeat(64) },
    { market: "KOSPI", short_code: "000002", standard_code: "KR7000000002", source_sector_label: "Provider sector A", ranking_entry_sha256: "2".repeat(64) },
    { market: "KOSPI", short_code: "000003", standard_code: "KR7000000003", source_sector_label: "Provider sector A", ranking_entry_sha256: "3".repeat(64) },
  ],
  next_cursor: "assignment-next-cursor",
};
const sectorExposures = {
  items: [
    { source_sector_label: "  Cloud / Infra  ", member_count: "1", member_share: { numerator: "1", denominator: "3" }, threshold: { numerator: "1", denominator: "2" }, threshold_status: "AT_OR_BELOW_THRESHOLD" },
    { source_sector_label: "Provider sector A", member_count: "2", member_share: { numerator: "2", denominator: "3" }, threshold: { numerator: "1", denominator: "2" }, threshold_status: "ABOVE_THRESHOLD" },
  ],
  next_cursor: "exposure-next-cursor",
};
export const factorHistory = {
  items: [{
    snapshot_sha256: factorSha,
    factor_set_id: factor.factor_set_id,
    factor_set_version: factor.factor_set_version,
    as_of_date: factor.as_of_date,
    published_at: factor.published_at,
    universe_snapshot_sha256: universeSha,
    bounded_grade: factor.bounded_grade,
  }],
};
const sectorHistory = {
  items: [...sectorDetails.values()].map((item) => ({
    snapshot_sha256: item.sector_regime_snapshot_sha256,
    ranking_snapshot_sha256: item.ranking_snapshot_sha256,
    definition_id: item.definition_id,
    definition_version: item.definition_version,
    as_of_date: item.as_of_date,
    published_at: item.published_at,
    result_grade: item.result_grade,
  })),
};
const factorContributions = [
  "SIZE_MARKET_CAP_RAW",
  "LIQUIDITY_TRADING_VALUE_RAW",
  "ACTIVITY_VOLUME_RAW",
].map((factor_id) => ({
  factor_id,
  factor_version: "v1",
  factor_definition_sha256: "e".repeat(64),
  raw_value_integer: largeExactInteger,
  normalized_score: { numerator: "2", denominator: "3" },
  direction: "HIGHER_IS_BETTER",
  weight_integer: "1",
  contribution: { numerator: "2", denominator: "3" },
}));
const rankingEntries = {
  items: ["1", "1", "3"].map((rank, index) => ({
    rank,
    market: "KOSPI",
    short_code: `00000${index + 1}`,
    standard_code: null,
    composite_score: index < 2 ? { numerator: "2", denominator: "1" } : { numerator: "1", denominator: "2" },
    factor_contributions: index < 2 ? factorContributions : factorContributions.map((item) => ({ ...item, raw_value_integer: "10", normalized_score: { numerator: "1", denominator: "6" }, contribution: { numerator: "1", denominator: "6" } })),
  })),
  next_cursor: null,
};
const memberships = {
  items: ["000001", "000002", "000003"].map((short_code) => ({
    market: "KOSPI",
    short_code,
    standard_code: null,
    status: "INCLUDED",
    reason_codes: ["INCLUDED_BOUNDED_RESEARCH_ELIGIBLE"],
  })),
  next_cursor: null,
};
const backtestHistory = {
  items: [{
    result_sha256: backtestSha,
    backtest_id: "backtest.synthetic",
    backtest_version: "v1",
    published_at: "2026-09-28T08:00:00Z",
    result_grade: "BOUNDED_SYNTHETIC_BACKTEST",
    step_count: 2,
    definition_sha256: "5".repeat(64),
  }],
  next_cursor: null,
};
const backtestMetrics = {
  step_count: 2,
  selected_count: 4,
  fill_count: 4,
  gross_return: { numerator: "-1", denominator: "100" },
  cost_total: { numerator: "1", denominator: "500" },
  net_return: { numerator: "-11999", denominator: "1000000" },
  max_drawdown: { numerator: "101", denominator: "1000" },
};
const backtestDetail = {
  result_sha256: backtestSha,
  backtest_id: "backtest.synthetic",
  backtest_version: "v1",
  definition_sha256: "5".repeat(64),
  published_at: "2026-09-28T08:00:00Z",
  result_grade: "BOUNDED_SYNTHETIC_BACKTEST",
  step_count: 2,
  definition: {
    selection_policy: "TOP_K_INCLUDE_ALL_TIES_V1",
    top_k: 1,
    fill_policy: "NEXT_PINNED_DATE_OPEN_CLOSE_V1",
    cost_policy: "FIXED_ENTRY_EXIT_BPS_V1",
    entry_cost_bps: "5",
    exit_cost_bps: "5",
    oos_start_signal_date: "2026-09-26",
    ranking_sequence: [
      { ranking_sha256: rankingSha, as_of_date: "2026-09-25" },
      { ranking_sha256: rankingSecondSha, as_of_date: "2026-09-26" },
      { ranking_sha256: rankingThirdSha, as_of_date: "2026-09-27" },
    ],
  },
  overall: backtestMetrics,
  in_sample: {
    step_count: 1, selected_count: 2, fill_count: 2,
    gross_return: { numerator: "1", denominator: "10" },
    cost_total: { numerator: "1", denominator: "1000" },
    net_return: { numerator: "99", denominator: "1000" },
    max_drawdown: { numerator: "0", denominator: "1" },
  },
  out_of_sample: {
    step_count: 1, selected_count: 2, fill_count: 2,
    gross_return: { numerator: "-1", denominator: "10" },
    cost_total: { numerator: "1", denominator: "1000" },
    net_return: { numerator: "-101", denominator: "1000" },
    max_drawdown: { numerator: "101", denominator: "1000" },
  },
};
const backtestSteps = {
  items: [
    {
      step_index: 1,
      signal_ranking_snapshot_sha256: rankingSha,
      signal_date: "2026-09-25",
      execution_ranking_snapshot_sha256: rankingSecondSha,
      execution_date: "2026-09-26",
      split: "IN_SAMPLE",
      selected_count: 2,
      fill_count: 2,
      gross_return: { numerator: "1", denominator: "10" },
      cost: { numerator: "1", denominator: "1000" },
      net_return: { numerator: "99", denominator: "1000" },
      equity_before: { numerator: "1", denominator: "1" },
      equity_after: { numerator: "1099", denominator: "1000" },
      cumulative_return: { numerator: "99", denominator: "1000" },
      peak_equity: { numerator: "1099", denominator: "1000" },
      drawdown: { numerator: "0", denominator: "1" },
    },
    {
      step_index: 2,
      signal_ranking_snapshot_sha256: rankingSecondSha,
      signal_date: "2026-09-26",
      execution_ranking_snapshot_sha256: rankingThirdSha,
      execution_date: "2026-09-27",
      split: "OUT_OF_SAMPLE",
      selected_count: 2,
      fill_count: 2,
      gross_return: { numerator: "-1", denominator: "10" },
      cost: { numerator: "1", denominator: "1000" },
      net_return: { numerator: "-101", denominator: "1000" },
      equity_before: { numerator: "1099", denominator: "1000" },
      equity_after: { numerator: "988001", denominator: "1000000" },
      cumulative_return: { numerator: "-11999", denominator: "1000000" },
      peak_equity: { numerator: "1099", denominator: "1000" },
      drawdown: { numerator: "101", denominator: "1000" },
    },
  ],
  next_cursor: null,
};
const backtestFills = {
  items: ["000001", "000002"].map((short_code) => ({
    market: "KOSPI",
    short_code,
    signal_rank: "1",
    target_weight: { numerator: "1", denominator: "2" },
    entry_open: "100",
    exit_close: "110",
    entry_cost_bps: "5",
    exit_cost_bps: "5",
    gross_contribution: { numerator: "1", denominator: "20" },
    cost_contribution: { numerator: "1", denominator: "2000" },
    net_contribution: { numerator: "99", denominator: "2000" },
  })),
  next_cursor: null,
};
const backtestEquity = {
  items: [
    {
      sequence_index: 0, label: "Start", execution_date: null, split: null,
      equity: { numerator: "1", denominator: "1" }, cumulative_return: null,
      drawdown: { numerator: "0", denominator: "1" },
    },
    {
      sequence_index: 1, label: null, execution_date: "2026-09-26", split: "IN_SAMPLE",
      equity: { numerator: "1099", denominator: "1000" },
      cumulative_return: { numerator: "99", denominator: "1000" },
      drawdown: { numerator: "0", denominator: "1" },
    },
    {
      sequence_index: 2, label: null, execution_date: "2026-09-27", split: "OUT_OF_SAMPLE",
      equity: { numerator: "988001", denominator: "1000000" },
      cumulative_return: { numerator: "-11999", denominator: "1000000" },
      drawdown: { numerator: "101", denominator: "1000" },
    },
  ],
};

export const demoIdentities = { universeSha, factorSha, rankingSha, sectorSha, backtestSha, portfolioSha, portfolioGenesisSha, portfolioSectorSha };

type FixtureRow = Record<string, unknown>;
type FixtureResponse = { status: number; body: unknown };

/** Filters and cursors are deterministic and bound to this exact path and filter scope. */
function page(rows: FixtureRow[], url: URL, history = false): FixtureResponse {
  const query = url.searchParams;
  const allowed = history
    ? ["limit", "cursor", "universe_id", "universe_version", "ranking_id", "ranking_version", "factor_set_id", "factor_set_version", "universe_sha256", "definition_id", "definition_version", "ranking_snapshot_sha256", "market", "as_of_date", "backtest_id", "backtest_version", "portfolio_id", "portfolio_version", "result_grade", "published_from", "published_to"]
    : ["limit", "cursor", "market", "short_code", "status", "rank_min", "rank_max", "factor_id", "source_sector_label", "split", "signal_date_from", "signal_date_to"];
  if ([...query.keys()].some((key) => !allowed.includes(key))) return { status: 422, body: null };
  const limit = Number(query.get("limit") ?? 25);
  if (!Number.isInteger(limit) || limit < 1 || limit > (history ? 50 : 100)) return { status: 422, body: null };
  if (query.has("status") && !["INCLUDED", "EXCLUDED"].includes(query.get("status")!)) return { status: 422, body: null };
  if (query.has("split") && !["IN_SAMPLE", "OUT_OF_SAMPLE"].includes(query.get("split")!)) return { status: 422, body: null };
  if (query.has("factor_id") && !factorContributions.some((item) => item.factor_id === query.get("factor_id"))) return { status: 422, body: null };
  for (const key of ["rank_min", "rank_max"]) {
    if (query.has(key) && !/^[1-9][0-9]*$/.test(query.get(key)!)) return { status: 422, body: null };
  }
  for (const key of ["signal_date_from", "signal_date_to", "as_of_date"]) {
    if (query.has(key) && !/^\d{4}-\d{2}-\d{2}$/.test(query.get(key)!)) return { status: 422, body: null };
  }
  const scope = new URLSearchParams(query);
  scope.delete("cursor");
  scope.sort();
  const signature = Buffer.from(`${url.pathname}?${scope}`).toString("base64url");
  let offset = 0;
  if (query.has("cursor")) {
    const cursor = query.get("cursor")!;
    const match = /^demo\.([A-Za-z0-9_-]+)\.([1-9][0-9]*)$/.exec(cursor);
    if (!match || match[1] !== signature) return { status: 422, body: null };
    offset = Number(match[2]);
    if (!Number.isSafeInteger(offset)) return { status: 422, body: null };
  }
  const filtered = rows.filter((row) => {
    for (const [key, value] of query) {
      if (["limit", "cursor"].includes(key)) continue;
      if (key === "rank_min" && BigInt(String(row.rank)) < BigInt(value)) return false;
      if (key === "rank_max" && BigInt(String(row.rank)) > BigInt(value)) return false;
      if (key === "signal_date_from" && String(row.signal_date) < value) return false;
      if (key === "signal_date_to" && String(row.signal_date) > value) return false;
      if (key === "published_from" && String(row.published_at) < value) return false;
      if (key === "published_to" && String(row.published_at).slice(0,10) > value) return false;
      if (key === "universe_sha256" && row.universe_snapshot_sha256 !== value) return false;
      if (key === "market" && Array.isArray(row.market_scope) && !row.market_scope.includes(value)) return false;
      if (key in row && !Array.isArray(row[key]) && String(row[key]) !== value) return false;
    }
    return true;
  });
  if (offset > filtered.length) return { status: 422, body: null };
  const items = filtered.slice(offset, offset + limit);
  const next_cursor = offset + limit < filtered.length ? `demo.${signature}.${offset + limit}` : null;
  return { status: 200, body: { items, next_cursor } };
}

/** In-memory frontend provider; never fetches or connects to an external service. */
export function syntheticResponse(path: string): FixtureResponse {
  const url = new URL(path, "http://synthetic.invalid");
  const trading = tradingSyntheticResponse(url);
  if (trading) return trading;
  const parts = url.pathname.split("/");
  const sha = parts[5];
  const child = parts[6];
  const ok = (body: unknown): FixtureResponse => ({ status: 200, body });
  if (parts[3] === "portfolio-snapshots") {
    const identity = parts[4], collection = parts[5];
    if (!identity) return page(portfolioDemo.map(({detail}) => ({portfolio_snapshot_sha256:detail.portfolio_snapshot_sha256,portfolio_id:detail.portfolio_id,portfolio_version:detail.portfolio_version,as_of_date:detail.as_of_date,published_at:detail.published_at,result_grade:detail.result_grade})),url,true);
    const fixture = [...portfolioDemo,noActionPortfolioDemo].find(({detail}) => detail.portfolio_snapshot_sha256 === identity);
    if (!fixture) return {status:404,body:null};
    if (!collection) return ok(fixture.detail);
    if (collection === "holdings") return page(fixture.holdings.map((item) => ({...item})),url);
    if (collection === "sector-weights") return page(fixture.sectors.map((item) => ({...item})),url);
    if (collection === "rebalance-deltas") return page(fixture.deltas.map((item) => ({...item})),url);
  }
  if (url.pathname === "/api/v1/dashboard/summary") return ok(summary);
  const research = parts[3] === "research";
  if (research && parts[4] === "universes") {
    if (!sha) return page([universe], url, true);
    if (sha !== universeSha) return { status: 404, body: null };
    if (!child) return ok(universe);
    if (child === "memberships") return page(memberships.items, url);
  }
  if (research && parts[4] === "factor-snapshots") {
    if (!sha) return page([factor], url, true);
    if (sha !== factorSha) return { status: 404, body: null };
    if (!child) return ok(factor);
    if (child === "observations") return page(factorObservations.items, url);
  }
  if (research && parts[4] === "ranking-snapshots") {
    if (!sha) return page([ranking], url, true);
    const index = [rankingSha, rankingSecondSha, rankingThirdSha].indexOf(sha);
    if (index < 0) return { status: 404, body: null };
    if (!child) return ok({ ...ranking, snapshot_sha256: sha, as_of_date: backtestDetail.definition.ranking_sequence[index].as_of_date });
    if (child === "entries") return page(sha === rankingSecondSha ? rankingEntries.items.map((item) => item.short_code === "000003" ? {...item,short_code:"000004",standard_code:"KR7000000004"} : item) : rankingEntries.items, url);
  }
  if (research && parts[4] === "sector-regime-snapshots") {
    if (!sha) return page(sectorHistory.items, url, true);
    if (sha === portfolioSectorSha) {
      if (!child) return ok({...sectorDetails.get(sectorSha),sector_regime_snapshot_sha256:sha,ranking_snapshot_sha256:rankingSecondSha,as_of_date:"2026-09-26",published_at:"2026-09-26T08:00:00Z"});
      if (child === "assignments") return page(sectorAssignments.items.map((item) => item.short_code === "000003" ? {...item,short_code:"000004",standard_code:"KR7000000004",ranking_entry_sha256:"4".repeat(64)} : item),url);
      if (child === "exposures") return page(sectorExposures.items,url);
    }
    if (!sectorDetails.has(sha)) return { status: 404, body: null };
    if (!child) return ok(sectorDetails.get(sha));
    if (child === "assignments") return page(sectorAssignments.items, url);
    if (child === "exposures") return page(sectorExposures.items, url);
  }
  if (parts[3] === "backtests") {
    const resultSha = parts[4];
    if (!resultSha) return page(backtestHistory.items, url, true);
    if (resultSha !== backtestSha) return { status: 404, body: null };
    if (!parts[5]) return ok(backtestDetail);
    if (parts[5] === "equity") return ok(backtestEquity);
    if (parts[5] === "steps" && !parts[6]) return page(backtestSteps.items, url);
    if (parts[5] === "steps" && parts[7] === "fills" && ["1", "2"].includes(parts[6])) {
      const rows = parts[6] === "1" ? backtestFills.items : backtestFills.items.map((fill) => ({
        ...fill, exit_close: "90", gross_contribution: { numerator: "-1", denominator: "20" },
        net_contribution: { numerator: "-101", denominator: "2000" },
      }));
      return page(rows, url);
    }
  }
  return { status: 404, body: null };
}
