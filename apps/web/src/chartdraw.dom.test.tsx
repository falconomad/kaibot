// @vitest-environment jsdom
// Charts draw in when they come into view (owner, 4 Dec 2026): each chart waits, undrawn at its full size, until it
// has been partly in view for 300 ms (15% of it, or 15% of the screen) (IntersectionObserver), then draws once: the pot line left to right in --d-draw (2500 ms, ease-out), the
// ladder, day bar and meters grow in --d-grow (~1650 ms): the owner slowed both by 40% (4 Dec 2026), 1500 and 1000 ms ÷ 0.6. The pot chart draws once per app start (D7-11, #1670: a later
// mount is drawn at once; a reload draws again); the grow-ins draw on every mount. Within a mount nothing replays (scrolling away and back, a poll, a live price). With reduced
// motion, or without IntersectionObserver, it is drawn at once.
import { act } from "react";
import { createRoot, type Root } from "react-dom/client";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import css from "./app.css?raw";
import tokens from "./tokens.css?raw";
import { PotChart } from "./components/PotChart";
import { Meter, TabBar } from "./components/Shell";
import { KeptPages } from "./components/KeptPages";
import { MemoryRouter, Route, Routes } from "react-router-dom";
import { Ladder } from "./pages/TradeDetail";
import { DRAW_DWELL_MS, DRAW_STEPS, drawVisible, resetMotionMemo } from "./lib/motion";

vi.mock("./lib/api", () => import("./pages/testkit-api"));

(globalThis as { IS_REACT_ACT_ENVIRONMENT?: boolean }).IS_REACT_ACT_ENVIRONMENT = true;

// A controllable IntersectionObserver: tests say when an element comes into view.
type Obs = { cb: IntersectionObserverCallback; els: Set<Element>; threshold: number | number[]; io: IntersectionObserver };
let observers: Obs[] = [];
class FakeIO {
  private o: Obs;
  constructor(cb: IntersectionObserverCallback, opts?: IntersectionObserverInit) {
    this.o = { cb, els: new Set(), threshold: opts?.threshold ?? 0, io: this as unknown as IntersectionObserver };
    observers.push(this.o);
  }
  observe(el: Element) { this.o.els.add(el); }
  unobserve(el: Element) { this.o.els.delete(el); }
  disconnect() { this.o.els.clear(); }
  takeRecords() { return []; }
}
/** Report every observed element as `ratio` in view (0: out of view), then let `ms` pass (by default past the dwell).
 *  The screen is 664 px tall (a 390 px iPhone's Safari with its toolbars); the element is `tall` px (a 200 px chart). */
const SCREEN = 664;
async function view(ratio: number, ms = DRAW_DWELL_MS + 50, tall = 200) {
  await act(async () => {
    for (const o of observers) {
      const entries = [...o.els].map((target) => ({ target, isIntersecting: ratio > 0, intersectionRatio: ratio,
        intersectionRect: { height: ratio * tall }, rootBounds: { height: SCREEN } }) as unknown as IntersectionObserverEntry);
      if (entries.length) o.cb(entries, o.io);
    }
  });
  await act(async () => { await vi.advanceTimersByTimeAsync(ms); });
}
const watched = () => observers.reduce((n, o) => n + o.els.size, 0);

let root: Root | null = null;
let reduce = false;
beforeEach(() => {
  reduce = false; observers = []; resetMotionMemo(); vi.useFakeTimers();
  vi.stubGlobal("IntersectionObserver", FakeIO);
  window.matchMedia = ((q: string) => ({ get matches() { return reduce && /prefers-reduced-motion/.test(q); }, media: q, onchange: null,
    addEventListener() {}, removeEventListener() {}, addListener() {}, removeListener() {}, dispatchEvent: () => false })) as unknown as typeof window.matchMedia;
});
afterEach(async () => { await act(async () => root?.unmount()); root = null; vi.unstubAllGlobals(); vi.useRealTimers(); });
async function mount(ui: React.ReactElement) {
  document.body.innerHTML = '<div id="r"></div>';
  root = createRoot(document.getElementById("r")!);
  await act(async () => root!.render(ui));
}
const series = (last: number) => [{ session: "2026-11-12", pot: 10000, spy: 10000 }, { session: "2026-11-13", pot: 10050, spy: 10020 },
  { session: "2026-11-14", pot: last, spy: 10030 }] as never;
