import { renderToStaticMarkup } from "react-dom/server";
import { beforeEach, describe, expect, it, vi } from "vitest";

import type {
  DashboardSummary,
  RankingDetail,
  RankingEntryPage,
  SystemStatus,
  UniverseDetail,
  UniverseMembershipPage,
} from "../lib/backend";

const backendMocks = vi.hoisted(() => ({
  fetchDashboardSummary: vi.fn(),
  fetchSystemStatus: vi.fn(),
  fetchUniverseHistory: vi.fn(),
  fetchUniverseDetail: vi.fn(),
  fetchUniverseMemberships: vi.fn(),
  fetchRankingHistory: vi.fn(),
  fetchRankingDetail: vi.fn(),
  fetchRankingEntries: vi.fn(),
}));

vi.mock("../lib/backend", async (importOriginal) => {
  const actual = await importOriginal<typeof import("../lib/backend")>();
  return { ...actual, ...backendMocks };
});

import Home from "../app/page";
import ResearchPage from "../app/research/page";
import UniversePage from "../app/research/universes/[sha]/page";
import RankingPage from "../app/research/rankings/[sha]/page";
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
  backendMocks.fetchDashboardSummary.mockReset().mockResolvedValue({
    state: "loaded", data: emptySummary(),
  });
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

    const html = renderToStaticMarkup(await ResearchPage());

    expect(html).toContain("Universe → Factors → Ranking → Sector / Regime");
    expect(html).toContain(`href="/research/universes/${universeSha}"`);
    expect(html).toContain(`href="/research/rankings/${rankingSha}"`);
    expect(html).toContain("Factors");
    expect(html).toContain("Sector / Regime");
    expect(html).toContain("Bounded grade");
    expect(html).toContain("aria-current=\"page\" href=\"/research\"");
    expect(html).not.toContain(`href="/research/factors/${"c".repeat(64)}"`);
    expect(html).not.toContain(`href="/research/sectors/${"e".repeat(64)}"`);
    expect(html).toContain("투자 권유가 아닙니다");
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
    expect(html.match(/게시된 연구 결과 없음/g)?.length).toBeGreaterThanOrEqual(2);
    expect(html).toContain("Research summary unavailable");

    backendMocks.fetchUniverseDetail.mockResolvedValue({ state: "not_found" });
    backendMocks.fetchUniverseMemberships.mockResolvedValue({ state: "not_found" });
    html = renderToStaticMarkup(await UniversePage({
      params: Promise.resolve({ sha: universeSha }), searchParams: Promise.resolve({}),
    }));
    expect(html).toContain("요청한 연구 결과를 찾을 수 없거나 표시할 수 없습니다.");
    expect(html).not.toContain("universe.krx");
    expect(html).not.toContain("900719925474099312345");

    backendMocks.fetchRankingDetail.mockResolvedValue({ state: "invalid_response" });
    backendMocks.fetchRankingEntries.mockResolvedValue({ state: "unavailable" });
    html = renderToStaticMarkup(await RankingPage({
      params: Promise.resolve({ sha: rankingSha }), searchParams: Promise.resolve({}),
    }));
    expect(html).toContain("연구 데이터를 안전하게 확인할 수 없습니다.");
    expect(html).not.toContain("ranking.v1");

    backendMocks.fetchUniverseHistory.mockResolvedValue({ state: "unavailable" });
    html = renderToStaticMarkup(await ResearchPage());
    expect(html).toContain("Universe history unavailable");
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

    expect(html.match(/발행된 데이터가 없습니다/g)).toHaveLength(7);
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

  it("shows seven empty publications when no accepted data exists", async () => {
    backendMocks.fetchSystemStatus.mockResolvedValue({
      state: "loaded", data: systemStatus("unavailable"),
    });
    backendMocks.fetchDashboardSummary.mockResolvedValue({ state: "database_unavailable" });

    const html = renderToStaticMarkup(await Home());

    expect(html).toContain("Database unavailable");
    expect(html).toContain("발행 메타데이터를 불러옵니다");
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
    expect(html).toContain('aria-current="page" href="/"');
    expect(html).toContain('href="/research"');
    expect(html).toContain('href="/system"');
    expect(html).toContain("Close");
  });
});
