export type Environment = "LOCAL" | "DEVELOPMENT" | "PAPER" | "PRODUCTION";
export type TradingMode = "PAPER" | "BACKTEST";
export type DatabaseStatus = "connected" | "not_configured" | "unavailable";
export type PublicationDomain =
  | "UNIVERSE"
  | "FACTORS"
  | "RANKING"
  | "SECTOR_REGIME"
  | "BACKTEST"
  | "PORTFOLIO"
  | "TRADING_CORE";
export type PublicationState = "AVAILABLE" | "NO_DATA" | "RESTRICTED" | "AMBIGUOUS";

export interface Readiness {
  pit_dataset_ready: "NO";
  backtest_grade_ready: "NO";
  paper_ready: "NO";
  live_ready: "NO";
  real_kis_connectivity_verified: "NO";
}

export interface SystemStatus {
  application_name: "richman-api";
  application_version: string;
  git_sha: string;
  environment: Environment;
  trading_mode: TradingMode;
  database_status: DatabaseStatus;
  readiness: Readiness;
}

export interface PublicationMetadata {
  domain: PublicationDomain;
  status: PublicationState;
  as_of_date: string | null;
  published_at: string | null;
  recorded_at: string | null;
  exact_sha256: string | null;
  result_grade: string | null;
  logical_id: string | null;
  logical_version: string | null;
}

export interface DashboardSummary {
  publications: PublicationMetadata[];
}

export interface UniverseHistoryItem {
  snapshot_sha256: string;
  universe_id: string;
  universe_version: string;
  as_of_date: string;
  published_at: string;
  market_scope: string[];
  bounded_grade: string;
  included_count: string;
  excluded_count: string;
}

export interface UniverseDetail extends UniverseHistoryItem {
  source_dataset_id: string;
  source_dataset_version: string;
  source_manifest_sha256: string;
}

export interface UniverseMembership {
  market: string;
  short_code: string;
  standard_code: string | null;
  status: "INCLUDED" | "EXCLUDED";
  reason_codes: string[];
}

export interface UniverseMembershipPage {
  items: UniverseMembership[];
  next_cursor: string | null;
}

export interface RankingHistoryItem {
  snapshot_sha256: string;
  ranking_id: string;
  ranking_version: string;
  as_of_date: string;
  published_at: string;
  universe_snapshot_sha256: string;
  factor_snapshot_sha256: string;
  bounded_grade: string;
}

export interface RankingDetail extends RankingHistoryItem {
  ranking_definition_sha256: string;
  factor_set_id: string;
  factor_set_version: string;
  dataset_id: string;
  dataset_version: string;
  manifest_sha256: string;
  factor_dataset_id: string;
  factor_dataset_version: string;
  factor_manifest_sha256: string;
  universe_dataset_id: string;
  universe_dataset_version: string;
  universe_manifest_sha256: string;
}

export interface ExactRationalValue {
  numerator: string;
  denominator: string;
}

export interface FactorContributionValue {
  factor_id: string;
  factor_version: string;
  factor_definition_sha256: string;
  raw_value_integer: string;
  normalized_score: ExactRationalValue;
  direction: "HIGHER_IS_BETTER";
  weight_integer: string;
  contribution: ExactRationalValue;
}

export interface RankingEntryValue {
  rank: string;
  market: string;
  short_code: string;
  standard_code: string | null;
  composite_score: ExactRationalValue;
  factor_contributions: FactorContributionValue[];
}

export interface RankingEntryPage {
  items: RankingEntryValue[];
  next_cursor: string | null;
}

export interface FactorHistoryItem {
  snapshot_sha256: string;
  factor_set_id: string;
  factor_set_version: string;
  as_of_date: string;
  published_at: string;
  universe_snapshot_sha256: string;
  bounded_grade: string;
}

export interface FactorDetail extends FactorHistoryItem {
  dataset_id: string;
  dataset_version: string;
  manifest_sha256: string;
}

export interface FactorObservationValue {
  market: "KOSPI" | "KOSDAQ";
  short_code: string;
  factor_id: (typeof FACTOR_IDS)[number];
  factor_version: string;
  source_metric: "MARKET_CAP" | "TRADING_VALUE" | "VOLUME";
  raw_value: string;
  unit: "KRW" | "SHARES";
  factor_definition_sha256: string;
  observation_sha256: string;
}

export interface FactorObservationPage {
  items: FactorObservationValue[];
  next_cursor: string | null;
}

export interface SignedExactRationalValue {
  numerator: string;
  denominator: string;
}

export interface SectorHistoryItem {
  snapshot_sha256: string;
  ranking_snapshot_sha256: string;
  definition_id: string;
  definition_version: string;
  as_of_date: string;
  published_at: string;
  result_grade: "BOUNDED_SECTOR_REGIME_RESEARCH";
}

export interface SectorBreadthSummaryValue {
  advancing_count: string;
  unchanged_count: string;
  declining_count: string;
  net_breadth: SignedExactRationalValue;
  positive_threshold: ExactRationalValue;
  negative_threshold: SignedExactRationalValue;
  regime_classification: "POSITIVE_BREADTH" | "MIXED_BREADTH" | "NEGATIVE_BREADTH";
}

export interface SectorDetail {
  sector_regime_snapshot_sha256: string;
  ranking_snapshot_sha256: string;
  definition_id: string;
  definition_version: string;
  definition_sha256: string;
  as_of_date: string;
  published_at: string;
  result_grade: "BOUNDED_SECTOR_REGIME_RESEARCH";
  dataset_id: string;
  dataset_version: string;
  manifest_sha256: string;
  breadth: SectorBreadthSummaryValue;
}

