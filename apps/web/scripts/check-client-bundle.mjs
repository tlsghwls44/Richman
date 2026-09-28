import { readdir, readFile } from "node:fs/promises";
import { join } from "node:path";

const markers = [
  "RICHMAN_CI_PRIVATE_CANARY",
  process.env.KIS_PAPER_APP_KEY,
  process.env.KIS_PAPER_APP_SECRET,
  process.env.DATABASE_URL,
  process.env.RICHMAN_CI_AUTHORIZATION_HEADER,
  process.env.KIS_PAPER_ACCOUNT_NUMBER,
  process.env.KIS_PAPER_ACCOUNT_PRODUCT_CODE,
].filter((value) => typeof value === "string" && value.length >= 4);

async function inspect(directory, htmlOnly = false) {
  for (const entry of await readdir(directory, { withFileTypes: true })) {
    const path = join(directory, entry.name);
    if (entry.isDirectory()) await inspect(path, htmlOnly);
    else if (/\.(js|json|map|html)$/.test(entry.name) && (!htmlOnly || entry.name.endsWith(".html"))) {
      const content = await readFile(path, "utf8");
      if (markers.some((marker) => content.includes(marker))) {
        throw new Error("Server-only canary found in client assets or rendered HTML");
      }
    }
  }
}
await inspect(".next/static");
await inspect(".next/server/app", true);
console.log("CLIENT_SECRET_ISOLATION=PASS");
