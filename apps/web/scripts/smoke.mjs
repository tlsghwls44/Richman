import { spawn } from "node:child_process";

const child = spawn(process.execPath, ["node_modules/next/dist/bin/next", "start", "-p", "3100"], {
  stdio: "inherit",
  env: { ...process.env, API_BASE_URL: "" },
});
try {
  let html = "";
  for (let attempt = 0; attempt < 60; attempt++) {
    if (child.exitCode !== null) throw new Error("Frontend process exited");
    try {
      const response = await fetch("http://127.0.0.1:3100", { signal: AbortSignal.timeout(2000) });
      if (response.ok) {
        html = await response.text();
        break;
      }
    } catch { /* Wait for startup, without changing the outcome. */ }
    await new Promise((resolve) => setTimeout(resolve, 250));
  }
  if (!html.includes("Richman") || !html.includes("DISABLED") || !html.includes("Not connected")) {
    throw new Error("Frontend startup/status smoke failed");
  }
  if (!process.env.GIT_SHA || !html.includes(process.env.GIT_SHA)) {
    throw new Error("Frontend Git SHA mismatch");
  }
  console.log("FRONTEND_STARTUP=PASS VERSION_TRACEABILITY=PASS");
} finally {
  child.kill("SIGTERM");
}
