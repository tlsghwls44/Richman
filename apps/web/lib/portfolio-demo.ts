// Deterministic invented research targets. BigInt arithmetic; no I/O.
import type { PortfolioDetail, PortfolioDelta, PortfolioHolding, PortfolioSector } from "./portfolio";

export const portfolioGenesisSha = "5".repeat(64);
export const portfolioSha = "4".repeat(64);
export const portfolioSectorSha = "3".repeat(64);
const equity = BigInt("10000000000000003"), reserve = BigInt("1000000000000003");
const ideal = (equity - reserve) / BigInt(3);
function fraction(n: bigint, d: bigint) {
  let a = n, b = d;
  while (b) [a,b] = [b,a % b];
  return {numerator:String(n / a),denominator:String(d / a)};
}
function reference(date: string, close: bigint, code: string) {
  return {reference_date:date,reference_close_krw:String(close),daily_evidence_sha256:code.slice(-1).repeat(64),reference_price_policy:"SIGNAL_DATE_CLOSE_REFERENCE_V1" as const};
}
function holding(code: string, close: bigint, date: string): PortfolioHolding {
  const quantity = ideal / close, value = quantity * close;
  return {...reference(date,close,code),market:"KOSPI",short_code:code,standard_code:`KR700000000${code.slice(-1)}`,
    signal_rank:code === "000001" || code === "000002" ? "1" : "3",
    source_ranking_entry_sha256:code.slice(-1).repeat(64),sector_assignment_sha256:"e".repeat(64),
    source_sector_label:code === "000001" ? "  Cloud / Infra  " : "Provider sector A",
    target_quantity:String(quantity),holding_value_krw:String(value),realized_weight:fraction(value,equity),holding_sha256:code.slice(-1).repeat(64)};
}
const genesisHoldings = [holding("000001",BigInt(100),"2026-09-25"),holding("000002",BigInt(200),"2026-09-25"),holding("000003",BigInt(300),"2026-09-25")];
const successorHoldings = [holding("000001",BigInt(50),"2026-09-26"),holding("000002",BigInt(200),"2026-09-26"),holding("000004",BigInt(300),"2026-09-26")];
function delta(code: string, old: bigint, target: bigint, close: bigint, date: string): PortfolioDelta {
  const change = target - old, absolute = change < BigInt(0) ? -change : change;
  return {...reference(date,close,code),market:"KOSPI",short_code:code,current_quantity:String(old),target_quantity:String(target),quantity_delta:String(change),absolute_delta_notional_krw:String(absolute * close),delta_sha256:code.slice(-1).repeat(64)};
}
const genesisDeltas = genesisHoldings.map((h) => delta(h.short_code,BigInt(0),BigInt(h.target_quantity),BigInt(h.reference_close_krw),h.reference_date));
const successorDeltas = [
  delta("000001",BigInt(genesisHoldings[0].target_quantity),BigInt(successorHoldings[0].target_quantity),BigInt(50),"2026-09-26"),
  delta("000002",BigInt(genesisHoldings[1].target_quantity),BigInt(successorHoldings[1].target_quantity),BigInt(200),"2026-09-26"),
  delta("000003",BigInt(genesisHoldings[2].target_quantity),BigInt(0),BigInt(450),"2026-09-26"),
  delta("000004",BigInt(0),BigInt(successorHoldings[2].target_quantity),BigInt(300),"2026-09-26"),
];
function composition(holdings: PortfolioHolding[]): PortfolioSector[] {
  const values = new Map<string,bigint>();
  holdings.forEach((h) => values.set(h.source_sector_label,(values.get(h.source_sector_label) ?? BigInt(0)) + BigInt(h.holding_value_krw)));
  return [...values].sort(([a],[b]) => a < b ? -1 : a > b ? 1 : 0).map(([label,value]) => ({source_sector_label:label,holding_value_krw:String(value),realized_weight:fraction(value,equity),sector_weight_sha256:"e".repeat(64)}));
}
function detail(identity: string, holdings: PortfolioHolding[], deltas: PortfolioDelta[], successor: boolean): PortfolioDetail {
  const sectors = composition(holdings), gross = deltas.reduce((sum,d) => sum + BigInt(d.absolute_delta_notional_krw),BigInt(0));
  return {portfolio_snapshot_sha256:identity,portfolio_id:"portfolio.synthetic",portfolio_version:"v1",as_of_date:successor ? "2026-09-26" : "2026-09-25",published_at:successor ? "2026-09-26T09:00:00Z" : "2026-09-25T09:00:00Z",result_grade:"BOUNDED_RESEARCH_PORTFOLIO",
    definition:{definition_sha256:"e".repeat(64),top_k:"3",initial_cash_krw:String(equity),minimum_cash_reserve_krw:String(reserve),max_single_name_weight:{numerator:"1",denominator:"2"},max_sector_weight:{numerator:"3",denominator:"4"},max_turnover:{numerator:"2",denominator:"1"},selection_policy_version:"TOP_K_INCLUDE_ALL_TIES_V1",capital_policy_version:"PREVIOUS_EQUITY_OR_INITIAL_CASH_V1",allocation_policy_version:"EQUAL_SELECTED_NOTIONAL_V1",integer_quantity_policy:"FLOOR_TARGET_NOTIONAL_V1",cash_reserve_policy:"MINIMUM_CASH_RESERVE_V1",turnover_policy_version:"GROSS_TRADE_NOTIONAL_OVER_EQUITY_V1",reference_price_policy:"SIGNAL_DATE_CLOSE_REFERENCE_V1"},
    constraint_summary:{selected_count:"3",sector_count:String(sectors.length),delta_count:String(deltas.length),single_name_cap_met:true,sector_cap_met:true,turnover_cap_met:true,cash_reserve_met:true,equity_conserved:true,all_selected_quantities_positive:true,deterministic_floor_policy_applied:true},
    pretrade_equity_krw:String(equity),previous_cash_krw:successor ? String(reserve) : null,investable_budget_krw:String(equity-reserve),ideal_target_notional_krw:{numerator:String(ideal),denominator:"1"},ending_cash_krw:String(reserve),cash_weight:fraction(reserve,equity),gross_trade_notional_krw:String(gross),turnover:fraction(gross,equity),holding_count:String(holdings.length),sector_count:String(sectors.length),delta_count:String(deltas.length),ranking_snapshot_sha256:(successor ? "8" : "b").repeat(64),sector_regime_snapshot_sha256:(successor ? "3" : "d").repeat(64),previous_portfolio_snapshot_sha256:successor ? portfolioGenesisSha : null,dataset_id:"dataset.synthetic",dataset_version:"v1",manifest_sha256:"d".repeat(64),materialization_sha256:"e".repeat(64),universe_id:"universe.synthetic",universe_version:"v1"};
}
export const portfolioDemo = [
  {detail:detail(portfolioSha,successorHoldings,successorDeltas,true),holdings:successorHoldings,deltas:successorDeltas,sectors:composition(successorHoldings)},
  {detail:detail(portfolioGenesisSha,genesisHoldings,genesisDeltas,false),holdings:genesisHoldings,deltas:genesisDeltas,sectors:composition(genesisHoldings)},
];
