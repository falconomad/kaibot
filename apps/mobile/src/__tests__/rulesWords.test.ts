// The app never writes its own sentences: every sentence typed in a Rules screen stands in the web's code too (its pages, its
// components or the shared modules). A change of words on the web that is not made here fails this test.
import { readFileSync, readdirSync, statSync } from "fs";
import { join } from "path";

const files = (dir: string): string[] => readdirSync(dir).flatMap((f) => { const p = join(dir, f); return statSync(p).isDirectory() ? files(p) : /\.tsx?$/.test(f) && !/\.test\./.test(f) ? [p] : []; });
/** Letters only, so markup, quotes and line breaks between the words do not matter. */
const plain = (s: string, tags = true, holes = true) => (tags ? s.replace(/<[^<>]*>/g, " ") : s).replace(/&[a-z]+;/g, " ").replace(holes ? /\$?\{[^{}]*\}/g : /\$\{[^{}]*\}/g, " ").replace(/[^A-Za-z]+/g, " ").toLowerCase();
const code = files(join(__dirname, "../../../web/src")).map((f) => readFileSync(f, "utf8")).join("\n");
// with and without what stands between < > and { }: a sentence may have a <b> or a figure in it, or stand inside either
const web = [[true, true], [true, false], [false, true], [false, false]].map(([a, b]) => plain(code, a, b)).join("\n");

/** What only the phone says: the names a screen reader needs where the web has a landmark or its own markup. */
const OWN = ["Rules and lists", "Your rule so far", "Open its settings", "Back to My lists", "Opens in the browser", "To change this list edit it in My lists", "Couldn t load this rule", "Undo the level change", "the real money review", "blue the rule dotted the same amount in SPY"];

const said = (src: string): string[] => {
  const own = src.replace(/\/\*[\s\S]*?\*\//g, "").replace(/(^|[^:])\/\/.*$/gm, "$1").replace(/^import .*$/gm, "");
  const out: string[] = [];
  for (const m of own.matchAll(/"((?:[^"\\\n]|\\.)*)"|`([^`]*)`|>([^<>{}]+)</g)) out.push(...(m[1] ?? m[2] ?? m[3]).split(/\$\{(?:[^{}]|\{[^{}]*\})*\}|["`]/));
  return out;
};
test("every sentence of the Rules screens is the web's", () => {
  const missing = files(join(__dirname, "../rules")).flatMap((f) => said(readFileSync(f, "utf8")).filter((s) => (s.match(/[A-Za-z]{2,}/g) ?? []).length >= 4 && /[a-z] [a-z]/.test(s) && !/[=;]|=>/.test(s))
    .map((s) => plain(s).trim()).filter((s) => !web.includes(s) && !OWN.some((o) => s.includes(plain(o).trim()))).map((s) => `${f.split("/").pop()}: ${s}`));
  expect(missing).toEqual([]);
});
