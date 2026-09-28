import assert from "node:assert/strict";
import { createServer } from "node:http";
import { spawn } from "node:child_process";
import { createConnection } from "node:net";
import { mkdir } from "node:fs/promises";
import path from "node:path";
import { chromium } from "playwright";

const webRoot = process.cwd();
const screenshotRoot = path.join(webRoot, "artifacts", "phase11a-browser");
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
    status: ["AVAILABLE", "NO_DATA", "RESTRICTED", "AMBIGUOUS", "AVAILABLE", "AMBIGUOUS", "NO_DATA"][index],
    as_of_date: [0, 4].includes(index) ? "2026-09-25" : null,
    published_at: [0, 4].includes(index) ? "2026-09-25T08:00:00Z" : null,
    recorded_at: null,
    exact_sha256: [0, 4].includes(index) ? (index === 0 ? "a" : "b").repeat(64) : null,
    result_grade: [0, 4].includes(index)
      ? index === 0 ? "BOUNDED_RESEARCH" : "BOUNDED_SYNTHETIC_BACKTEST"
      : null,
    logical_id: index === 0 ? "universe.synthetic" : null,
    logical_version: index === 0 ? "v1" : null,
  })),
};

const apiServer = createServer((request, response) => {
  response.setHeader("content-type", "application/json; charset=utf-8");
  response.setHeader("cache-control", "no-store");
  if (request.url === "/api/v1/system/status") {
    response.end(JSON.stringify(status));
  } else if (request.url === "/api/v1/dashboard/summary") {
    response.end(JSON.stringify(summary));
  } else {
    response.statusCode = 404;
    response.end(JSON.stringify({ error: { code: "NOT_FOUND" } }));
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
  nextProcess = spawn("npm", ["start"], {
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
      viewport: document.documentElement.clientWidth,
      document: document.documentElement.scrollWidth,
      body: document.body.scrollWidth,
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
  assert.equal(await page.getByText("KIS 연결은 NOT VERIFIED", { exact: true }).count(), 1);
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
  console.log("VISUAL_DESKTOP=PASS VISUAL_MOBILE=PASS VISUAL_NARROW_MOBILE=PASS VISUAL_TABLET=PASS MOBILE_NAV_ACCESSIBILITY=PASS RESPONSIVE_OVERFLOW=PASS CLIENT_SECRET_BOUNDARY=PASS WEB_SERVER_BINDING=LOOPBACK_ONLY");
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
