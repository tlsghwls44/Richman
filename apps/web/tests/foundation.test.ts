import { describe, expect, it } from "vitest";
import { fetchBackendStatus } from "../lib/backend";
import { runtimeIdentity } from "../lib/runtime";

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

const identity = {
  application_name: "richman-api", application_version: "0.1.0",
  git_sha: "b".repeat(40), environment: "DEVELOPMENT", trading_mode: "PAPER",
  trading_enabled: false, live_trading_enabled: false,
};

function mockFetch(ready: boolean, unsafe = false): typeof fetch {
  return async (input) => {
    const path = String(input);
    if (path.endsWith("/version")) return Response.json({
      ...identity, live_trading_enabled: unsafe,
    });
    if (path.endsWith("/health/live")) return Response.json({ status: "alive" });
    return Response.json({
      status: ready ? "ready" : "not_ready",
      database: ready ? "connected" : "not_configured",
    }, { status: ready ? 200 : 503 });
  };
}

describe("backend status", () => {
  it("does not fabricate health when no API is configured", async () => {
    expect(await fetchBackendStatus(undefined)).toEqual({ status: "not_configured" });
  });
  it("reports actual readiness", async () => {
    expect((await fetchBackendStatus("http://localhost:8000", mockFetch(true))).status).toBe("ready");
  });
  it("separates a live process from database readiness", async () => {
    const result = await fetchBackendStatus("http://localhost:8000", mockFetch(false));
    expect(result).toMatchObject({ status: "not_ready", database: "not_configured" });
  });
  it("rejects a response claiming live enable", async () => {
    const result = await fetchBackendStatus("http://localhost:8000", mockFetch(true, true));
    expect(result.status).toBe("invalid_response");
  });
  it("does not expose a failing URL or credential", async () => {
    const result = await fetchBackendStatus("http://user:TEST_ONLY_SECRET@localhost:8000");
    expect(result).toEqual({ status: "invalid_response" });
  });
  it("reports a disconnected API", async () => {
    const failing: typeof fetch = async () => { throw new Error("TEST_ONLY_PRIVATE_ERROR"); };
    expect(await fetchBackendStatus("http://localhost:8000", failing)).toEqual({ status: "unavailable" });
  });
});
