// #1370: the word list (docs/design/content_guide.md, #1327). Every page of the dashboard, in its four states
// (loading, error, empty, with data), and the shell around it: no word of the guide's "never" rows reaches the screen,
// an aria-label, a title or an alt text, except inside the Technical details fold on Safety (guide section 8) and the
// retired day-rule pages (kept behind one row until they go; owner's choice on #1321).
import { describe, expect, it, vi } from "vitest";
import { Shell } from "./components/Shell";
import { NEVER, bannedWords, withoutTechnical } from "./lib/words";
import { PAGES, loadedCtx, run, type Page } from "./a11y/fixtures";
import { boom, ctxFor, emptyOverview, render, type Seed } from "./pages/testkit";
import type { RunCtx } from "./components/Shell";

vi.mock("./lib/api", () => import("./pages/testkit-api"));
vi.stubGlobal("localStorage", { getItem: () => null, setItem: () => {} });

/** Joined, so a failure prints every hit in full. */
const none = (html: string) => expect(bannedWords(html).join("\n")).toBe("");
const at = (p: Page, seeds: Seed[] = [], ctx?: RunCtx) => render(p.el, { path: p.path, route: p.route, children: p.children, seeds, ctx });

describe("the check itself", () => {
  it("finds a listed word in text and in what a screen reader reads, with the word to use", () => {
    expect(bannedWords("<p>Flatten and stop</p>")[0]).toContain("Sell everything and end the run");
    expect(bannedWords('<button aria-label="Watchdog">x</button>')).toHaveLength(1);
    expect(bannedWords('<span title="code: trend_momentum">Trend momentum</span>')).toHaveLength(1);
    expect(bannedWords("<p>9 sh</p>")).toHaveLength(1);
    expect(bannedWords("<p>All good. kaibo is running.</p>")).toEqual([]);
  });
  it("leaves the Technical details fold out, nested folds included, and nothing after it", () => {
    const fold = '<details class="acc"><summary><span class="acc-title">Technical details</span></summary>'
      + '<details><summary>Inner</summary>fingerprint</details>code sha</details><p>after</p>';
    expect(withoutTechnical(fold)).toBe("<p>after</p>");
    expect(bannedWords(fold)).toEqual([]);
    expect(bannedWords(`${fold}<p>Watchdog</p>`)).toHaveLength(1);
  });
  it("S7-11 (#1651): the engineer words audit 7 found on screen are on the list", () => {
    for (const w of ["Average gap 52.4 bp a session (allowed: 10 bp)", "They will come directly from the database (#1349).",
      "Ready (paper keys in Vault)", "no: see docs/ops/failsafe.md", "Alpaca paper account · data on Supabase"])
      expect(bannedWords(`<p>${w}</p>`)).toHaveLength(1);
    expect(bannedWords("<p>Average gap 0.52% a day (allowed: 0.10%)</p>")).toEqual([]);
  });
  it("one entry per word, each with the word to use", () => {
    for (const b of NEVER) expect(b.say.length).toBeGreaterThan(2);
  });
});

for (const p of PAGES) {
  describe(`${p.name}: no word of the list on screen`, () => {
    it("while it loads", () => none(at(p)));
    it("when its data could not be read", () => none(at(p, p.keys.map((key) => ({ key, error: boom() })))));
    it("with nothing to show yet", () => none(at(p, p.empty, ctxFor(run, { overview: emptyOverview(run) }))));
    it("with data", () => none(at(p, p.loaded, loadedCtx())));
  });
}

describe("the shell (header chip, navigation)", () => {
  const seeds = (o: unknown): Seed[] => [{ key: ["runs"], data: [run] }, { key: ["overview", 1], data: o }];
  it("loaded", () => none(render(<Shell />, { seeds: seeds(loadedCtx().overview) })));
  it("loading", () => none(render(<Shell />, { seeds: [{ key: ["runs"], data: [run] }] })));
});
