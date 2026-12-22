// @vitest-environment jsdom
// The owner, 22 Dec 2026: "there is noticeable delay between transitions on each screen". What keeps a change of tab
// fast, so that it cannot creep back: the tapped tab is marked before the next page is drawn; a page shown again is
// shown as it was left and brought up to date right after; Safety is never shown from before; the tab pages are built
// ahead of their first visit; only a detail page uses the browser's page transition, which holds the screen still.
import { afterEach, describe, expect, it, vi } from "vitest";
import { Activity, act, startTransition, Suspense, use, useEffect, useState } from "react";
import { createRoot, type Root } from "react-dom/client";
import { MemoryRouter, Route, Routes, useLocation, useNavigate } from "react-router-dom";
import { CALM_MS, calm } from "./lib/prefetch";
import { KeptPages } from "./components/KeptPages";
import { TabBar, TopNav, useRunCtx } from "./components/Shell";
import css from "./app.css?raw";
import { SegLinks } from "./components/SegLinks";
import mainSrc from "./main.tsx?raw";
import shellSrc from "./components/Shell.tsx?raw";
import homeSrc from "./pages/Home.tsx?raw";
import experimentSrc from "./components/Experiment.tsx?raw";
import warmSrc from "./lib/warm.ts?raw";
import activitySrc from "./lib/useActivity.ts?raw";
import activityWords from "./lib/activityview.ts?raw";
import resultsSrc from "./lib/useResults.ts?raw";
import safetySrc from "./pages/Safety.tsx?raw";
import rulesSrc from "./pages/Rules.tsx?raw";
import listsSrc from "./pages/MyLists.tsx?raw";
import positionsSrc from "./lib/usePortfolio.ts?raw";
import ruleSrc from "./pages/Rule.tsx?raw";

vi.mock("./lib/api", () => ({ api: {}, supa: { auth: {} }, stopRealtime: () => undefined }));
(globalThis as { IS_REACT_ACT_ENVIRONMENT?: boolean }).IS_REACT_ACT_ENVIRONMENT = true;
let root: Root | null = null;
afterEach(async () => { await act(async () => root?.unmount()); root = null; vi.unstubAllGlobals(); vi.useRealTimers(); });

let go: (to: string) => void = () => {};
let pot = 1;
const drawn: string[] = [], started: string[] = [];
function Page({ name }: { name: string }) {
  const v = (useRunCtx() as unknown as { pot: number }).pot;
  drawn.push(`${name} ${v}`);
  useEffect(() => { started.push(name); }, [name]);
  return <p id={name}>{name} {v}</p>;
}
const TABS = { "/": <Page name="home" />, "/positions": <Page name="positions" />, "/safety": <Page name="safety" /> };
function Layout({ ready }: { ready: boolean }) {
  go = useNavigate(); useLocation();
  return <Suspense fallback={null}><KeptPages context={{ pot }} tabs={TABS} ready={ready} /></Suspense>;
}
async function app(ready = false) {
  drawn.length = started.length = 0; pot = 1;
  document.body.innerHTML = '<div id="app"></div>';
  root = createRoot(document.getElementById("app")!);
  await act(async () => { root!.render(<MemoryRouter><Routes><Route element={<Layout ready={ready} />}>
    <Route index element={TABS["/"]} /><Route path="positions" element={TABS["/positions"]} /><Route path="safety" element={TABS["/safety"]} />
  </Route></Routes></MemoryRouter>); });
}
const text = (id: string) => document.getElementById(id)?.textContent;
const visible = (id: string) => { const e = document.getElementById(id); return !!e && !e.closest('[style*="display: none"]'); };

