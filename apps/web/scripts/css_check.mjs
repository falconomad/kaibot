// The built stylesheet keeps what the browsers need (#1664, audit 7 D7-5). Runs at the end of `npm run build`.
// The minifier once merged `backdrop-filter` and `-webkit-backdrop-filter` into the prefixed one alone, so the header
// and tab bar were not blurred in Chrome, Edge or Firefox. Node only.
//
//   node scripts/css_check.mjs [--dist dist]
import { existsSync, readdirSync, readFileSync } from "node:fs";
import { join, resolve, dirname } from "node:path";
import { fileURLToPath } from "node:url";

export function check(dist) {
  const dir = join(dist, "assets");
  if (!existsSync(dir)) return ["no build: dist/assets is missing"];
  const css = readdirSync(dir).filter((f) => f.endsWith(".css")).map((f) => readFileSync(join(dir, f), "utf8")).join("\n");
  const bad = [];
  const std = (css.match(/(?<![-\w])backdrop-filter:\s*blur/g) ?? []).length;
  const pre = (css.match(/-webkit-backdrop-filter:\s*blur/g) ?? []).length;
  if (std < 2) bad.push(`the standard backdrop-filter is in the build ${std} times (the header and the tab bar need it; -webkit- only: ${pre})`);
  if (pre < 2) bad.push(`-webkit-backdrop-filter is in the build ${pre} times (older Safari needs it)`);
  return bad;
}

if (process.argv[1] && resolve(process.argv[1]) === fileURLToPath(import.meta.url)) {
  const i = process.argv.indexOf("--dist");
  const dist = resolve(i > 0 ? process.argv[i + 1] : join(dirname(fileURLToPath(import.meta.url)), "..", "dist"));
  const bad = check(dist);
  if (bad.length) { for (const b of bad) console.error(`css check: ${b}`); process.exit(1); }
  console.log("css check: backdrop-filter kept, prefixed and standard");
}
