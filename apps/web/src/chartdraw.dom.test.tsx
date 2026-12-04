// @vitest-environment jsdom
// Charts draw in on mount (owner, 4 Dec 2026): each time a chart appears (first visit, reload, coming back to the page),
// the pot line draws left to right and the bars and zones grow from their left edge, in --d-draw (600-900 ms, ease-out).
// A new value (a poll, a live price) never replays the draw, and with reduced motion there is none.
import { act } from "react";
import { createRoot, type Root } from "react-dom/client";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import css from "./app.css?raw";
import tokens from "./tokens.css?raw";
import { PotChart } from "./components/PotChart";
import { Meter } from "./components/Shell";
import { Ladder } from "./pages/TradeDetail";
import { DayBar } from "./pages/StrategyShared";
import { resetMotionMemo } from "./lib/motion";

vi.mock("./lib/api", () => import("./pages/testkit-api"));

(globalThis as { IS_REACT_ACT_ENVIRONMENT?: boolean }).IS_REACT_ACT_ENVIRONMENT = true;
let root: Root | null = null;
let reduce = false;
beforeEach(() => {
  reduce = false; resetMotionMemo();
  window.matchMedia = ((q: string) => ({ get matches() { return reduce && /prefers-reduced-motion/.test(q); }, media: q, onchange: null,
    addEventListener() {}, removeEventListener() {}, addListener() {}, removeListener() {}, dispatchEvent: () => false })) as unknown as typeof window.matchMedia;
});
afterEach(async () => { await act(async () => root?.unmount()); root = null; });
async function mount(ui: React.ReactElement) {
  document.body.innerHTML = '<div id="r"></div>';
  root = createRoot(document.getElementById("r")!);
  await act(async () => root!.render(ui));
}
const series = (last: number) => [{ session: "2026-11-12", pot: 10000, spy: 10000 }, { session: "2026-11-13", pot: 10050, spy: 10020 },
  { session: "2026-11-14", pot: last, spy: 10030 }] as never;
const clip = () => document.querySelector("clipPath#kb-potdraw rect.chart-draw");
const trade = { entry_px: 100, stop_px: 94, target_px: 112, exit_px: 104 } as never;

describe("the pot chart draws in on mount", () => {
  it("on every mount, not only the first of the app (navigating away and back remounts it)", async () => {
    await mount(<PotChart data={series(10080)} start={10000} />);
    expect(clip()).not.toBeNull();
    await act(async () => root!.unmount());
    await mount(<PotChart data={series(10080)} start={10000} />);
    expect(clip()).not.toBeNull();
  });
  it("when its data arrives after the mount (the empty state first), the draw runs then", async () => {
    await mount(<PotChart data={[] as never} start={10000} />);
    expect(clip()).toBeNull();
    await act(async () => root!.render(<PotChart data={series(10080)} start={10000} />));
    expect(clip()).not.toBeNull();
  });
  it("a new value keeps the same clip element, so the draw is not replayed (the paths morph instead)", async () => {
    await mount(<PotChart data={series(10080)} start={10000} />);
    const before = clip();
    await act(async () => root!.render(<PotChart data={series(10120)} start={10000} />));
    expect(clip()).toBe(before);
    expect(document.querySelectorAll("path.morph").length).toBe(3);
  });
  it("with reduced motion there is no draw at all", async () => {
    reduce = true;
    await mount(<PotChart data={series(10080)} start={10000} />);
    expect(clip()).toBeNull();
    expect(document.querySelector("svg path.morph")).not.toBeNull(); // the line itself is there, whole
  });
});

describe("the other graphs grow in on mount", () => {
  it("the trade's price ladder, the day bar and the limit meters carry the grow-in", async () => {
    await mount(<><div className="ladder-in"><Ladder t={trade} /></div><DayBar body={{ timing: { entry_start: "09:45", entry_end: "15:30", event_window_min: 15 } } as never} />
      <Meter label="Run drawdown" value="1.0 / 8.0%" frac={0.12} /></>);
    expect(document.querySelectorAll("svg .chart-grow").length).toBe(2); // the day bar's window and quiet time
    expect(document.querySelectorAll(".ladder-in svg line").length).toBe(4); // the ladder's four price lines
    expect(css).toMatch(/\.ladder-in svg :is\(rect, line\) \{[^}]*animation: kb-grow-in var\(--d-draw\) var\(--ease\) backwards/);
    expect(css).toMatch(/\.ladder-in svg :is\(text, path\) \{ animation: kb-fade/);
    expect(document.querySelector(".meter .bar i")).not.toBeNull();
  });
});

describe("the motion itself (CSS)", () => {
  const ms = Number(tokens.match(/--d-draw: (\d+)ms/)![1]);
  it("lasts 600-900 ms with the ease-out curve", () => {
    expect(ms).toBeGreaterThanOrEqual(600);
    expect(ms).toBeLessThanOrEqual(900);
    expect(tokens).toMatch(/--ease: cubic-bezier\(\.2, \.7, \.2, 1\)/);
    expect(css).toMatch(/\.chart-draw \{[^}]*animation: kb-draw-x var\(--d-draw\) var\(--ease\)/);
    expect(css).toMatch(/\.chart-grow \{[^}]*animation: kb-grow-in var\(--d-draw\) var\(--ease\) backwards/);
    expect(css).toMatch(/\.meter \.bar i \{ animation: kb-grow-in var\(--d-draw\) var\(--ease\) backwards; \}/);
  });
  it("moves by transform only (no layout shift: the chart's box is drawn at its full size from the start)", () => {
    expect(css).toMatch(/@keyframes kb-draw-x \{ from \{ transform: scaleX\(0\); \} to \{ transform: none; \} \}/);
    expect(css).toMatch(/@keyframes kb-grow-in \{ from \{ transform: scaleX\(0\); \} \}/);
  });
  it("reduced motion stops every animation", () => {
    expect(css).toMatch(/@media \(prefers-reduced-motion: reduce\) \{\s*\*, \*::before, \*::after \{ animation: none !important; transition: none !important; \}/);
  });
});
