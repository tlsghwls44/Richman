import assert from "node:assert/strict";
import { createServer } from "node:http";
import { spawn } from "node:child_process";
import { createConnection } from "node:net";
import { mkdir } from "node:fs/promises";
import path from "node:path";
import { chromium } from "playwright";

const webRoot = process.cwd();
const screenshotRoot = path.join(webRoot, "output", "playwright", "phase11c");
const gitSha = process.env.GIT_SHA;
assert.match(gitSha ?? "", /^[0-9a-f]{40}$/, "browser acceptance requires the reviewed Git SHA");
await mkdir(screenshotRoot, { recursive: true });

const readiness = {
  pit_dataset_ready: "NO",
  backtest_grade_ready: "NO",
  paper_ready: "NO",
  live_ready: "NO",
  real_kis_connectivity_verified: "NO",
};
const status = {
  application_name: "richman-api",
  application_version: "0.1.0",
  git_sha: "c".repeat(40),
  environment: "DEVELOPMENT",
  trading_mode: "PAPER",
  database_status: "connected",
  readiness,
};
const universeSha = "a".repeat(64);
const rankingSha = "b".repeat(64);
const factorSha = "f".repeat(64);
const sectorSha = "d".repeat(64);
const mixedSectorSha = "e".repeat(64);
const positiveSectorSha = "9".repeat(64);
const backtestSha = "6".repeat(64);
const rankingSecondSha = "8".repeat(64);
const rankingThirdSha = "7".repeat(64);
const largeExactInteger = "9007199254740993123456789";
const domains = [
  "UNIVERSE",
  "FACTORS",
  "RANKING",
  "SECTOR_REGIME",
  "BACKTEST",
  "PORTFOLIO",
  "TRADING_CORE",
];
const summary = {
  publications: domains.map((domain, index) => ({
    domain,
    status: ["AVAILABLE", "AVAILABLE", "AVAILABLE", "AVAILABLE", "AVAILABLE", "AMBIGUOUS", "RESTRICTED"][index],
    as_of_date: [0, 1, 2, 3, 4].includes(index) ? "2026-09-25" : null,
    published_at: [0, 1, 2, 3, 4].includes(index) ? "2026-09-25T08:00:00Z" : null,
    recorded_at: null,
    exact_sha256: [0, 1, 2, 3, 4].includes(index)
      ? [universeSha, factorSha, rankingSha, sectorSha, backtestSha][index]
      : null,
    result_grade: index === 4 ? "BOUNDED_SYNTHETIC_BACKTEST" : [0, 1, 2, 3].includes(index) ? "BOUNDED_RESEARCH" : null,
    logical_id: ["universe.synthetic", "raw-market-observations", "ranking.synthetic", "source-sector-breadth", "backtest.synthetic"][index] ?? null,
    logical_version: [0, 1, 2, 3, 4].includes(index) ? "v1" : null,
  })),
};

