import assert from "node:assert/strict";
import { spawn } from "node:child_process";
import { createServer } from "node:http";
import { copyFile, mkdir, stat, writeFile } from "node:fs/promises";
import path from "node:path";
import { chromium } from "playwright";

const output = path.join(process.cwd(), "output/playwright/web-v1");
await mkdir(output, { recursive: true });
const portfolioOutput = path.join(process.cwd(), "output/playwright/phase11d");
await mkdir(portfolioOutput, { recursive: true });
const ordersOutput = path.join(process.cwd(), "output/playwright/phase11e");
await mkdir(ordersOutput, { recursive: true });
const batchSha = "1".repeat(64);
const blockedBatchSha = "2".repeat(64);
const orderSha = "a1".padEnd(64,"0");
const runSha = "d1".padEnd(64,"0");
const ordersRoutes = new Set(["orders","batch-detail","order-detail","reconciliation"]);
const gitSha = process.env.GIT_SHA;
assert.match(gitSha ?? "", /^[0-9a-f]{40}$/);
const base = "http://127.0.0.1:3101";
let providerCalls = 0;
const privateApi = createServer((_request, response) => { providerCalls++; response.writeHead(500).end(); });
await new Promise((resolve, reject) => { privateApi.once("error", reject); privateApi.listen(8001, "127.0.0.1", resolve); });
const next = spawn(process.execPath, ["node_modules/next/dist/bin/next", "start", "--hostname", "127.0.0.1", "-p", "3101"], {
  stdio: "inherit", env: { ...process.env, RICHMAN_DEMO_MODE: "", VERCEL_ENV: "preview", API_BASE_URL: "http://127.0.0.1:8001", GIT_SHA: gitSha, APP_ENV: "DEVELOPMENT", TRADING_MODE: "BACKTEST", TRADING_ENABLED: "false", LIVE_TRADING_ENABLED: "false", DATABASE_URL: "WEB_V1_PRIVATE_DATABASE_CANARY", KIS_APP_SECRET: "WEB_V1_PRIVATE_BROKER_CANARY" },
});
let browser;
try {
  let ready = false;
  for (let attempt = 0; attempt < 80; attempt++) {
    if (next.exitCode !== null) throw new Error("Synthetic Preview server exited");
    try { const response = await fetch(base); if (response.ok) { ready = true; break; } } catch { /* Startup is polled against a live handle. */ }
    await new Promise((resolve) => setTimeout(resolve, 250));
  }
  assert.ok(ready, "Synthetic Preview must start");
  browser = await chromium.launch({ headless: true });
  const context = await browser.newContext({ permissions: ["clipboard-read", "clipboard-write"] });
  const page = await context.newPage();
  const errors = [];
  const privateRequests = [];
  page.on("pageerror", (error) => errors.push(error.message));
  page.on("request", (request) => { if (request.url().includes(":8001") || /\/api\/v1\//.test(request.url())) privateRequests.push(request.url()); });
  const routes = [
    ["landing", "/", "Research with"], ["dashboard", "/dashboard", "Your research workspace"],
    ["research", "/research", "Published research"], ["universe", `/research/universes/${"a".repeat(64)}`, "Universe"],
    ["factors", `/research/factors/${"f".repeat(64)}`, "Factors"], ["ranking", `/research/rankings/${"b".repeat(64)}`, "Ranking"],
    ["sector-regime", `/research/sector-regime/${"d".repeat(64)}`, "Sector / Regime"],
    ["backtests", "/backtests", "Published Backtests"], ["backtest-detail", `/backtests/${"6".repeat(64)}`, "Backtest"], ["system", "/system", "System"],
    ["portfolio", "/portfolio", "Published Portfolios"], ["portfolio-detail", `/portfolio/${"4".repeat(64)}`, "portfolio.synthetic"],
    ["orders", "/orders", "Orders / OMS"], ["batch-detail", `/orders/batches/${batchSha}`, "Trading Batch"],
    ["order-detail", `/orders/${orderSha}`, "Internal OMS Order"],
    ["reconciliation", `/orders?view=reconciliation&run_sha256=${runSha}`, "Orders / OMS"],
  ];
  const sizes = [
    ["desktop",1440,1000], ["tablet",768,1024], ["mobile",390,844], ["narrow-mobile",375,812],
  ];
  const screenshots = [];
  const findings = [];
  for (const [size,width,height] of sizes) {
    await page.setViewportSize({width,height});
    for (const [name,route,title] of routes) {
      const response = await page.goto(base+route, { waitUntil: "networkidle" });
      assert.equal(response.status(), 200, `${name} ${size}: HTTP 200`);
      await page.evaluate(() => document.fonts.ready);
      assert.ok((await page.locator("h1").innerText()).includes(title), `${name}: canonical heading`);
      assert.ok((await page.locator("main").innerText()).includes("DEMO · SYNTHETIC DATA"), `${name}: synthetic label`);
      assert.ok((await page.locator("main").innerText()).includes("No real market or broker data"));
      assert.ok((await page.locator("body").innerText()).includes("READ ONLY"));
      const geometry = await page.evaluate(() => ({ width: innerWidth, document: document.documentElement.scrollWidth, body: document.body.scrollWidth }));
      assert.ok(geometry.document <= width && geometry.body <= width, `${name} ${size}: page overflow ${JSON.stringify(geometry)}`);
      if (name !== "landing") assert.ok(await page.locator('a[href="/orders"]').count() > 0, "Orders navigation is active");
      assert.equal(await page.locator("[data-nextjs-dialog]").count(), 0);
      const html = await page.content();
      for (const secret of ["WEB_V1_PRIVATE_DATABASE_CANARY","WEB_V1_PRIVATE_BROKER_CANARY","http://127.0.0.1:8001"]) assert.ok(!html.includes(secret), `${name}: server boundary`);
      if (name !== "landing") assert.equal(await page.locator(width >= 1024 ? ".sidebar .nav-link[aria-current]" : ".mobile-drawer .nav-link[aria-current]").count(), 1);
      if (name === "landing") {
        assert.equal(await page.getByRole("link", {name:"Open Demo Workspace",exact:true}).first().getAttribute("href"), "/dashboard");
        for (const asset of await page.locator(".landing-chart img:visible").all()) {
          assert.ok(await asset.evaluate((img) => img.complete && img.naturalWidth > 0), "Figma asset must load");
        }
      }
      if (name === "ranking") {
        assert.deepEqual(await page.locator(".ranking-table tbody th[scope=row]").allTextContents(), ["1","1","3"]);
        const cells = await page.locator(".contribution-table tbody tr:first-child > *").evaluateAll((elements) => elements.map((el) => ({ width:el.getBoundingClientRect().width, gutter:getComputedStyle(el).borderRightWidth })));
        if (width >= 640) cells.forEach((cell) => assert.equal(cell.gutter,"16px"));
      }
      if (name === "factors") assert.equal(await page.locator(".raw-integer").first().getAttribute("title"),"9007199254740993123456789");
      if (name === "sector-regime") assert.match(await page.locator("main").innerText(), /Negative source breadth/);
      if (name === "backtest-detail") {
        assert.equal(await page.locator(".backtest-chart svg[role=img]").count(), 2);
        assert.equal(await page.locator(".chart-data-details summary").count(), 1);
        for (const svg of await page.locator(".backtest-chart svg").all()) {
          const box = await svg.boundingBox(); assert.ok(box.width > 0 && box.x >= 0 && box.x + box.width <= width);
        }
        assert.equal(await page.locator(".backtest-metric-card").count(), 3);
        assert.match(await page.locator("main").innerText(),/BACKTEST_GRADE_READY=NO/);
      }
      const filename = `${name}-${size}-${width}x${height}.png`;
      await page.screenshot({ path:path.join(output,filename),fullPage:true });
      if (name.startsWith("portfolio")) {
        await copyFile(path.join(output,filename),path.join(portfolioOutput,filename));
        const text = await page.locator("main").innerText();
        assert.ok(text.includes("BOUNDED_RESEARCH_PORTFOLIO"));
        assert.equal(await page.getByRole("button",{name:/order|submit|execute|approve|cancel|replace|buy|sell/i}).count(),0);
        if (name === "portfolio-detail") {
          assert.ok(text.includes("10000000000000003"));
          for (const label of ["Increase target","Decrease target","Maintain target"]) assert.ok(text.includes(label));
          assert.ok(text.includes("not an order"));
        }
      }
      if (ordersRoutes.has(name)) {
        await copyFile(path.join(output,filename),path.join(ordersOutput,filename));
        const text = await page.locator("main").innerText();
        assert.ok(text.includes("BOUNDED_TRADING_CORE_SIMULATION"), `${name}: bounded scope`);
        assert.equal(await page.getByRole("button",{name:/submit|cancel|replace|retry|resubmit|approve|reject|resolve|reconcile now|sync broker|trade now/i}).count(),0, `${name}: read-only controls`);
        if (name === "order-detail") {
          assert.ok(text.includes("UNKNOWN"));
          assert.match(text,/Submission outcome is ambiguous/i);
          assert.ok(text.includes("AUTO_RESUBMIT=FORBIDDEN"));
          assert.ok(!text.includes("Order was not submitted"));
        }
        if (name === "batch-detail") assert.match(text,/internal OMS/i);
        if (name === "reconciliation") {
          assert.match(text,/historical/i);
          assert.ok(text.includes("DEMO-EXT-"));
        }
      }
      screenshots.push(filename); findings.push({route,size,width,height,overflow:false,synthetic:true});
    }
  }
  await page.setViewportSize({width:390,height:844});
  await page.goto(base+"/");
  await page.getByRole("link",{name:"Open Demo Workspace",exact:true}).first().click();
  await page.waitForURL(base+"/dashboard");
  const menu = page.getByRole("button",{name:"Open navigation menu"});
  await menu.focus(); await page.keyboard.press("Enter");
  const dialog = page.getByRole("dialog",{name:"Navigation"});
  assert.ok(await dialog.isVisible());
  await page.keyboard.press("Escape");
  assert.ok(!await dialog.isVisible());
  assert.ok(await menu.evaluate((element) => document.activeElement === element));
  await menu.click(); await dialog.getByRole("link",{name:"Research",exact:true}).click(); await page.waitForURL(base+"/research");
  await page.getByText("Recent published history",{exact:true}).first().click();
  await page.getByRole("tab",{name:"Universe",exact:true}).focus();
  await page.keyboard.press("End");
  assert.equal(await page.getByRole("tab",{name:"Sector / Regime",exact:true}).getAttribute("aria-selected"),"true");
  assert.ok(await page.getByRole("tabpanel").getByText("Sector / Regime history",{exact:true}).isVisible());
  await page.locator(".research-stage .button").first().click(); await page.waitForURL(base+routes[3][1]);
  const identity = page.locator(".snapshot-identity .sha-disclosure");
  await identity.locator("summary").click(); await identity.getByRole("button",{name:"Copy full SHA"}).click();
  assert.equal(await page.evaluate(() => navigator.clipboard.readText()), "a".repeat(64));
  assert.equal(await identity.getByRole("status").innerText(), "Copied exact value");
  await page.setViewportSize({width:1440,height:1000});
  await page.goto(base+routes[5][1]+"?rank_min=1");
  await page.getByRole("link",{name:/Inspect factor contributions/}).last().click();
  await page.waitForURL((url) => url.searchParams.get("entry") === "KOSPI:000003");
  await page.locator("#ranking-contributions .section-description").filter({hasText:"000003"}).waitFor();
  assert.equal(new URL(page.url()).searchParams.get("rank_min"),"1");
  assert.match(await page.locator("#ranking-contributions").innerText(),/1\/6/);
  await page.goto(base+routes[5][1]+"?cursor=invalid");
  await page.getByRole("button",{name:"Apply filters"}).click();
  assert.equal(new URL(page.url()).searchParams.has("cursor"),false);
  await page.goto(base+routes[5][1]+"?short_code=missing");
  assert.ok(await page.getByRole("status").filter({hasText:"조건에 맞는 결과 없음"}).count() > 0);
  await page.goto(base+`/backtests/${"6".repeat(64)}?selected_step=2`);
  assert.match(await page.locator("#backtest-fills-title").innerText(), /Step 2/);
  await page.goto(base+`/backtests/${"0".repeat(64)}`);
  assert.ok((await page.locator("main").innerText()).includes("missing or restricted"));
  await page.setViewportSize({width:1440,height:1000});
  await page.goto(base+"/dashboard");
  await page.locator(`.publication-exact-link[href="/portfolio/${"4".repeat(64)}"]:visible`).click();
  await page.waitForURL(base+`/portfolio/${"4".repeat(64)}`);
  const provenance = page.locator("main > .provenance");
  await provenance.locator(":scope > summary").click();
  await provenance.locator(".provenance-identity").getByRole("button",{name:"Copy full SHA"}).click();
  assert.equal(await page.evaluate(() => navigator.clipboard.readText()),"4".repeat(64));
  await page.goto(base+"/portfolio?limit=1");
  await page.getByRole("link",{name:"Next Portfolio history page",exact:true}).click();
  await page.locator(`a[href="/portfolio/${"5".repeat(64)}"]:visible`).first().waitFor();
  assert.equal(await page.getByRole("link",{name:"Open exact Portfolio",exact:true}).first().getAttribute("href"),`/portfolio/${"5".repeat(64)}`);
  await page.getByRole("link",{name:"Open exact Portfolio",exact:true}).first().click();
  await page.waitForURL(base+`/portfolio/${"5".repeat(64)}`);
  assert.match(await page.locator("main").innerText(),/Genesis/);
  await page.goto(base+"/portfolio?portfolio_id=missing");
  assert.match(await page.locator("main").innerText(),/No records match/);
  await page.goto(base+`/portfolio/${"4".repeat(64)}?child_limit=1`);
  await page.getByRole("link",{name:"Next holdings page",exact:true}).click();
  await page.waitForURL((url) => url.searchParams.has("holding_cursor"));
  await page.locator(".portfolio-table").filter({has:page.locator("caption",{hasText:"Research targets at signal-date CLOSE"})}).locator("tbody th").filter({hasText:"000002"}).waitFor();
  assert.equal(new URL(page.url()).searchParams.has("holding_cursor"),true);
  assert.match(await page.locator("#portfolio-holdings-title").locator("xpath=ancestor::section").innerText(),/000002/);
  await page.goto(base+`/portfolio/${"4".repeat(64)}?source_sector_label=${encodeURIComponent("  Cloud / Infra  ")}`);
  assert.equal(await page.locator('table').filter({has:page.locator('caption', {hasText:"Portfolio target value composition"})}).locator("tbody tr").count(),1);
  await page.setViewportSize({width:375,height:812});
  await page.goto(base+"/dashboard");
  await page.getByRole("button",{name:"Open navigation menu"}).click();
  await page.getByRole("dialog",{name:"Navigation"}).getByRole("link",{name:"Portfolio",exact:true}).click();
  await page.waitForURL(base+"/portfolio");
  assert.equal(await page.locator(".mobile-drawer .nav-link[aria-current]").getAttribute("href"),"/portfolio");
  await page.getByRole("button",{name:"Open navigation menu"}).click();
  await page.getByRole("dialog",{name:"Navigation"}).getByRole("link",{name:"Orders / OMS",exact:true}).click();
  await page.waitForURL(base+"/orders");
  assert.equal(await page.locator(".mobile-drawer .nav-link[aria-current]").getAttribute("href"),"/orders");
  await page.setViewportSize({width:1440,height:1000});
  await page.goto(base+"/dashboard");
  await page.locator(`.publication-exact-link[href="/orders/batches/${batchSha}"]:visible`).click();
  await page.waitForURL(base+`/orders/batches/${batchSha}`);
  await page.goto(base+`/orders/batches/${blockedBatchSha}`);
  assert.match(await page.locator("main").innerText(),/RISK_BLOCKED/);
  assert.match(await page.locator("main").innerText(),/PASS/);
  assert.match(await page.locator("main").innerText(),/BLOCKED/);
  await page.goto(base+`/orders/${orderSha}`);
  assert.ok(await page.locator(`a[href="/orders/batches/${batchSha}"]`).count() > 0);
  assert.match(await page.locator("main").innerText(),/SUBMISSION_STARTED/);
  assert.match(await page.locator("main").innerText(),/SUBMISSION_UNKNOWN/);
  await page.goto(base+`/orders?view=reconciliation&run_sha256=${runSha}`);
  assert.match(await page.locator("main").innerText(),/UNKNOWN_RESOLVED/);
  await page.goto(base+"/orders?limit=1");
  await page.getByRole("link",{name:"Next Batch history page",exact:true}).click();
  await page.waitForURL((url) => url.searchParams.has("cursor"));
  assert.ok(await page.locator(`a[href="/orders/batches/${blockedBatchSha}"]:visible`).count() > 0);
  await page.goto(base+"/orders?cursor=invalid");
  await page.getByRole("button",{name:"Apply Batch filters",exact:true}).click();
  assert.equal(new URL(page.url()).searchParams.has("cursor"),false);
  await page.locator('select[name="status"]').selectOption("NO_ACTION");
  await page.getByRole("button",{name:"Apply Batch filters",exact:true}).click();
  await page.waitForURL((url) => url.searchParams.get("status") === "NO_ACTION");
  await page.getByRole("link",{name:/Open exact Batch/}).first().click();
  await page.waitForURL(base+`/orders/batches/${"0".repeat(64)}`);
  assert.match(await page.locator("main").innerText(),/NO_ACTION/);
  assert.equal(await page.getByRole("link",{name:/Open exact internal Order/}).count(),0);
  await page.goto(base+`/orders/batches/${batchSha}?limit=1`);
  const batchProvenance = page.locator("main > .provenance");
  await batchProvenance.locator(":scope > summary").click();
  await batchProvenance.locator(".provenance-identity").getByRole("button",{name:"Copy full SHA"}).click();
  assert.equal(await page.evaluate(() => navigator.clipboard.readText()),batchSha);
  await page.getByRole("link",{name:"Next Batch items page",exact:true}).click();
  await page.waitForURL((url) => url.searchParams.has("cursor"));
  await page.getByRole("link",{name:/Open exact internal Order/}).first().click();
  await page.waitForURL((url) => url.pathname.startsWith("/orders/a") && !url.pathname.startsWith("/orders/batches"));
  await page.goto(base+`/orders/${orderSha}?limit=1`);
  await page.getByRole("link",{name:"Next Order events page",exact:true}).click();
  await page.waitForURL((url) => url.searchParams.has("cursor"));
  assert.match(await page.locator("main").innerText(),/SUBMISSION_UNKNOWN/);
  assert.match(await page.locator("#oms-state-title").locator("xpath=ancestor::section").innerText(),/UNKNOWN/);
  await page.locator('select[name="event_type"]').selectOption("SUBMISSION_STARTED");
  await page.getByRole("button",{name:"Apply event filters",exact:true}).click();
  await page.waitForURL((url) => url.searchParams.get("event_type") === "SUBMISSION_STARTED");
  assert.equal(new URL(page.url()).searchParams.has("cursor"),false);
  await page.goto(base+"/orders?view=reconciliation");
  await page.getByRole("link",{name:/Select exact run/}).first().click();
  await page.waitForURL((url) => url.searchParams.get("run_sha256") === runSha);
  await page.goto(base+`/orders?view=reconciliation&run_sha256=${runSha}&run_limit=1`);
  await page.getByRole("link",{name:"Next reconciliation findings page",exact:true}).click();
  await page.waitForURL((url) => url.searchParams.has("run_cursor"));
  const findingsForm = page.locator('form').filter({has:page.getByRole("button",{name:"Apply finding filters",exact:true})});
  await findingsForm.locator('select[name="run_finding_type"]').selectOption("UNKNOWN_RESOLVED");
  await findingsForm.getByRole("button",{name:"Apply finding filters",exact:true}).click();
  await page.waitForURL((url) => url.searchParams.get("run_finding_type") === "UNKNOWN_RESOLVED");
  assert.equal(new URL(page.url()).searchParams.has("run_cursor"),false);
  assert.match(await page.locator("main").innerText(),/UNKNOWN_RESOLVED/);
  await page.goto(base+`/orders/${"f".repeat(64)}`);
  assert.match(await page.locator("main").innerText(),/missing.*restricted/i);
  assert.equal(providerCalls,0,"Demo server must not call even a configured loopback API");
  assert.deepEqual(privateRequests,[]); assert.deepEqual(errors,[]);
  for (const filename of screenshots) assert.ok((await stat(path.join(output,filename))).size > 0);
  await writeFile(path.join(output,"acceptance.json"),JSON.stringify({ gitSha,mode:"VERCEL_ENV=preview",providerCalls,findings,screenshots },null,2));
  await writeFile(path.join(portfolioOutput,"acceptance.json"),JSON.stringify({gitSha,providerCalls,findings:findings.filter((f) => f.route.startsWith("/portfolio")),screenshots:screenshots.filter((f) => f.startsWith("portfolio"))},null,2));
  const orderScreenshots = screenshots.filter((f) => [...ordersRoutes].some((name) => f.startsWith(name+"-")));
  assert.equal(orderScreenshots.length,16);
  for (const filename of orderScreenshots) assert.ok((await stat(path.join(ordersOutput,filename))).size > 0);
  await writeFile(path.join(ordersOutput,"acceptance.json"),JSON.stringify({gitSha,providerCalls,privateRequests,findings:findings.filter((f) => f.route.startsWith("/orders")),screenshots:orderScreenshots},null,2));
  console.log("PHASE11E_ORDERS_OMS_BROWSER_ACCEPTANCE=PASS PHASE11D_PORTFOLIO_BROWSER_ACCEPTANCE=PASS WEB_V1_BROWSER_ACCEPTANCE=PASS SYNTHETIC_PROVIDER_CALLS=0 RESPONSIVE_OVERFLOW=PASS DRAWER=PASS EXACT_COPY=PASS");
} finally {
  if (browser) await browser.close();
  next.kill("SIGTERM");
  await new Promise((resolve) => { if (next.exitCode !== null) return resolve(); next.once("exit",resolve); });
  await new Promise((resolve) => privateApi.close(resolve));
}
