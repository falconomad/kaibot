// @vitest-environment jsdom
// P7-3 (#1634) and P7-4 (#1635): a tab page whose chunk is loaded opens with no skeleton; a page whose chunk is still
// loading leaves the current page on screen; tab pages stay mounted, stop their effects while hidden, keep their own
// address and scroll place, and replay no entrance when shown again; detail pages open fresh.
import { afterEach, describe, expect, it, vi } from "vitest";
import { act, startTransition, Suspense, useEffect, useState } from "react";
import { createRoot, type Root } from "react-dom/client";
import { Link, MemoryRouter, Route, Routes, useLocation, useNavigate } from "react-router-dom";
import { KeptPages, KEPT, slotOf } from "./components/KeptPages";
import { lazyPage } from "./components/lazyPage";
import { PageBoundary } from "./components/ErrorBoundary";
import css from "./app.css?raw";
import shellSrc from "./components/Shell.tsx?raw";
import mainSrc from "./main.tsx?raw";

(globalThis as { IS_REACT_ACT_ENVIRONMENT?: boolean }).IS_REACT_ACT_ENVIRONMENT = true;

let root: Root | null = null;
afterEach(async () => { await act(async () => root?.unmount()); root = null; vi.unstubAllGlobals(); });

const effects: string[] = [];
function Counter({ name }: { name: string }) {
  const [n, setN] = useState(0);
  const { pathname, search } = useLocation();
  useEffect(() => { effects.push(`on ${name}`); return () => { effects.push(`off ${name}`); }; }, [name]);
  return <div id={name}><button type="button" onClick={() => setN(n + 1)}>{name} {n}</button><span className="where">{pathname}{search}</span></div>;
}
let go: (to: string) => void = () => {};
function Nav() { go = useNavigate(); return <Link to="/">home</Link>; }
const Layout = () => <><Nav /><Suspense fallback={<p id="skeleton">loading</p>}><KeptPages context={{}} /></Suspense></>;

async function app(extra?: React.ReactNode) {
  document.body.innerHTML = '<div id="app"></div>';
  root = createRoot(document.getElementById("app")!);
  await act(async () => {
    root!.render(
      <MemoryRouter initialEntries={["/"]}>
        <Routes><Route element={<Layout />}>
          <Route index element={<Counter name="home" />} />
          <Route path="positions" element={<Counter name="positions" />} />
          <Route path="positions/:id" element={<Counter name="detail" />} />
          {extra}
        </Route></Routes>
      </MemoryRouter>,
    );
  });
}
const to = (path: string) => act(async () => { go(path); });
const click = (sel: string) => act(async () => { document.querySelector<HTMLButtonElement>(sel)!.click(); });
const shown = (id: string) => { const el = document.getElementById(id); return !!el && !el.closest('[style*="display: none"]'); };

describe("tab pages stay mounted (P7-4)", () => {
  it("a page left and shown again keeps its state and its elements, and its effects stop while hidden", async () => {
    effects.length = 0;
    await app();
    await click("#home button"); await click("#home button");
    const node = document.querySelector("#home button");
    await to("/positions");
    expect(shown("home")).toBe(false);
    expect(document.getElementById("home")).not.toBeNull(); // kept, hidden
    expect(effects).toEqual(["on home", "off home", "on positions"]);
    await to("/");
    expect(shown("home")).toBe(true);
    expect(document.querySelector("#home button")!.textContent).toBe("home 2");
    expect(document.querySelector("#home button")).toBe(node);
    expect(effects.slice(-2)).toEqual(["off positions", "on home"]);
  });

  it("a hidden page keeps the address it was left at; a query is part of its page", async () => {
    await app();
    await to("/positions?show=closed");
    await to("/");
    expect(document.querySelector("#positions .where")!.textContent).toBe("/positions?show=closed");
    await to("/positions");
    expect(document.querySelector("#positions .where")!.textContent).toBe("/positions");
  });

  it("detail pages are not kept: they open fresh", async () => {
    await app();
    await to("/positions/12");
    await click("#detail button");
    await to("/positions");
    expect(document.getElementById("detail")).toBeNull();
    await to("/positions/12");
    expect(document.querySelector("#detail button")!.textContent).toBe("detail 0");
  });

  it("a page shown again is marked so its entrance animations do not replay; a first visit is not", async () => {
    await app();
    expect(document.querySelector("#home")!.closest(".page-keep")!.className).toBe("page-keep");
    await to("/positions");
    expect(document.querySelector("#positions")!.closest(".page-keep")!.className).toBe("page-keep");
    await to("/");
    expect(document.querySelector("#home")!.closest(".page-keep")!.className).toBe("page-keep back");
    expect(css).toContain(".page-keep.back, .page-keep.back * { animation-duration: 0s !important; animation-delay: 0s !important; }");
  });

  it("each page's scroll place: restored when it comes back, a new page at the top", async () => {
    const scrolls: number[] = [];
    let y = 0;
    vi.stubGlobal("scrollTo", (_x: number, yy: number) => { scrolls.push(yy); y = yy; });
    Object.defineProperty(window, "scrollY", { configurable: true, get: () => y });
    await app();
    y = 640; window.dispatchEvent(new Event("scroll"));
    await to("/positions");
    expect(scrolls.at(-1)).toBe(0);
    y = 120; window.dispatchEvent(new Event("scroll"));
    await to("/");
    expect(scrolls.at(-1)).toBe(640);
    await to("/positions");
    expect(scrolls.at(-1)).toBe(120);
    await to("/positions/3");
    expect(scrolls.at(-1)).toBe(0);
  });

  it("a page that is not kept has its tab's slot: an address change inside it (the builder's first save) keeps it", () => {
    expect(slotOf("/rule/rules/new")).toBe(slotOf("/rule/rules/9"));
    expect(slotOf("/positions/12")).toBe("~positions");
    expect(slotOf("/rule/rules")).toBe("/rule/rules");
    expect(shellSrc).toContain("}, [slotOf(pathname)]);"); // focus moves to the page only when the slot changes
  });

  it("the kept pages are the tab and segment pages, and the shell renders them under one Suspense", () => {
    expect(KEPT).toEqual(expect.arrayContaining(["/", "/positions", "/activity", "/rule/rules", "/rule/lists", "/rule", "/safety", "/more", "/results"]));
    expect(KEPT).not.toContain("/positions/:id");
    expect(shellSrc).toMatch(/<Suspense fallback=\{<PageSkeleton page=\{skeletonFor\(pathname, search\)\} title=\{pageHeading\(pathname\)\} delay=\{0\} \/>\}>\s*<KeptPages tabs=\{tabs\} ready=\{ready\} context=/); // D7-10
    expect(shellSrc).not.toMatch(/RouteVisit|VisitContext\.Provider/); // a chart draws once per app start, not per visit
  });
});