describe("a change of tab", () => {
  it("marks the tapped tab at once, while the next page still waits for its file", async () => {
    const never = new Promise<void>(() => {});
    const Slow = () => { use(never); return null; };
    document.body.innerHTML = '<div id="app"></div>';
    root = createRoot(document.getElementById("app")!);
    const Bar = () => { const nav = useNavigate(); return <div onClickCapture={(e) => { const a = (e.target as Element).closest("a"); if (a) { e.preventDefault(); startTransition(() => nav(a.getAttribute("href")!)); } }}><TabBar dot={null} /></div>; };
    await act(async () => { root!.render(<MemoryRouter><Suspense fallback={null}><Bar /><Routes><Route index element={<p id="here">here</p>} /><Route path="safety" element={<Slow />} /></Routes></Suspense></MemoryRouter>); });
    const tab = (l: string) => [...document.querySelectorAll<HTMLAnchorElement>(".tabbar a")].find((a) => a.textContent === l)!;
    expect(tab("Home").getAttribute("aria-current")).toBe("page");
    await act(async () => { tab("Safety").click(); });
    expect(document.getElementById("here")).not.toBeNull(); // the page on screen stays
    expect(tab("Safety").getAttribute("aria-current")).toBe("page");
    expect(tab("Home").getAttribute("aria-current")).toBeNull();
  });

  it("marks a link of the desktop's top row at once too", async () => {
    const never = new Promise<void>(() => {});
    const Slow = () => { use(never); return null; };
    document.body.innerHTML = '<div id="app"></div>';
    root = createRoot(document.getElementById("app")!);
    const Bar = () => { const nav = useNavigate(); return <div onClickCapture={(e) => { const a = (e.target as Element).closest("a"); if (a) { e.preventDefault(); startTransition(() => nav(a.getAttribute("href")!)); } }}><TopNav dot={null} /></div>; };
    await act(async () => { root!.render(<MemoryRouter><Suspense fallback={null}><Bar /><Routes><Route index element={null} /><Route path="safety" element={<Slow />} /></Routes></Suspense></MemoryRouter>); });
    const on = () => [...document.querySelectorAll(".topnav > a[aria-current=page]")].map((a) => a.textContent);
    expect(on()).toEqual(["Home"]);
    await act(async () => { [...document.querySelectorAll<HTMLAnchorElement>(".topnav > a")].find((a) => a.textContent === "Safety")!.click(); });
    expect(on()).toEqual(["Safety"]);
  });

  it("shows a page as it was left without drawing it again, then brings it up to date", async () => {
    await app();
    await act(async () => { go("/positions"); });
    await act(async () => { await new Promise((r) => setTimeout(r, 60)); });
    pot = 2; drawn.length = 0;
    // held between the two steps: the frame that shows the page has not come yet
    let frame: FrameRequestCallback | null = null;
    vi.stubGlobal("requestAnimationFrame", (f: FrameRequestCallback) => { frame = f; return 1; });
    vi.stubGlobal("cancelAnimationFrame", () => undefined);
    await act(async () => { go("/"); });
    expect(visible("home")).toBe(true);
    expect(drawn.filter((d) => d.startsWith("home"))).toEqual([]);
    expect(frame).not.toBeNull();
    await act(async () => { frame!(0); await new Promise((r) => setTimeout(r, 20)); });
    expect(text("home")).toBe("home 2");
  });

  it("never shows Safety from before, not for one frame", async () => {
    await app();
    await act(async () => { go("/safety"); });
    await act(async () => { go("/"); });
    pot = 3;
    vi.stubGlobal("requestAnimationFrame", () => 1);
    vi.stubGlobal("cancelAnimationFrame", () => undefined);
    await act(async () => { go("/safety"); });
    expect(text("safety")).toBe("safety 3");
  });

  it("builds the tab pages ahead, hidden and not started, and shows them with the present figures; Safety is not built ahead", async () => {
    await app(true);
    await act(async () => { await new Promise((r) => setTimeout(r, 400)); });
    expect(text("positions")).toBe("positions 1");
    expect(visible("positions")).toBe(false);
    expect(started).toEqual(["home"]);
    expect(document.getElementById("safety")).toBeNull();
    const node = document.getElementById("positions");
    pot = 5;
    await act(async () => { go("/positions"); });
    expect(document.getElementById("positions")).toBe(node);
    expect(text("positions")).toBe("positions 5");
    expect(started).toEqual(["home", "positions"]);
  });

  it("leaves a long list's rows below the first screen to the browser until they are near", () => {
    expect(css).toContain(":is(.rows, .lc) > :nth-child(n+6) { content-visibility: auto; contain-intrinsic-block-size: auto 88px; }");
  });

  it("only a push or a Back uses the browser's page transition", () => {
    expect(shellSrc).toContain('drawn.current !== visit && (d === "forward" || d === "back") ? "kb-nav" : "none"');
    expect(shellSrc).toContain("<ViewTransition default={vt}>");
  });
});

describe("the warm-up (lib/prefetch calm)", () => {
  it("waits while a finger was just on the screen, so a tapped page does not wait for the others", async () => {
    vi.useFakeTimers();
    let ok = false;
    window.dispatchEvent(new Event("pointerdown"));
    void calm().then(() => { ok = true; });
    await vi.advanceTimersByTimeAsync(CALM_MS - 300);
    window.dispatchEvent(new Event("pointerdown"));
    await vi.advanceTimersByTimeAsync(CALM_MS - 100);
    expect(ok).toBe(false);
    await vi.advanceTimersByTimeAsync(1_300);
    expect(ok).toBe(true);
    expect(mainSrc).toContain("for (const p of pages) { await calm(); await p.preload(); }");
  });
});

