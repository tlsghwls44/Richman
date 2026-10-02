import { renderToStaticMarkup } from "react-dom/server";
import { afterEach, expect, it, vi } from "vitest";
import { demoIdentities } from "../lib/demo-fixtures";
import { portfolioDemo } from "../lib/portfolio-demo";
import { fetchPortfolioHistory, fetchPortfolioDetail, fetchPortfolioHoldings, fetchPortfolioSectors, fetchPortfolioDeltas, parsePortfolioDetail } from "../lib/portfolio";
import HistoryPage from "../app/portfolio/page";
import DetailPage from "../app/portfolio/[sha]/page";
import { PublicationCard } from "../components/dashboard-components";

afterEach(() => vi.unstubAllEnvs());
it("loads every synthetic Portfolio path without the normal fetcher",async () => {
  vi.stubEnv("RICHMAN_DEMO_MODE","synthetic");
  const fetcher = vi.fn(() => {throw new Error("Portfolio invoked API network");});
  const sha = demoIdentities.portfolioSha;
  const results = await Promise.all([fetchPortfolioHistory("https://private.invalid",{},fetcher),fetchPortfolioDetail(undefined,sha,fetcher),fetchPortfolioDetail(undefined,demoIdentities.portfolioGenesisSha,fetcher),fetchPortfolioHoldings(undefined,sha,{},fetcher),fetchPortfolioSectors(undefined,sha,{},fetcher),fetchPortfolioDeltas(undefined,sha,{},fetcher)]);
  results.forEach((result) => expect(result.state).toBe("loaded"));
  expect(fetcher).not.toHaveBeenCalled();
});
it("preserves canonical integer and rational strings and rejects invalid exact forms",() => {
  const p = portfolioDemo[0].detail;
  expect(BigInt(p.pretrade_equity_krw)).toBeGreaterThan(BigInt(Number.MAX_SAFE_INTEGER));
  expect(parsePortfolioDetail(p)?.pretrade_equity_krw).toBe("10000000000000003");
  expect(parsePortfolioDetail(p)?.definition.max_turnover).toEqual({numerator:"2",denominator:"1"});
  for (const bad of ["01","+1","-0",9007199254740992]) expect(parsePortfolioDetail({...p,ending_cash_krw:bad})).toBeNull();
  expect(parsePortfolioDetail({...p,turnover:{numerator:"2",denominator:"2"}})).toBeNull();
});
it("fixtures conserve equity, floor allocation, previous cash and target transitions exactly",() => {
  const [current,previous] = portfolioDemo;
  for (const fixture of portfolioDemo) {
    const p = fixture.detail, equity = BigInt(p.pretrade_equity_krw);
    expect(fixture.holdings.reduce((s,h) => s + BigInt(h.holding_value_krw),BigInt(p.ending_cash_krw))).toBe(equity);
    expect(BigInt(p.investable_budget_krw)).toBe(equity - BigInt(p.definition.minimum_cash_reserve_krw));
    for (const h of fixture.holdings) {
      expect(BigInt(h.target_quantity)).toBe(BigInt(p.investable_budget_krw) / BigInt(p.holding_count) / BigInt(h.reference_close_krw));
      expect(BigInt(h.holding_value_krw) * BigInt(h.realized_weight.denominator)).toBe(equity * BigInt(h.realized_weight.numerator));
    }
    for (const d of fixture.deltas) {
      expect(BigInt(d.quantity_delta)).toBe(BigInt(d.target_quantity)-BigInt(d.current_quantity));
      const abs = BigInt(d.quantity_delta) < BigInt(0) ? -BigInt(d.quantity_delta) : BigInt(d.quantity_delta);
      expect(BigInt(d.absolute_delta_notional_krw)).toBe(abs * BigInt(d.reference_close_krw));
    }
    expect(fixture.deltas.reduce((s,d) => s + BigInt(d.absolute_delta_notional_krw),BigInt(0))*BigInt(p.turnover.denominator)).toBe(equity*BigInt(p.turnover.numerator));
  }
  expect(current.detail.previous_cash_krw).toBe(previous.detail.ending_cash_krw);
  expect(current.deltas.reduce((s,d) => s+BigInt(d.current_quantity)*BigInt(d.reference_close_krw),BigInt(current.detail.previous_cash_krw!))).toBe(BigInt(current.detail.pretrade_equity_krw));
  for (const d of current.deltas) expect(d.current_quantity).toBe(previous.holdings.find((h) => h.short_code === d.short_code)?.target_quantity ?? "0");
  expect(current.deltas.some((d) => BigInt(d.quantity_delta)>BigInt(0))).toBe(true);
  expect(current.deltas.some((d) => BigInt(d.quantity_delta)<BigInt(0))).toBe(true);
  expect(current.deltas.some((d) => d.quantity_delta==="0")).toBe(true);
});
it("renders both active routes, exact lineage, precision and research-only wording",async () => {
  vi.stubEnv("RICHMAN_DEMO_MODE","synthetic");
  const history = renderToStaticMarkup(await HistoryPage({searchParams:Promise.resolve({limit:"1"})}));
  expect(history).toContain(`/portfolio/${demoIdentities.portfolioSha}`);
  expect(history).toContain("Next Portfolio history page");
  const detail = renderToStaticMarkup(await DetailPage({params:Promise.resolve({sha:demoIdentities.portfolioSha}),searchParams:Promise.resolve({})}));
  for (const text of ["BOUNDED_RESEARCH_PORTFOLIO","Increase target","Decrease target","Maintain target","10000000000000003","Previous exact Portfolio","SIGNAL_DATE_CLOSE_REFERENCE_V1"]) expect(detail).toContain(text);
  expect(detail).not.toMatch(/>BUY<|>SELL<|Submit order|Place order|Risk approval/);
  expect(detail).not.toContain('href="/orders"');
});
it("Dashboard links only an AVAILABLE exact Portfolio SHA; ambiguity remains unlinked",() => {
  const base={domain:"PORTFOLIO" as const,as_of_date:null,published_at:null,recorded_at:null,exact_sha256:demoIdentities.portfolioSha,result_grade:null,logical_id:null,logical_version:null};
  expect(renderToStaticMarkup(<PublicationCard publication={{...base,status:"AVAILABLE"}} />)).toContain(`/portfolio/${base.exact_sha256}`);
  for (const status of ["NO_DATA","RESTRICTED","AMBIGUOUS"] as const) expect(renderToStaticMarkup(<PublicationCard publication={{...base,status}} />)).not.toContain("href=");
  expect(renderToStaticMarkup(<PublicationCard publication={{...base,status:"AVAILABLE",exact_sha256:"bad"}} />)).not.toContain("href=");
});
it("binds synthetic history/child cursors and exact source-sector labels",async () => {
  vi.stubEnv("RICHMAN_DEMO_MODE","synthetic");
  const first = await fetchPortfolioHistory(undefined,{limit:1});
  if (first.state !== "loaded") throw new Error("missing history");
  const next = await fetchPortfolioHistory(undefined,{limit:1,cursor:first.data.next_cursor!});
  expect(next.state === "loaded" && next.data.items[0].portfolio_snapshot_sha256).toBe(demoIdentities.portfolioGenesisSha);
  expect((await fetchPortfolioHistory(undefined,{limit:1,cursor:first.data.next_cursor!,portfolio_id:"other"})).state).toBe("request_rejected");
  const sectors=await fetchPortfolioSectors(undefined,demoIdentities.portfolioSha,{source_sector_label:"Cloud / Infra"});
  expect(sectors.state === "loaded" && sectors.data.items.length).toBe(0);
  const exact=await fetchPortfolioSectors(undefined,demoIdentities.portfolioSha,{source_sector_label:"  Cloud / Infra  "});
  expect(exact.state === "loaded" && exact.data.items.length).toBe(1);
});
