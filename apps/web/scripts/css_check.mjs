// The built stylesheet blurs nothing behind itself (Product, 22 Dec 2026; it replaces #1664's check that the blur was
// kept). A backdrop blur behind the header and the tab bar is worked out again in every frame that something moves under
// them: each scroll and each change of page. Both bars are opaque now, in the colour they had over the page. Runs at the
// end of `npm run build`. Node only.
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
  const n = (css.match(/backdrop-filter:\s*(?!none)/g) ?? []).length;
  if (n) bad.push(`backdrop-filter is in the build ${n} times: use an opaque surface (--paper, --surface)`);
  return bad;
}

if (process.argv[1] && resolve(process.argv[1]) === fileURLToPath(import.meta.url)) {
  const i = process.argv.indexOf("--dist");
  const dist = resolve(i > 0 ? process.argv[i + 1] : join(dirname(fileURLToPath(import.meta.url)), "..", "dist"));
  const bad = check(dist);
  if (bad.length) { for (const b of bad) console.error(`css check: ${b}`); process.exit(1); }
  console.log("css check: no backdrop-filter");
}