const clipRect = () => document.querySelector("clipPath#kb-potdraw rect");
const state = () => document.querySelector(".potchart")?.getAttribute("data-draw");
const trade = { entry_px: 100, stop_px: 94, target_px: 112, exit_px: 104 } as never;

describe("the pot chart draws when it comes into view", () => {
  it("no draw before it intersects: the clip is closed and the chart keeps its full box", async () => {
    await mount(<PotChart data={series(10080)} start={10000} />);
    expect(state()).toBe("wait");
    expect(clipRect()?.getAttribute("class")).toBe("chart-wait");
    expect(document.querySelector(".chart svg")?.getAttribute("viewBox")).toBe("0 0 760 240"); // the space is there
    await view(0.1); // 10% of a 200 px chart, 3% of the screen: still waiting
    expect(state()).toBe("wait");
    expect(observers[0].threshold).toEqual(DRAW_STEPS); // called back at every 5%, so 15% is seen as it is crossed
    expect(DRAW_STEPS).toContain(0.15);
  });
  it("starts with 15% of it visible (owner, 4 Dec 2026: on a phone only its top 17% showed and it never drew)", async () => {
    await mount(<PotChart data={series(10080)} start={10000} />);
    await view(0.15);
    expect(state()).toBe("go");
  });
  it("or when its visible part fills 15% of the screen: a chart taller than the screen, 10% of it showing", async () => {
    await mount(<PotChart data={series(10080)} start={10000} />);
    await view(0.1, undefined, 1200); // 120 px of a 1200 px chart: 18% of a 664 px screen
    expect(state()).toBe("go");
  });
  it("the rule itself: 15% of the chart or 15% of the screen, whichever comes first; nothing when not intersecting", () => {
    const e = (ratio: number, h: number, screen: number | null = SCREEN) =>
      ({ isIntersecting: ratio > 0, intersectionRatio: ratio, intersectionRect: { height: h }, rootBounds: screen === null ? null : { height: screen } }) as never;
    expect(drawVisible(e(0.17, 43))).toBe(true); // the owner's phone: the chart's top 43 px of 250
    expect(drawVisible(e(0.14, 28))).toBe(false);
    expect(drawVisible(e(0.05, 100))).toBe(true); // 100 px is 15% of 664
    expect(drawVisible(e(0.05, 99))).toBe(false);
    expect(drawVisible(e(0.05, 100, null), 664)).toBe(true); // no root bounds (an iframe): the window's height
    expect(drawVisible(e(0, 0))).toBe(false);
  });
  it("in view only for a moment (pushed below the fold as the cards above it arrive): no draw", async () => {
    await mount(<PotChart data={series(10080)} start={10000} />);
    await view(0.6, 50);
    await view(0);
    expect(state()).toBe("wait");
    await view(0.6);
    expect(state()).toBe("go");
  });
  it("draws on intersect, and then stops watching", async () => {
    await mount(<PotChart data={series(10080)} start={10000} />);
    await view(0.4);
    expect(state()).toBe("go");
    expect(clipRect()?.getAttribute("class")).toBe("chart-draw");
    expect(watched()).toBe(0);
  });
  it("plays once per mount: scrolling away and back, or a new value, never replays it; the clip comes off when done", async () => {
    await mount(<PotChart data={series(10080)} start={10000} />);
    await view(0.5);
    const rect = clipRect()!;
    await view(0); await view(1);
    await act(async () => root!.render(<PotChart data={series(10120)} start={10000} />));
    expect(clipRect()).toBe(rect); // the same element, still drawing: no restart
    // the browser's animationend (jsdom has no AnimationEvent, so React listens for the prefixed name there)
    await act(async () => { for (const type of ["animationend", "webkitAnimationEnd"]) rect.dispatchEvent(new Event(type, { bubbles: true })); });
    expect(state()).toBe("done");
    expect(clipRect()).toBeNull();
    await act(async () => root!.render(<PotChart data={series(10150)} start={10000} />));
    expect(state()).toBe("done");
    expect(clipRect()).toBeNull();
  });
  it("draws once per app start (D7-11, #1670): a later mount (Results, a rule's test) is drawn at once, nothing watched", async () => {
    await mount(<PotChart data={series(10080)} start={10000} />);
    await view(0.5);
    expect(state()).toBe("go");
    await act(async () => root!.unmount());
    observers = [];
    await mount(<PotChart data={series(10080)} start={10000} />);
    expect(state()).toBe("still");
    expect(clipRect()).toBeNull();
    expect(watched()).toBe(0);
    // the end value is not held back: nothing in the drawn chart waits for a draw
    expect(document.querySelector(".potchart [data-draw=go], .potchart [data-draw=wait]")).toBeNull();
  });
  it("a chart that never started its draw (left before it was in view) does not use up the app start's draw", async () => {
    await mount(<PotChart data={series(10080)} start={10000} />);
    await view(0.5, 100); // in view for less than the dwell
    await act(async () => root!.unmount());
    observers = [];
    await mount(<PotChart data={series(10080)} start={10000} />);
    expect(state()).toBe("wait");
    await view(0.5);
    expect(state()).toBe("go");
  });
  it("a new app start (a reload) draws it again", async () => {
    await mount(<PotChart data={series(10080)} start={10000} />);
    await view(0.5);
    await act(async () => root!.unmount());
    resetMotionMemo(); observers = []; // what a reload does to module state
    await mount(<PotChart data={series(10080)} start={10000} />);
    expect(state()).toBe("wait");
  });
  it("when the data arrives after the mount, the chart is watched from then on", async () => {
    await mount(<PotChart data={[] as never} start={10000} />);
    expect(watched()).toBe(0);
    await act(async () => root!.render(<PotChart data={series(10080)} start={10000} />));
    expect(state()).toBe("wait");
    await view(0.5);
    expect(state()).toBe("go");
  });
  it("with reduced motion it is drawn at once: no clip, nothing watched", async () => {
    reduce = true;
    await mount(<PotChart data={series(10080)} start={10000} />);
    expect(state()).toBe("still");
    expect(clipRect()).toBeNull();
    expect(watched()).toBe(0);
  });
  it("without IntersectionObserver it is drawn at once", async () => {
    vi.stubGlobal("IntersectionObserver", undefined);
    await mount(<PotChart data={series(10080)} start={10000} />);
    expect(state()).toBe("still");
    expect(clipRect()).toBeNull();
  });
});

