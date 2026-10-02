import { requestResearch } from "./backend";
import type { ExactRationalValue, ResearchFetchResult } from "./backend";

export interface PortfolioHistoryItem {
  portfolio_snapshot_sha256: string; portfolio_id: string; portfolio_version: string;
  as_of_date: string; published_at: string; result_grade: "BOUNDED_RESEARCH_PORTFOLIO";
}
export interface PortfolioDefinition {
  definition_sha256: string; top_k: string; initial_cash_krw: string; minimum_cash_reserve_krw: string;
  max_single_name_weight: ExactRationalValue; max_sector_weight: ExactRationalValue; max_turnover: ExactRationalValue;
  selection_policy_version: string; capital_policy_version: string; allocation_policy_version: string;
  integer_quantity_policy: string; cash_reserve_policy: string; turnover_policy_version: string;
  reference_price_policy: "SIGNAL_DATE_CLOSE_REFERENCE_V1";
}
export interface PortfolioConstraints {
  selected_count: string; sector_count: string; delta_count: string;
  single_name_cap_met: true; sector_cap_met: true; turnover_cap_met: true; cash_reserve_met: true;
  equity_conserved: true; all_selected_quantities_positive: true; deterministic_floor_policy_applied: true;
}
export interface PortfolioDetail extends PortfolioHistoryItem {
  definition: PortfolioDefinition; constraint_summary: PortfolioConstraints;
  pretrade_equity_krw: string; previous_cash_krw: string | null; investable_budget_krw: string;
  ideal_target_notional_krw: ExactRationalValue; ending_cash_krw: string; cash_weight: ExactRationalValue;
  gross_trade_notional_krw: string; turnover: ExactRationalValue;
  holding_count: string; sector_count: string; delta_count: string;
  ranking_snapshot_sha256: string; sector_regime_snapshot_sha256: string;
  previous_portfolio_snapshot_sha256: string | null; dataset_id: string; dataset_version: string;
  manifest_sha256: string; materialization_sha256: string; universe_id: string; universe_version: string;
}
export interface PortfolioReference {
  reference_date: string; reference_close_krw: string; daily_evidence_sha256: string;
  reference_price_policy: "SIGNAL_DATE_CLOSE_REFERENCE_V1";
}
export interface PortfolioHolding extends PortfolioReference {
  market: string; short_code: string; standard_code: string; signal_rank: string;
  source_ranking_entry_sha256: string; source_sector_label: string; sector_assignment_sha256: string;
  target_quantity: string; holding_value_krw: string; realized_weight: ExactRationalValue; holding_sha256: string;
}
export interface PortfolioSector {
  source_sector_label: string; holding_value_krw: string; realized_weight: ExactRationalValue; sector_weight_sha256: string;
}
export interface PortfolioDelta extends PortfolioReference {
  market: string; short_code: string; current_quantity: string; target_quantity: string;
  quantity_delta: string; absolute_delta_notional_krw: string; delta_sha256: string;
}
export interface PortfolioPage<T> { items: T[]; next_cursor: string | null }
export type PortfolioOptions = Record<string, string | number | undefined>;

type Check = (value: unknown) => boolean;
type Shape = Record<string, Check>;
const text: Check = (v) => typeof v === "string" && v.trim().length > 0;
const uint: Check = (v) => typeof v === "string" && /^(0|[1-9][0-9]*)$/.test(v);
const sint: Check = (v) => typeof v === "string" && /^(0|-?[1-9][0-9]*)$/.test(v);
const sha: Check = (v) => typeof v === "string" && /^[0-9a-f]{64}$/.test(v);
const date: Check = (v) => typeof v === "string" && /^\d{4}-\d{2}-\d{2}$/.test(v) && Number.isFinite(Date.parse(v));
const timestamp: Check = (v) => typeof v === "string" && /(?:Z|[+-]\d{2}:\d{2})$/.test(v) && Number.isFinite(Date.parse(v));
const literal = (expected: unknown): Check => (v) => v === expected;
const nullable = (check: Check): Check => (v) => v === null || check(v);
function object(v: unknown): v is Record<string, unknown> { return typeof v === "object" && v !== null && !Array.isArray(v); }
function rational(v: unknown): v is ExactRationalValue {
  if (!object(v) || !uint(v.numerator) || !uint(v.denominator) || v.denominator === "0") return false;
  let a = BigInt(v.numerator as string), b = BigInt(v.denominator as string);
  while (b !== BigInt(0)) [a,b] = [b,a % b];
  return a === BigInt(1);
}
const weight: Check = (v) => rational(v) && BigInt(v.numerator) <= BigInt(v.denominator);
const grade = literal("BOUNDED_RESEARCH_PORTFOLIO");
const historyShape: Shape = {portfolio_snapshot_sha256:sha,portfolio_id:text,portfolio_version:text,as_of_date:date,published_at:timestamp,result_grade:grade};
const definitionShape: Shape = {
  definition_sha256:sha,top_k:uint,initial_cash_krw:uint,minimum_cash_reserve_krw:uint,
  max_single_name_weight:weight,max_sector_weight:weight,max_turnover:rational,
  selection_policy_version:literal("TOP_K_INCLUDE_ALL_TIES_V1"),capital_policy_version:literal("PREVIOUS_EQUITY_OR_INITIAL_CASH_V1"),
  allocation_policy_version:literal("EQUAL_SELECTED_NOTIONAL_V1"),integer_quantity_policy:literal("FLOOR_TARGET_NOTIONAL_V1"),
  cash_reserve_policy:literal("MINIMUM_CASH_RESERVE_V1"),turnover_policy_version:literal("GROSS_TRADE_NOTIONAL_OVER_EQUITY_V1"),
  reference_price_policy:literal("SIGNAL_DATE_CLOSE_REFERENCE_V1"),
};
const constraintShape: Shape = {selected_count:uint,sector_count:uint,delta_count:uint,
  ...Object.fromEntries(["single_name_cap_met","sector_cap_met","turnover_cap_met","cash_reserve_met","equity_conserved","all_selected_quantities_positive","deterministic_floor_policy_applied"].map((k) => [k,literal(true)]))};