export interface SectorAssignmentValue {
  market: "KOSPI" | "KOSDAQ";
  short_code: string;
  standard_code: string;
  source_sector_label: string;
  ranking_entry_sha256: string;
}

export interface SectorAssignmentPage {
  items: SectorAssignmentValue[];
  next_cursor: string | null;
}

export interface SectorExposureValue {
  source_sector_label: string;
  member_count: string;
  member_share: ExactRationalValue;
  threshold: ExactRationalValue;
  threshold_status: "AT_OR_BELOW_THRESHOLD" | "ABOVE_THRESHOLD";
}

export interface SectorExposurePage {
  items: SectorExposureValue[];
  next_cursor: string | null;
}

export interface ResearchFetchOptions {
  limit?: number;
  cursor?: string;
  market?: string;
  short_code?: string;
  status?: string;
  rank_min?: string;
  rank_max?: string;
  factor_id?: string;
  source_sector_label?: string;
}

export interface HistoryOptions {
  limit?: number;
  universe_id?: string;
  universe_version?: string;
  ranking_id?: string;
  ranking_version?: string;
  factor_set_id?: string;
  factor_set_version?: string;
  universe_sha256?: string;
  definition_id?: string;
  definition_version?: string;
  ranking_snapshot_sha256?: string;
  market?: string;
  as_of_date?: string;
}

export type ResearchFetchResult<T> =
  | { state: "loaded"; data: T }
  | { state: "not_configured" | "unavailable" | "invalid_response" | "not_found" | "request_rejected" }
  | { state: "database_unavailable" };

export type FetchResult<T> =
  | { state: "loaded"; data: T }
  | { state: "not_configured" | "unavailable" | "invalid_response" }
  | { state: "database_unavailable" };

const DOMAINS: PublicationDomain[] = [
  "UNIVERSE",
  "FACTORS",
  "RANKING",
  "SECTOR_REGIME",
  "BACKTEST",
  "PORTFOLIO",
  "TRADING_CORE",
];
const ENVIRONMENTS: Environment[] = ["LOCAL", "DEVELOPMENT", "PAPER", "PRODUCTION"];
const TRADING_MODES: TradingMode[] = ["PAPER", "BACKTEST"];
const PUBLICATION_STATES: PublicationState[] = [
  "AVAILABLE",
  "NO_DATA",
  "RESTRICTED",
  "AMBIGUOUS",
];
const SHA_PATTERN = /^(unknown-local|[0-9a-f]{40})$/;

function record(value: unknown): value is Record<string, unknown> {
  return typeof value === "object" && value !== null;
}

function safeApiRoot(baseUrl: string | undefined): string | null | undefined {
  if (!baseUrl?.trim()) return undefined;
  try {
    const url = new URL(baseUrl);
    if (
      !["http:", "https:"].includes(url.protocol) ||
      url.username || url.password || url.search || url.hash ||
      !["localhost", "127.0.0.1", "[::1]"].includes(url.hostname)
    ) return null;
    return baseUrl.replace(/\/+$/, "");
  } catch {
    return null;
  }
}

async function requestJson(
  root: string,
  path: string,
  fetcher: typeof fetch,
): Promise<{ response: Response; body: unknown } | null> {
  try {
    const response = await fetcher(`${root}${path}`, {
      cache: "no-store",
      redirect: "error",
      signal: AbortSignal.timeout(3000),
    });
    let body: unknown;
    try {
      body = await response.json();
    } catch {
      return { response, body: null };
    }
    return { response, body };
  } catch {
    return null;
  }
}

function isRecord(value: unknown): value is Record<string, unknown> {
  return typeof value === "object" && value !== null;
}

const EXACT_DECIMAL = /^(0|[1-9][0-9]*)$/;
const POSITIVE_DECIMAL = /^[1-9][0-9]*$/;
const SIGNED_DECIMAL = /^(0|[1-9][0-9]*|-[1-9][0-9]*)$/;
const RESEARCH_SHA = /^[0-9a-f]{64}$/;
const UNIVERSE_STATUSES = ["INCLUDED", "EXCLUDED"] as const;
const UNIVERSE_REASONS = [
  "INCLUDED_BOUNDED_RESEARCH_ELIGIBLE",
  "LISTING_AFTER_AS_OF",
  "MARKET_NOT_ALLOWED",
  "MISSING_MASTER_EVIDENCE",
  "MISSING_DAILY_EVIDENCE",
  "DAILY_MASTER_PAIRING_MISMATCH",
  "NO_TRADE_OR_SUSPENSION_CANDIDATE",
  "SECURITY_TYPE_NOT_ALLOWED",
  "BELOW_MIN_MARKET_CAP",
  "BELOW_MIN_TRADING_VALUE",
  "BELOW_MIN_VOLUME",
  "UNSUPPORTED_SOURCE_STATE",
] as const;
const FACTOR_IDS = [
  "SIZE_MARKET_CAP_RAW",
  "LIQUIDITY_TRADING_VALUE_RAW",
  "ACTIVITY_VOLUME_RAW",
] as const;
const FACTOR_SOURCE_CONTRACT = {
  SIZE_MARKET_CAP_RAW: { source_metric: "MARKET_CAP", unit: "KRW" },
  LIQUIDITY_TRADING_VALUE_RAW: { source_metric: "TRADING_VALUE", unit: "KRW" },
  ACTIVITY_VOLUME_RAW: { source_metric: "VOLUME", unit: "SHARES" },
} as const;

function isText(value: unknown): value is string {
  return typeof value === "string" && value.length > 0;
}

