// Vercel runs api/*.ts as plain ES modules, one file each, not bundled: Node needs the full file name in an import, so "./_png" crashes
// the whole route in production (22 Dec 2026: every company logo; before it, the extended-hours prices) while vitest and
// the build stay green. Follows every relative import from api/ to the last file.
import { expect, it } from "vitest";

const sources = {
  ...import.meta.glob("../api/*.ts", { query: "?raw", import: "default", eager: true }),
  ...import.meta.glob("./lib/*.ts", { query: "?raw", import: "default", eager: true }),
  ...import.meta.glob("./data/*.ts", { query: "?raw", import: "default", eager: true }),
} as Record<string, string>;
const join = (from: string, to: string) => new URL(to, `file:///web/src/${from}`).pathname.replace("/web/src/", "./").replace("/web/api/", "../api/");

it("every relative import a Vercel route reaches names its file with .js", () => {
  const todo = Object.keys(sources).filter((f) => f.startsWith("../api/")), routes = todo.length, seen = new Set<string>(), bad: string[] = [];
  while (todo.length) {
    const file = todo.pop()!;
    if (seen.has(file)) continue;
    seen.add(file);
    expect(sources[file], file).toBeTypeOf("string");
    for (const m of sources[file].matchAll(/^(?:import|export)\s(?!type\s)[^;]*?["'](\.{1,2}\/[^"']+)["']/gm)) {
      if (m[1].endsWith(".js")) todo.push(join(file, m[1].replace(/\.js$/, ".ts")));
      else bad.push(`${file}: ${m[1]}`);
    }
  }
  expect(routes).toBeGreaterThan(5);
  expect(seen.size).toBeGreaterThan(routes); // it did follow imports out of api/
  expect(bad).toEqual([]);
});
