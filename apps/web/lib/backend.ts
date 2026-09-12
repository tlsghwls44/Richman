export interface BackendIdentity {
  application_name: "richman-api";
  application_version: string;
  git_sha: string;
  environment: string;
  trading_mode: "PAPER" | "BACKTEST";
  trading_enabled: false;
  live_trading_enabled: false;
}

export type BackendStatus =
  | { status: "not_configured" | "unavailable" | "invalid_response" }
  | { status: "ready" | "not_ready"; identity: BackendIdentity; database: string };

function record(value: unknown): value is Record<string, unknown> {
  return typeof value === "object" && value !== null;
}

function isIdentity(value: unknown): value is BackendIdentity {
  return (
    record(value) &&
    value.application_name === "richman-api" &&
    typeof value.application_version === "string" &&
    typeof value.git_sha === "string" &&
    /^(unknown-local|[0-9a-f]{40})$/.test(value.git_sha) &&
    typeof value.environment === "string" &&
    ["LOCAL", "DEVELOPMENT", "PAPER", "PRODUCTION"].includes(value.environment) &&
    ["PAPER", "BACKTEST"].includes(String(value.trading_mode)) &&
    value.trading_enabled === false &&
    value.live_trading_enabled === false
  );
}

export async function fetchBackendStatus(
  baseUrl: string | undefined,
  fetcher: typeof fetch = fetch,
): Promise<BackendStatus> {
  if (!baseUrl?.trim()) return { status: "not_configured" };
  try {
    const url = new URL(baseUrl);
    if (
      !["http:", "https:"].includes(url.protocol) ||
      url.username ||
      url.password ||
      url.search ||
      url.hash ||
      (url.protocol === "http:" && !["localhost", "127.0.0.1", "[::1]"].includes(url.hostname))
    ) return { status: "invalid_response" };
    const root = baseUrl.replace(/\/+$/, "");
    const get = (path: string) =>
      fetcher(root + path, {
        cache: "no-store",
        redirect: "error",
        signal: AbortSignal.timeout(3000),
      });
    const [live, ready, version] = await Promise.all([
      get("/health/live"), get("/health/ready"), get("/version"),
    ]);
    if (!live.ok || !version.ok || ![200, 503].includes(ready.status)) {
      return { status: "unavailable" };
    }
    const liveBody: unknown = await live.json();
    const readyBody: unknown = await ready.json();
    const identity: unknown = await version.json();
    if (
      !record(liveBody) || liveBody.status !== "alive" ||
      !isIdentity(identity) || !record(readyBody)
    ) return { status: "invalid_response" };
    if (ready.status === 200 && readyBody.status === "ready" && readyBody.database === "connected") {
      return { status: "ready", database: "connected", identity };
    }
    if (
      ready.status === 503 && readyBody.status === "not_ready" &&
      ["not_configured", "unavailable"].includes(String(readyBody.database))
    ) return { status: "not_ready", database: String(readyBody.database), identity };
    return { status: "invalid_response" };
  } catch {
    return { status: "unavailable" };
  }
}