function isDate(value: unknown): value is string {
  return typeof value === "string" && /^\d{4}-\d{2}-\d{2}$/.test(value);
}

function isTimestamp(value: unknown): value is string {
  return typeof value === "string" && Number.isFinite(Date.parse(value));
}

function parseRational(value: unknown): ExactRationalValue | null {
  if (!isRecord(value)) return null;
  if (
    typeof value.numerator !== "string" || !EXACT_DECIMAL.test(value.numerator) ||
    typeof value.denominator !== "string" || !POSITIVE_DECIMAL.test(value.denominator)
  ) return null;
  return { numerator: value.numerator, denominator: value.denominator };
}

function bigintGcd(left: bigint, right: bigint): bigint {
  let a = left < BigInt(0) ? -left : left;
  let b = right < BigInt(0) ? -right : right;
  while (b !== BigInt(0)) [a, b] = [b, a % b];
  return a;
}

function parseSignedRational(value: unknown): SignedExactRationalValue | null {
  if (!isRecord(value)) return null;
  if (
    typeof value.numerator !== "string" || !SIGNED_DECIMAL.test(value.numerator) ||
    typeof value.denominator !== "string" || !POSITIVE_DECIMAL.test(value.denominator)
  ) return null;
  if (bigintGcd(BigInt(value.numerator), BigInt(value.denominator)) !== BigInt(1)) return null;
  return { numerator: value.numerator, denominator: value.denominator };
}

function rationalWithinUnitInterval(value: ExactRationalValue, positive: boolean): boolean {
  const numerator = BigInt(value.numerator);
  const denominator = BigInt(value.denominator);
  return (positive ? numerator > BigInt(0) : numerator >= BigInt(0)) && numerator <= denominator;
}

function parseUniverseHistoryItem(value: unknown): UniverseHistoryItem | null {
  if (
    !isRecord(value) ||
    typeof value.snapshot_sha256 !== "string" || !RESEARCH_SHA.test(value.snapshot_sha256) ||
    !isText(value.universe_id) || !isText(value.universe_version) || !isDate(value.as_of_date) ||
    !isTimestamp(value.published_at) || !Array.isArray(value.market_scope) ||
    !value.market_scope.every(isText) || !isText(value.bounded_grade) ||
    typeof value.included_count !== "string" || !EXACT_DECIMAL.test(value.included_count) ||
    typeof value.excluded_count !== "string" || !EXACT_DECIMAL.test(value.excluded_count)
  ) return null;
  return {
    snapshot_sha256: value.snapshot_sha256,
    universe_id: value.universe_id,
    universe_version: value.universe_version,
    as_of_date: value.as_of_date,
    published_at: value.published_at,
    market_scope: [...value.market_scope],
    bounded_grade: value.bounded_grade,
    included_count: value.included_count,
    excluded_count: value.excluded_count,
  };
}

function parseUniverseHistory(value: unknown): { items: UniverseHistoryItem[] } | null {
  if (!isRecord(value) || !Array.isArray(value.items) || value.items.length > 50) return null;
  const items = value.items.map(parseUniverseHistoryItem);
  return items.some((item) => item === null) ? null : { items: items as UniverseHistoryItem[] };
}

function parseUniverseDetail(value: unknown): UniverseDetail | null {
  const item = parseUniverseHistoryItem(value);
  if (
    !item || !isRecord(value) || !isText(value.source_dataset_id) ||
    !isText(value.source_dataset_version) || typeof value.source_manifest_sha256 !== "string" ||
    !RESEARCH_SHA.test(value.source_manifest_sha256)
  ) return null;
  return {
    ...item,
    source_dataset_id: value.source_dataset_id,
    source_dataset_version: value.source_dataset_version,
    source_manifest_sha256: value.source_manifest_sha256,
  };
}

function parseUniverseMembershipPage(value: unknown): UniverseMembershipPage | null {
  if (!isRecord(value) || !Array.isArray(value.items) || value.items.length > 100) return null;
  const items: UniverseMembership[] = [];
  for (const row of value.items) {
    if (
      !isRecord(row) || !isText(row.market) || !isText(row.short_code) ||
      !(row.standard_code === null || isText(row.standard_code)) ||
      typeof row.status !== "string" || !UNIVERSE_STATUSES.includes(row.status as typeof UNIVERSE_STATUSES[number]) ||
      !Array.isArray(row.reason_codes) || row.reason_codes.length < 1 ||
      !row.reason_codes.every((reason) =>
        typeof reason === "string" && UNIVERSE_REASONS.includes(reason as typeof UNIVERSE_REASONS[number])
      )
    ) return null;
    items.push({
      market: row.market,
      short_code: row.short_code,
      standard_code: row.standard_code,
      status: row.status as UniverseMembership["status"],
      reason_codes: [...row.reason_codes] as string[],
    });
  }
  if (!(value.next_cursor === null || isText(value.next_cursor))) return null;
  return { items, next_cursor: value.next_cursor };
}

function parseRankingHistoryItem(value: unknown): RankingHistoryItem | null {
  if (
    !isRecord(value) ||
    typeof value.snapshot_sha256 !== "string" || !RESEARCH_SHA.test(value.snapshot_sha256) ||
    !isText(value.ranking_id) || !isText(value.ranking_version) || !isDate(value.as_of_date) ||
    !isTimestamp(value.published_at) || typeof value.universe_snapshot_sha256 !== "string" ||
    !RESEARCH_SHA.test(value.universe_snapshot_sha256) || typeof value.factor_snapshot_sha256 !== "string" ||
    !RESEARCH_SHA.test(value.factor_snapshot_sha256) || !isText(value.bounded_grade)
  ) return null;
  return {
    snapshot_sha256: value.snapshot_sha256,
    ranking_id: value.ranking_id,
    ranking_version: value.ranking_version,
    as_of_date: value.as_of_date,
    published_at: value.published_at,
    universe_snapshot_sha256: value.universe_snapshot_sha256,
    factor_snapshot_sha256: value.factor_snapshot_sha256,
    bounded_grade: value.bounded_grade,
  };
}

