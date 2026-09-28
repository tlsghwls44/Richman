import { renderToStaticMarkup } from "react-dom/server";
import { beforeEach, describe, expect, it, vi } from "vitest";

import type { DashboardSummary, SystemStatus } from "../lib/backend";

const backendMocks = vi.hoisted(() => ({
  fetchDashboardSummary: vi.fn(),
  fetchSystemStatus: vi.fn(),
}));

vi.mock("../lib/backend", async (importOriginal) => {
  const actual = await importOriginal<typeof import("../lib/backend")>();
  return { ...actual, ...backendMocks };
});

import Home from "../app/page";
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
    expect(html).toContain('href="/system"');
    expect(html).toContain("Close");
  });
});
