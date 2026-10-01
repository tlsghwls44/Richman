import { afterEach, describe, expect, it, vi } from "vitest";
import { isSyntheticDemo } from "../lib/demo";
import { demoIdentities, syntheticResponse } from "../lib/demo-fixtures";
import { fetchBacktestDetail, fetchBacktestEquity, fetchBacktestFills, fetchBacktestSteps, fetchDashboardSummary, fetchFactorDetail, fetchFactorObservations, fetchRankingDetail, fetchRankingEntries, fetchSectorRegimeDetail, fetchSectorRegimeExposures, fetchSystemStatus, fetchUniverseDetail, fetchUniverseMemberships } from "../lib/backend";

afterEach(() => vi.unstubAllEnvs());
describe("Server synthetic provider", () => {
  it("activates only for explicit synthetic override or Vercel Preview", () => {
    expect(isSyntheticDemo({})).toBe(false);
    expect(isSyntheticDemo({ VERCEL_ENV: "production" })).toBe(false);
    expect(isSyntheticDemo({ RICHMAN_DEMO_MODE: "synthetic" })).toBe(true);
    expect(isSyntheticDemo({ VERCEL_ENV: "preview" })).toBe(true);
    expect(isSyntheticDemo({ VERCEL_ENV: "production", RICHMAN_DEMO_MODE: "synthetic" })).toBe(true);
    expect(isSyntheticDemo({ RICHMAN_DEMO_MODE: "true" })).toBe(false);
  });
  it("passes every accepted DTO parser without invoking a supplied fetcher", async () => {
    vi.stubEnv("RICHMAN_DEMO_MODE", "synthetic");
    const fetcher = vi.fn(() => { throw new Error("Demo made a network request"); });
    const { universeSha: u, factorSha: f, rankingSha: r, sectorSha: s, backtestSha: b } = demoIdentities;
    const results = await Promise.all([
      fetchDashboardSummary("https://private.invalid", fetcher),
      fetchUniverseDetail(undefined, u, fetcher), fetchUniverseMemberships(undefined, u, {}, fetcher),
      fetchFactorDetail(undefined, f, fetcher), fetchFactorObservations(undefined, f, {}, fetcher),
      fetchRankingDetail(undefined, r, fetcher), fetchRankingEntries(undefined, r, {}, fetcher),
      fetchSectorRegimeDetail(undefined, s, fetcher), fetchSectorRegimeExposures(undefined, s, {}, fetcher),
      fetchBacktestDetail(undefined, b, fetcher), fetchBacktestSteps(undefined, b, {}, fetcher),
      fetchBacktestFills(undefined, b, 1, {}, fetcher), fetchBacktestEquity(undefined, b, fetcher),
    ]);
    results.forEach((result) => expect(result.state).toBe("loaded"));
    expect(await fetchSystemStatus(undefined, fetcher)).toEqual({ state: "not_configured" });
    expect(fetcher).not.toHaveBeenCalled();
  });
  it("retains large strings, exact tied ranks, signed split metrics and date-free starting equity", async () => {
    vi.stubEnv("RICHMAN_DEMO_MODE", "synthetic");
    const ranking = await fetchRankingEntries(undefined, demoIdentities.rankingSha);
    const factor = await fetchFactorObservations(undefined, demoIdentities.factorSha);
    const equity = await fetchBacktestEquity(undefined, demoIdentities.backtestSha);
    const backtest = await fetchBacktestDetail(undefined, demoIdentities.backtestSha);
    if (ranking.state !== "loaded" || factor.state !== "loaded" || equity.state !== "loaded" || backtest.state !== "loaded") throw new Error("Invalid fixture contract");
    expect(ranking.data.items.map((item) => item.rank)).toEqual(["1", "1", "3"]);
    expect(factor.data.items[0].raw_value).toBe("9007199254740993123456789");
    expect(equity.data.items[0]).toMatchObject({ execution_date: null, equity: { numerator: "1", denominator: "1" } });
    expect(backtest.data.overall.net_return).toEqual({ numerator: "-11999", denominator: "1000000" });
    expect(backtest.data.definition.fill_policy).toBe("NEXT_PINNED_DATE_OPEN_CLOSE_V1");
    for (const pin of backtest.data.definition.ranking_sequence) {
      const detail = await fetchRankingDetail(undefined, pin.ranking_sha256);
      if (detail.state !== "loaded") throw new Error("Missing demo lineage");
      expect(detail.data.as_of_date).toBe(pin.as_of_date);
    }
    const summary = await fetchDashboardSummary(undefined);
    const detail = await fetchRankingDetail(undefined, demoIdentities.rankingSha);
    if (summary.state !== "loaded" || detail.state !== "loaded") throw new Error("Invalid demo identity");
    expect(summary.data.publications.find((item) => item.domain === "RANKING")?.as_of_date).toBe(detail.data.as_of_date);
  });
  it("paginates stably and rejects cursors reused across a different filter or parent", () => {
    const path = `/api/v1/research/ranking-snapshots/${demoIdentities.rankingSha}/entries`;
    const first = syntheticResponse(`${path}?limit=1`);
    expect(first.status).toBe(200);
    const body = first.body as { items: { short_code: string }[]; next_cursor: string };
    expect(body.items[0].short_code).toBe("000001");
    const next = syntheticResponse(`${path}?limit=1&cursor=${body.next_cursor}`);
    expect((next.body as typeof body).items[0].short_code).toBe("000002");
    expect(syntheticResponse(`${path}?limit=1&market=KOSPI&cursor=${body.next_cursor}`).status).toBe(422);
    expect(syntheticResponse(path.replace(demoIdentities.rankingSha,"8".repeat(64)) + `?limit=1&cursor=${body.next_cursor}`).status).toBe(422);
    expect(syntheticResponse(`${path}?short_code=missing`).body).toEqual({ items: [], next_cursor: null });
    expect(syntheticResponse(`${path}?rank_min=NaN`).status).toBe(422);
  });
  it("keeps unknown and protected results indistinguishable and local remote-URL validation intact", async () => {
    vi.stubEnv("RICHMAN_DEMO_MODE", "synthetic");
    expect(await fetchBacktestDetail(undefined, "0".repeat(64))).toEqual({ state: "not_found" });
    vi.stubEnv("RICHMAN_DEMO_MODE", "");
    vi.stubEnv("VERCEL_ENV", "");
    const fetcher = vi.fn();
    expect(await fetchDashboardSummary("https://private.invalid", fetcher)).toEqual({ state: "invalid_response" });
    expect(fetcher).not.toHaveBeenCalled();
  });
});