function parseRankingHistory(value: unknown): { items: RankingHistoryItem[] } | null {
  if (!isRecord(value) || !Array.isArray(value.items) || value.items.length > 50) return null;
  const items = value.items.map(parseRankingHistoryItem);
  return items.some((item) => item === null) ? null : { items: items as RankingHistoryItem[] };
}

function parseRankingDetail(value: unknown): RankingDetail | null {
  const item = parseRankingHistoryItem(value);
  if (
    !item || !isRecord(value) || !isText(value.ranking_definition_sha256) ||
    !RESEARCH_SHA.test(value.ranking_definition_sha256) || !isText(value.factor_set_id) ||
    !isText(value.factor_set_version) || !isText(value.dataset_id) || !isText(value.dataset_version) ||
    !isText(value.manifest_sha256) || !RESEARCH_SHA.test(value.manifest_sha256) ||
    !isText(value.factor_dataset_id) || !isText(value.factor_dataset_version) ||
    !isText(value.factor_manifest_sha256) || !RESEARCH_SHA.test(value.factor_manifest_sha256) ||
    !isText(value.universe_dataset_id) || !isText(value.universe_dataset_version) ||
    !isText(value.universe_manifest_sha256) || !RESEARCH_SHA.test(value.universe_manifest_sha256)
  ) return null;
  return {
    ...item,
    ranking_definition_sha256: value.ranking_definition_sha256,
    factor_set_id: value.factor_set_id,
    factor_set_version: value.factor_set_version,
    dataset_id: value.dataset_id,
    dataset_version: value.dataset_version,
    manifest_sha256: value.manifest_sha256,
    factor_dataset_id: value.factor_dataset_id,
    factor_dataset_version: value.factor_dataset_version,
    factor_manifest_sha256: value.factor_manifest_sha256,
    universe_dataset_id: value.universe_dataset_id,
    universe_dataset_version: value.universe_dataset_version,
    universe_manifest_sha256: value.universe_manifest_sha256,
  };
}

function parseRankingEntryPage(value: unknown): RankingEntryPage | null {
  if (!isRecord(value) || !Array.isArray(value.items) || value.items.length > 100) return null;
  const items: RankingEntryValue[] = [];
  for (const row of value.items) {
    const composite = isRecord(row) ? parseRational(row.composite_score) : null;
    if (
      !isRecord(row) || typeof row.rank !== "string" || !POSITIVE_DECIMAL.test(row.rank) ||
      !isText(row.market) || !isText(row.short_code) ||
      !(row.standard_code === null || isText(row.standard_code)) || !composite ||
      !Array.isArray(row.factor_contributions) || row.factor_contributions.length !== FACTOR_IDS.length
    ) return null;
    const contributions: FactorContributionValue[] = [];
    for (const contribution of row.factor_contributions) {
      const normalized = isRecord(contribution) ? parseRational(contribution.normalized_score) : null;
      const exactContribution = isRecord(contribution) ? parseRational(contribution.contribution) : null;
      if (
        !isRecord(contribution) || typeof contribution.factor_id !== "string" ||
        !FACTOR_IDS.includes(contribution.factor_id as typeof FACTOR_IDS[number]) ||
        !isText(contribution.factor_version) || !isText(contribution.factor_definition_sha256) ||
        !RESEARCH_SHA.test(contribution.factor_definition_sha256) ||
        typeof contribution.raw_value_integer !== "string" || !EXACT_DECIMAL.test(contribution.raw_value_integer) ||
        !normalized || contribution.direction !== "HIGHER_IS_BETTER" ||
        typeof contribution.weight_integer !== "string" || !POSITIVE_DECIMAL.test(contribution.weight_integer) ||
        !exactContribution
      ) return null;
      contributions.push({
        factor_id: contribution.factor_id,
        factor_version: contribution.factor_version,
        factor_definition_sha256: contribution.factor_definition_sha256,
        raw_value_integer: contribution.raw_value_integer,
        normalized_score: normalized,
        direction: "HIGHER_IS_BETTER",
        weight_integer: contribution.weight_integer,
        contribution: exactContribution,
      });
    }
    if (new Set(contributions.map((item) => item.factor_id)).size !== FACTOR_IDS.length) return null;
    items.push({
      rank: row.rank,
      market: row.market,
      short_code: row.short_code,
      standard_code: row.standard_code,
      composite_score: composite,
      factor_contributions: contributions,
    });
  }
  if (!(value.next_cursor === null || isText(value.next_cursor))) return null;
  return { items, next_cursor: value.next_cursor };
}

function parseFactorHistoryItem(value: unknown): FactorHistoryItem | null {
  if (
    !isRecord(value) || typeof value.snapshot_sha256 !== "string" ||
    !RESEARCH_SHA.test(value.snapshot_sha256) || !isText(value.factor_set_id) ||
    !isText(value.factor_set_version) || !isDate(value.as_of_date) ||
    !isTimestamp(value.published_at) || typeof value.universe_snapshot_sha256 !== "string" ||
    !RESEARCH_SHA.test(value.universe_snapshot_sha256) || !isText(value.bounded_grade)
  ) return null;
  return {
    snapshot_sha256: value.snapshot_sha256,
    factor_set_id: value.factor_set_id,
    factor_set_version: value.factor_set_version,
    as_of_date: value.as_of_date,
    published_at: value.published_at,
    universe_snapshot_sha256: value.universe_snapshot_sha256,
    bounded_grade: value.bounded_grade,
  };
}

