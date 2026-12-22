// Writes packages/shared/src/tokens.ts from the web's token CSS. Run from apps/mobile: `npm run tokens`
// (Node 22.18+ runs TypeScript directly). `--check` exits 1 when the file is out of date.
import { readFileSync, writeFileSync } from "node:fs";
import { dirname, join } from "node:path";
import { fileURLToPath } from "node:url";
import { buildTokens } from "../src/tokensgen.ts";

const root = join(dirname(fileURLToPath(import.meta.url)), "../../..");
const web = join(root, "apps/web/src");
const out = join(root, "packages/shared/src/tokens.ts");
const text = buildTokens(readFileSync(join(web, "tokens.css"), "utf8"), readFileSync(join(web, "v4tokens.css"), "utf8"),
  ...["hues.css", "tones.css", "potbar.css"].map((f) => readFileSync(join(web, "components", f), "utf8")) as [string, string, string]);
if (process.argv.includes("--check")) {
  if (readFileSync(out, "utf8") !== text) { console.error("tokens.ts is out of date: run `npm run tokens` in apps/mobile"); process.exit(1); }
} else writeFileSync(out, text);
