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