function parseFactorHistory(value: unknown): { items: FactorHistoryItem[] } | null {
  if (!isRecord(value) || !Array.isArray(value.items) || value.items.length > 50) return null;
  const items = value.items.map(parseFactorHistoryItem);
  return items.some((item) => item === null) ? null : { items: items as FactorHistoryItem[] };
}

function parseFactorDetail(value: unknown): FactorDetail | null {
  const item = parseFactorHistoryItem(value);
  if (
    !item || !isRecord(value) || !isText(value.dataset_id) || !isText(value.dataset_version) ||
    typeof value.manifest_sha256 !== "string" || !RESEARCH_SHA.test(value.manifest_sha256)
  ) return null;
  return {
    ...item,
    dataset_id: value.dataset_id,
    dataset_version: value.dataset_version,
    manifest_sha256: value.manifest_sha256,
  };
}

function parseFactorObservationPage(value: unknown): FactorObservationPage | null {
  if (!isRecord(value) || !Array.isArray(value.items) || value.items.length > 100) return null;
  const items: FactorObservationValue[] = [];
  for (const row of value.items) {
    if (
      !isRecord(row) || (row.market !== "KOSPI" && row.market !== "KOSDAQ") ||
      !isText(row.short_code) || typeof row.factor_id !== "string" ||
      !FACTOR_IDS.includes(row.factor_id as (typeof FACTOR_IDS)[number]) ||
      row.factor_version !== "v1" || !isText(row.source_metric) ||
      typeof row.raw_value !== "string" || !EXACT_DECIMAL.test(row.raw_value) ||
      typeof row.unit !== "string" || typeof row.factor_definition_sha256 !== "string" ||
      !RESEARCH_SHA.test(row.factor_definition_sha256) || typeof row.observation_sha256 !== "string" ||
      !RESEARCH_SHA.test(row.observation_sha256)
    ) return null;
    const expected = FACTOR_SOURCE_CONTRACT[row.factor_id as (typeof FACTOR_IDS)[number]];
    if (row.source_metric !== expected.source_metric || row.unit !== expected.unit) return null;
    items.push({
      market: row.market,
      short_code: row.short_code,
      factor_id: row.factor_id as (typeof FACTOR_IDS)[number],
      factor_version: row.factor_version,
      source_metric: expected.source_metric,
      raw_value: row.raw_value,
      unit: expected.unit,
      factor_definition_sha256: row.factor_definition_sha256,
      observation_sha256: row.observation_sha256,
    });
  }
  if (!(value.next_cursor === null || isText(value.next_cursor))) return null;
  return { items, next_cursor: value.next_cursor };
}

function signedWithinUnitInterval(value: SignedExactRationalValue): boolean {
  const numerator = BigInt(value.numerator);
  const denominator = BigInt(value.denominator);
  return numerator >= -denominator && numerator <= denominator;
}

function parseSectorHistoryItem(value: unknown): SectorHistoryItem | null {
  if (
    !isRecord(value) || typeof value.snapshot_sha256 !== "string" ||
    !RESEARCH_SHA.test(value.snapshot_sha256) || typeof value.ranking_snapshot_sha256 !== "string" ||
    !RESEARCH_SHA.test(value.ranking_snapshot_sha256) || !isText(value.definition_id) ||
    !isText(value.definition_version) || !isDate(value.as_of_date) ||
    !isTimestamp(value.published_at) || value.result_grade !== "BOUNDED_SECTOR_REGIME_RESEARCH"
  ) return null;
  return {
    snapshot_sha256: value.snapshot_sha256,
    ranking_snapshot_sha256: value.ranking_snapshot_sha256,
    definition_id: value.definition_id,
    definition_version: value.definition_version,
    as_of_date: value.as_of_date,
    published_at: value.published_at,
    result_grade: "BOUNDED_SECTOR_REGIME_RESEARCH",
  };
}

function parseSectorHistory(value: unknown): { items: SectorHistoryItem[] } | null {
  if (!isRecord(value) || !Array.isArray(value.items) || value.items.length > 50) return null;
  const items = value.items.map(parseSectorHistoryItem);
  return items.some((item) => item === null) ? null : { items: items as SectorHistoryItem[] };
}

function parseSectorBreadth(value: unknown): SectorBreadthSummaryValue | null {
  if (!isRecord(value)) return null;
  const net = parseSignedRational(value.net_breadth);
  const positive = parseRational(value.positive_threshold);
  const negative = parseSignedRational(value.negative_threshold);
  const classification = value.regime_classification;
  if (
    typeof value.advancing_count !== "string" || !EXACT_DECIMAL.test(value.advancing_count) ||
    typeof value.unchanged_count !== "string" || !EXACT_DECIMAL.test(value.unchanged_count) ||
    typeof value.declining_count !== "string" || !EXACT_DECIMAL.test(value.declining_count) ||
    !net || !signedWithinUnitInterval(net) || !positive ||
    !rationalWithinUnitInterval(positive, false) || !negative || !signedWithinUnitInterval(negative) ||
    BigInt(negative.numerator) >= BigInt(0) ||
    (classification !== "POSITIVE_BREADTH" && classification !== "MIXED_BREADTH" &&
      classification !== "NEGATIVE_BREADTH")
  ) return null;
  return {
    advancing_count: value.advancing_count,
    unchanged_count: value.unchanged_count,
    declining_count: value.declining_count,
    net_breadth: net,
    positive_threshold: positive,
    negative_threshold: negative,
    regime_classification: classification,
  };
}