const universe = {
  snapshot_sha256: universeSha,
  universe_id: "universe.synthetic",
  universe_version: "v1",
  as_of_date: "2026-09-25",
  published_at: "2026-09-25T08:00:00Z",
  market_scope: ["KOSPI", "KOSDAQ"],
  bounded_grade: "BOUNDED_RESEARCH",
  included_count: "9007199254740993",
  excluded_count: "2",
  source_dataset_id: "dataset.synthetic",
  source_dataset_version: "v1",
  source_manifest_sha256: "d".repeat(64),
};
const ranking = {
  snapshot_sha256: rankingSha,
  ranking_id: "ranking.synthetic",
  ranking_version: "v1",
  as_of_date: "2026-09-25",
  published_at: "2026-09-25T08:00:00Z",
  universe_snapshot_sha256: universeSha,
  factor_snapshot_sha256: factorSha,
  bounded_grade: "BOUNDED_RESEARCH",
  ranking_definition_sha256: "e".repeat(64),
  factor_set_id: "factor-set.v1",
  factor_set_version: "v1",
  dataset_id: "dataset.synthetic",
  dataset_version: "v1",
  manifest_sha256: "d".repeat(64),
  factor_dataset_id: "dataset.synthetic",
  factor_dataset_version: "v1",
  factor_manifest_sha256: "d".repeat(64),
  universe_dataset_id: "dataset.synthetic",
  universe_dataset_version: "v1",
  universe_manifest_sha256: "d".repeat(64),
};
const factor = {
  snapshot_sha256: factorSha,
  factor_set_id: "raw-market-observations",
  factor_set_version: "v1",
  as_of_date: "2026-09-25",
  published_at: "2026-09-25T08:00:00Z",
  universe_snapshot_sha256: universeSha,
  bounded_grade: "BOUNDED_RESEARCH",
  dataset_id: "dataset.synthetic",
  dataset_version: "v1",
  manifest_sha256: "d".repeat(64),
};
const factorObservations = {
  items: [
    ["SIZE_MARKET_CAP_RAW", "MARKET_CAP", "KRW"],
    ["LIQUIDITY_TRADING_VALUE_RAW", "TRADING_VALUE", "KRW"],
    ["ACTIVITY_VOLUME_RAW", "VOLUME", "SHARES"],
  ].map(([factor_id, source_metric, unit]) => ({
    market: "KOSPI",
    short_code: "000001",
    factor_id,
    factor_version: "v1",
    source_metric,
    raw_value: largeExactInteger,
    unit,
    factor_definition_sha256: "e".repeat(64),
    observation_sha256: "f".repeat(64),
  })),
  next_cursor: "factor-next-cursor",
};
const sectorDetails = new Map([
  [sectorSha, {
    sector_regime_snapshot_sha256: sectorSha,
    ranking_snapshot_sha256: rankingSha,
    definition_id: "source-sector-breadth",
    definition_version: "v1",
    definition_sha256: "e".repeat(64),
    as_of_date: "2026-09-25",
    published_at: "2026-09-25T08:00:00Z",
    result_grade: "BOUNDED_SECTOR_REGIME_RESEARCH",
    dataset_id: "dataset.synthetic",
    dataset_version: "v1",
    manifest_sha256: "d".repeat(64),
    breadth: {
      advancing_count: "0", unchanged_count: "2", declining_count: "1",
      net_breadth: { numerator: "-1", denominator: "3" },
      positive_threshold: { numerator: "1", denominator: "3" },
      negative_threshold: { numerator: "-1", denominator: "3" },
      regime_classification: "NEGATIVE_BREADTH",
    },
  }],
  [mixedSectorSha, {
    sector_regime_snapshot_sha256: mixedSectorSha,
    ranking_snapshot_sha256: rankingSha,
    definition_id: "source-sector-breadth",
    definition_version: "v1",
    definition_sha256: "e".repeat(64),
    as_of_date: "2026-09-24",
    published_at: "2026-09-24T08:00:00Z",
    result_grade: "BOUNDED_SECTOR_REGIME_RESEARCH",
    dataset_id: "dataset.synthetic",
    dataset_version: "v1",
    manifest_sha256: "d".repeat(64),
    breadth: {
      advancing_count: "1", unchanged_count: "1", declining_count: "1",
      net_breadth: { numerator: "0", denominator: "1" },
      positive_threshold: { numerator: "1", denominator: "3" },
      negative_threshold: { numerator: "-1", denominator: "3" },
      regime_classification: "MIXED_BREADTH",
    },
  }],
  [positiveSectorSha, {
    sector_regime_snapshot_sha256: positiveSectorSha,
    ranking_snapshot_sha256: rankingSha,
    definition_id: "source-sector-breadth",
    definition_version: "v1",
    definition_sha256: "e".repeat(64),
    as_of_date: "2026-09-23",
    published_at: "2026-09-23T08:00:00Z",
    result_grade: "BOUNDED_SECTOR_REGIME_RESEARCH",
    dataset_id: "dataset.synthetic",
    dataset_version: "v1",
    manifest_sha256: "d".repeat(64),
    breadth: {
      advancing_count: "2", unchanged_count: "1", declining_count: "0",
      net_breadth: { numerator: "2", denominator: "3" },
      positive_threshold: { numerator: "1", denominator: "3" },
      negative_threshold: { numerator: "-1", denominator: "3" },
      regime_classification: "POSITIVE_BREADTH",
    },
  }],
]);
const sectorAssignments = {
  items: [
    { market: "KOSPI", short_code: "000001", standard_code: "KR7000000001", source_sector_label: "  Cloud / Infra  ", ranking_entry_sha256: "1".repeat(64) },
    { market: "KOSPI", short_code: "000002", standard_code: "KR7000000002", source_sector_label: "Provider sector A", ranking_entry_sha256: "2".repeat(64) },
    { market: "KOSDAQ", short_code: "000003", standard_code: "KR7000000003", source_sector_label: "Provider sector A", ranking_entry_sha256: "3".repeat(64) },
  ],
  next_cursor: "assignment-next-cursor",
};
const sectorExposures = {
  items: [
    { source_sector_label: "  Cloud / Infra  ", member_count: "1", member_share: { numerator: "1", denominator: "3" }, threshold: { numerator: "1", denominator: "2" }, threshold_status: "AT_OR_BELOW_THRESHOLD" },
    { source_sector_label: "Provider sector A", member_count: "2", member_share: { numerator: "2", denominator: "3" }, threshold: { numerator: "1", denominator: "2" }, threshold_status: "ABOVE_THRESHOLD" },
  ],
  next_cursor: "exposure-next-cursor",
};
const factorHistory = {
  items: [{
    snapshot_sha256: factorSha,
    factor_set_id: factor.factor_set_id,
    factor_set_version: factor.factor_set_version,
    as_of_date: factor.as_of_date,
    published_at: factor.published_at,
    universe_snapshot_sha256: universeSha,
    bounded_grade: factor.bounded_grade,
  }],
};
const sectorHistory = {
  items: [...sectorDetails.values()].map((item) => ({
    snapshot_sha256: item.sector_regime_snapshot_sha256,
    ranking_snapshot_sha256: item.ranking_snapshot_sha256,
    definition_id: item.definition_id,
    definition_version: item.definition_version,
    as_of_date: item.as_of_date,
    published_at: item.published_at,
    result_grade: item.result_grade,
  })),
};
const factorContributions = [
  "SIZE_MARKET_CAP_RAW",
  "LIQUIDITY_TRADING_VALUE_RAW",
  "ACTIVITY_VOLUME_RAW",
].map((factor_id, index) => ({
  factor_id,
  factor_version: "v1",
  factor_definition_sha256: "e".repeat(64),
  raw_value_integer: largeExactInteger,
  normalized_score: { numerator: largeExactInteger, denominator: String(index + 3) },
  direction: "HIGHER_IS_BETTER",
  weight_integer: "1",
  contribution: { numerator: largeExactInteger, denominator: String(9 * (index + 1)) },
}));
const rankingEntries = {
  items: ["1", "1", "3"].map((rank, index) => ({
    rank,
    market: "KOSPI",
    short_code: `00000${index + 1}`,
    standard_code: null,
    composite_score: { numerator: largeExactInteger, denominator: "9" },
    factor_contributions: factorContributions,
  })),
  next_cursor: null,
};
const memberships = {
  items: [{
    market: "KOSPI",
    short_code: "000001",
    standard_code: null,
    status: "INCLUDED",
    reason_codes: ["INCLUDED_BOUNDED_RESEARCH_ELIGIBLE"],
  }],
  next_cursor: "next-membership-cursor",
};
const backtestHistory = {
  items: [{
    result_sha256: backtestSha,
    backtest_id: "backtest.synthetic",
    backtest_version: "v1",
    published_at: "2026-09-25T08:00:00Z",
    result_grade: "BOUNDED_SYNTHETIC_BACKTEST",
    step_count: 2,
    definition_sha256: "5".repeat(64),
  }],
  next_cursor: "next-backtest-history",
};
const backtestMetrics = {
  step_count: 2,
  selected_count: 2,
  fill_count: 2,
  gross_return: { numerator: "-1", denominator: "100" },
  cost_total: { numerator: "1", denominator: "500" },
  net_return: { numerator: "-11999", denominator: "1000000" },
  max_drawdown: { numerator: "101", denominator: "1000" },
};
const backtestDetail = {
  result_sha256: backtestSha,
  backtest_id: "backtest.synthetic",
  backtest_version: "v1",
  definition_sha256: "5".repeat(64),
  published_at: "2026-09-25T08:00:00Z",
  result_grade: "BOUNDED_SYNTHETIC_BACKTEST",
  step_count: 2,
  definition: {
    selection_policy: "TOP_K_INCLUDE_ALL_TIES_V1",
    top_k: 1,
    fill_policy: "NEXT_PINNED_DATE_OPEN_CLOSE_V1",
    cost_policy: "FIXED_ENTRY_EXIT_BPS_V1",
    entry_cost_bps: "5",
    exit_cost_bps: "5",
    oos_start_signal_date: "2026-09-23",
    ranking_sequence: [
      { ranking_sha256: rankingSha, as_of_date: "2026-09-22" },
      { ranking_sha256: rankingSecondSha, as_of_date: "2026-09-23" },
      { ranking_sha256: rankingThirdSha, as_of_date: "2026-09-24" },
    ],
  },
  overall: backtestMetrics,
  in_sample: {
    step_count: 1, selected_count: 1, fill_count: 1,
    gross_return: { numerator: "1", denominator: "10" },
    cost_total: { numerator: "1", denominator: "1000" },
    net_return: { numerator: "99", denominator: "1000" },
    max_drawdown: { numerator: "0", denominator: "1" },
  },
  out_of_sample: {
    step_count: 1, selected_count: 1, fill_count: 1,
    gross_return: { numerator: "-1", denominator: "10" },
    cost_total: { numerator: "1", denominator: "1000" },
    net_return: { numerator: "-101", denominator: "1000" },
    max_drawdown: { numerator: "101", denominator: "1000" },
  },
};
const backtestSteps = {
  items: [
    {
      step_index: 1,
      signal_ranking_snapshot_sha256: rankingSha,
      signal_date: "2026-09-22",
      execution_ranking_snapshot_sha256: rankingSecondSha,
      execution_date: "2026-09-23",
      split: "IN_SAMPLE",
      selected_count: 1,
      fill_count: 1,
      gross_return: { numerator: "1", denominator: "10" },
      cost: { numerator: "1", denominator: "1000" },
      net_return: { numerator: "99", denominator: "1000" },
      equity_before: { numerator: "1", denominator: "1" },
      equity_after: { numerator: "1099", denominator: "1000" },
      cumulative_return: { numerator: "99", denominator: "1000" },
      peak_equity: { numerator: "1099", denominator: "1000" },
      drawdown: { numerator: "0", denominator: "1" },
    },
    {
      step_index: 2,
      signal_ranking_snapshot_sha256: rankingSecondSha,
      signal_date: "2026-09-23",
      execution_ranking_snapshot_sha256: rankingThirdSha,
      execution_date: "2026-09-24",
      split: "OUT_OF_SAMPLE",
      selected_count: 1,
      fill_count: 1,
      gross_return: { numerator: "-1", denominator: "10" },
      cost: { numerator: "1", denominator: "1000" },
      net_return: { numerator: "-101", denominator: "1000" },
      equity_before: { numerator: "1099", denominator: "1000" },
      equity_after: { numerator: "988001", denominator: "1000000" },
      cumulative_return: { numerator: "-11999", denominator: "1000000" },
      peak_equity: { numerator: "1099", denominator: "1000" },
      drawdown: { numerator: "101", denominator: "1000" },
    },
  ],
  next_cursor: "next-backtest-steps",
};
const backtestFills = {
  items: [{
    market: "KOSPI",
    short_code: "000001",
    signal_rank: "1",
    target_weight: { numerator: "1", denominator: "1" },
    entry_open: "100",
    exit_close: "110",
    entry_cost_bps: "5",
    exit_cost_bps: "5",
    gross_contribution: { numerator: "1", denominator: "10" },
    cost_contribution: { numerator: "1", denominator: "1000" },
    net_contribution: { numerator: "99", denominator: "1000" },
  }],
  next_cursor: "next-backtest-fills",
};
const backtestEquity = {
  items: [
    {
      sequence_index: 0, label: "Start", execution_date: null, split: null,
      equity: { numerator: "1", denominator: "1" }, cumulative_return: null,
      drawdown: { numerator: "0", denominator: "1" },
    },
    {
      sequence_index: 1, label: null, execution_date: "2026-09-23", split: "IN_SAMPLE",
      equity: { numerator: "1099", denominator: "1000" },
      cumulative_return: { numerator: "99", denominator: "1000" },
      drawdown: { numerator: "0", denominator: "1" },
    },
    {
      sequence_index: 2, label: null, execution_date: "2026-09-24", split: "OUT_OF_SAMPLE",
      equity: { numerator: "988001", denominator: "1000000" },
      cumulative_return: { numerator: "-11999", denominator: "1000000" },
      drawdown: { numerator: "101", denominator: "1000" },
    },
  ],
};

