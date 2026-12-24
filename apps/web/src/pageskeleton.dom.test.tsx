// @vitest-environment jsdom
// D7-10 (#1669, docs/design/motion_loading_v5.md section 2): a skeleton per page, chosen by address, after 300 ms.
import { act } from "react";
import { createRoot, type Root } from "react-dom/client";
import { afterEach, beforeAll, beforeEach, describe, expect, it, vi } from "vitest";
import { loadShapes, PageSkeleton, SKELETON_DELAY_MS, skeletonFor, type SkeletonPage } from "./components/PageSkeleton";
import { pageHeading } from "./lib/pagetitle";

(globalThis as { IS_REACT_ACT_ENVIRONMENT?: boolean }).IS_REACT_ACT_ENVIRONMENT = true;
let root: Root | null = null;
beforeAll(async () => { await loadShapes(); }); // the shapes are a lazy chunk: on a busy machine it came after the first check
beforeEach(() => { vi.useFakeTimers(); document.body.innerHTML = '<div id="r"></div>'; root = createRoot(document.getElementById("r")!); });
afterEach(async () => { await act(async () => root?.unmount()); root = null; vi.useRealTimers(); });
const render = async (ui: React.ReactElement) => { await act(async () => root!.render(ui)); };

describe("the skeleton for an address (page map v6)", () => {
  it.each([
    ["/", "home"], ["/positions", "portfolio"], ["/positions?view=closed", "closed"], ["/positions?show=closed", "closed"], ["/positions/137", "position"],
    ["/activity", "activity"], ["/rule/rules", "rules"], ["/rule/lists", "lists"], ["/rule", "rule"], ["/rule/rules/abc", "rule"],
    ["/safety", "safety"], ["/more", "more"], ["/results", "results"], ["/settings", "settings"], ["/how", "page"],
  ])("%s → %s", (url, page) => {
    const [p, q = ""] = url.split("?");
    expect(skeletonFor(p, q ? `?${q}` : "")).toBe(page);
  });
});

describe("PageSkeleton", () => {
  it("says what is loading at once, but draws nothing for the first 300 ms", async () => {
    await render(<PageSkeleton page="safety" />);
    const s = document.querySelector(".psk")!;
    expect(s.getAttribute("role")).toBe("status");
    expect(s.getAttribute("aria-label")).toBe("Loading Safety");
    expect(s.querySelector(".sk")).toBeNull();
    await act(async () => { vi.advanceTimersByTime(SKELETON_DELAY_MS - 1); });
    expect(s.querySelector(".sk")).toBeNull();
    await act(async () => { vi.advanceTimersByTime(1); });
    expect(s.querySelectorAll(".sk").length).toBeGreaterThan(5);
  });

  it("the page's name stands there at once, before any bar, and only once", async () => {
    await render(<PageSkeleton page="closed" title={pageHeading("/positions")} />);
    const s = document.querySelector(".psk")!;
    expect(s.textContent).toBe("Portfolio");
    expect(s.querySelector(".sk")).toBeNull();
    expect(["/", "/positions/12", "/rule/lists", "/safety/"].map(pageHeading)).toEqual([null, null, "Rules", "Safety"]);
  });

  it("every bar is hidden from screen readers, and there is one status per page", async () => {
    await render(<PageSkeleton page="home" delay={0} />);
    expect(document.querySelectorAll("[role=status]")).toHaveLength(1);
    for (const b of document.querySelectorAll(".sk")) expect(b.closest("[aria-hidden=true]")).not.toBeNull();
  });

  it("Safety draws Pause buying as its 52 px pill, and the row of Sell everything under it", async () => {
    await render(<PageSkeleton page="safety" delay={0} />);
    const bars = [...document.querySelectorAll<HTMLElement>(".psk-controls > .psk-b")];
    expect(bars).toHaveLength(1);
    expect(document.querySelectorAll(".psk-controls .psk-row")).toHaveLength(1);
    for (const b of bars) { expect(b.style.height).toBe("52px"); expect(b.classList.contains("sk-chip")).toBe(true); }
  });

  it("Home: three holding rows as high as the page's; no notice is guessed", async () => {
    await render(<PageSkeleton page="home" delay={0} />);
    const rows = [...document.querySelectorAll<HTMLElement>(".psk-home-hold .psk-row")];
    expect(rows.map((r) => r.style.getPropertyValue("--p"))).toEqual(["70px", "71px", "71px"]);
    expect(document.querySelector(".notice, .banner, .halt-chip")).toBeNull();
  });

  it("every page has a shape", async () => {
    for (const page of ["home", "portfolio", "closed", "activity", "rules", "lists", "rule", "safety", "more", "results", "settings", "position", "page"] as SkeletonPage[]) {
      await render(<PageSkeleton key={page} page={page} delay={0} />);
      expect(document.querySelectorAll(".sk").length, page).toBeGreaterThan(3);
    }
  });
});
