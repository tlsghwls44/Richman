import { readFileSync } from "node:fs";
import { describe, expect, it, vi } from "vitest";

import {
  fetchBacktestDetail,
  fetchBacktestEquity,
  fetchBacktestFills,
  fetchBacktestHistory,
  fetchBacktestSteps,
  fetchDashboardSummary,
  fetchFactorDetail,
  fetchFactorHistory,
  fetchFactorObservations,
  fetchRankingEntries,
  fetchSectorRegimeAssignments,
  fetchSectorRegimeDetail,
  fetchSectorRegimeExposures,
  fetchSectorRegimeHistory,
  fetchSystemStatus,
  fetchUniverseDetail,
  fetchUniverseHistory,
  fetchUniverseMemberships,
  type DashboardSummary,
} from "../lib/backend";
import { runtimeIdentity } from "../lib/runtime";

const readiness = {
  pit_dataset_ready: "NO",
  backtest_grade_ready: "NO",
  paper_ready: "NO",
  live_ready: "NO",
  real_kis_connectivity_verified: "NO",
};

const systemStatus = {
  application_name: "richman-api",
  application_version: "0.1.0",
  git_sha: "b".repeat(40),
  environment: "DEVELOPMENT",
  trading_mode: "PAPER",
  database_status: "connected",
  readiness,
};

const domains = [
  "UNIVERSE", "FACTORS", "RANKING", "SECTOR_REGIME", "BACKTEST", "PORTFOLIO", "TRADING_CORE",
];

