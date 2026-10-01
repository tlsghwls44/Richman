import { renderToStaticMarkup } from "react-dom/server";
import { beforeEach, describe, expect, it, vi } from "vitest";

import type {
  BacktestDetail,
  BacktestEquity,
  BacktestFillPage,
  BacktestHistory,
  BacktestStepPage,
  DashboardSummary,
  FactorDetail,
  FactorObservationPage,
  RankingDetail,
  RankingEntryPage,
  SectorAssignmentPage,
  SectorDetail,
  SectorExposurePage,
  SystemStatus,
  UniverseDetail,
  UniverseMembershipPage,
} from "../lib/backend";

const backendMocks = vi.hoisted(() => ({
  fetchBacktestHistory: vi.fn(),
  fetchBacktestDetail: vi.fn(),
  fetchBacktestSteps: vi.fn(),
  fetchBacktestFills: vi.fn(),
  fetchBacktestEquity: vi.fn(),
  fetchDashboardSummary: vi.fn(),
  fetchFactorHistory: vi.fn(),
  fetchFactorDetail: vi.fn(),
  fetchFactorObservations: vi.fn(),
  fetchSystemStatus: vi.fn(),
  fetchUniverseHistory: vi.fn(),
  fetchUniverseDetail: vi.fn(),
  fetchUniverseMemberships: vi.fn(),
  fetchRankingHistory: vi.fn(),
  fetchRankingDetail: vi.fn(),
  fetchRankingEntries: vi.fn(),
  fetchSectorRegimeHistory: vi.fn(),
  fetchSectorRegimeDetail: vi.fn(),
  fetchSectorRegimeAssignments: vi.fn(),
  fetchSectorRegimeExposures: vi.fn(),
}));

vi.mock("../lib/backend", async (importOriginal) => {
  const actual = await importOriginal<typeof import("../lib/backend")>();
  return { ...actual, ...backendMocks };
});

import Home from "../app/dashboard/page";
import BacktestsPage from "../app/backtests/page";
import BacktestPage from "../app/backtests/[sha]/page";
import ResearchPage from "../app/research/page";
import FactorPage from "../app/research/factors/[sha]/page";
import UniversePage from "../app/research/universes/[sha]/page";
import RankingPage from "../app/research/rankings/[sha]/page";
import SectorRegimePage from "../app/research/sector-regime/[sha]/page";
import SystemPage from "../app/system/page";

const readiness = {
  pit_dataset_ready: "NO" as const,
  backtest_grade_ready: "NO" as const,
  paper_ready: "NO" as const,
  live_ready: "NO" as const,
  real_kis_connectivity_verified: "NO" as const,
};

function systemStatus(databaseStatus: SystemStatus["database_status"] = "connected"): SystemStatus {
  return {
    application_name: "richman-api",
    application_version: "0.1.0",
    git_sha: "a".repeat(40),
    environment: "DEVELOPMENT",
    trading_mode: "PAPER",
    database_status: databaseStatus,
    readiness,
  };
}

function emptySummary(): DashboardSummary {
  return {
    publications: [
      "UNIVERSE", "FACTORS", "RANKING", "SECTOR_REGIME", "BACKTEST", "PORTFOLIO", "TRADING_CORE",
    ].map((domain) => ({
      domain: domain as DashboardSummary["publications"][number]["domain"],
      status: "NO_DATA" as const,
      as_of_date: null,
      published_at: null,
      recorded_at: null,
      exact_sha256: null,
      result_grade: null,
      logical_id: null,
      logical_version: null,
    })),
  };
}

const universeSha = "a".repeat(64);
const rankingSha = "b".repeat(64);
const factorSha = "c".repeat(64);
const sectorSha = "e".repeat(64);
const backtestSha = "6".repeat(64);
const rankingSecondSha = "8".repeat(64);
const rankingThirdSha = "7".repeat(64);
const exactLarge = "900719925474099312345";

function backtestMetrics(
  overrides: Partial<BacktestDetail["overall"]> = {},
): BacktestDetail["overall"] {
  return {
    step_count: 2,
    selected_count: 2,
    fill_count: 2,
    gross_return: { numerator: "-1", denominator: "100" },
    cost_total: { numerator: "1", denominator: "500" },
    net_return: { numerator: "-11999", denominator: "1000000" },
    max_drawdown: { numerator: "101", denominator: "1000" },
    ...overrides,
  };
}

