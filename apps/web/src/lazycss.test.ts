// A page is a chunk of its own with its own stylesheets. A class styled only in another page's stylesheet looks right
// after that page has been opened and wrong before: "Show table" was a grey pill until Results had loaded (23 Dec 2026).
// For every chunk (each `import()` target, and the first load) this follows the static imports, and names each class in a
// className that has a style somewhere, but in no stylesheet the chunk brings along.
import ts from "typescript";
import { describe, expect, it } from "vitest";

const code = import.meta.glob(["./**/*.{ts,tsx}", "!./**/*.test.{ts,tsx}", "!./a11y/**", "!./pages/testkit*"], { query: "?raw", import: "default", eager: true }) as Record<string, string>;
const sheets = import.meta.glob("./**/*.css", { query: "?raw", import: "default", eager: true }) as Record<string, string>;

/** The selectors of a stylesheet, each as the classes it asks for (`.gc.narrow b` asks for gc and narrow). */
export function selectors(css: string): string[][] {
  const plain = css.replace(/\/\*[\s\S]*?\*\//g, "").replace(/"[^"]*"/g, "").replace(/:not\([^)]*\)/g, "");
  return [...plain.matchAll(/([^{};]*)\{/g)].flatMap((m) => m[1].split(",")).map((x) => [...x.matchAll(/\.([a-z][\w-]*)/gi)].map((c) => c[1])).filter((x) => x.length > 0);
}
interface Module { statics: string[]; lazy: string[]; classes: Set<string> }
/** What a file imports, statically and with import(), and the whole class names written in its className attributes. */
export function read(source: string, name = "x.tsx"): Module {
  const out: Module = { statics: [], lazy: [], classes: new Set() };
  /** `open`: a piece of a template that touches a ${}: its first or last word is only part of a name. */
  const words = (s: string, cutStart = false, cutEnd = false) => {
    const w = s.split(/\s+/);
    if (cutStart) w.shift();
    if (cutEnd) w.pop();
    for (const c of w) if (c) out.classes.add(c);
  };
  const strings = (n: ts.Node): void => {
    // the condition of a choice is not a class: only its two answers
    if (ts.isConditionalExpression(n)) { strings(n.whenTrue); strings(n.whenFalse); return; }
    if (ts.isBinaryExpression(n) && n.operatorToken.kind === ts.SyntaxKind.AmpersandAmpersandToken) return strings(n.right);
    if (ts.isBinaryExpression(n) && /^[=!]==?$/.test(n.operatorToken.getText(file))) return;
    if (ts.isElementAccessExpression(n)) return;
    if (ts.isStringLiteral(n) || ts.isNoSubstitutionTemplateLiteral(n)) return words(n.text);
    if (ts.isTemplateExpression(n)) {
      words(n.head.text, false, true);
      n.templateSpans.forEach((s, i) => { strings(s.expression); words(s.literal.text, true, i < n.templateSpans.length - 1); });
      return;
    }
    ts.forEachChild(n, strings);
  };
  const file = ts.createSourceFile(name, source, ts.ScriptTarget.Latest, true, name.endsWith("x") ? ts.ScriptKind.TSX : ts.ScriptKind.TS);
  const visit = (n: ts.Node): void => {
    if ((ts.isImportDeclaration(n) && !n.importClause?.isTypeOnly || ts.isExportDeclaration(n) && !n.isTypeOnly) && n.moduleSpecifier && ts.isStringLiteral(n.moduleSpecifier)) out.statics.push(n.moduleSpecifier.text);
    if (ts.isCallExpression(n) && n.expression.kind === ts.SyntaxKind.ImportKeyword && ts.isStringLiteral(n.arguments[0])) out.lazy.push(n.arguments[0].text);
    if (ts.isJsxAttribute(n) && n.name.getText(file) === "className" && n.initializer) strings(n.initializer);
    ts.forEachChild(n, visit);
  };
  visit(file);
  return out;
}

const place = (from: string, to: string) => {
  if (!to.startsWith(".")) return null;
  const parts = from.split("/").slice(0, -1);
  for (const p of to.replace(/\?.*$/, "").split("/")) { if (p === "..") parts.pop(); else if (p !== ".") parts.push(p); }
  const base = parts.join("/");
  return ["", ".ts", ".tsx", "/index.ts", "/index.tsx"].map((e) => base + e).find((f) => f in code || f in sheets) ?? null;
};
const modules = Object.fromEntries(Object.entries(code).map(([f, s]) => [f, read(s, f)]));
const rules = Object.fromEntries(Object.entries(sheets).map(([f, s]) => [f, selectors(s)]));
/** Everything one chunk brings along: the files its static imports reach. */
function reach(start: string): Set<string> {
  const seen = new Set<string>(), todo = [start];
  for (let f = todo.pop(); f; f = todo.pop()) {
    if (seen.has(f)) continue;
    seen.add(f);
    for (const i of modules[f]?.statics ?? []) { const p = place(f, i); if (p) todo.push(p); }
  }
  return seen;
}

describe("a page brings the styles of its own classes", () => {
  it("reads classes, choices and templates", () => {
    const m = read('import "./a.css"; import type { T } from "./t"; const L = lazy(() => import("./L")); <i className="a b" />; <i className={on === "no" ? "c" : `d d-${x} ${y && "e"} f`} />;');
    expect([...m.classes]).toEqual(["a", "b", "c", "d", "e", "f"]);
    expect([m.statics, m.lazy]).toEqual([["./a.css"], ["./L"]]);
    expect(selectors("/* .no */ @media (x) { .a > .b:hover { top: .5px; } } .c.d:not(.x), .e { }")).toEqual([["a", "b"], ["c", "d"], ["e"]]);
  });
  it("no class is styled only in a stylesheet of another page", () => {
    const MAIN = "./main.tsx", lazies = (f: string) => (modules[f]?.lazy ?? []).map((l) => place(f, l)).filter((p): p is string => !!p && p in code);
    const roots = [...new Set([MAIN, ...Object.keys(modules).flatMap(lazies)])], files = new Map(roots.map((r) => [r, reach(r)]));
    expect(roots.length).toBeGreaterThan(20);
    const own = (r: string) => [...files.get(r)!].filter((f) => f in rules);
    // the stylesheets that are there whenever a chunk is: its own, and those every chunk that asks for it has too
    const parents = new Map(roots.map((r) => [r, roots.filter((p) => [...files.get(p)!].some((f) => lazies(f).includes(r)))]));
    const have = new Map(roots.map((r) => [r, new Set(r === MAIN ? own(MAIN) : Object.keys(rules))]));
    for (let changed = true; changed;) {
      changed = false;
      for (const r of roots) if (r !== MAIN) {
        const ps = parents.get(r)!, next = new Set([...own(MAIN), ...own(r), ...Object.keys(rules).filter((c) => ps.length > 0 && ps.every((p) => have.get(p)!.has(c)))]);
        if (next.size < have.get(r)!.size) { have.set(r, next); changed = true; }
      }
    }
    const missing = new Map<string, string[]>();
    const has = (sheet: string, c: string) => rules[sheet].some((x) => x.includes(c));
    for (const r of roots) for (const f of files.get(r)!) {
      if (r !== MAIN && files.get(MAIN)!.has(f)) continue; // the first load is looked at once, as itself
      const later = new Set(lazies(f).flatMap(own)); // a file may leave a style to its own lazy part (PageSkeleton)
      const used = new Set([...files.get(MAIN)!, ...files.get(r)!].flatMap((x) => [...(modules[x]?.classes ?? [])]));
      for (const c of modules[f]?.classes ?? []) {
        // a rule for the same word on something else (`.gc.narrow`) is not this class's style
        const at = Object.keys(rules).filter((k) => rules[k].some((x) => x.includes(c) && x.every((o) => used.has(o))));
        if (at.length && !Object.keys(rules).some((k) => (have.get(r)!.has(k) || later.has(k)) && has(k, c))) { const k = `${f}: .${c} has its style only in ${at.join(", ")}`; missing.set(k, [...missing.get(k) ?? [], r]); }
      }
    }
    expect([...missing].map(([what, on]) => `${what}; not loaded by ${on.join(", ")}`).sort()).toEqual([]);
  });
});