function parseSectorDetail(value: unknown): SectorDetail | null {
  const breadth = isRecord(value) ? parseSectorBreadth(value.breadth) : null;
  if (
    !isRecord(value) || typeof value.sector_regime_snapshot_sha256 !== "string" ||
    !RESEARCH_SHA.test(value.sector_regime_snapshot_sha256) ||
    typeof value.ranking_snapshot_sha256 !== "string" || !RESEARCH_SHA.test(value.ranking_snapshot_sha256) ||
    !isText(value.definition_id) || !isText(value.definition_version) ||
    typeof value.definition_sha256 !== "string" || !RESEARCH_SHA.test(value.definition_sha256) ||
    !isDate(value.as_of_date) || !isTimestamp(value.published_at) ||
    value.result_grade !== "BOUNDED_SECTOR_REGIME_RESEARCH" || !isText(value.dataset_id) ||
    !isText(value.dataset_version) || typeof value.manifest_sha256 !== "string" ||
    !RESEARCH_SHA.test(value.manifest_sha256) || !breadth
  ) return null;
  return {
    sector_regime_snapshot_sha256: value.sector_regime_snapshot_sha256,
    ranking_snapshot_sha256: value.ranking_snapshot_sha256,
    definition_id: value.definition_id,
    definition_version: value.definition_version,
    definition_sha256: value.definition_sha256,
    as_of_date: value.as_of_date,
    published_at: value.published_at,
    result_grade: "BOUNDED_SECTOR_REGIME_RESEARCH",
    dataset_id: value.dataset_id,
    dataset_version: value.dataset_version,
    manifest_sha256: value.manifest_sha256,
    breadth,
  };
}

function parseSectorAssignmentPage(value: unknown): SectorAssignmentPage | null {
  if (!isRecord(value) || !Array.isArray(value.items) || value.items.length > 100) return null;
  const items: SectorAssignmentValue[] = [];
  for (const row of value.items) {
    if (
      !isRecord(row) || (row.market !== "KOSPI" && row.market !== "KOSDAQ") ||
      !isText(row.short_code) || !isText(row.standard_code) || !isText(row.source_sector_label) ||
      typeof row.ranking_entry_sha256 !== "string" || !RESEARCH_SHA.test(row.ranking_entry_sha256)
    ) return null;
    items.push({
      market: row.market,
      short_code: row.short_code,
      standard_code: row.standard_code,
      source_sector_label: row.source_sector_label,
      ranking_entry_sha256: row.ranking_entry_sha256,
    });
  }
  if (!(value.next_cursor === null || isText(value.next_cursor))) return null;
  return { items, next_cursor: value.next_cursor };
}

function parseSectorExposurePage(value: unknown): SectorExposurePage | null {
  if (!isRecord(value) || !Array.isArray(value.items) || value.items.length > 100) return null;
  const items: SectorExposureValue[] = [];
  for (const row of value.items) {
    const share = isRecord(row) ? parseRational(row.member_share) : null;
    const threshold = isRecord(row) ? parseRational(row.threshold) : null;
    if (
      !isRecord(row) || !isText(row.source_sector_label) ||
      typeof row.member_count !== "string" || !POSITIVE_DECIMAL.test(row.member_count) ||
      !share || !rationalWithinUnitInterval(share, true) || !threshold ||
      !rationalWithinUnitInterval(threshold, false) ||
      (row.threshold_status !== "AT_OR_BELOW_THRESHOLD" && row.threshold_status !== "ABOVE_THRESHOLD")
    ) return null;
    const aboveThreshold =
      BigInt(share.numerator) * BigInt(threshold.denominator) >
      BigInt(threshold.numerator) * BigInt(share.denominator);
    if (aboveThreshold !== (row.threshold_status === "ABOVE_THRESHOLD")) return null;
    items.push({
      source_sector_label: row.source_sector_label,
      member_count: row.member_count,
      member_share: share,
      threshold,
      threshold_status: row.threshold_status,
    });
  }
  if (!(value.next_cursor === null || isText(value.next_cursor))) return null;
  return { items, next_cursor: value.next_cursor };
}

function buildQuery(values: HistoryOptions | ResearchFetchOptions): string {
  const query = new URLSearchParams();
  for (const [key, value] of Object.entries(values)) {
    if (value !== undefined && value !== "") query.set(key, String(value));
  }
  const serialized = query.toString();
  return serialized ? `?${serialized}` : "";
}

async function requestResearch<T>(
  baseUrl: string | undefined,
  path: string,
  parser: (value: unknown) => T | null,
  fetcher: typeof fetch,
): Promise<ResearchFetchResult<T>> {
  const root = safeApiRoot(baseUrl);
  if (root === undefined) return { state: "not_configured" };
  if (root === null) return { state: "invalid_response" };
  const result = await requestJson(root, path, fetcher);
  if (!result) return { state: "unavailable" };
  if (result.response.status === 404) return { state: "not_found" };
  if (result.response.status === 422) return { state: "request_rejected" };
  if (result.response.status === 503) {
    const code = isRecord(result.body) && isRecord(result.body.error) ? result.body.error.code : null;
    return code === "DATABASE_UNAVAILABLE" || code === "DATABASE_NOT_CONFIGURED"
      ? { state: "database_unavailable" }
      : { state: "unavailable" };
  }
  if (!result.response.ok) return { state: "unavailable" };
  const data = parser(result.body);
  return data === null ? { state: "invalid_response" } : { state: "loaded", data };
}