function backtestDetail(): BacktestDetail {
  return {
    result_sha256: backtestSha,
    backtest_id: "synthetic.backtest",
    backtest_version: "v1",
    definition_sha256: "5".repeat(64),
    published_at: "2026-09-25T08:00:00Z",
    result_grade: "BOUNDED_SYNTHETIC_BACKTEST",
    step_count: 2,
    definition: {
      selection_policy: "TOP_K_INCLUDE_ALL_TIES_V1",
      top_k: 1,
      fill_policy: "NEXT_PINNED_DATE_OPEN_CLOSE_V1",
      cost_policy: "FIXED_ENTRY_EXIT_BPS_V1",
      entry_cost_bps: "5",
      exit_cost_bps: "5",
      oos_start_signal_date: "2026-09-23",
      ranking_sequence: [
        { ranking_sha256: rankingSha, as_of_date: "2026-09-22" },
        { ranking_sha256: rankingSecondSha, as_of_date: "2026-09-23" },
        { ranking_sha256: rankingThirdSha, as_of_date: "2026-09-24" },
      ],
    },
    overall: backtestMetrics(),
    in_sample: backtestMetrics({
      step_count: 1,
      selected_count: 1,
      fill_count: 1,
      gross_return: { numerator: "1", denominator: "10" },
      cost_total: { numerator: "1", denominator: "1000" },
      net_return: { numerator: "99", denominator: "1000" },
      max_drawdown: { numerator: "0", denominator: "1" },
    }),
    out_of_sample: backtestMetrics({
      step_count: 1,
      selected_count: 1,
      fill_count: 1,
      gross_return: { numerator: "-1", denominator: "10" },
      cost_total: { numerator: "1", denominator: "1000" },
      net_return: { numerator: "-101", denominator: "1000" },
      max_drawdown: { numerator: "101", denominator: "1000" },
    }),
  };
}