describe("no skeleton on the way to a page (P7-3)", () => {
  it("a page whose chunk is loaded renders at once; one still loading leaves the current page on screen", async () => {
    let release: () => void = () => {};
    const gate = new Promise<void>((r) => { release = r; });
    const Ready = lazyPage(async () => ({ P: () => <p id="ready">ready</p> }), (m) => m.P);
    const Slow = lazyPage(() => gate.then(() => ({ P: () => <p id="slow">slow</p> })), (m) => m.P);
    await Ready.preload();
    expect(Ready.ready()).toBe(true);
    await app(<><Route path="more" element={<Ready />} /><Route path="results" element={<Slow />} /></>);
    await to("/more");
    expect(document.getElementById("ready")).not.toBeNull();
    expect(document.getElementById("skeleton")).toBeNull();
    // navigations are transitions (as BrowserRouter makes them): the page on screen stays while the chunk loads
    await act(async () => { startTransition(() => go("/results")); });
    expect(document.getElementById("skeleton")).toBeNull();
    expect(shown("ready") || document.getElementById("ready") !== null).toBe(true);
    await act(async () => { release(); await gate; });
    expect(document.getElementById("slow")).not.toBeNull();
    expect(document.getElementById("skeleton")).toBeNull();
  });

  it("the tab pages' chunks are loaded at the first idle moment after the owner's first screen; pages have no Suspense of their own", () => {
    expect(mainSrc).toMatch(/const TAB_PAGES = \[Health, Positions, Rules, More, Tape, StockLists, Rule, Results, Settings, TradeDetailPage, RuleScreen, HowItDecides\];/);
    expect(mainSrc).toContain("if (isOwner) { prefetchSafetyWhenIdle(); preloadTabsWhenIdle(() => setReady(true)); }");
    expect(mainSrc).toContain("<PageBoundary key={name} name={name} fallback={fallback}>{el}</PageBoundary>");
    expect(mainSrc).not.toMatch(/const (Positions|Tape|Rules|More|Results|Rule|Settings|Health) = lazy\(/);
  });

  it("a chunk that failed loads again on the next try", async () => {
    let n = 0;
    const P = lazyPage(async () => { n++; if (n === 1) throw new Error("offline"); return { P: () => <p>x</p> }; }, (m) => m.P);
    await P.preload();
    expect(P.ready()).toBe(false);
    await P.preload();
    expect(P.ready()).toBe(true);
    expect(n).toBe(2);
  });

  it("#1933: a chunk that cannot load shows the boundary's fallback after one import, not an endless wait; Retry imports again", async () => {
    const quiet = vi.spyOn(console, "error").mockImplementation(() => {});
    let n = 0, online = false;
    const P = lazyPage(async () => { n++; if (!online) throw new Error("offline"); return { P: () => <p id="safe">safety</p> }; }, (m) => m.P);
    await P.preload(); // the warm-up failed too: not shown to anyone, so the page itself still tries
    await app(<Route path="safety" element={<PageBoundary name="Safety" fallback={(retry) => <button type="button" id="retry" onClick={retry}>Pause buying</button>}><P /></PageBoundary>} />);
    await act(async () => { startTransition(() => go("/safety")); });
    await act(async () => { await new Promise((r) => setTimeout(r, 50)); });
    expect(document.getElementById("retry")).not.toBeNull();
    expect(n).toBe(2);
    await click("#retry"); // still offline: the fallback again
    expect(document.getElementById("retry")).not.toBeNull();
    expect(n).toBe(3);
    online = true;
    await click("#retry");
    expect(document.getElementById("safe")).not.toBeNull();
    expect(n).toBe(4);
    quiet.mockRestore();
  });
});
