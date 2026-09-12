import { version } from "../package.json";

export type Environment = "LOCAL" | "DEVELOPMENT" | "PAPER" | "PRODUCTION";
export type FoundationMode = "PAPER" | "BACKTEST";

export interface RuntimeIdentity {
  environment: Environment;
  application_version: string;
  git_sha: string;
  trading_mode: FoundationMode;
  live_trading_enabled: false;
}

export function runtimeIdentity(
  env: Record<string, string | undefined> = process.env,
): RuntimeIdentity {
  const environment = (env.APP_ENV ?? "LOCAL").trim().toUpperCase();
  if (!["LOCAL", "DEVELOPMENT", "PAPER", "PRODUCTION"].includes(environment)) {
    throw new Error("Invalid application environment");
  }
  const mode = (env.TRADING_MODE ?? "PAPER").trim().toUpperCase();
  if (mode !== "PAPER" && mode !== "BACKTEST") {
    throw new Error("LIVE mode is unavailable in Phase 1");
  }
  for (const key of ["TRADING_ENABLED", "LIVE_TRADING_ENABLED"]) {
    if ((env[key] ?? "false").trim().toLowerCase() !== "false") {
      throw new Error("Trading enable is unavailable in Phase 1");
    }
  }
  const sha = env.GIT_SHA || env.VERCEL_GIT_COMMIT_SHA || "unknown-local";
  if (sha !== "unknown-local" && !/^[0-9a-f]{40}$/.test(sha)) {
    throw new Error("A complete Git SHA is required");
  }
  if (sha === "unknown-local" && (
    ["PAPER", "PRODUCTION"].includes(environment) || env.CI === "true" || Boolean(env.VERCEL_ENV)
  )) {
    throw new Error("Deployed identity requires a real Git SHA");
  }
  return {
    environment: environment as Environment,
    application_version: version,
    git_sha: sha,
    trading_mode: mode,
    live_trading_enabled: false,
  };
}
