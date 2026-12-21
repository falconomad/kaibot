// @vitest-environment jsdom
// S7-6 (#1646): before the run list answers, the header and the tab bar are on screen with the page's own skeleton.
// S7-7 (#1647): pull to refresh on Home, Portfolio and Activity asks the questions on screen again; a tap on the open
// tab takes its page back to the top.
import { act } from "react";
import { QueryClient, QueryClientProvider, useQuery } from "@tanstack/react-query";
import { createRoot, type Root } from "react-dom/client";
import { MemoryRouter } from "react-router-dom";
import { afterEach, describe, expect, it, vi } from "vitest";
import { render } from "./pages/testkit";
import { Shell } from "./components/Shell";
import { PULL_PX, PullToRefresh } from "./components/PullRefresh";
import { useTabTapTop } from "./components/tabtop";

vi.mock("./lib/api", () => import("./pages/testkit-api"));
vi.stubGlobal("localStorage", { getItem: () => null, setItem: () => {} });

describe("S7-6: the shell is drawn while the runs load", () => {
  it("the logo, the navigation and the tab bar are there; the page area is a skeleton of the page's shape", () => {
    const html = render(<Shell />, { path: "/positions", route: "/positions" });
    expect(html).toContain('class="shell shell-pending"');
    expect(html).toContain('class="brand"');
    expect(html).toContain('class="tabbar"');
    expect(html).toContain("Checking…");
    expect(html).toContain('aria-busy="true"');
    // D7-10 (#1669): Portfolio's own skeleton (components/PageSkeleton.tsx), named for screen readers
    expect(html).toContain('aria-label="Loading Portfolio"');
    expect(html).toContain('data-page="portfolio"');
  });
});

let root: Root | null = null, host: HTMLDivElement | null = null;
afterEach(() => { act(() => root?.unmount()); host?.remove(); root = null; host = null; });
const touch = (type: string, y: number | null) => {
  const e = new Event(type, { bubbles: true });
  Object.defineProperty(e, "touches", { value: y === null ? [] : [{ clientY: y }] });
  window.dispatchEvent(e);
};

describe("S7-7: pull to refresh", () => {
  it("a pull past the mark at the page's top refetches the active questions and says 'Updated just now'; a short pull does not", async () => {
    const qc = new QueryClient();
    const fn = vi.fn(async () => 1);
    function Page() { useQuery({ queryKey: ["x"], queryFn: fn }); return <PullToRefresh on />; }
    host = document.createElement("div"); document.body.appendChild(host); root = createRoot(host);
    await act(async () => { root!.render(<QueryClientProvider client={qc}><Page /></QueryClientProvider>); });
    expect(fn).toHaveBeenCalledTimes(1);
    await act(async () => { touch("touchstart", 100); touch("touchmove", 100 + PULL_PX / 2); touch("touchend", null); });
    expect(fn).toHaveBeenCalledTimes(1);
    await act(async () => { touch("touchstart", 100); touch("touchmove", 140); });
    expect(host.textContent).toBe("Pull to refresh");
    await act(async () => { touch("touchmove", 100 + PULL_PX + 10); });
    expect(host.textContent).toBe("Release to refresh");
    await act(async () => { touch("touchend", null); await Promise.resolve(); });
    await act(async () => { await new Promise((r) => setTimeout(r, 0)); });
    expect(fn).toHaveBeenCalledTimes(2);
    expect(host.textContent).toBe("Updated just now");
  });

  it("a tap on the open tab, on its own page, goes back to the top", async () => {
    const to = vi.fn();
    vi.stubGlobal("scrollTo", to);
    Object.defineProperty(window, "scrollY", { value: 600, configurable: true });
    function Bar() { useTabTapTop(); return <nav className="tabbar"><a href={window.location.pathname} aria-current="page" onClick={(e) => e.preventDefault()}>Home</a></nav>; }
    host = document.createElement("div"); document.body.appendChild(host); root = createRoot(host);
    await act(async () => { root!.render(<MemoryRouter><Bar /></MemoryRouter>); });
    // the link's own handler prevents the browser's navigation, as react-router's Link does
    const a = host.querySelector("a")!;
    await act(async () => { a.dispatchEvent(new MouseEvent("click", { bubbles: true, button: 0 })); });
    expect(to).toHaveBeenCalledWith(expect.objectContaining({ top: 0 }));
    Object.defineProperty(window, "scrollY", { value: 0, configurable: true });
  });
});
