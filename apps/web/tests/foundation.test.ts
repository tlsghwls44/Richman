import { readFileSync } from "node:fs";
import { describe, expect, it, vi } from "vitest";

import { fetchDashboardSummary, fetchSystemStatus, type DashboardSummary } from "../lib/backend";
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
});