const apiServer = createServer((request, response) => {
  response.setHeader("content-type", "application/json; charset=utf-8");
  response.setHeader("cache-control", "no-store");
  if (request.url === "/api/v1/system/status") {
    response.end(JSON.stringify(status));
  } else if (request.url === "/api/v1/dashboard/summary") {
    response.end(JSON.stringify(summary));
  } else {
    const url = new URL(request.url ?? "/", "http://127.0.0.1:8000");
    const path = url.pathname;
    if (path === "/api/v1/backtests") {
      response.end(JSON.stringify(backtestHistory));
    } else if (path === `/api/v1/backtests/${backtestSha}`) {
      response.end(JSON.stringify(backtestDetail));
    } else if (path === `/api/v1/backtests/${backtestSha}/equity`) {
      response.end(JSON.stringify(backtestEquity));
    } else if (path === `/api/v1/backtests/${backtestSha}/steps`) {
      response.end(JSON.stringify(backtestSteps));
    } else if (/^\/api\/v1\/backtests\/[0-9a-f]{64}\/steps\/[1-9][0-9]*\/fills$/.test(path)) {
      response.end(JSON.stringify(backtestFills));
    } else if (path === "/api/v1/research/universes") {
      response.end(JSON.stringify({ items: [universe] }));
    } else if (path === `/api/v1/research/universes/${universeSha}`) {
      response.end(JSON.stringify(universe));
    } else if (path === `/api/v1/research/universes/${universeSha}/memberships`) {
      response.end(JSON.stringify(memberships));
    } else if (path === "/api/v1/research/ranking-snapshots") {
      response.end(JSON.stringify({ items: [ranking] }));
    } else if (path === `/api/v1/research/ranking-snapshots/${rankingSha}`) {
      response.end(JSON.stringify(ranking));
    } else if (path === `/api/v1/research/ranking-snapshots/${rankingSha}/entries`) {
      response.end(JSON.stringify(rankingEntries));
    } else if (path === "/api/v1/research/factor-snapshots") {
      response.end(JSON.stringify(factorHistory));
    } else if (path === `/api/v1/research/factor-snapshots/${factorSha}`) {
      response.end(JSON.stringify(factor));
    } else if (path === `/api/v1/research/factor-snapshots/${factorSha}/observations`) {
      response.end(JSON.stringify(factorObservations));
    } else if (path === "/api/v1/research/sector-regime-snapshots") {
      response.end(JSON.stringify(sectorHistory));
    } else if (path.startsWith("/api/v1/research/sector-regime-snapshots/")) {
      const [, , , , , snapshotSha, childCollection] = path.split("/");
      if (childCollection === "assignments") response.end(JSON.stringify(sectorAssignments));
      else if (childCollection === "exposures") response.end(JSON.stringify(sectorExposures));
      else if (sectorDetails.has(snapshotSha)) response.end(JSON.stringify(sectorDetails.get(snapshotSha)));
      else {
        response.statusCode = 404;
        response.end(JSON.stringify({ error: { code: "NOT_FOUND" } }));
      }
    } else {
      response.statusCode = 404;
      response.end(JSON.stringify({ error: { code: "NOT_FOUND" } }));
    }
  }
});