function matches(v: unknown, shape: Shape): boolean { return object(v) && Object.entries(shape).every(([k,check]) => check(v[k])); }
function parse<T>(v: unknown, shape: Shape): T | null {
  if (!matches(v,shape) || !object(v)) return null;
  return Object.fromEntries(Object.keys(shape).map((key) => [key,v[key]])) as T;
}
const detailShape: Shape = {...historyShape,definition:(v) => matches(v,definitionShape),constraint_summary:(v) => matches(v,constraintShape),
  pretrade_equity_krw:uint,previous_cash_krw:nullable(uint),investable_budget_krw:uint,ideal_target_notional_krw:rational,
  ending_cash_krw:uint,cash_weight:weight,gross_trade_notional_krw:uint,turnover:rational,
  holding_count:uint,sector_count:uint,delta_count:uint,ranking_snapshot_sha256:sha,sector_regime_snapshot_sha256:sha,
  previous_portfolio_snapshot_sha256:nullable(sha),dataset_id:text,dataset_version:text,manifest_sha256:sha,
  materialization_sha256:sha,universe_id:text,universe_version:text};
export function parsePortfolioDetail(v: unknown): PortfolioDetail | null {
  const result = parse<PortfolioDetail>(v,detailShape);
  if (!result) return null;
  // Re-project nested allowlists too; never forward unexpected backend evidence.
  result.definition = parse<PortfolioDefinition>(result.definition,definitionShape)!;
  result.constraint_summary = parse<PortfolioConstraints>(result.constraint_summary,constraintShape)!;
  return result;
}
const referenceShape: Shape = {reference_date:date,reference_close_krw:uint,daily_evidence_sha256:sha,reference_price_policy:literal("SIGNAL_DATE_CLOSE_REFERENCE_V1")};
const securityShape: Shape = {market:(v) => v === "KOSPI" || v === "KOSDAQ",short_code:text};
const holdingShape: Shape = {...referenceShape,...securityShape,standard_code:text,signal_rank:uint,source_ranking_entry_sha256:sha,
  source_sector_label:text,sector_assignment_sha256:sha,target_quantity:uint,holding_value_krw:uint,realized_weight:weight,holding_sha256:sha};
const sectorShape: Shape = {source_sector_label:text,holding_value_krw:uint,realized_weight:weight,sector_weight_sha256:sha};
const deltaShape: Shape = {...referenceShape,...securityShape,current_quantity:uint,target_quantity:uint,quantity_delta:sint,absolute_delta_notional_krw:uint,delta_sha256:sha};
function pageParser<T>(shape: Shape, maximum = 100) {
  return (v: unknown): PortfolioPage<T> | null => {
    if (!object(v) || !Array.isArray(v.items) || v.items.length > maximum || !nullable(text)(v.next_cursor)) return null;
    const items = v.items.map((item) => parse<T>(item,shape));
    return items.some((item) => item === null) ? null : {items:items as T[],next_cursor:v.next_cursor as string | null};
  };
}
function query(options: PortfolioOptions): string {
  const params = new URLSearchParams();
  Object.entries(options).forEach(([key,value]) => { if (value !== undefined && value !== "") params.set(key,String(value)); });
  return params.size ? `?${params}` : "";
}
export function fetchPortfolioHistory(base: string | undefined, options: PortfolioOptions = {}, fetcher: typeof fetch = fetch): Promise<ResearchFetchResult<PortfolioPage<PortfolioHistoryItem>>> {
  return requestResearch(base,`/api/v1/portfolio-snapshots${query(options)}`,pageParser<PortfolioHistoryItem>(historyShape,50),fetcher);
}
export function fetchPortfolioDetail(base: string | undefined, identity: string, fetcher: typeof fetch = fetch) {
  return requestResearch(base,`/api/v1/portfolio-snapshots/${encodeURIComponent(identity)}`,parsePortfolioDetail,fetcher);
}
function children<T>(base: string | undefined, identity: string, collection: string, shape: Shape, options: PortfolioOptions, fetcher: typeof fetch) {
  return requestResearch(base,`/api/v1/portfolio-snapshots/${encodeURIComponent(identity)}/${collection}${query(options)}`,pageParser<T>(shape),fetcher);
}
export function fetchPortfolioHoldings(base: string | undefined, identity: string, options: PortfolioOptions = {}, fetcher: typeof fetch = fetch) {
  return children<PortfolioHolding>(base,identity,"holdings",holdingShape,options,fetcher);
}
export function fetchPortfolioSectors(base: string | undefined, identity: string, options: PortfolioOptions = {}, fetcher: typeof fetch = fetch) {
  return children<PortfolioSector>(base,identity,"sector-weights",sectorShape,options,fetcher);
}
export function fetchPortfolioDeltas(base: string | undefined, identity: string, options: PortfolioOptions = {}, fetcher: typeof fetch = fetch) {
  return children<PortfolioDelta>(base,identity,"rebalance-deltas",deltaShape,options,fetcher);
}
