// Vercel runs api/*.ts as plain ES modules, one file each, not bundled: Node needs the full file name in an import, so "./_png" crashes
// the whole route in production (22 Dec 2026: every company logo; before it, the extended-hours prices) while vitest and
// the build stay green. Follows every relative import from api/ to the last file.
import { readFileSync, readdirSync } from "node:fs";
import { dirname, join, resolve } from "node:path";
import { expect, it } from "vitest";

const api = resolve(__dirname, "../api");

it("every relative import a Vercel route reaches names its file with .js", () => {
  const todo = readdirSync(api).filter((f) => f.endsWith(".ts")).map((f) => join(api, f)), seen = new Set<string>(), bad: string[] = [];
  while (todo.length) {
    const file = todo.pop()!;
    if (seen.has(file)) continue;
    seen.add(file);
    for (const m of readFileSync(file, "utf8").matchAll(/^(?:import|export)\s(?!type\s)[^;]*?["'](\.{1,2}\/[^"']+)["']/gm)) {
      if (!m[1].endsWith(".js")) { bad.push(`${file.slice(api.length - 3)}: ${m[1]}`); continue; }
      todo.push(join(dirname(file), m[1].replace(/\.js$/, ".ts")));
    }
  }
  expect(seen.size).toBeGreaterThan(8);
  expect(bad).toEqual([]);
});
