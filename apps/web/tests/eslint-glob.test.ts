import { mkdtempSync, mkdirSync, rmSync } from "node:fs";
import { createRequire } from "node:module";
import path from "node:path";
import { expect, it } from "vitest";

const require = createRequire(import.meta.url);
const { getRootDirs } = require("@next/eslint-plugin-next/dist/utils/get-root-dirs") as {
  getRootDirs: (context: { cwd: string; settings: { next?: { rootDir: string | string[] } } }) => string[];
};

it("retains Next ESLint literal, brace and array directory glob behavior", () => {
  const temporaryParent = path.resolve("node_modules");
  const root = mkdtempSync(path.join(temporaryParent, ".richman-eslint-glob-"));
  try {
    for (const directory of ["web", "api", "other"]) {
      mkdirSync(path.join(root, directory));
    }
    const normalized = root.replaceAll("\\", "/");
    const dirs = (rootDir: string | string[]) => getRootDirs({
      cwd: root, settings: { next: { rootDir } },
    }).map((directory) => path.basename(directory)).sort();
    expect(getRootDirs({ cwd: root, settings: {} })).toEqual([root]);
    expect(dirs(`${normalized}/web`)).toEqual(["web"]);
    expect(dirs(`${normalized}/{web,api}`)).toEqual(["api", "web"]);
    expect(dirs([`${normalized}/web`, `${normalized}/api`])).toEqual(["api", "web"]);
  } finally {
    expect(path.dirname(path.resolve(root))).toBe(temporaryParent);
    expect(path.basename(root)).toMatch(/^\.richman-eslint-glob-/);
    rmSync(root, { recursive: true, force: true });
  }
});