describe("what is not in the first load (22 Dec 2026: 203.0 of 204.0 kB)", () => {
  it("Home's lower part and the sheet are files of their own: only their loaders are in it", () => {
    expect(homeSrc).toContain('import("../components/HomeLow")');
    expect(homeSrc).not.toMatch(/from "\.\.\/components\/(HomeLow|StatusRows|DailyNote|Sheet)"/);
    for (const src of [shellSrc, experimentSrc]) { expect(src).toContain('from "./SheetLater"'); expect(src).not.toMatch(/from "\.\/(Sheet|StatusRows|HomeLow)"/); }
    expect(mainSrc).toContain('if (window.location.pathname === "/") void loadLow();');
    expect(mainSrc).toContain("await loadSheet()");
  });
});

describe("a change of segment (Open, Closed, Activity; Rules, Lists)", () => {
  it("marks the tapped segment at once, while its page waits, and forgets the tap when the page is left", async () => {
    const never = new Promise<void>(() => {});
    const Slow = () => { use(never); return null; };
    document.body.innerHTML = '<div id="app"></div>';
    root = createRoot(document.getElementById("app")!);
    const items = [{ key: "a", to: "/", label: "Open" }, { key: "b", to: "/b", label: "Activity" }];
    const Page = () => { const nav = useNavigate(); return <div onClickCapture={(e) => { const a = (e.target as Element).closest("a"); if (a) { e.preventDefault(); startTransition(() => nav(a.getAttribute("href")!)); } }}><SegLinks label="Portfolio" items={items} current="a" /></div>; };
    let mode: (m: "visible" | "hidden") => void = () => {};
    const App = () => { const [m, set] = useState<"visible" | "hidden">("visible"); mode = set; return <Activity mode={m}><Page /></Activity>; };
    await act(async () => { root!.render(<MemoryRouter><Suspense fallback={null}><App /><Routes><Route index element={null} /><Route path="b" element={<Slow />} /></Routes></Suspense></MemoryRouter>); });
    const on = () => document.querySelector("[aria-current=page]")?.textContent;
    expect(on()).toBe("Open");
    await act(async () => { document.querySelectorAll<HTMLAnchorElement>("a")[1].click(); });
    expect(on()).toBe("Activity");
    await act(async () => { mode("hidden"); });
    await act(async () => { mode("visible"); });
    expect(on()).toBe("Open");
  });
});

describe("the answers asked ahead (lib/warm)", () => {
  it("uses the pages' own keys and functions, so a page finds them", () => {
    for (const [src, q] of [
      [rulesSrc, 'queryKey: ["rules"], queryFn: library'],
      [safetySrc, 'queryKey: ["deadman_state"], queryFn: () => api.deadmanState().then(readDeadmanState)'],
      [positionsSrc, 'queryKey: ["md-plan", run.id], queryFn: () => api.multidayPlan(run.id)'],
      [activitySrc, 'queryKey: ["md-sold", run.id, 50], queryFn: () => api.bookClosed(run.id, 50)'],
      [resultsSrc, 'queryKey: ["md-sold", run.id, 200], queryFn: () => api.bookClosed(run.id, 200)'],
      [listsSrc, 'queryKey: ["tickerLists"], queryFn: api.tickerLists'],
      [ruleSrc, "queryKey: PK.run(run.id), queryFn: () => profilesRpc.runProfile(run.id)"],
    ] as const) { expect(src).toContain(q); expect(warmSrc).toContain(q); }
    expect(positionsSrc).toContain('queryKey: ["trades", run.id, page], queryFn: () => api.trades(run.id, TRADES_PAGE, page * TRADES_PAGE)');
    expect(warmSrc).toContain('queryKey: ["trades", run.id, 0], queryFn: () => api.trades(run.id, TRADES_PAGE, 0)');
    expect(activitySrc).toContain('queryKey: ["tape", run.id]');
    expect(activityWords).toContain(`const PAGE = ${/TAPE_PAGE = (\d+)/.exec(warmSrc)![1]};`);
  });
  it("is not in the first load", () => {
    expect(mainSrc).toContain('import("./lib/warm")');
    expect(mainSrc).not.toMatch(/from "\.\/lib\/warm"/);
  });
});