function emptySummary(): DashboardSummary {
  return {
    publications: domains.map((domain) => ({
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

describe("foundation identity", () => {
  it("keeps safe defaults with an honest local SHA", () => {
    expect(runtimeIdentity({})).toMatchObject({
      environment: "LOCAL", git_sha: "unknown-local",
      trading_mode: "PAPER", live_trading_enabled: false,
    });
  });
  it.each([
    { TRADING_MODE: "LIVE" },
    { TRADING_ENABLED: "true" },
    { LIVE_TRADING_ENABLED: "true" },
    { LIVE_TRADING_ENABLED: "1" },
    { APP_ENV: "unexpected" },
    { GIT_SHA: "fake" },
    { APP_ENV: "PRODUCTION" },
  ])("rejects unsafe or misleading config: %j", (env) => {
    expect(() => runtimeIdentity(env)).toThrow();
  });
  it("uses the actual deployment SHA", () => {
    expect(runtimeIdentity({ VERCEL_GIT_COMMIT_SHA: "a".repeat(40) }).git_sha).toBe("a".repeat(40));
  });
});

describe("server-side dashboard API access", () => {
  it("binds reviewed Next launch commands and smoke server to loopback", () => {
    const packageJson = JSON.parse(readFileSync(new URL("../package.json", import.meta.url), "utf8")) as {
      scripts: { dev: string; start: string };
    };
    const smoke = readFileSync(new URL("../scripts/smoke.mjs", import.meta.url), "utf8");

    expect(packageJson.scripts.dev).toBe("next dev --hostname 127.0.0.1");
    expect(packageJson.scripts.start).toBe("next start --hostname 127.0.0.1");
    expect(smoke).toContain('"--hostname", "127.0.0.1"');
    expect(smoke).not.toContain("0.0.0.0");
  });

  it("does not fabricate status when no API is configured", async () => {
    expect(await fetchSystemStatus(undefined)).toEqual({ state: "not_configured" });
    expect(await fetchDashboardSummary(undefined)).toEqual({ state: "not_configured" });
  });

  it("accepts system identity and explicit false readiness gates", async () => {
    const fetcher: typeof fetch = async () => Response.json(systemStatus);
    expect(await fetchSystemStatus("http://localhost:8000", fetcher)).toEqual({
      state: "loaded",
      data: { ...systemStatus, readiness },
    });
  });

  it("keeps database-unavailable metadata while respecting the 503 response", async () => {
    const fetcher: typeof fetch = async () => Response.json(
      { ...systemStatus, database_status: "unavailable" },
      { status: 503 },
    );
    expect(await fetchSystemStatus("http://127.0.0.1:8000", fetcher)).toMatchObject({
      state: "loaded", data: { database_status: "unavailable" },
    });
  });

  it.each([
    "https://preview.example.test",
    "http://user:password@localhost:8000",
    "http://localhost:8000/?tenant=remote",
    "http://localhost:8000/#token",
  ])("rejects non-local or decorated API roots before fetching: %s", async (baseUrl) => {
    const fetcher = vi.fn<typeof fetch>();
    expect(await fetchSystemStatus(baseUrl, fetcher)).toEqual({ state: "invalid_response" });
    expect(await fetchDashboardSummary(baseUrl, fetcher)).toEqual({ state: "invalid_response" });
    expect(fetcher).not.toHaveBeenCalled();
  });

  it("validates readiness instead of trusting an unsafe API response", async () => {
    const fetcher: typeof fetch = async () => Response.json({
      ...systemStatus,
      readiness: { ...readiness, live_ready: "YES" },
    });
    expect(await fetchSystemStatus("http://localhost:8000", fetcher)).toEqual({
      state: "invalid_response",
    });
  });

  it("parses all seven bounded recent-publication cards", async () => {
    const summary = emptySummary();
    summary.publications[0] = {
      ...summary.publications[0],
      status: "AVAILABLE",
      as_of_date: "2026-09-25",
      published_at: "2026-09-25T08:00:00Z",
      exact_sha256: "c".repeat(64),
      result_grade: "BOUNDED_RESEARCH",
      logical_id: "universe.krx",
      logical_version: "v1",
    };
    const fetcher: typeof fetch = async () => Response.json(summary);
    const result = await fetchDashboardSummary("http://localhost:8000", fetcher);
    expect(result.state).toBe("loaded");
    if (result.state !== "loaded") throw new Error("expected loaded summary");
    expect(result.data.publications).toHaveLength(7);
    expect(result.data.publications[0]).toMatchObject({
      status: "AVAILABLE", exact_sha256: "c".repeat(64), result_grade: "BOUNDED_RESEARCH",
    });
    expect(result.data.publications.slice(1).every((item) => item.status === "NO_DATA")).toBe(true);
  });

  it("parses read-only Backtest DTOs with reduced signed fractions and exact lineage", async () => {
    const sha = "6".repeat(64);
    const rankings = ["b", "8", "7"].map((character, index) => ({
      ranking_sha256: character.repeat(64),
      as_of_date: [`2026-09-22`, `2026-09-23`, `2026-09-24`][index],
    }));
    const metrics = {
      step_count: 2,
      selected_count: 2,
      fill_count: 2,
      gross_return: { numerator: "-1", denominator: "100" },
      cost_total: { numerator: "1", denominator: "500" },
      net_return: { numerator: "-11999", denominator: "1000000" },
      max_drawdown: { numerator: "101", denominator: "1000" },
    };
    const detail = {
      result_sha256: sha,
      backtest_id: "backtest.synthetic",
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
        ranking_sequence: rankings,
      },
      overall: metrics,
      in_sample: {
        ...metrics, step_count: 1, selected_count: 1, fill_count: 1,
        gross_return: { numerator: "1", denominator: "10" },
        cost_total: { numerator: "1", denominator: "1000" },
        net_return: { numerator: "99", denominator: "1000" },
        max_drawdown: { numerator: "0", denominator: "1" },
      },
      out_of_sample: {
        ...metrics, step_count: 1, selected_count: 1, fill_count: 1,
        gross_return: { numerator: "-1", denominator: "10" },
        cost_total: { numerator: "1", denominator: "1000" },
        net_return: { numerator: "-101", denominator: "1000" },
      },
    };
    const steps = {
      items: [1, 2].map((step_index) => ({
        step_index,
        signal_ranking_snapshot_sha256: rankings[step_index - 1]?.ranking_sha256,
        signal_date: rankings[step_index - 1]?.as_of_date,
        execution_ranking_snapshot_sha256: rankings[step_index]?.ranking_sha256,
        execution_date: rankings[step_index]?.as_of_date,
        split: step_index === 1 ? "IN_SAMPLE" : "OUT_OF_SAMPLE",
        selected_count: 1,
        fill_count: 1,
        gross_return: { numerator: step_index === 1 ? "1" : "-1", denominator: "10" },
        cost: { numerator: "1", denominator: "1000" },
        net_return: { numerator: step_index === 1 ? "99" : "-101", denominator: "1000" },
        equity_before: { numerator: step_index === 1 ? "1" : "1099", denominator: step_index === 1 ? "1" : "1000" },
        equity_after: { numerator: step_index === 1 ? "1099" : "988001", denominator: step_index === 1 ? "1000" : "1000000" },
        cumulative_return: { numerator: step_index === 1 ? "99" : "-11999", denominator: step_index === 1 ? "1000" : "1000000" },
        peak_equity: { numerator: "1099", denominator: "1000" },
        drawdown: { numerator: step_index === 1 ? "0" : "101", denominator: step_index === 1 ? "1" : "1000" },
      })),
      next_cursor: "step-cursor",
    };
    const fills = {
      items: [{
        market: "KOSPI", short_code: "000001", signal_rank: "1",
        target_weight: { numerator: "1", denominator: "1" },
        entry_open: "100", exit_close: "110", entry_cost_bps: "5", exit_cost_bps: "5",
        gross_contribution: { numerator: "1", denominator: "10" },
        cost_contribution: { numerator: "1", denominator: "1000" },
        net_contribution: { numerator: "99", denominator: "1000" },
      }],
      next_cursor: null,
    };
    const equity = {
      items: [
        { sequence_index: 0, label: "Start", execution_date: null, split: null,
          equity: { numerator: "1", denominator: "1" }, cumulative_return: null,
          drawdown: { numerator: "0", denominator: "1" } },
        { sequence_index: 1, label: null, execution_date: "2026-09-23", split: "IN_SAMPLE",
          equity: { numerator: "1099", denominator: "1000" },
          cumulative_return: { numerator: "99", denominator: "1000" },
          drawdown: { numerator: "0", denominator: "1" } },
        { sequence_index: 2, label: null, execution_date: "2026-09-24", split: "OUT_OF_SAMPLE",
          equity: { numerator: "988001", denominator: "1000000" },
          cumulative_return: { numerator: "-11999", denominator: "1000000" },
          drawdown: { numerator: "101", denominator: "1000" } },
      ],
    };
    const responses = new Map<string, unknown>([
      ["/api/v1/backtests", { items: [{
        result_sha256: sha, backtest_id: "backtest.synthetic", backtest_version: "v1",
        published_at: "2026-09-25T08:00:00Z", result_grade: "BOUNDED_SYNTHETIC_BACKTEST",
        step_count: 2, definition_sha256: "5".repeat(64),
      }], next_cursor: null }],
      [`/api/v1/backtests/${sha}`, detail],
      [`/api/v1/backtests/${sha}/steps`, steps],
      [`/api/v1/backtests/${sha}/steps/1/fills`, fills],
      [`/api/v1/backtests/${sha}/equity`, equity],
    ]);
    const fetcher: typeof fetch = async (input) => {
      const body = responses.get(new URL(String(input)).pathname);
      return body === undefined
        ? Response.json({ error: { code: "NOT_FOUND" } }, { status: 404 })
        : Response.json(body);
    };

    expect((await fetchBacktestHistory("http://localhost:8000", {}, fetcher)).state).toBe("loaded");
    const parsedDetail = await fetchBacktestDetail("http://localhost:8000", sha, fetcher);
    expect(parsedDetail.state).toBe("loaded");
    if (parsedDetail.state === "loaded") {
      expect(parsedDetail.data.overall.net_return).toEqual({ numerator: "-11999", denominator: "1000000" });
      expect(parsedDetail.data.definition.ranking_sequence).toHaveLength(3);
    }
    expect((await fetchBacktestSteps("http://localhost:8000", sha, {}, fetcher)).state).toBe("loaded");
    expect((await fetchBacktestFills("http://localhost:8000", sha, 1, {}, fetcher)).state).toBe("loaded");
    expect((await fetchBacktestEquity("http://localhost:8000", sha, fetcher)).state).toBe("loaded");

    const unreducedDetailFetcher: typeof fetch = async () => Response.json({
      ...detail,
      overall: { ...metrics, max_drawdown: { numerator: "110999", denominator: "1099000" } },
    });
    expect(await fetchBacktestDetail("http://localhost:8000", sha, unreducedDetailFetcher)).toEqual({
      state: "invalid_response",
    });
  });

  it("handles database unavailability without leaking error details", async () => {
    const fetcher: typeof fetch = async () => Response.json(
      { error: { code: "DATABASE_UNAVAILABLE", request_id: "safe-id", message: "TEST_ONLY_HOST" } },
      { status: 503 },
    );
    expect(await fetchDashboardSummary("http://localhost:8000", fetcher)).toEqual({
      state: "database_unavailable",
    });
  });

  it("handles network failure and malformed publication data safely", async () => {
    const failure: typeof fetch = async () => { throw new Error("TEST_ONLY_PRIVATE_ERROR"); };
    expect(await fetchDashboardSummary("http://localhost:8000", failure)).toEqual({
      state: "unavailable",
    });
    const malformed: typeof fetch = async () => Response.json({ publications: [] });
    expect(await fetchDashboardSummary("http://localhost:8000", malformed)).toEqual({
      state: "invalid_response",
    });
  });

  it("drops unknown response fields and exact large business integers", async () => {
    const summary = emptySummary() as ReturnType<typeof emptySummary> & { secret: string; amount: string };
    summary.secret = "TEST_ONLY_ACCOUNT_IDENTIFIER";
    summary.amount = "900719925474099312345";
    const fetcher: typeof fetch = async () => Response.json(summary);
    const result = await fetchDashboardSummary("http://localhost:8000", fetcher);
    expect(result.state).toBe("loaded");
    if (result.state !== "loaded") throw new Error("expected loaded summary");
    expect(JSON.stringify(result.data)).not.toContain("TEST_ONLY_ACCOUNT_IDENTIFIER");
    expect(JSON.stringify(result.data)).not.toContain("900719925474099312345");
  });

  it("validates research responses and preserves large exact values as strings", async () => {
    const sha = "c".repeat(64);
    const urls: string[] = [];
    const fetcher: typeof fetch = async (input) => {
      urls.push(String(input));
      if (String(input).includes("/universes?")) {
        return Response.json({ items: [{
          snapshot_sha256: sha,
          universe_id: "universe.krx",
          universe_version: "v1",
          as_of_date: "2026-09-25",
          published_at: "2026-09-25T08:00:00Z",
          market_scope: ["KOSPI", "KOSDAQ"],
          bounded_grade: "BOUNDED_RESEARCH",
          included_count: "9007199254740993",
          excluded_count: "1",
          capture_id: "TEST_ONLY_CAPTURE_ID",
        }] });
      }
      if (String(input).includes("/memberships")) {
        return Response.json({
          items: [{
            market: "KOSPI",
            short_code: "000001",
            standard_code: null,
            status: "INCLUDED",
            reason_codes: ["INCLUDED_BOUNDED_RESEARCH_ELIGIBLE"],
            issuer_name: "TEST_ONLY_ISSUER",
          }],
          next_cursor: "opaque-cursor",
        });
      }
      if (String(input).includes("/universes/")) {
        return Response.json({
          snapshot_sha256: sha,
          universe_id: "universe.krx",
          universe_version: "v1",
          as_of_date: "2026-09-25",
          published_at: "2026-09-25T08:00:00Z",
          market_scope: ["KOSPI"],
          bounded_grade: "BOUNDED_RESEARCH",
          included_count: "1",
          excluded_count: "0",
          source_dataset_id: "dataset.krx",
          source_dataset_version: "v1",
          source_manifest_sha256: "d".repeat(64),
        });
      }
      return new Response(null, { status: 404 });
    };

    const [history, detail, memberships] = await Promise.all([
      fetchUniverseHistory("http://localhost:8000", { limit: 5 }, fetcher),
      fetchUniverseDetail("http://localhost:8000", sha, fetcher),
      fetchUniverseMemberships("http://localhost:8000", sha, { limit: 25, market: "KOSPI" }, fetcher),
    ]);

    expect(history.state).toBe("loaded");
    if (history.state === "loaded") {
      expect(history.data.items[0].included_count).toBe("9007199254740993");
      expect(JSON.stringify(history.data)).not.toContain("TEST_ONLY_CAPTURE_ID");
    }
    expect(detail.state).toBe("loaded");
    expect(memberships.state).toBe("loaded");
    if (memberships.state === "loaded") {
      expect(memberships.data.items[0].short_code).toBe("000001");
      expect(JSON.stringify(memberships.data)).not.toContain("TEST_ONLY_ISSUER");
    }
    expect(urls).toContain(`http://localhost:8000/api/v1/research/universes?limit=5`);
    expect(urls).toContain(`http://localhost:8000/api/v1/research/universes/${sha}`);
    expect(urls).toContain(`http://localhost:8000/api/v1/research/universes/${sha}/memberships?limit=25&market=KOSPI`);
  });

  it("rejects malformed exact ranking values and maps exact 404/422 states safely", async () => {
    const sha = "a".repeat(64);
    const unsafe: typeof fetch = async () => Response.json({
      items: [{
        rank: "1",
        market: "KOSPI",
        short_code: "000001",
        standard_code: null,
        composite_score: { numerator: 9007199254740993, denominator: "3" },
        factor_contributions: [],
      }],
      next_cursor: null,
    });
    expect(await fetchRankingEntries("http://localhost:8000", sha, {}, unsafe)).toEqual({
      state: "invalid_response",
    });
    const missing: typeof fetch = async () => new Response(null, { status: 404 });
    const rejected: typeof fetch = async () => Response.json({ error: { code: "INVALID_REQUEST" } }, { status: 422 });
    expect(await fetchUniverseDetail("http://localhost:8000", sha, missing)).toEqual({ state: "not_found" });
    expect(await fetchUniverseMemberships("http://localhost:8000", sha, {}, rejected)).toEqual({ state: "request_rejected" });
  });

  it("validates Factor history, exact detail, large raw integers, and observation unit contracts", async () => {
    const sha = "c".repeat(64);
    const large = "9007199254740993123456789";
    const historyItem = {
      snapshot_sha256: sha,
      factor_set_id: "raw-market-observations",
      factor_set_version: "v1",
      as_of_date: "2026-09-25",
      published_at: "2026-09-25T08:00:00Z",
      universe_snapshot_sha256: "a".repeat(64),
      bounded_grade: "BOUNDED_RESEARCH",
    };
    const detail = {
      ...historyItem,
      dataset_id: "dataset.krx",
      dataset_version: "v1",
      manifest_sha256: "d".repeat(64),
    };
    const observations = {
      items: [{
        market: "KOSPI",
        short_code: "000001",
        factor_id: "SIZE_MARKET_CAP_RAW",
        factor_version: "v1",
        source_metric: "MARKET_CAP",
        raw_value: large,
        unit: "KRW",
        factor_definition_sha256: "e".repeat(64),
        observation_sha256: "f".repeat(64),
        capture_id: "MUST_NOT_BE_RETURNED",
      }],
      next_cursor: null,
    };
    const urls: string[] = [];
    const fetcher: typeof fetch = async (input) => {
      urls.push(String(input));
      if (String(input).includes("factor-snapshots?")) return Response.json({ items: [historyItem] });
      if (String(input).endsWith(`/factor-snapshots/${sha}/observations?limit=25&market=KOSPI`)) {
        return Response.json(observations);
      }
      return Response.json(detail);
    };
    const [history, exactDetail, page] = await Promise.all([
      fetchFactorHistory("http://localhost:8000", { limit: 5, factor_set_id: "raw-market-observations" }, fetcher),
      fetchFactorDetail("http://localhost:8000", sha, fetcher),
      fetchFactorObservations("http://localhost:8000", sha, { limit: 25, market: "KOSPI" }, fetcher),
    ]);
    expect(history.state).toBe("loaded");
    expect(exactDetail.state).toBe("loaded");
    expect(page.state).toBe("loaded");
    if (page.state === "loaded") {
      expect(page.data.items[0].raw_value).toBe(large);
      expect(page.data.items[0].unit).toBe("KRW");
      expect(JSON.stringify(page.data)).not.toContain("MUST_NOT_BE_RETURNED");
    }
    expect(urls).toContain(
      "http://localhost:8000/api/v1/research/factor-snapshots?limit=5&factor_set_id=raw-market-observations",
    );
    expect(urls).toContain(
      `http://localhost:8000/api/v1/research/factor-snapshots/${sha}/observations?limit=25&market=KOSPI`,
    );

    const unsafeInteger: typeof fetch = async () => Response.json({
      items: [{ ...observations.items[0], raw_value: 9007199254740993 }],
      next_cursor: null,
    });
    expect(await fetchFactorObservations("http://localhost:8000", sha, {}, unsafeInteger)).toEqual({
      state: "invalid_response",
    });
    const wrongVersion: typeof fetch = async () => Response.json({
      items: [{ ...observations.items[0], factor_version: "v2" }],
      next_cursor: null,
    });
    expect(await fetchFactorObservations("http://localhost:8000", sha, {}, wrongVersion)).toEqual({
      state: "invalid_response",
    });
  });

  it("accepts signed breadth fractions and rejects noncanonical signed syntax", async () => {
    const sha = "e".repeat(64);
    const sectorDetail = {
      sector_regime_snapshot_sha256: sha,
      ranking_snapshot_sha256: "b".repeat(64),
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
        declining_count: "1",
        net_breadth: { numerator: "0", denominator: "1" },
        positive_threshold: { numerator: "0", denominator: "1" },
        negative_threshold: { numerator: "-1", denominator: "3" },
        regime_classification: "MIXED_BREADTH",
      },
    };
    const valid: typeof fetch = async () => Response.json(sectorDetail);
    const loaded = await fetchSectorRegimeDetail("http://localhost:8000", sha, valid);
    expect(loaded.state).toBe("loaded");
    if (loaded.state === "loaded") {
      expect(loaded.data.breadth.net_breadth).toEqual({ numerator: "0", denominator: "1" });
      expect(loaded.data.breadth.negative_threshold).toEqual({ numerator: "-1", denominator: "3" });
    }
    const historyFetcher: typeof fetch = async () => Response.json({ items: [{
      snapshot_sha256: sha,
      ranking_snapshot_sha256: "b".repeat(64),
      definition_id: "source-sector-breadth",
      definition_version: "v1",
      as_of_date: "2026-09-25",
      published_at: "2026-09-25T08:00:00Z",
      result_grade: "BOUNDED_SECTOR_REGIME_RESEARCH",
    }] });
    expect(await fetchSectorRegimeHistory(
      "http://localhost:8000",
      { limit: 5, definition_id: "source-sector-breadth", ranking_snapshot_sha256: "b".repeat(64) },
      historyFetcher,
    )).toMatchObject({ state: "loaded" });

    for (const invalid of ["-0", "01", "-01", "+1"]) {
      const malformed: typeof fetch = async () => Response.json({
        ...sectorDetail,
        breadth: {
          ...sectorDetail.breadth,
          net_breadth: { numerator: invalid, denominator: "1" },
        },
      });
      expect(await fetchSectorRegimeDetail("http://localhost:8000", sha, malformed)).toEqual({
        state: "invalid_response",
      });
    }
    const zeroDenominator: typeof fetch = async () => Response.json({
      ...sectorDetail,
      breadth: {
        ...sectorDetail.breadth,
        net_breadth: { numerator: "1", denominator: "0" },
      },
    });
    expect(await fetchSectorRegimeDetail("http://localhost:8000", sha, zeroDenominator)).toEqual({
      state: "invalid_response",
    });
  });

  it("preserves opaque source labels and rejects negative unsigned Ranking composition ratios", async () => {
    const sha = "e".repeat(64);
    const exactLabel = "  IT Services / Cloud  ";
    const assignmentFetcher: typeof fetch = async () => Response.json({
      items: [{
        market: "KOSDAQ",
        short_code: "000002",
        standard_code: "KR7000000002",
        source_sector_label: exactLabel,
        ranking_entry_sha256: "f".repeat(64),
      }],
      next_cursor: null,
    });
    const assignments = await fetchSectorRegimeAssignments(
      "http://localhost:8000", sha, { source_sector_label: exactLabel }, assignmentFetcher,
    );
    expect(assignments.state).toBe("loaded");
    if (assignments.state === "loaded") {
      expect(assignments.data.items[0].source_sector_label).toBe(exactLabel);
    }

    const negativeShare: typeof fetch = async () => Response.json({
      items: [{
        source_sector_label: exactLabel,
        member_count: "1",
        member_share: { numerator: "-1", denominator: "3" },
        threshold: { numerator: "0", denominator: "1" },
        threshold_status: "AT_OR_BELOW_THRESHOLD",
      }],
      next_cursor: null,
    });
    expect(await fetchSectorRegimeExposures("http://localhost:8000", sha, {}, negativeShare)).toEqual({
      state: "invalid_response",
    });

    const inconsistentThresholdStatus: typeof fetch = async () => Response.json({
      items: [{
        source_sector_label: exactLabel,
        member_count: "1",
        member_share: { numerator: "1", denominator: "2" },
        threshold: { numerator: "1", denominator: "3" },
        threshold_status: "AT_OR_BELOW_THRESHOLD",
      }],
      next_cursor: null,
    });
    expect(await fetchSectorRegimeExposures(
      "http://localhost:8000", sha, {}, inconsistentThresholdStatus,
    )).toEqual({ state: "invalid_response" });

    const negativeRanking: typeof fetch = async () => Response.json({
      items: [{
        rank: "1",
        market: "KOSPI",
        short_code: "000001",
        standard_code: null,
        composite_score: { numerator: "-1", denominator: "3" },
        factor_contributions: [],
      }],
      next_cursor: null,
    });
    expect(await fetchRankingEntries("http://localhost:8000", sha, {}, negativeRanking)).toEqual({
      state: "invalid_response",
    });
  });
});