function backtestSteps(): BacktestStepPage {
  return {
    items: [
      {
        step_index: 1,
        signal_ranking_snapshot_sha256: rankingSha,
        signal_date: "2026-09-22",
        execution_ranking_snapshot_sha256: rankingSecondSha,
        execution_date: "2026-09-23",
        split: "IN_SAMPLE",
        selected_count: 1,
        fill_count: 1,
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
        signal_date: "2026-09-23",
        execution_ranking_snapshot_sha256: rankingThirdSha,
        execution_date: "2026-09-24",
        split: "OUT_OF_SAMPLE",
        selected_count: 1,
        fill_count: 1,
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
}

function backtestFills(): BacktestFillPage {
  return {
    items: [{
      market: "KOSPI",
      short_code: "000001",
      signal_rank: "1",
      target_weight: { numerator: "1", denominator: "1" },
      entry_open: "100",
      exit_close: "110",
      entry_cost_bps: "5",
      exit_cost_bps: "5",
      gross_contribution: { numerator: "1", denominator: "10" },
      cost_contribution: { numerator: "1", denominator: "1000" },
      net_contribution: { numerator: "99", denominator: "1000" },
    }],
    next_cursor: null,
  };
}

function backtestEquity(): BacktestEquity {
  return {
    items: [
      {
        sequence_index: 0, label: "Start", execution_date: null, split: null,
        equity: { numerator: "1", denominator: "1" }, cumulative_return: null,
        drawdown: { numerator: "0", denominator: "1" },
      },
      {
        sequence_index: 1, label: null, execution_date: "2026-09-23", split: "IN_SAMPLE",
        equity: { numerator: "1099", denominator: "1000" },
        cumulative_return: { numerator: "99", denominator: "1000" },
        drawdown: { numerator: "0", denominator: "1" },
      },
      {
        sequence_index: 2, label: null, execution_date: "2026-09-24", split: "OUT_OF_SAMPLE",
        equity: { numerator: "988001", denominator: "1000000" },
        cumulative_return: { numerator: "-11999", denominator: "1000000" },
        drawdown: { numerator: "101", denominator: "1000" },
      },
    ],
  };
}

function universeDetail(): UniverseDetail {
  return {
    snapshot_sha256: universeSha,
    universe_id: "universe.krx",
    universe_version: "v1",
    as_of_date: "2026-09-25",
    published_at: "2026-09-25T08:00:00Z",
    market_scope: ["KOSPI"],
    bounded_grade: "BOUNDED_RESEARCH",
    included_count: "900719925474099312345",
    excluded_count: "0",
    source_dataset_id: "dataset.krx",
    source_dataset_version: "v1",
    source_manifest_sha256: "c".repeat(64),
  };
}

function rankingDetail(): RankingDetail {
  return {
    snapshot_sha256: rankingSha,
    ranking_id: "ranking.v1",
    ranking_version: "v1",
    as_of_date: "2026-09-25",
    published_at: "2026-09-25T08:00:00Z",
    universe_snapshot_sha256: universeSha,
    factor_snapshot_sha256: "c".repeat(64),
    bounded_grade: "BOUNDED_RESEARCH",
    ranking_definition_sha256: "d".repeat(64),
    factor_set_id: "factor-set.v1",
    factor_set_version: "v1",
    dataset_id: "dataset.krx",
    dataset_version: "v1",
    manifest_sha256: "e".repeat(64),
    factor_dataset_id: "dataset.krx",
    factor_dataset_version: "v1",
    factor_manifest_sha256: "e".repeat(64),
    universe_dataset_id: "dataset.krx",
    universe_dataset_version: "v1",
    universe_manifest_sha256: "e".repeat(64),
  };
}

function factorDetail(): FactorDetail {
  return {
    snapshot_sha256: factorSha,
    factor_set_id: "raw-market-observations",
    factor_set_version: "v1",
    as_of_date: "2026-09-25",
    published_at: "2026-09-25T08:00:00Z",
    universe_snapshot_sha256: universeSha,
    bounded_grade: "BOUNDED_RESEARCH",
    dataset_id: "dataset.krx",
    dataset_version: "v1",
    manifest_sha256: "d".repeat(64),
  };
}

function factorObservationPage(): FactorObservationPage {
  return {
    items: ([
      { factor_id: "SIZE_MARKET_CAP_RAW", source_metric: "MARKET_CAP", unit: "KRW" },
      { factor_id: "LIQUIDITY_TRADING_VALUE_RAW", source_metric: "TRADING_VALUE", unit: "KRW" },
      { factor_id: "ACTIVITY_VOLUME_RAW", source_metric: "VOLUME", unit: "SHARES" },
    ] as const).map((factor) => ({
      market: "KOSPI",
      short_code: "000001",
      factor_id: factor.factor_id,
      factor_version: "v1",
      source_metric: factor.source_metric,
      raw_value: exactLarge,
      unit: factor.unit,
      factor_definition_sha256: "d".repeat(64),
      observation_sha256: "f".repeat(64),
    })),
    next_cursor: "factor-next-cursor",
  };
}

function sectorDetail(): SectorDetail {
  return {
    sector_regime_snapshot_sha256: sectorSha,
    ranking_snapshot_sha256: rankingSha,
    definition_id: "source-sector-breadth",
    definition_version: "v1",
    definition_sha256: "c".repeat(64),
    as_of_date: "2026-09-25",
    published_at: "2026-09-25T08:00:00Z",
    result_grade: "BOUNDED_SECTOR_REGIME_RESEARCH",
    dataset_id: "dataset.krx",
    dataset_version: "v1",
    manifest_sha256: "d".repeat(64),
    breadth: {
      advancing_count: "1",
      unchanged_count: "1",
      declining_count: "3",
      net_breadth: { numerator: "-2", denominator: "5" },
      positive_threshold: { numerator: "1", denominator: "3" },
      negative_threshold: { numerator: "-1", denominator: "3" },
      regime_classification: "NEGATIVE_BREADTH",
    },
  };
}

function sectorAssignments(): SectorAssignmentPage {
  return {
    items: [{
      market: "KOSPI",
      short_code: "000001",
      standard_code: "KR7000000001",
      source_sector_label: "  IT Services / Cloud  ",
      ranking_entry_sha256: "b".repeat(64),
    }],
    next_cursor: "assignment-next-cursor",
  };
}

function sectorExposures(): SectorExposurePage {
  return {
    items: [{
      source_sector_label: "  IT Services / Cloud  ",
      member_count: "2",
      member_share: { numerator: "2", denominator: "3" },
      threshold: { numerator: "1", denominator: "2" },
      threshold_status: "ABOVE_THRESHOLD",
    }],
    next_cursor: "exposure-next-cursor",
  };
}

function membershipPage(): UniverseMembershipPage {
  return {
    items: [{
      market: "KOSPI",
      short_code: "000001",
      standard_code: null,
      status: "INCLUDED",
      reason_codes: ["INCLUDED_BOUNDED_RESEARCH_ELIGIBLE"],
    }],
    next_cursor: "next-membership-cursor",
  };
}

function rankingEntryPage(): RankingEntryPage {
  const exactLarge = "900719925474099312345";
  const contribution = {
    factor_id: "SIZE_MARKET_CAP_RAW",
    factor_version: "v1",
    factor_definition_sha256: "d".repeat(64),
    raw_value_integer: exactLarge,
    normalized_score: { numerator: exactLarge, denominator: "3" },
    direction: "HIGHER_IS_BETTER" as const,
    weight_integer: "1",
    contribution: { numerator: exactLarge, denominator: "9" },
  };
  return {
    items: ["1", "1", "3"].map((rank, index) => ({
      rank,
      market: "KOSPI",
      short_code: `00000${index + 1}`,
      standard_code: null,
      composite_score: { numerator: exactLarge, denominator: "9" },
      factor_contributions: [contribution],
    })),
    next_cursor: null,
  };
}

beforeEach(() => {
  vi.stubEnv("APP_ENV", "LOCAL");
  vi.stubEnv("TRADING_MODE", "PAPER");
  vi.stubEnv("TRADING_ENABLED", "false");
  vi.stubEnv("LIVE_TRADING_ENABLED", "false");
  vi.stubEnv("GIT_SHA", "d".repeat(40));
  vi.stubEnv("API_BASE_URL", "");
  vi.stubEnv("KIS_PAPER_APP_KEY", "TEST_ONLY_APP_KEY");
  vi.stubEnv("KIS_PAPER_APP_SECRET", "TEST_ONLY_APP_SECRET");
  vi.stubEnv("KIS_PAPER_ACCOUNT_NUMBER", "11223344");
  vi.stubEnv("DATABASE_URL", "postgresql://TEST_ONLY_DATABASE_URL");
  vi.stubEnv("AUTHORIZATION", "Bearer TEST_ONLY_AUTHORIZATION");
  backendMocks.fetchSystemStatus.mockReset().mockResolvedValue({
    state: "loaded", data: systemStatus(),
  });
  backendMocks.fetchBacktestHistory.mockReset().mockResolvedValue({
    state: "loaded",
    data: {
      items: [{
        result_sha256: backtestSha,
        backtest_id: "synthetic.backtest",
        backtest_version: "v1",
        published_at: "2026-09-25T08:00:00Z",
        result_grade: "BOUNDED_SYNTHETIC_BACKTEST",
        step_count: 2,
        definition_sha256: "5".repeat(64),
      }],
      next_cursor: null,
    } satisfies BacktestHistory,
  });
  backendMocks.fetchBacktestDetail.mockReset().mockResolvedValue({
    state: "loaded", data: backtestDetail(),
  });
  backendMocks.fetchBacktestSteps.mockReset().mockResolvedValue({
    state: "loaded", data: backtestSteps(),
  });
  backendMocks.fetchBacktestFills.mockReset().mockResolvedValue({
    state: "loaded", data: backtestFills(),
  });
  backendMocks.fetchBacktestEquity.mockReset().mockResolvedValue({
    state: "loaded", data: backtestEquity(),
  });
  backendMocks.fetchDashboardSummary.mockReset().mockResolvedValue({
    state: "loaded", data: emptySummary(),
  });
  backendMocks.fetchFactorHistory.mockReset().mockResolvedValue({ state: "loaded", data: { items: [] } });
  backendMocks.fetchFactorDetail.mockReset().mockResolvedValue({ state: "loaded", data: factorDetail() });
  backendMocks.fetchFactorObservations.mockReset().mockResolvedValue({ state: "loaded", data: factorObservationPage() });
  backendMocks.fetchUniverseHistory.mockReset().mockResolvedValue({
    state: "loaded", data: { items: [] },
  });
  backendMocks.fetchUniverseDetail.mockReset().mockResolvedValue({
    state: "loaded", data: universeDetail(),
  });
  backendMocks.fetchUniverseMemberships.mockReset().mockResolvedValue({
    state: "loaded", data: membershipPage(),
  });
  backendMocks.fetchRankingHistory.mockReset().mockResolvedValue({
    state: "loaded", data: { items: [] },
  });
  backendMocks.fetchRankingDetail.mockReset().mockResolvedValue({
    state: "loaded", data: rankingDetail(),
  });
  backendMocks.fetchRankingEntries.mockReset().mockResolvedValue({
    state: "loaded", data: rankingEntryPage(),
  });
  backendMocks.fetchSectorRegimeHistory.mockReset().mockResolvedValue({ state: "loaded", data: { items: [] } });
  backendMocks.fetchSectorRegimeDetail.mockReset().mockResolvedValue({ state: "loaded", data: sectorDetail() });
  backendMocks.fetchSectorRegimeAssignments.mockReset().mockResolvedValue({ state: "loaded", data: sectorAssignments() });
  backendMocks.fetchSectorRegimeExposures.mockReset().mockResolvedValue({ state: "loaded", data: sectorExposures() });
});

describe("Research pages", () => {
  it("shows the lineage and exact available Universe and Ranking destinations", async () => {
    const summary = emptySummary();
    summary.publications[0] = {
      ...summary.publications[0], status: "AVAILABLE", exact_sha256: universeSha,
      as_of_date: "2026-09-25", published_at: "2026-09-25T08:00:00Z",
      result_grade: "BOUNDED_RESEARCH", logical_id: "universe.krx", logical_version: "v1",
    };
    summary.publications[1] = {
      ...summary.publications[1], status: "AVAILABLE", exact_sha256: "c".repeat(64),
      as_of_date: "2026-09-25", published_at: "2026-09-25T08:00:00Z",
      result_grade: "BOUNDED_RESEARCH", logical_id: "factors.krx", logical_version: "v1",
    };
    summary.publications[2] = {
      ...summary.publications[2], status: "AVAILABLE", exact_sha256: rankingSha,
      as_of_date: "2026-09-25", published_at: "2026-09-25T08:00:00Z",
      result_grade: "BOUNDED_RESEARCH", logical_id: "ranking.krx", logical_version: "v1",
    };
    summary.publications[3] = {
      ...summary.publications[3], status: "AVAILABLE", exact_sha256: "e".repeat(64),
      as_of_date: "2026-09-25", published_at: "2026-09-25T08:00:00Z",
      result_grade: "BOUNDED_RESEARCH", logical_id: "sector.krx", logical_version: "v1",
    };
    backendMocks.fetchDashboardSummary.mockResolvedValue({ state: "loaded", data: summary });
    backendMocks.fetchUniverseHistory.mockResolvedValue({ state: "loaded", data: { items: [{
      ...universeDetail(),
    }] } });
    backendMocks.fetchRankingHistory.mockResolvedValue({ state: "loaded", data: { items: [{
      snapshot_sha256: rankingSha,
      ranking_id: "ranking.krx",
      ranking_version: "v1",
      as_of_date: "2026-09-25",
      published_at: "2026-09-25T08:00:00Z",
      universe_snapshot_sha256: universeSha,
      factor_snapshot_sha256: "c".repeat(64),
      bounded_grade: "BOUNDED_RESEARCH",
    }] } });

    backendMocks.fetchFactorHistory.mockResolvedValue({ state: "loaded", data: { items: [{
      snapshot_sha256: factorSha,
      factor_set_id: "raw-market-observations",
      factor_set_version: "v1",
      as_of_date: "2026-09-25",
      published_at: "2026-09-25T08:00:00Z",
      universe_snapshot_sha256: universeSha,
      bounded_grade: "BOUNDED_RESEARCH",
    }] } });
    backendMocks.fetchSectorRegimeHistory.mockResolvedValue({ state: "loaded", data: { items: [{
      snapshot_sha256: sectorSha,
      ranking_snapshot_sha256: rankingSha,
      definition_id: "source-sector-breadth",
      definition_version: "v1",
      as_of_date: "2026-09-25",
      published_at: "2026-09-25T08:00:00Z",
      result_grade: "BOUNDED_SECTOR_REGIME_RESEARCH",
    }] } });
    const html = renderToStaticMarkup(await ResearchPage());

    expect(html).toMatch(/Universe.*Factors.*Ranking.*Sector \/ Regime/);
    expect(html).toContain(`href="/research/universes/${universeSha}"`);
    expect(html).toContain(`href="/research/rankings/${rankingSha}"`);
    expect(html).toContain("Factors");
    expect(html).toContain("Sector / Regime");
    expect(html).toContain("Bounded grade");
    expect(html).toContain("aria-current=\"page\" href=\"/research\"");
    expect(html).toContain(`href="/research/factors/${factorSha}"`);
    expect(html).toContain(`href="/research/sector-regime/${sectorSha}"`);
    expect(html).toContain("Raw factors are research inputs");
  });

  it("renders Factor detail with exact raw integers, units, filters, pagination, and lineage", async () => {
    const html = renderToStaticMarkup(await FactorPage({
      params: Promise.resolve({ sha: factorSha }),
      searchParams: Promise.resolve({
        market: "KOSPI", short_code: "000001", factor_id: "SIZE_MARKET_CAP_RAW",
        limit: "25", cursor: "factor-cursor",
      }),
    }));

    expect(html).toContain(factorSha);
    expect(html).toContain(`href="/research/universes/${universeSha}"`);
    expect(html).toContain("raw-market-observations");
    expect(html).toContain("Raw research factor observations");
    expect(html).toContain("SIZE_MARKET_CAP_RAW");
    expect(html).toContain("LIQUIDITY_TRADING_VALUE_RAW");
    expect(html).toContain("ACTIVITY_VOLUME_RAW");
    expect(html).toContain("900,719,925,474,099,312,345");
    expect(html).toContain("KRW");
    expect(html).toContain("SHARES");
    expect(html).toContain("Raw exact value");
    expect(html).toContain("Apply filters");
    expect(html).toContain("Open next Factor observation page");
    expect(html).toContain("factor-observation-cards mobile-only");
    expect(backendMocks.fetchFactorObservations).toHaveBeenCalledWith(
      "", factorSha, {
        limit: 25,
        cursor: "factor-cursor",
        market: "KOSPI",
        short_code: "000001",
        factor_id: "SIZE_MARKET_CAP_RAW",
      },
    );
  });

  it("renders Sector / Regime lineage, exact source labels, composition, and signed breadth", async () => {
    const label = "  IT Services / Cloud  ";
    const html = renderToStaticMarkup(await SectorRegimePage({
      params: Promise.resolve({ sha: sectorSha }),
      searchParams: Promise.resolve({
        assignment_market: "KOSPI",
        assignment_short_code: "000001",
        assignment_sector_label: label,
        assignment_limit: "25",
        assignment_cursor: "assignment-cursor",
        exposure_sector_label: label,
        exposure_limit: "50",
        exposure_cursor: "exposure-cursor",
      }),
    }));

    expect(html).toContain(sectorSha);
    expect(html).toContain(`href="/research/rankings/${rankingSha}"`);
    expect(html).toContain("BOUNDED_SECTOR_REGIME_RESEARCH");
    expect(html).toContain("-2/5");
    expect(html).toContain("-1/3");
    expect(html).toContain("Negative source breadth");
    expect(html).toContain("Ranking composition");
    expect(html).toContain("Provider/source label");
    expect(html).toContain(label);
    expect(html).toContain("2/3");
    expect(html).toContain("Apply filters");
    expect(html).toContain("Open next Ranking composition page");
    expect(html).toContain("Open next Sector assignment page");
    expect(html).toContain("sector-assignment-cards mobile-only");
    expect(backendMocks.fetchSectorRegimeAssignments).toHaveBeenCalledWith(
      "", sectorSha, {
        limit: 25,
        cursor: "assignment-cursor",
        market: "KOSPI",
        short_code: "000001",
        source_sector_label: label,
      },
    );
    expect(backendMocks.fetchSectorRegimeExposures).toHaveBeenCalledWith(
      "", sectorSha, { limit: 50, cursor: "exposure-cursor", source_sector_label: label },
    );
  });

  it("renders exact Universe membership identity, pagination, and URL filter state", async () => {
    const html = renderToStaticMarkup(await UniversePage({
      params: Promise.resolve({ sha: universeSha }),
      searchParams: Promise.resolve({ market: "KOSPI", status: "INCLUDED", limit: "25", cursor: "page-2" }),
    }));

    expect(html).toContain(universeSha);
    expect(html).toContain("900719925474099312345");
    expect(html).toContain("KOSPI");
    expect(html).toContain("000001");
    expect(html).toContain("INCLUDED_BOUNDED_RESEARCH_ELIGIBLE");
    expect(html).toContain("Open next membership page");
    expect(html).toContain('action="/research/universes/');
    expect(html).not.toMatch(/<form[^>]*cursor=/);
    expect(backendMocks.fetchUniverseMemberships).toHaveBeenCalledWith(
      "", universeSha, { limit: 25, cursor: "page-2", market: "KOSPI", status: "INCLUDED" },
    );
    expect(html).toContain("No issuer names are available");
  });

  it("preserves tied stored ranks and large exact contribution values on Ranking", async () => {
    const html = renderToStaticMarkup(await RankingPage({
      params: Promise.resolve({ sha: rankingSha }),
      searchParams: Promise.resolve({ market: "KOSPI", rank_min: "1", rank_max: "3" }),
    }));

    expect(html).toContain(rankingSha);
    expect(html).toContain("Persisted rank");
    expect(html).toContain("1, 1, 3");
    expect(html).toContain("900719925474099312345/9");
    expect(html).toContain("900719925474099312345/3");
    expect(html).toContain("SIZE_MARKET_CAP_RAW");
    expect(html).toContain("Raw factor value");
    expect(html).toContain("Normalized score");
    expect(html).toContain("Contribution");
    expect(html).toContain("not expected return, alpha, a buy score");
  });

  it("renders safe empty, restricted, not-found, unavailable, and malformed states", async () => {
    backendMocks.fetchUniverseHistory.mockResolvedValue({ state: "loaded", data: { items: [] } });
    backendMocks.fetchRankingHistory.mockResolvedValue({ state: "loaded", data: { items: [] } });
    backendMocks.fetchDashboardSummary.mockResolvedValue({ state: "not_configured" });
    let html = renderToStaticMarkup(await ResearchPage());
    expect(html).toContain("\uac8c\uc2dc\ub41c \uc5f0\uad6c \uacb0\uacfc \uc5c6\uc74c");
    expect(html).toContain("Research summary unavailable");

    backendMocks.fetchUniverseDetail.mockResolvedValue({ state: "not_found" });
    backendMocks.fetchUniverseMemberships.mockResolvedValue({ state: "not_found" });
    html = renderToStaticMarkup(await UniversePage({
      params: Promise.resolve({ sha: universeSha }), searchParams: Promise.resolve({}),
    }));
    expect(html).toContain("The published research result is missing or restricted.");
    expect(html).not.toContain("universe.krx");
    expect(html).not.toContain("900719925474099312345");

    backendMocks.fetchRankingDetail.mockResolvedValue({ state: "invalid_response" });
    backendMocks.fetchRankingEntries.mockResolvedValue({ state: "unavailable" });
    html = renderToStaticMarkup(await RankingPage({
      params: Promise.resolve({ sha: rankingSha }), searchParams: Promise.resolve({}),
    }));
    expect(html).toContain("The research response did not pass validation.");
    expect(html).not.toContain("ranking.v1");

    backendMocks.fetchUniverseHistory.mockResolvedValue({ state: "unavailable" });
    html = renderToStaticMarkup(await ResearchPage());
    expect(html).toContain("Universe history unavailable");
  });
});

describe("Backtest pages", () => {
  it("shows bounded published history, lightweight fields, exact destinations, and URL filters", async () => {
    const html = renderToStaticMarkup(await BacktestsPage({
      searchParams: Promise.resolve({
        backtest_id: "synthetic.backtest",
        published_from: "2026-09-01",
        cursor: "history-cursor",
      }),
    }));

    expect(html).toContain("Published Backtests");
    expect(html).toContain("Recent published Backtests");
    expect(html).toContain("BOUNDED_SYNTHETIC_BACKTEST");
    expect(html).toContain("synthetic.backtest / v1");
    expect(html).toContain(`href="/backtests/${backtestSha}"`);
    expect(html).toContain("Result SHA");
    expect(html).not.toMatch(/Best strategy|Top strategy|Winning strategy|Current strategy/i);
    expect(html).toContain('aria-current="page" href="/backtests"');
    expect(backendMocks.fetchBacktestHistory).toHaveBeenCalledWith(
      "",
      expect.objectContaining({
        backtest_id: "synthetic.backtest",
        published_from: "2026-09-01",
        cursor: "history-cursor",
      }),
    );
  });

  it("renders exact signed metrics, warnings, charts, fill wording, and Ranking links", async () => {
    const html = renderToStaticMarkup(await BacktestPage({
      params: Promise.resolve({ sha: backtestSha }),
      searchParams: Promise.resolve({ selected_step: "2", split: "OUT_OF_SAMPLE" }),
    }));

    expect(html).toContain("BACKTEST_GRADE_READY=NO");
    expect(html).toContain("P2_PIT_DATASET_READY=NO");
    expect(html).toContain("P2_BOUNDED_INGEST_READY=NO");
    expect(html).toContain("MARKET_DATA_GATE=NO_GO");
    expect(html).toContain("Overall / In sample / Out of sample");
    expect(html).toContain("−1.20%");
    expect(html).toContain("−10.10%");
    expect(html).toContain("-11999/1000000");
    expect(html).toContain("FIXED_ENTRY_EXIT_BPS_V1");
    expect(html).toContain("not asserted to be the next KRX trading session");
    expect(html).toContain("not independent external validation");
    expect(html).toContain("Simulated research fill under NEXT_PINNED_DATE_OPEN_CLOSE_V1");
    expect(html).toContain("not broker execution, a PAPER fill, a LIVE fill, or an actual trade");
    expect(html).toContain("Company-name authority is not available");
    expect(html).toContain(`href="/research/rankings/${rankingSha}"`);
    expect(html).toContain(`href="/research/rankings/${rankingSecondSha}"`);
    expect(html).toContain(`href="/research/rankings/${rankingThirdSha}"`);
    expect(html).toContain("Exact chart data table");
    expect(html).toContain("aria-describedby=");
    expect(html).toContain("A diamond marks the Start point, circles indicate in sample steps, and squares indicate");
    expect(html).toContain("drawdown");
    expect(backendMocks.fetchBacktestSteps).toHaveBeenCalledWith(
      "",
      backtestSha,
      expect.objectContaining({ split: "OUT_OF_SAMPLE" }),
    );
    expect(backendMocks.fetchBacktestFills).toHaveBeenCalledWith(
      "",
      backtestSha,
      2,
      expect.any(Object),
    );
  });

  it("shows safe unavailable and empty history states", async () => {
    backendMocks.fetchBacktestHistory.mockResolvedValue({ state: "loaded", data: { items: [], next_cursor: null } });
    const history = renderToStaticMarkup(await BacktestsPage({ searchParams: Promise.resolve({}) }));
    expect(history).toContain("No published Backtests match this request.");

    backendMocks.fetchBacktestDetail.mockResolvedValue({ state: "not_found" });
    const detail = renderToStaticMarkup(await BacktestPage({
      params: Promise.resolve({ sha: backtestSha }),
      searchParams: Promise.resolve({}),
    }));
    expect(detail).toContain("The exact published result is missing or restricted.");
    expect(detail).not.toContain(backtestSha);
  });
});

describe("Dashboard server page", () => {
  it("renders system summary, readiness labels, and recent metadata cards", async () => {
    const summary = emptySummary();
    summary.publications[0] = {
      domain: "UNIVERSE",
      status: "AVAILABLE",
      as_of_date: "2026-09-25",
      published_at: "2026-09-25T08:00:00Z",
      recorded_at: null,
      exact_sha256: "f".repeat(64),
      result_grade: "BOUNDED_RESEARCH",
      logical_id: "universe.kospi",
      logical_version: "v1",
    };
    backendMocks.fetchDashboardSummary.mockResolvedValue({ state: "loaded", data: summary });

    const html = renderToStaticMarkup(await Home());

    expect(html).toContain("Product &amp; system");
    expect(html).toContain("Latest published metadata");
    expect(html).toContain("PIT Dataset");
    expect(html).toContain("Backtest Grade");
    expect(html).toContain("NOT VERIFIED");
    expect(html).toContain("BOUNDED_RESEARCH");
    expect(html).toContain("f".repeat(64));
    expect(html).toContain("Recent publication");
    expect(html).toContain("Recent does not indicate current authority");
  });

  it("renders explicit empty states instead of demo data", async () => {
    const html = renderToStaticMarkup(await Home());

    expect(html.match(/\ubc1c\ud589\ub41c \ub370\uc774\ud130 \uc5c6\uc74c/g)).toHaveLength(7);
    expect(html).not.toContain("₩");
    expect(html).not.toContain("P&amp;L");
  });

  it("keeps the shell usable and reports API or database errors safely", async () => {
    backendMocks.fetchSystemStatus.mockResolvedValue({ state: "unavailable" });
    backendMocks.fetchDashboardSummary.mockResolvedValue({ state: "database_unavailable" });

    const html = renderToStaticMarkup(await Home());

    expect(html).toContain("Dashboard");
    expect(html).toContain("API status unavailable");
    expect(html).toContain("Database unavailable");
    expect(html).toContain("NOT VERIFIED");
    expect(html).not.toContain("TEST_ONLY");
  });

  it("shows database failure without inventing publications", async () => {
    backendMocks.fetchSystemStatus.mockResolvedValue({
      state: "loaded", data: systemStatus("unavailable"),
    });
    backendMocks.fetchDashboardSummary.mockResolvedValue({ state: "database_unavailable" });

    const html = renderToStaticMarkup(await Home());

    expect(html).toContain("Database unavailable");
    expect(html).toContain("Published metadata could not be safely loaded.");
  });
});

describe("System page and mobile navigation", () => {
  it("renders web and API identity, DB readiness, and not-verified KIS wording", async () => {
    backendMocks.fetchSystemStatus.mockResolvedValue({
      state: "loaded", data: systemStatus("unavailable"),
    });

    const html = renderToStaticMarkup(await SystemPage());

    expect(html).toContain("Runtime identity");
    expect(html).toContain("Web version");
    expect(html).toContain("API version");
    expect(html).toContain("d".repeat(40));
    expect(html).toContain("a".repeat(40));
    expect(html).toContain("DATABASE NOT READY");
    expect(html).toContain("NOT VERIFIED");
    expect(html).toContain("LOCAL ONLY");
    expect(html).not.toContain("TEST_ONLY");
    expect(html).not.toContain("11223344");
  });

  it("provides semantic mobile navigation with active location and native dialog controls", async () => {
    const html = renderToStaticMarkup(await Home());

    expect(html).toContain('aria-label="Open navigation menu"');
    expect(html).toContain('aria-haspopup="dialog"');
    expect(html).toContain('<dialog class="mobile-drawer"');
    expect(html).toContain('aria-label="Mobile primary navigation"');
    expect(html).toContain('aria-current="page" href="/dashboard"');
    expect(html).toContain('href="/research"');
    expect(html).toContain('href="/system"');
    expect(html).toContain("Close");
  });
});
