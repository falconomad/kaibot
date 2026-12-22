// Mobile audit follow-ups (owner, 4 Dec 2026): the chart's scale in millions, the experiment tag's flask on the word's
// line, and a run's name kept whole in Settings' runs table.
import { describe, expect, it, vi } from "vitest";
import css from "./app.css?raw";
import { tick } from "./components/PotChart";
import { Settings } from "./pages/Settings";
import { ctxFor, paperRun, render } from "./pages/testkit";

vi.mock("./lib/api", () => import("./pages/testkit-api"));

describe("the chart's scale", () => {
  it("a million and up reads in millions, never \"$1000k\"", () => {
    expect(tick(1_000_000, 500_000)).toBe("$1.0M");
    expect(tick(1_500_000, 500_000)).toBe("$1.5M");
    expect(tick(1_250_000, 50_000)).toBe("$1.25M");
    expect(tick(2_000_000, 1_000_000)).toBe("$2M");
  });
  it("below a million it is unchanged: thousands on a whole-thousand step, dollars otherwise", () => {
    expect(tick(500_000, 500_000)).toBe("$500k");
    expect(tick(0, 500_000)).toBe("$0k");
    expect(tick(10_150, 50)).toBe("$10,150");
  });
  it("labels on one axis never repeat", () => {
    for (const step of [5_000, 20_000, 50_000, 100_000, 200_000, 500_000]) {
      const labels = Array.from({ length: 6 }, (_, i) => tick(1_000_000 + i * step, step));
      expect(new Set(labels).size).toBe(labels.length);
    }
  });
});

describe("the experiment tag", () => {
  it("never parts its flask from its word", () => {
    expect(css).toMatch(/\.row-tag \{[^}]*white-space: nowrap; \}/);
  });
  it("on the narrowest phones it is compact enough to sit beside a six-figure value (~90 px column at 320 px)", () => {
    const tiny = /@media \(max-width: 360px\) \{\n {2}\.row-tag \{([^}]*)\}\n {2}\.row-tag::before \{([^}]*)\}/.exec(css);
    expect(tiny?.[1]).toMatch(/padding: var\(--sp-hair\) var\(--sp-1\); font-size: var\(--t-cap\); letter-spacing: 0;/);
    expect(tiny?.[2]).toMatch(/width: 12px; height: 12px; margin-right: var\(--sp-1\);/);
  });
});

describe("Settings' runs", () => {
  it("S7-26 (#1659): a run's name and status are rows of their own, never a table cut at 390 px", () => {
    const html = render(<Settings />, { ctx: ctxFor(paperRun()), path: "/settings?s=runs", route: "/settings" });
    expect(html).toMatch(/<ul class="lc" aria-label="All runs">/);
    expect(html).not.toContain("<table");
  });
});

// Found in the 375 / 414 px pass of the mobile audit.
import listsCss from "./pages/lists.css?raw";
import { shortHost } from "./pages/Safety";

describe("375 / 414 px pass", () => {
  it("Engine shows the host whole; only a very long one is cut, with an ellipsis", () => {
    expect(shortHost("kai-macbook.local")).toBe("kai-macbook.local"); // was "kai-macbook.loca"
    expect(shortHost("a-very-long-hostname.example.internal")).toBe("a-very-long-hostname.ex…");
    expect(shortHost(undefined)).toBe("");
  });
  it("a search field and its button: the button goes under the field before the placeholder is cut", () => {
    expect(listsCss).toMatch(/\n\.kb-search \{ flex: 1 1 260px;/);
    expect(listsCss).toMatch(/\.kb-search input \{ text-overflow: ellipsis;/);
    expect(listsCss).toMatch(/\.kb-ml-addrow > \.kb-search \{ flex: 1 1 220px; \}/);
  });
});