function listen(server, port) {
  return new Promise((resolve, reject) => {
    server.once("error", reject);
    server.listen(port, "127.0.0.1", resolve);
  });
}

function close(server) {
  return new Promise((resolve, reject) => {
    server.close((error) => error ? reject(error) : resolve());
  });
}

function connectionSucceeds(host, port) {
  return new Promise((resolve) => {
    const socket = createConnection({ host, port });
    socket.setTimeout(1000);
    socket.once("connect", () => {
      socket.destroy();
      resolve(true);
    });
    socket.once("error", () => resolve(false));
    socket.once("timeout", () => {
      socket.destroy();
      resolve(false);
    });
  });
}

function waitForNext(child) {
  return new Promise(async (resolve, reject) => {
    for (let attempt = 0; attempt < 80; attempt += 1) {
      if (child.exitCode !== null) return reject(new Error("Next production server exited early"));
      try {
        const response = await fetch("http://127.0.0.1:3100", { signal: AbortSignal.timeout(1500) });
        if (response.ok) return resolve();
      } catch { /* Continue waiting for the reviewed local server. */ }
      await new Promise((done) => setTimeout(done, 250));
    }
    reject(new Error("Next production server did not become ready"));
  });
}

let nextProcess;
let browser;
await listen(apiServer, 8000);
try {
  nextProcess = spawn(process.execPath, [
    "node_modules/next/dist/bin/next", "start", "--hostname", "127.0.0.1", "-p", "3100",
  ], {
    cwd: webRoot,
    stdio: "inherit",
    detached: process.platform !== "win32",
    env: {
      ...process.env,
      API_BASE_URL: "http://127.0.0.1:8000",
      RICHMAN_DEMO_MODE: "", VERCEL_ENV: "",
      APP_ENV: "DEVELOPMENT",
      TRADING_MODE: "PAPER",
      TRADING_ENABLED: "false",
      LIVE_TRADING_ENABLED: "false",
      GIT_SHA: gitSha,
      KIS_PAPER_APP_KEY: "BROWSER_TEST_KIS_APP_KEY_CANARY",
      KIS_PAPER_APP_SECRET: "BROWSER_TEST_KIS_APP_SECRET_CANARY",
      KIS_PAPER_ACCOUNT_NUMBER: "BROWSER_TEST_ACCOUNT_CANARY",
      KIS_PAPER_ACCOUNT_PRODUCT_CODE: "BROWSER_TEST_PRODUCT_CANARY",
      DATABASE_URL: "BROWSER_TEST_DATABASE_URL_CANARY",
      RICHMAN_CI_AUTHORIZATION_HEADER: "BROWSER_TEST_AUTHORIZATION_CANARY",
      NEXT_TELEMETRY_DISABLED: "1",
      PORT: "3100",
    },
  });
  await waitForNext(nextProcess);
  assert.equal(await connectionSucceeds("127.0.0.1", 3100), true);
  assert.equal(await connectionSucceeds("127.0.0.2", 3100), false,
    "Next must not accept connections on other loopback addresses (a wildcard bind)");

  browser = await chromium.launch({ headless: true });
  const page = await browser.newPage({ viewport: { width: 1440, height: 1000 } });
  const browserErrors = [];
  const browserApiRequests = [];
  page.on("pageerror", (error) => browserErrors.push(error.message));
  page.on("request", (request) => {
    if (new URL(request.url()).port === "8000") browserApiRequests.push(request.url());
  });

  const assertNoOverflow = async (width) => {
    const result = await page.evaluate(() => ({
      path: location.pathname,
      viewport: document.documentElement.clientWidth,
      document: document.documentElement.scrollWidth,
      body: document.body.scrollWidth,
      offenders: [...document.querySelectorAll("body *")]
        .map((element) => ({
          tag: element.tagName,
          className: typeof element.className === "string" ? element.className : "",
          right: Math.round(element.getBoundingClientRect().right),
          text: (element.textContent ?? "").trim().slice(0, 80),
        }))
        .filter((element) => element.right > document.documentElement.clientWidth + 1)
        .slice(0, 8),
    }));
    assert.ok(result.document <= width, `document overflow at ${width}px: ${JSON.stringify(result)}`);
    assert.ok(result.body <= width, `body overflow at ${width}px: ${JSON.stringify(result)}`);
  };
  const assertNoSecrets = async () => {
    const html = await page.content();
    for (const canary of [
      "BROWSER_TEST_KIS_APP_KEY_CANARY",
      "BROWSER_TEST_KIS_APP_SECRET_CANARY",
      "BROWSER_TEST_ACCOUNT_CANARY",
      "BROWSER_TEST_PRODUCT_CANARY",
      "BROWSER_TEST_DATABASE_URL_CANARY",
      "BROWSER_TEST_AUTHORIZATION_CANARY",
    ]) assert.ok(!html.includes(canary), `private canary leaked into HTML: ${canary}`);
  };
  const dashboardUrl = "http://127.0.0.1:3100/dashboard";
  const researchUrl = "http://127.0.0.1:3100/research";
  const universeUrl = `${researchUrl}/universes/${universeSha}`;
  const factorUrl = `${researchUrl}/factors/${factorSha}`;
  const rankingUrl = `${researchUrl}/rankings/${rankingSha}`;
  const sectorUrl = `${researchUrl}/sector-regime/${sectorSha}`;

  await page.goto(dashboardUrl, { waitUntil: "networkidle" });
  assert.equal(await page.locator('.publication-exact-link[href^="/portfolio/"]').count(),0,"Ambiguous Portfolio must not link");
  await page.getByText("Product & system", {exact:true}).click();
  assert.equal(await page.getByRole("heading", { name: "Your research workspace", level: 1 }).count(), 1);
  assert.equal(await page.locator(".publication-card").count(), 7);
  assert.equal(await page.locator(".sidebar").isVisible(), true);
  assert.equal(await page.getByText("NOT VERIFIED", { exact: true }).filter({visible:true}).count(), 1);
  assert.equal(await page.getByText("Recent does not indicate current authority", { exact: true }).count(), 1);
  assert.ok(await page.getByText("a".repeat(64), { exact: true }).count() >= 1);
  assert.equal(await page.getByText("Restricted / unavailable", { exact: true }).count(), 1);
  assert.equal(await page.getByText("Ambiguous authority", { exact: true }).count(), 1);
  assert.equal(
    await page.locator(`.publication-card a[href="/backtests/${backtestSha}"]`).count(),
    1,
    "Dashboard Backtest publication must link to its exact result SHA",
  );
  await assertNoOverflow(1440);
  await assertNoSecrets();
  await page.screenshot({ path: path.join(screenshotRoot, "dashboard-desktop-1440x1000.png"), fullPage: true });

  const backtestsUrl = "http://127.0.0.1:3100/backtests";
  const backtestDetailUrl = `${backtestsUrl}/${backtestSha}`;
  await page.goto(backtestsUrl, { waitUntil: "networkidle" });
  assert.equal(await page.getByRole("heading", { name: "Published Backtests", level: 1 }).count(), 1);
  assert.equal(await page.locator(".backtest-history-table").isVisible(), true,
    "published Backtest table should be visible at 1440x1000");
  assert.equal(await page.locator(".sidebar .nav-link[aria-current='page']").getAttribute("href"), "/backtests");
  assert.equal(await page.locator(".backtest-history-cards").isVisible(), false,
    "published Backtest cards should be hidden at 1440x1000");
  assert.equal(await page.locator(`.backtest-history-table a[href="/backtests/${backtestSha}"]`).count(), 1);
  assert.equal(await page.locator(`.backtest-history-card a[href="/backtests/${backtestSha}"]`).count(), 1);
  assert.match(await page.locator("main").innerText(), /Recent published Backtests/);
  assert.doesNotMatch(await page.locator("main").innerText(), /Best strategy|Top strategy|Winning strategy|Current strategy/i);
  await assertNoOverflow(1440);
  await assertNoSecrets();
  await page.screenshot({ path: path.join(screenshotRoot, "backtests-desktop-1440x1000.png"), fullPage: true });

  await page.getByRole("link", { name: "Open next Backtest history page" }).click();
  await page.waitForURL((url) => url.pathname === "/backtests" && url.searchParams.get("cursor") === "next-backtest-history");
  await page.locator('input[name="backtest_id"]').fill("backtest.synthetic");
  await page.getByRole("button", { name: "Apply filters" }).click();
  await page.waitForURL((url) => url.pathname === "/backtests" && url.searchParams.get("backtest_id") === "backtest.synthetic");
  assert.equal(new URL(page.url()).searchParams.has("cursor"), false,
    "Backtest filter changes must reset the history cursor");

  await page.goto(backtestDetailUrl, { waitUntil: "networkidle" });
  assert.equal(await page.getByRole("heading", { name: /Backtest .*backtest.synthetic/, level: 1 }).count(), 1,
    await page.locator("main").innerText());
  assert.equal(await page.locator(".backtest-step-table").isVisible(), true,
    "ordered step table should be visible at 1440x1000");
  assert.equal(await page.locator(".backtest-step-cards").isVisible(), false,
    "step cards should be hidden at 1440x1000");
  assert.equal(await page.locator(".backtest-fill-table").isVisible(), true,
    "simulated fill table should be visible at 1440x1000");
  assert.equal(await page.locator(".backtest-fill-cards").isVisible(), false,
    "fill cards should be hidden at 1440x1000");
  assert.equal(await page.locator(".backtest-chart svg").count(), 2);
  assert.equal(await page.locator(".backtest-chart-data-table").count(), 1);
  assert.equal(await page.locator(`a[href="/research/rankings/${rankingSha}"]`).count(), 1);
  assert.equal(await page.locator(`a[href="/research/rankings/${rankingSecondSha}"]`).count(), 1);
  assert.equal(await page.locator(`a[href="/research/rankings/${rankingThirdSha}"]`).count(), 1);
  assert.match(await page.locator("main").innerText(), /BACKTEST_GRADE_READY=NO/);
  assert.match(await page.locator("main").innerText(), /not asserted to be the next KRX trading session/i);
  assert.match(await page.locator("main").innerText(), /not broker execution, a PAPER fill, a LIVE fill, or an actual trade/i);
  await page.locator(".chart-data-details summary").click();
  assert.equal(await page.locator(".chart-data-details").getAttribute("open"), "");
  await assertNoOverflow(1440);
  await assertNoSecrets();
  await page.screenshot({ path: path.join(screenshotRoot, "backtest-detail-desktop-1440x1000.png"), fullPage: true });

  await page.getByRole("link", { name: "Open next step page" }).click();
  await page.waitForURL((url) => url.pathname === `/backtests/${backtestSha}` && url.searchParams.get("step_cursor") === "next-backtest-steps");
  assert.equal(new URL(page.url()).searchParams.has("split"), false);
  await page.getByRole("link", { name: "Open next fill page" }).click();
  await page.waitForURL((url) => url.pathname === `/backtests/${backtestSha}` && url.searchParams.get("fill_cursor") === "next-backtest-fills");
  await page.locator('.backtest-step-filter select[name="split"]').selectOption("OUT_OF_SAMPLE");
  await page.getByRole("button", { name: "Apply step filters" }).click();
  await page.waitForURL((url) => url.pathname === `/backtests/${backtestSha}` && url.searchParams.get("split") === "OUT_OF_SAMPLE");
  assert.equal(new URL(page.url()).searchParams.has("step_cursor"), false,
    "Backtest step filter changes must reset the step cursor");
  assert.equal(new URL(page.url()).searchParams.has("fill_cursor"), false,
    "Backtest step filter changes must reset the selected step fill cursor");

  await page.goto(researchUrl, { waitUntil: "networkidle" });
  assert.equal(await page.getByRole("heading", { name: "Published research", level: 1 }).count(), 1);
  assert.equal(await page.locator(".research-stage").count(), 4);
  assert.equal(await page.locator(`a[href="${universeUrl.replace("http://127.0.0.1:3100", "")}"]`).count(), 3);
  assert.equal(await page.locator(`a[href="${rankingUrl.replace("http://127.0.0.1:3100", "")}"]`).count(), 3);
  assert.equal(await page.locator(`a[href="${factorUrl.replace("http://127.0.0.1:3100", "")}"]`).count(), 3);
  assert.equal(await page.locator(`a[href="${sectorUrl.replace("http://127.0.0.1:3100", "")}"]`).count(), 3);
  assert.equal(await page.locator("a[href*='/research/sectors/'], a[href*='/research/regimes/']").count(), 0);
  assert.equal(await page.locator(".sidebar .nav-link[aria-current='page']").getAttribute("href"), "/research");
  await assertNoOverflow(1440);
  await assertNoSecrets();
  await page.screenshot({ path: path.join(screenshotRoot, "research-desktop-1440x1000.png"), fullPage: true });

  await page.goto(universeUrl, { waitUntil: "networkidle" });
  assert.equal(await page.getByRole("heading", { name: "Universe", level: 1 }).count(), 1);
  assert.ok(await page.getByText(universeSha, { exact: true }).count() >= 1);
  assert.equal(await page.locator(".membership-table tbody tr").count(), 1);
  assert.match(await page.locator(".membership-table tbody tr").innerText(), /000001/);
  assert.match(await page.locator(".membership-table tbody tr").innerText(), /INCLUDED_BOUNDED_RESEARCH_ELIGIBLE/);
  assert.equal(await page.locator(".sidebar .nav-link[aria-current='page']").getAttribute("href"), "/research");
  await assertNoOverflow(1440);
  await page.screenshot({ path: path.join(screenshotRoot, "universe-desktop-1440x1000.png"), fullPage: true });
  await page.locator('.research-filter-form input[name="market"]').fill("KOSPI");
  await page.getByRole("button", { name: "Apply filters" }).click();
  await page.waitForURL((url) => url.pathname.includes("/research/universes/") && url.searchParams.get("market") === "KOSPI");
  assert.equal(new URL(page.url()).searchParams.has("cursor"), false, "filter changes must reset the cursor");
  await page.getByRole("link", { name: "Open next membership page" }).click();
  await page.waitForURL((url) => url.pathname.includes("/research/universes/") && url.searchParams.get("cursor") === "next-membership-cursor");

  await page.goto(rankingUrl, { waitUntil: "networkidle" });
  assert.equal(await page.getByRole("heading", { name: "Ranking", level: 1 }).count(), 1);
  assert.ok(await page.getByText(rankingSha, { exact: true }).count() >= 1);
  assert.deepEqual(await page.locator(".ranking-table tbody th[scope='row']").allTextContents(), ["1", "1", "3"]);
  assert.equal(await page.locator(".ranking-table tbody tr").count(), 3);
  assert.equal(await page.locator(".ranking-table tbody tr:first-child > td:nth-child(5)").innerText(), `${largeExactInteger}/9`);
  const openedDesktopContribution = page.locator(".contribution-table");
  assert.equal(await openedDesktopContribution.getByText("SIZE_MARKET_CAP_RAW", { exact: true }).count(), 1);
  assert.equal(await openedDesktopContribution.getByText(`${largeExactInteger}/3`, { exact: true }).count(), 1);
  await assertNoOverflow(1440);
  await assertNoSecrets();
  await page.screenshot({ path: path.join(screenshotRoot, "ranking-desktop-1440x1000.png"), fullPage: true });

  await page.setViewportSize({ width: 1440, height: 1000 });
  await page.goto(factorUrl, { waitUntil: "networkidle" });
  assert.equal(await page.getByRole("heading", { name: "Factors", level: 1 }).count(), 1);
  assert.equal(await page.locator(".factor-table tbody tr").count(), 3);
  assert.equal(await page.locator(".research-table-wrap.desktop-only").isVisible(), true,
    "desktop Factor observations table should be visible at 1440x1000");
  assert.equal(await page.locator(".factor-observation-cards.mobile-only").isVisible(), false,
    "mobile Factor observation cards should be hidden at 1440x1000");
  assert.equal(await page.locator(".raw-integer").first().getAttribute("title"), largeExactInteger);
  assert.equal(await page.locator(".lineage-sha-link").first().getAttribute("href"), `/research/universes/${universeSha}`);
  assert.match(await page.locator(".research-boundary-note").innerText(), /raw research inputs/i);
  assert.doesNotMatch(await page.locator("main").innerText(), /investment score|alpha|expected return|buy score|signal strength/i);
  await page.getByRole("link", { name: "Open next Factor observation page" }).click();
  await page.waitForURL((url) => url.pathname === `/research/factors/${factorSha}` && url.searchParams.get("cursor") === "factor-next-cursor");
  await page.locator('input[name="short_code"]').fill("000001");
  await page.getByRole("button", { name: "Apply filters" }).click();
  await page.waitForURL((url) => url.pathname === `/research/factors/${factorSha}` && url.searchParams.get("short_code") === "000001");
  assert.equal(new URL(page.url()).searchParams.has("cursor"), false, "Factor filter changes must reset the cursor");
  await assertNoOverflow(1440);
  await assertNoSecrets();
  await page.screenshot({ path: path.join(screenshotRoot, "factors-desktop-1440x1000.png"), fullPage: true });

  await page.setViewportSize({ width: 1440, height: 1000 });
  await page.goto(sectorUrl, { waitUntil: "networkidle" });
  assert.equal(await page.getByRole("heading", { name: "Sector / Regime", level: 1 }).count(), 1);
  assert.equal(await page.locator(".breadth-table tbody tr").count(), 1);
  for (const tableSelector of [".breadth-table", ".composition-table", ".assignment-table"]) {
    assert.equal(await page.locator(tableSelector).isVisible(), true,
      `${tableSelector} should be visible at 1440x1000`);
  }
  for (const cardSelector of [
    ".breadth-cards.mobile-only",
    ".sector-exposure-cards.mobile-only",
    ".sector-assignment-cards.mobile-only",
  ]) {
    assert.equal(await page.locator(cardSelector).isVisible(), false,
      `${cardSelector} should be hidden at 1440x1000`);
  }
  assert.equal(await page.locator(".breadth-table").getByText("-1/3", { exact: true }).count(), 2);
  assert.match(await page.locator("main").innerText(), /Negative source breadth/);
  assert.match(await page.locator("main").innerText(), /Ranking composition/);
  assert.equal(await page.locator(".composition-table tbody tr").count(), 2);
  assert.equal(await page.locator(".assignment-table tbody tr").count(), 3);
  assert.equal(await page.locator(".opaque-sector-label").first().textContent(), "  Cloud / Infra  ");
  assert.equal(await page.locator("a.lineage-sha-link").first().getAttribute("href"), `/research/rankings/${rankingSha}`);
  await page.getByRole("link", { name: "Open next Ranking composition page" }).click();
  await page.waitForURL((url) => url.pathname === `/research/sector-regime/${sectorSha}` && url.searchParams.get("exposure_cursor") === "exposure-next-cursor");
  await page.locator('input[name="exposure_sector_label"]').fill("Provider sector A");
  await page.getByRole("button", { name: "Apply filters" }).first().click();
  await page.waitForURL((url) => url.pathname === `/research/sector-regime/${sectorSha}` && url.searchParams.get("exposure_sector_label") === "Provider sector A");
  assert.equal(new URL(page.url()).searchParams.has("exposure_cursor"), false,
    "Sector exposure filter changes must reset its cursor");
  for (const [snapshotSha, safeLabel] of [
    [mixedSectorSha, "Mixed source breadth"],
    [positiveSectorSha, "Positive source breadth"],
  ]) {
    await page.goto(`${researchUrl}/sector-regime/${snapshotSha}`, { waitUntil: "networkidle" });
    assert.match(await page.locator("main").innerText(), new RegExp(safeLabel));
    assert.doesNotMatch(await page.locator("main").innerText(), /bull|bear|risk.on|risk.off|market timing|buy|sell/i);
  }
  await assertNoOverflow(1440);
  await assertNoSecrets();
  await page.goto(sectorUrl, { waitUntil: "networkidle" });
  await page.screenshot({ path: path.join(screenshotRoot, "sector-regime-desktop-1440x1000.png"), fullPage: true });

  const menu = page.getByRole("button", { name: "Open navigation menu" });
  for (const viewport of [
    { label: "mobile-390x844", width: 390, height: 844 },
    { label: "narrow-mobile-375x812", width: 375, height: 812 },
    { label: "tablet-768x1024", width: 768, height: 1024 },
  ]) {
    await page.setViewportSize({ width: viewport.width, height: viewport.height });
    await page.goto(dashboardUrl, { waitUntil: "networkidle" });
  await page.getByText("Product & system", {exact:true}).click();
    assert.equal(await page.locator(".sidebar").isVisible(), false, `${viewport.label}: sidebar should collapse`);
    assert.equal(await menu.isVisible(), true, `${viewport.label}: compact menu should be visible`);
    assert.equal(await page.locator(".publication-card").count(), 7);
    assert.equal(await page.getByText("NOT VERIFIED", { exact: true }).filter({visible:true}).count(), 1);
    assert.ok(await page.getByText("a".repeat(64), { exact: true }).count() >= 1);
    await assertNoOverflow(viewport.width);
    const menuBox = await menu.boundingBox();
    assert.ok(menuBox && menuBox.width >= 44 && menuBox.height >= 44,
      `${viewport.label}: navigation touch target is smaller than 44px`);
    if (viewport.width === 390) {
      await page.screenshot({ path: path.join(screenshotRoot, "dashboard-mobile-390x844.png"), fullPage: true });
    } else {
      await page.screenshot({ path: path.join(screenshotRoot, `${viewport.label}.png`), fullPage: true });
    }

    await page.goto(researchUrl, { waitUntil: "networkidle" });
    assert.equal(await page.getByRole("heading", { name: "Published research", level: 1 }).count(), 1);
    assert.equal(await page.locator(".mobile-drawer .nav-link[aria-current='page']").getAttribute("href"), "/research",
      `${viewport.label}: Research must be the active mobile navigation destination`);
    await assertNoOverflow(viewport.width);
    if (viewport.width === 390) {
      await page.screenshot({ path: path.join(screenshotRoot, "research-mobile-390x844.png"), fullPage: true });
    }
    await page.goto(universeUrl, { waitUntil: "networkidle" });
    assert.equal(await page.locator(".membership-card").count(), 1, `${viewport.label}: membership card should render`);
    assert.equal(await page.locator(".research-table-wrap.desktop-only:visible").count(), viewport.width < 640 ? 0 : 1,
      `${viewport.label}: wide membership table should be hidden`);
    assert.equal(await page.locator(".membership-card-list .membership-card-identity strong").innerText(), "000001");
    await assertNoOverflow(viewport.width);
    await page.goto(rankingUrl, { waitUntil: "networkidle" });
    assert.equal(await page.locator(".ranking-entry-card").count(), 3, `${viewport.label}: Ranking cards should render`);
    assert.equal(await page.locator(".research-table-wrap.desktop-only:visible").count(), viewport.width < 640 ? 0 : 2,
      `${viewport.label}: wide Ranking table should be hidden`);
    assert.deepEqual(await page.locator(".ranking-rank").allTextContents(), ["1", "1", "3"]);
    if (viewport.width < 640) {
      await page.locator(".ranking-entry-card summary").first().click();
      assert.equal(await page.locator(".ranking-entry-card:first-child details[open]").getByText("SIZE_MARKET_CAP_RAW", { exact: true }).count(), 1);
    } else assert.equal(await page.locator(".contribution-table").getByText("SIZE_MARKET_CAP_RAW", {exact:true}).count(),1);
    await assertNoOverflow(viewport.width);
    if (viewport.width === 390) {
      await page.screenshot({ path: path.join(screenshotRoot, "ranking-mobile-390x844.png"), fullPage: true });
    }
    await page.goto(factorUrl, { waitUntil: "networkidle" });
    assert.equal(await page.locator(".factor-observation-card").count(), 3,
      `${viewport.label}: raw-factor cards should render`);
    assert.equal(await page.locator(".research-table-wrap.desktop-only").isVisible(), viewport.width >= 640,
      `${viewport.label}: wide factor table should be hidden`);
    assert.equal(await page.locator(".factor-observation-cards.mobile-only").isVisible(), viewport.width < 640,
      `${viewport.label}: raw-factor cards should be visible`);
    await assertNoOverflow(viewport.width);
    await page.goto(backtestsUrl, { waitUntil: "networkidle" });
    assert.equal(await page.locator(".mobile-drawer .nav-link[aria-current='page']").getAttribute("href"), "/backtests",
      `${viewport.label}: Backtests must be the active mobile navigation destination`);
    assert.equal(await page.locator(".backtest-history-table").isVisible(), viewport.width >= 640,
      `${viewport.label}: wide Backtest history table should be hidden`);
    assert.equal(await page.locator(".backtest-history-cards").isVisible(), viewport.width < 640,
      `${viewport.label}: published Backtest cards should be visible`);
    await assertNoOverflow(viewport.width);
    if (viewport.width === 390) {
      await page.screenshot({ path: path.join(screenshotRoot, "backtests-mobile-390x844.png"), fullPage: true });
    }
    await page.goto(backtestDetailUrl, { waitUntil: "networkidle" });
    assert.equal(await page.locator(".backtest-step-table").isVisible(), viewport.width >= 640,
      `${viewport.label}: wide Backtest steps table should be hidden`);
    assert.equal(await page.locator(".backtest-step-cards").isVisible(), viewport.width < 640,
      `${viewport.label}: ordered Backtest step cards should be visible`);
    assert.equal(await page.locator(".backtest-fill-table").isVisible(), viewport.width >= 640,
      `${viewport.label}: wide simulated fill table should be hidden`);
    assert.equal(await page.locator(".backtest-fill-cards").isVisible(), viewport.width < 640,
      `${viewport.label}: simulated fill cards should be visible`);
    assert.equal(await page.locator(".backtest-chart svg").count(), 2);
    assert.equal(await page.locator(".backtest-chart-data-table").count(), 1,
      `${viewport.label}: exact chart data alternative should be available`);
    assert.equal(await page.locator(".backtest-grade-warning").isVisible(), true);
    await assertNoOverflow(viewport.width);
    await assertNoSecrets();
    if (viewport.width === 390) {
      await page.screenshot({ path: path.join(screenshotRoot, "backtest-mobile-390x844.png"), fullPage: true });
    } else if (viewport.width === 375) {
      await page.screenshot({ path: path.join(screenshotRoot, "backtest-narrow-mobile-375x812.png"), fullPage: true });
    } else {
      await page.screenshot({ path: path.join(screenshotRoot, "backtest-tablet-768x1024.png"), fullPage: true });
    }
    await page.goto(sectorUrl, { waitUntil: "networkidle" });
    assert.equal(await page.locator(".breadth-cards.mobile-only").isVisible(), viewport.width < 640,
      `${viewport.label}: breadth summary should stack`);
    assert.equal(await page.locator(".sector-exposure-cards.mobile-only").isVisible(), viewport.width < 640,
      `${viewport.label}: composition cards should be visible`);
    assert.equal(await page.locator(".sector-assignment-cards.mobile-only").isVisible(), viewport.width < 640,
      `${viewport.label}: assignment cards should be visible`);
    assert.equal(await page.locator(".sector-exposure-card").count(), 2,
      `${viewport.label}: composition cards should render`);
    assert.equal(await page.locator(".sector-assignment-card").count(), 3,
      `${viewport.label}: assignment cards should render`);
    assert.equal(await page.locator(".research-table-wrap.desktop-only:visible").count(), viewport.width < 640 ? 0 : 3,
      `${viewport.label}: wide Sector / Regime tables should be hidden`);
    await assertNoOverflow(viewport.width);
    if (viewport.width === 390) {
      await page.screenshot({ path: path.join(screenshotRoot, "factor-sector-mobile-390x844.png"), fullPage: true });
    }
  }

  await page.setViewportSize({ width: 390, height: 844 });
  await page.goto(dashboardUrl, { waitUntil: "networkidle" });
  await page.getByText("Product & system", {exact:true}).click();
  await menu.focus();
  assert.equal(await menu.evaluate((element) => document.activeElement === element), true,
    "mobile menu trigger must receive keyboard focus");
  await page.keyboard.press("Enter");
  const dialog = page.getByRole("dialog", { name: "Navigation" });
  assert.equal(await dialog.isVisible(), true, "Enter must open the navigation dialog");
  assert.equal(await menu.getAttribute("aria-expanded"), "true");
  const closeButton = dialog.getByRole("button", { name: "Close" });
  assert.equal(await closeButton.evaluate((element) => document.activeElement === element), true,
    "dialog should place focus on a usable close control");
  await page.keyboard.press("Tab");
  const dashboardLink = dialog.getByRole("link", { name: "Dashboard" });
  assert.equal(await dashboardLink.evaluate((element) => document.activeElement === element), true,
    "Tab must move focus into dialog navigation");
  assert.equal(await dashboardLink.getAttribute("aria-current"), "page");
  await page.keyboard.press("Escape");
  assert.equal(await dialog.isVisible(), false, "Escape must close the drawer");
  assert.equal(await menu.evaluate((element) => document.activeElement === element), true,
    "Escape should restore focus to the menu trigger");

  await page.keyboard.press("Space");
  assert.equal(await dialog.isVisible(), true, "Space must open the navigation dialog");
  await closeButton.click();
  assert.equal(await dialog.isVisible(), false, "close button must close the drawer");

  await menu.click();
  await dialog.getByRole("link", { name: "System" }).click();
  await page.waitForURL("**/system");
  assert.equal(await page.getByRole("heading", { name: "System", level: 1 }).count(), 1);
  assert.equal(await page.getByText("Runtime identity", { exact: true }).count(), 1);
  assert.ok(await page.getByText(/NOT VERIFIED/).count() >= 1);
  assert.equal(await page.locator("input, select, textarea").count(), 0, "System page must have no data-entry controls");
  await assertNoOverflow(390);
  await assertNoSecrets();
  await page.screenshot({ path: path.join(screenshotRoot, "system-mobile-390x844.png"), fullPage: true });

  await menu.click();
  const systemLink = page.getByRole("dialog", { name: "Navigation" }).getByRole("link", { name: "System" });
  assert.equal(await systemLink.getAttribute("aria-current"), "page");
  await page.getByRole("dialog", { name: "Navigation" }).getByRole("link", { name: "Dashboard" }).click();
  await page.waitForURL("http://127.0.0.1:3100/dashboard");

  await page.setViewportSize({ width: 1440, height: 1000 });
  await page.goto("http://127.0.0.1:3100/system", { waitUntil: "networkidle" });
  assert.equal(await page.locator(".sidebar").isVisible(), true);
  assert.equal(await page.getByRole("heading", { name: "Runtime identity", level: 2 }).count(), 1);
  assert.equal(await page.locator("input, select, textarea").count(), 0);
  await assertNoOverflow(1440);
  await assertNoSecrets();
  await page.screenshot({ path: path.join(screenshotRoot, "system-desktop-1440x1000.png"), fullPage: true });

  assert.deepEqual(browserApiRequests, [], "browser must not call the private FastAPI directly");
  assert.deepEqual(browserErrors, [], "browser runtime must not report uncaught errors");
  console.log("VISUAL_DESKTOP=PASS VISUAL_MOBILE=PASS VISUAL_NARROW_MOBILE=PASS VISUAL_TABLET=PASS BACKTEST_HISTORY=PASS BACKTEST_DETAIL=PASS BACKTEST_CHART_ACCESSIBILITY=PASS BACKTEST_RESPONSIVE_LAYOUT=PASS RESEARCH_DESKTOP=PASS UNIVERSE_DESKTOP=PASS FACTOR_DESKTOP=PASS SECTOR_REGIME_DESKTOP=PASS RANKING_DESKTOP=PASS RESEARCH_MOBILE=PASS UNIVERSE_MOBILE=PASS FACTOR_MOBILE=PASS SECTOR_REGIME_MOBILE=PASS RANKING_MOBILE=PASS TIE_RANKS=PASS FILTER_CURSOR_RESET=PASS SOURCE_BREADTH_WORDING=PASS MOBILE_NAV_ACCESSIBILITY=PASS RESPONSIVE_OVERFLOW=PASS CLIENT_SECRET_BOUNDARY=PASS WEB_SERVER_BINDING=LOOPBACK_ONLY");
} finally {
  if (browser) await browser.close();
  if (nextProcess && nextProcess.exitCode === null) {
    const shutdown = new Promise((resolve) => {
      const timeout = setTimeout(() => {
        try {
          if (process.platform === "win32" || !nextProcess.pid) nextProcess.kill("SIGKILL");
          else process.kill(-nextProcess.pid, "SIGKILL");
        } catch { /* The process group may already be gone. */ }
        resolve();
      }, 5000);
      nextProcess.once("exit", () => {
        clearTimeout(timeout);
        resolve();
      });
    });
    try {
      if (process.platform === "win32" || !nextProcess.pid) nextProcess.kill("SIGTERM");
      else process.kill(-nextProcess.pid, "SIGTERM");
    } catch {
      nextProcess.kill("SIGTERM");
    }
    await shutdown;
  }
  await close(apiServer);
}
