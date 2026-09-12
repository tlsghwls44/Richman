import { readdir, readFile } from "node:fs/promises";
import { join } from "node:path";

const marker = "RICHMAN_CI_PRIVATE_CANARY";
async function inspect(directory) {
  for (const entry of await readdir(directory, { withFileTypes: true })) {
    const path = join(directory, entry.name);
    if (entry.isDirectory()) await inspect(path);
    else if (/\.(js|json|map|html)$/.test(entry.name)) {
      if ((await readFile(path, "utf8")).includes(marker)) {
        throw new Error("Server-only canary found in client assets");
      }
    }
  }
}
await inspect(".next/static");
console.log("CLIENT_SECRET_ISOLATION=PASS");