export function fetchUniverseHistory(
  baseUrl: string | undefined,
  options: HistoryOptions = {},
  fetcher: typeof fetch = fetch,
): Promise<ResearchFetchResult<{ items: UniverseHistoryItem[] }>> {
  return requestResearch(
    baseUrl,
    `/api/v1/research/universes${buildQuery(options)}`,
    parseUniverseHistory,
    fetcher,
  );
}

export function fetchUniverseDetail(
  baseUrl: string | undefined,
  sha: string,
  fetcher: typeof fetch = fetch,
): Promise<ResearchFetchResult<UniverseDetail>> {
  return requestResearch(baseUrl, `/api/v1/research/universes/${encodeURIComponent(sha)}`, parseUniverseDetail, fetcher);
}

export function fetchUniverseMemberships(
  baseUrl: string | undefined,
  sha: string,
  options: ResearchFetchOptions = {},
  fetcher: typeof fetch = fetch,
): Promise<ResearchFetchResult<UniverseMembershipPage>> {
  return requestResearch(
    baseUrl,
    `/api/v1/research/universes/${encodeURIComponent(sha)}/memberships${buildQuery(options)}`,
    parseUniverseMembershipPage,
    fetcher,
  );
}

export function fetchRankingHistory(
  baseUrl: string | undefined,
  options: HistoryOptions = {},
  fetcher: typeof fetch = fetch,
): Promise<ResearchFetchResult<{ items: RankingHistoryItem[] }>> {
  return requestResearch(
    baseUrl,
    `/api/v1/research/ranking-snapshots${buildQuery(options)}`,
    parseRankingHistory,
    fetcher,
  );
}

export function fetchRankingDetail(
  baseUrl: string | undefined,
  sha: string,
  fetcher: typeof fetch = fetch,
): Promise<ResearchFetchResult<RankingDetail>> {
  return requestResearch(
    baseUrl,
    `/api/v1/research/ranking-snapshots/${encodeURIComponent(sha)}`,
    parseRankingDetail,
    fetcher,
  );
}

export function fetchRankingEntries(
  baseUrl: string | undefined,
  sha: string,
  options: ResearchFetchOptions = {},
  fetcher: typeof fetch = fetch,
): Promise<ResearchFetchResult<RankingEntryPage>> {
  return requestResearch(
    baseUrl,
    `/api/v1/research/ranking-snapshots/${encodeURIComponent(sha)}/entries${buildQuery(options)}`,
    parseRankingEntryPage,
    fetcher,
  );
}

export function fetchFactorHistory(
  baseUrl: string | undefined,
  options: HistoryOptions = {},
  fetcher: typeof fetch = fetch,
): Promise<ResearchFetchResult<{ items: FactorHistoryItem[] }>> {
  return requestResearch(
    baseUrl,
    `/api/v1/research/factor-snapshots${buildQuery(options)}`,
    parseFactorHistory,
    fetcher,
  );
}

export function fetchFactorDetail(
  baseUrl: string | undefined,
  sha: string,
  fetcher: typeof fetch = fetch,
): Promise<ResearchFetchResult<FactorDetail>> {
  return requestResearch(
    baseUrl,
    `/api/v1/research/factor-snapshots/${encodeURIComponent(sha)}`,
    parseFactorDetail,
    fetcher,
  );
}

export function fetchFactorObservations(
  baseUrl: string | undefined,
  sha: string,
  options: ResearchFetchOptions = {},
  fetcher: typeof fetch = fetch,
): Promise<ResearchFetchResult<FactorObservationPage>> {
  return requestResearch(
    baseUrl,
    `/api/v1/research/factor-snapshots/${encodeURIComponent(sha)}/observations${buildQuery(options)}`,
    parseFactorObservationPage,
    fetcher,
  );
}

export function fetchSectorRegimeHistory(
  baseUrl: string | undefined,
  options: HistoryOptions = {},
  fetcher: typeof fetch = fetch,
): Promise<ResearchFetchResult<{ items: SectorHistoryItem[] }>> {
  return requestResearch(
    baseUrl,
    `/api/v1/research/sector-regime-snapshots${buildQuery(options)}`,
    parseSectorHistory,
    fetcher,
  );
}

export function fetchSectorRegimeDetail(
  baseUrl: string | undefined,
  sha: string,
  fetcher: typeof fetch = fetch,
): Promise<ResearchFetchResult<SectorDetail>> {
  return requestResearch(
    baseUrl,
    `/api/v1/research/sector-regime-snapshots/${encodeURIComponent(sha)}`,
    parseSectorDetail,
    fetcher,
  );
}

export function fetchSectorRegimeAssignments(
  baseUrl: string | undefined,
  sha: string,
  options: ResearchFetchOptions = {},
  fetcher: typeof fetch = fetch,
): Promise<ResearchFetchResult<SectorAssignmentPage>> {
  return requestResearch(
    baseUrl,
    `/api/v1/research/sector-regime-snapshots/${encodeURIComponent(sha)}/assignments${buildQuery(options)}`,
    parseSectorAssignmentPage,
    fetcher,
  );
}

export function fetchSectorRegimeExposures(
  baseUrl: string | undefined,
  sha: string,
  options: ResearchFetchOptions = {},
  fetcher: typeof fetch = fetch,
): Promise<ResearchFetchResult<SectorExposurePage>> {
  return requestResearch(
    baseUrl,
    `/api/v1/research/sector-regime-snapshots/${encodeURIComponent(sha)}/exposures${buildQuery(options)}`,
    parseSectorExposurePage,
    fetcher,
  );
}