describe("the grow-ins (ladder, meters) wait for the view too", () => {
  const all = () => [...document.querySelectorAll("[data-draw]")].map((e) => e.getAttribute("data-draw"));
  it("wait, then go on intersect; once per mount; drawn at once with reduced motion", async () => {
    await mount(<><Ladder t={trade} /><div className="ladder-wrap" /><Meter label="Run drawdown" value="1.0 / 8.0%" frac={0.12} /></>);
    expect(all()).toEqual(["wait"]); // the meter (the bare Ladder has no wrapper)
    await view(0.5);
    expect(all()).toEqual(["go"]);
    await view(0);
    expect(all()).toEqual(["go"]);
    await act(async () => root!.unmount());
    reduce = true; observers = [];
    await mount(<><Meter label="Run drawdown" value="1.0 / 8.0%" frac={0.12} /></>);
    expect(all()).toEqual(["still"]);
  });
  it("the ladder's wrapper waits for the view (TradeDetail's LadderIn)", async () => {
    const src = (await import("./pages/TradeDetail.tsx?raw")).default;
    expect(src).toMatch(/<div className="ladder-in" ref=\{viewRef\} data-draw=\{drawState\}><Ladder t=\{t\} \/><\/div>/);
  });
});

describe("the motion itself (CSS)", () => {
  const ms = (name: string) => Number(new RegExp(`--${name}: (\\d+)ms`).exec(tokens)![1]);
  it("the pot line takes 2500 ms and the grow-ins about 1650 ms (1500 and 1000 ms slowed by 40%), ease-out", () => {
    expect(ms("d-draw")).toBe(2500);
    expect(ms("d-grow")).toBeGreaterThanOrEqual(1600); expect(ms("d-grow")).toBeLessThanOrEqual(1700);
    expect(tokens).toMatch(/--ease: cubic-bezier\(\.2, \.7, \.2, 1\)/);
    expect(css).toMatch(/\.chart-draw \{[^}]*animation: kb-draw-x var\(--d-draw\) var\(--ease\)/);
    expect(css).toMatch(/\[data-draw=go\] \.chart-grow, \.ladder-in\[data-draw=go\] svg :is\(rect, line\), \.meter\[data-draw=go\] \.bar i \{ animation: kb-grow-in var\(--d-grow\) var\(--ease\) backwards; \}/);
  });
  it("nothing animates before \"go\"; while waiting the marks are undrawn, not removed (no layout shift)", () => {
    expect(css).toMatch(/\.chart-wait \{[^}]*transform: scaleX\(0\); \}/);
    expect(css).toMatch(/\[data-draw=wait\] \.chart-grow, \.ladder-in\[data-draw=wait\] svg :is\(rect, line, text, path\), \.meter\[data-draw=wait\] \.bar i \{ visibility: hidden; \}/);
    expect(css).not.toMatch(/^\.meter \.bar i \{ animation/m);
    expect(css).not.toMatch(/^\.chart-grow \{[^}]*animation/m);
  });
  it("moves by transform only, and reduced motion stops every animation", () => {
    expect(css).toMatch(/@keyframes kb-draw-x \{ from \{ transform: scaleX\(0\); \} to \{ transform: none; \} \}/);
    expect(css).toMatch(/@keyframes kb-grow-in \{ from \{ transform: scaleX\(0\); \} \}/);
    expect(css).toMatch(/@media \(prefers-reduced-motion: reduce\) \{\s*\*, \*::before, \*::after \{ animation: none !important; transition: none !important; \}/);
  });
});

describe("the chart draws once per app start (P7-4, #1635; Product for the owner, 17 Dec 2026)", () => {
  // The Shell's own pieces: KeptPages keeps the tab pages mounted, and the real tab bar navigates. Two charts: one on
  // the Home page (kept mounted while Positions shows) and one above the pages (never remounted).
  const Layout = () => (
    <>
      <div id="kept"><PotChart data={series(10080)} start={10000} /></div>
      <KeptPages context={{}} />
      <TabBar dot={null} />
    </>
  );
  const app = (
    <MemoryRouter initialEntries={["/"]}>
      <Routes><Route element={<Layout />}>
        <Route index element={<div id="home"><PotChart data={series(10080)} start={10000} /></div>} />
        <Route path="positions" element={<p>Positions page</p>} />
      </Route></Routes>
    </MemoryRouter>
  );
  const kept = () => document.querySelector("#kept .potchart")?.getAttribute("data-draw");
  const home = () => document.querySelector("#home .potchart")?.getAttribute("data-draw") ?? "gone";
  const tab = async (name: string) => {
    const a = [...document.querySelectorAll<HTMLAnchorElement>("nav.tabbar a")].find((x) => x.textContent === name)!;
    await act(async () => { a.click(); });
  };
  const finish = async () => {
    await act(async () => { for (const r of document.querySelectorAll("clipPath rect")) for (const type of ["animationend", "webkitAnimationEnd"]) r.dispatchEvent(new Event(type, { bubbles: true })); });
  };

  it("Home → Portfolio → Home through the tab bar: drawn once; the same chart comes back, drawn, with no entrance replayed", async () => {
    await mount(app);
    expect([kept(), home()]).toEqual(["wait", "wait"]);
    await view(0.6);
    expect([kept(), home()]).toEqual(["go", "go"]);
    await finish();
    expect([kept(), home()]).toEqual(["done", "done"]);
    const node = document.querySelector("#home .potchart");

    await tab("Portfolio");
    expect(document.querySelector("#home")?.closest(".page-keep")?.parentElement).toBeTruthy(); // still mounted, hidden
    expect(kept()).toBe("done");

    await tab("Home");
    expect([kept(), home()]).toEqual(["done", "done"]);
    expect(document.querySelector("#home .potchart")).toBe(node); // not rebuilt
    expect(document.querySelector("#home")!.closest(".page-keep")!.classList.contains("back")).toBe(true);
    await view(0.6);
    expect([kept(), home()]).toEqual(["done", "done"]);
  });
  it("within one visit: scrolling away and back does not replay it", async () => {
    await mount(app);
    await view(0.6); await finish();
    await view(0); await view(1);
    expect([kept(), home()]).toEqual(["done", "done"]);
  });
  it("with reduced motion a tab switch leaves it drawn", async () => {
    reduce = true;
    await mount(app);
    await tab("Portfolio"); await tab("Home");
    expect([kept(), home()]).toEqual(["still", "still"]);
  });
});
