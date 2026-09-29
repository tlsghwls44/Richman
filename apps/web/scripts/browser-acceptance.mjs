import assert from "node:assert/strict";
import { createServer } from "node:http";
import { spawn } from "node:child_process";
import { createConnection } from "node:net";
import { mkdir } from "node:fs/promises";
import path from "node:path";
import { chromium } from "playwright";

const webRoot = process.cwd();
const screenshotRoot = path.join(webRoot, "output", "playwright", "phase11b2");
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
    status: ["AVAILABLE", "AVAILABLE", "AVAILABLE", "AVAILABLE", "AMBIGUOUS", "AMBIGUOUS", "RESTRICTED"][index],
    as_of_date: [0, 1, 2, 3].includes(index) ? "2026-09-25" : null,
    published_at: [0, 1, 2, 3].includes(index) ? "2026-09-25T08:00:00Z" : null,
    recorded_at: null,
    exact_sha256: [0, 1, 2, 3].includes(index)
      ? [universeSha, factorSha, rankingSha, sectorSha][index]
      : null,
    result_grade: [0, 1, 2, 3].includes(index) ? "BOUNDED_RESEARCH" : null,
    logical_id: ["universe.synthetic", "raw-market-observations", "ranking.synthetic", "source-sector-breadth"][index] ?? null,
    logical_version: [0, 1, 2, 3].includes(index) ? "v1" : null,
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
    if (path === "/api/v1/research/universes") {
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
  const dashboardUrl = "http://127.0.0.1:3100/";
  const researchUrl = "http://127.0.0.1:3100/research";
  const universeUrl = `${researchUrl}/universes/${universeSha}`;
  const factorUrl = `${researchUrl}/factors/${factorSha}`;
  const rankingUrl = `${researchUrl}/rankings/${rankingSha}`;
  const sectorUrl = `${researchUrl}/sector-regime/${sectorSha}`;

  await page.goto(dashboardUrl, { waitUntil: "networkidle" });
  assert.equal(await page.getByRole("heading", { name: "Dashboard", level: 1 }).count(), 1);
  assert.equal(await page.locator(".publication-card").count(), 7);
  assert.equal(await page.locator(".sidebar").isVisible(), true);
  assert.equal(await page.getByText("NOT VERIFIED", { exact: true }).count(), 1);
  assert.equal(await page.getByText("Recent does not indicate current authority", { exact: true }).count(), 1);
  assert.equal(await page.getByText("a".repeat(64), { exact: true }).count(), 1);
  assert.equal(await page.getByText("Restricted / unavailable", { exact: true }).count(), 1);
  assert.equal(await page.getByText("Ambiguous authority", { exact: true }).count(), 2);
  await assertNoOverflow(1440);
  await assertNoSecrets();
  await page.screenshot({ path: path.join(screenshotRoot, "dashboard-desktop-1440x1000.png"), fullPage: true });

  await page.goto(researchUrl, { waitUntil: "networkidle" });
  assert.equal(await page.getByRole("heading", { name: "Research", level: 1 }).count(), 1);
  assert.equal(await page.locator(".research-stage").count(), 4);
  assert.equal(await page.locator(`a[href="${universeUrl.replace("http://127.0.0.1:3100", "")}"]`).count(), 2);
  assert.equal(await page.locator(`a[href="${rankingUrl.replace("http://127.0.0.1:3100", "")}"]`).count(), 2);
  assert.equal(await page.locator(`a[href="${factorUrl.replace("http://127.0.0.1:3100", "")}"]`).count(), 2);
  assert.equal(await page.locator(`a[href="${sectorUrl.replace("http://127.0.0.1:3100", "")}"]`).count(), 2);
  assert.equal(await page.locator("a[href*='/research/sectors/'], a[href*='/research/regimes/']").count(), 0);
  assert.equal(await page.locator(".sidebar .nav-link[aria-current='page']").getAttribute("href"), "/research");
  await assertNoOverflow(1440);
  await assertNoSecrets();
  await page.screenshot({ path: path.join(screenshotRoot, "research-desktop-1440x1000.png"), fullPage: true });

  await page.goto(universeUrl, { waitUntil: "networkidle" });
  assert.equal(await page.getByRole("heading", { name: "Universe", level: 1 }).count(), 1);
  assert.equal(await page.getByText(universeSha, { exact: true }).count(), 1);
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
  assert.equal(await page.getByText(rankingSha, { exact: true }).count(), 1);
  assert.deepEqual(await page.locator(".ranking-table tbody th[scope='row']").allTextContents(), ["1", "1", "3"]);
  assert.equal(await page.locator(".ranking-table tbody tr").count(), 3);
  assert.equal(await page.locator(".ranking-table tbody tr:first-child > td:nth-child(5)").innerText(), `${largeExactInteger}/9`);
  await page.locator(".ranking-table summary").first().click();
  const openedDesktopContribution = page.locator(".ranking-table details[open]");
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
  assert.equal(await page.locator(".lineage-sha-link").getAttribute("href"), `/research/universes/${universeSha}`);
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
  assert.equal(await page.locator("a.lineage-sha-link").getAttribute("href"), `/research/rankings/${rankingSha}`);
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
    assert.equal(await page.locator(".sidebar").isVisible(), false, `${viewport.label}: sidebar should collapse`);
    assert.equal(await menu.isVisible(), true, `${viewport.label}: compact menu should be visible`);
    assert.equal(await page.locator(".publication-card").count(), 7);
    assert.equal(await page.getByText("NOT VERIFIED", { exact: true }).count(), 1);
    assert.equal(await page.getByText("a".repeat(64), { exact: true }).count(), 1);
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
    assert.equal(await page.getByRole("heading", { name: "Research", level: 1 }).count(), 1);
    assert.equal(await page.locator(".mobile-drawer .nav-link[aria-current='page']").getAttribute("href"), "/research",
      `${viewport.label}: Research must be the active mobile navigation destination`);
    await assertNoOverflow(viewport.width);
    if (viewport.width === 390) {
      await page.screenshot({ path: path.join(screenshotRoot, "research-mobile-390x844.png"), fullPage: true });
    }
    await page.goto(universeUrl, { waitUntil: "networkidle" });
    assert.equal(await page.locator(".membership-card").count(), 1, `${viewport.label}: membership card should render`);
    assert.equal(await page.locator(".research-table-wrap").isVisible(), false,
      `${viewport.label}: wide membership table should be hidden`);
    assert.equal(await page.locator(".membership-card-list .membership-card-identity strong").innerText(), "000001");
    await assertNoOverflow(viewport.width);
    await page.goto(rankingUrl, { waitUntil: "networkidle" });
    assert.equal(await page.locator(".ranking-entry-card").count(), 3, `${viewport.label}: Ranking cards should render`);
    assert.equal(await page.locator(".research-table-wrap").isVisible(), false,
      `${viewport.label}: wide Ranking table should be hidden`);
    assert.deepEqual(await page.locator(".ranking-rank").allTextContents(), ["1", "1", "3"]);
    await page.locator(".ranking-entry-card summary").first().click();
    assert.equal(await page.locator(".ranking-entry-card:first-child details[open]").getByText("SIZE_MARKET_CAP_RAW", { exact: true }).count(), 1);
    await assertNoOverflow(viewport.width);
    if (viewport.width === 390) {
      await page.screenshot({ path: path.join(screenshotRoot, "ranking-mobile-390x844.png"), fullPage: true });
    }
    await page.goto(factorUrl, { waitUntil: "networkidle" });
    assert.equal(await page.locator(".factor-observation-card").count(), 3,
      `${viewport.label}: raw-factor cards should render`);
    assert.equal(await page.locator(".research-table-wrap.desktop-only").isVisible(), false,
      `${viewport.label}: wide factor table should be hidden`);
    assert.equal(await page.locator(".factor-observation-cards.mobile-only").isVisible(), true,
      `${viewport.label}: raw-factor cards should be visible`);
    await assertNoOverflow(viewport.width);
    await page.goto(sectorUrl, { waitUntil: "networkidle" });
    assert.equal(await page.locator(".breadth-cards.mobile-only").isVisible(), true,
      `${viewport.label}: breadth summary should stack`);
    assert.equal(await page.locator(".sector-exposure-cards.mobile-only").isVisible(), true,
      `${viewport.label}: composition cards should be visible`);
    assert.equal(await page.locator(".sector-assignment-cards.mobile-only").isVisible(), true,
      `${viewport.label}: assignment cards should be visible`);
    assert.equal(await page.locator(".sector-exposure-card").count(), 2,
      `${viewport.label}: composition cards should render`);
    assert.equal(await page.locator(".sector-assignment-card").count(), 3,
      `${viewport.label}: assignment cards should render`);
    assert.equal(await page.locator(".research-table-wrap.desktop-only:visible").count(), 0,
      `${viewport.label}: wide Sector / Regime tables should be hidden`);
    await assertNoOverflow(viewport.width);
    if (viewport.width === 390) {
      await page.screenshot({ path: path.join(screenshotRoot, "factor-sector-mobile-390x844.png"), fullPage: true });
    }
  }

  await page.setViewportSize({ width: 390, height: 844 });
  await page.goto(dashboardUrl, { waitUntil: "networkidle" });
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
  await page.waitForURL("http://127.0.0.1:3100/");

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
  console.log("VISUAL_DESKTOP=PASS VISUAL_MOBILE=PASS VISUAL_NARROW_MOBILE=PASS VISUAL_TABLET=PASS RESEARCH_DESKTOP=PASS UNIVERSE_DESKTOP=PASS FACTOR_DESKTOP=PASS SECTOR_REGIME_DESKTOP=PASS RANKING_DESKTOP=PASS RESEARCH_MOBILE=PASS UNIVERSE_MOBILE=PASS FACTOR_MOBILE=PASS SECTOR_REGIME_MOBILE=PASS RANKING_MOBILE=PASS TIE_RANKS=PASS FILTER_CURSOR_RESET=PASS SOURCE_BREADTH_WORDING=PASS MOBILE_NAV_ACCESSIBILITY=PASS RESPONSIVE_OVERFLOW=PASS CLIENT_SECRET_BOUNDARY=PASS WEB_SERVER_BINDING=LOOPBACK_ONLY");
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