function isReadiness(value: unknown): value is Readiness {
  return (
    record(value) &&
    value.pit_dataset_ready === "NO" &&
    value.backtest_grade_ready === "NO" &&
    value.paper_ready === "NO" &&
    value.live_ready === "NO" &&
    value.real_kis_connectivity_verified === "NO"
  );
}

function parseSystemStatus(value: unknown): SystemStatus | null {
  if (
    !record(value) ||
    value.application_name !== "richman-api" ||
    typeof value.application_version !== "string" ||
    typeof value.git_sha !== "string" || !SHA_PATTERN.test(value.git_sha) ||
    typeof value.environment !== "string" || !ENVIRONMENTS.includes(value.environment as Environment) ||
    typeof value.trading_mode !== "string" || !TRADING_MODES.includes(value.trading_mode as TradingMode) ||
    typeof value.database_status !== "string" ||
    !["connected", "not_configured", "unavailable"].includes(value.database_status) ||
    !isReadiness(value.readiness)
  ) return null;

  return {
    application_name: "richman-api",
    application_version: value.application_version,
    git_sha: value.git_sha,
    environment: value.environment as Environment,
    trading_mode: value.trading_mode as TradingMode,
    database_status: value.database_status as DatabaseStatus,
    readiness: {
      pit_dataset_ready: "NO",
      backtest_grade_ready: "NO",
      paper_ready: "NO",
      live_ready: "NO",
      real_kis_connectivity_verified: "NO",
    },
  };
}

function parsePublication(value: unknown): PublicationMetadata | null {
  if (
    !record(value) ||
    typeof value.domain !== "string" || !DOMAINS.includes(value.domain as PublicationDomain) ||
    typeof value.status !== "string" || !PUBLICATION_STATES.includes(value.status as PublicationState)
  ) return null;

  const optionalString = (key: string): string | null =>
    value[key] === null || value[key] === undefined
      ? null
      : typeof value[key] === "string" ? value[key] : "INVALID";
  const asOfDate = optionalString("as_of_date");
  const publishedAt = optionalString("published_at");
  const recordedAt = optionalString("recorded_at");
  const exactSha = optionalString("exact_sha256");
  const resultGrade = optionalString("result_grade");
  const logicalId = optionalString("logical_id");
  const logicalVersion = optionalString("logical_version");
  if ([asOfDate, publishedAt, recordedAt, exactSha, resultGrade, logicalId, logicalVersion].includes("INVALID")) {
    return null;
  }
  if (exactSha !== null && !/^[0-9a-f]{64}$/.test(exactSha)) return null;
  const status = value.status as PublicationState;
  const hasMetadata = [asOfDate, publishedAt, recordedAt, exactSha, resultGrade, logicalId, logicalVersion]
    .some((item) => item !== null);
  if ((status === "AVAILABLE" && exactSha === null) || (status !== "AVAILABLE" && hasMetadata)) {
    return null;
  }

  return {
    domain: value.domain as PublicationDomain,
    status,
    as_of_date: asOfDate,
    published_at: publishedAt,
    recorded_at: recordedAt,
    exact_sha256: exactSha,
    result_grade: resultGrade,
    logical_id: logicalId,
    logical_version: logicalVersion,
  };
}

export async function fetchSystemStatus(
  baseUrl: string | undefined,
  fetcher: typeof fetch = fetch,
): Promise<FetchResult<SystemStatus>> {
  const root = safeApiRoot(baseUrl);
  if (root === undefined) return { state: "not_configured" };
  if (root === null) return { state: "invalid_response" };
  const result = await requestJson(root, "/api/v1/system/status", fetcher);
  if (!result) return { state: "unavailable" };
  if (![200, 503].includes(result.response.status)) {
    return result.response.status >= 500 ? { state: "unavailable" } : { state: "invalid_response" };
  }
  const data = parseSystemStatus(result.body);
  if (!data) return { state: "invalid_response" };
  if (result.response.status === 200 && data.database_status !== "connected") {
    return { state: "invalid_response" };
  }
  if (result.response.status === 503 && data.database_status === "connected") {
    return { state: "invalid_response" };
  }
  return { state: "loaded", data };
}

export async function fetchDashboardSummary(
  baseUrl: string | undefined,
  fetcher: typeof fetch = fetch,
): Promise<FetchResult<DashboardSummary>> {
  const root = safeApiRoot(baseUrl);
  if (root === undefined) return { state: "not_configured" };
  if (root === null) return { state: "invalid_response" };
  const result = await requestJson(root, "/api/v1/dashboard/summary", fetcher);
  if (!result) return { state: "unavailable" };
  if (result.response.status === 503) {
    const code = record(result.body) && record(result.body.error) ? result.body.error.code : null;
    return code === "DATABASE_UNAVAILABLE" || code === "DATABASE_NOT_CONFIGURED"
      ? { state: "database_unavailable" }
      : { state: "unavailable" };
  }
  if (!result.response.ok || !record(result.body) || !Array.isArray(result.body.publications)) {
    return result.response.ok ? { state: "invalid_response" } : { state: "unavailable" };
  }
  const publications = result.body.publications.map(parsePublication);
  if (
    publications.length !== DOMAINS.length ||
    publications.some((item) => item === null) ||
    publications.map((item) => item?.domain).join(",") !== DOMAINS.join(",")
  ) return { state: "invalid_response" };
  return { state: "loaded", data: { publications: publications as PublicationMetadata[] } };
}
