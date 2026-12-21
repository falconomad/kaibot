// @vitest-environment jsdom
// D7-1 (#1660): direction from the history, not the address depth.
import { afterEach, describe, expect, it } from "vitest";
import { mainNav, navDirection, watchNavDirection } from "./lib/navDirection";

const TABS = new Set(["/", "/positions", "/activity", "/rule/rules", "/rule/lists", "/rule", "/safety", "/more", "/results", "/settings"]);
const isTab = (p: string) => TABS.has(p);

describe("navDirection", () => {
  it("tab to tab is a tab change, whatever the index says", () => {
    expect(navDirection("/", "/safety", 0, 1, false, isTab)).toBe("tab");
    expect(navDirection("/safety", "/", 3, 2, false, isTab)).toBe("tab");
  });
  it("a row opening its detail is forward; Back from it is back (no longer a push from the right)", () => {
    expect(navDirection("/rule/rules", "/rule/rules/x", 1, 2, false, isTab)).toBe("forward");
    expect(navDirection("/rule/rules/x", "/rule/rules", 2, 1, false, isTab)).toBe("back");
    expect(navDirection("/positions/137", "/positions", 4, 3, false, isTab)).toBe("back");
  });
  it("the tab tapped while on its own detail page is back; another tab is a tab change", () => {
    expect(navDirection("/positions/137", "/positions", 2, 3, false, isTab)).toBe("back");
    expect(navDirection("/positions/137", "/safety", 2, 3, false, isTab)).toBe("tab");
  });
  it("a replace, or the same page, does not animate", () => {
    expect(navDirection("/positions", "/positions", 1, 1, false, isTab)).toBe("none");
    expect(navDirection("/start", "/", 0, 0, true, isTab)).toBe("none");
  });
});

describe("watchNavDirection", () => {
  let stop: (() => void) | null = null;
  afterEach(() => { stop?.(); stop = null; window.history.replaceState(null, "", "/"); });
  it("writes each navigation's direction on <html data-nav> before the page is drawn", () => {
    window.history.replaceState({ idx: 0 }, "", "/rule/rules");
    stop = watchNavDirection(isTab);
    window.history.pushState({ idx: 1 }, "", "/rule/rules/abc");
    expect(document.documentElement.dataset.nav).toBe("forward");
    window.history.pushState({ idx: 2 }, "", "/safety");
    expect(document.documentElement.dataset.nav).toBe("tab");
    // the browser's Back: the address and state change first, then popstate
    window.history.replaceState({ idx: 1 }, "", "/rule/rules/abc"); // (jsdom has no real history traversal here)
    expect(document.documentElement.dataset.nav).toBe("none");
    window.history.replaceState({ idx: 0 }, "", "/rule/rules");
    window.dispatchEvent(new PopStateEvent("popstate", { state: { idx: 0 } }));
    stop(); stop = null;
    expect(document.documentElement.dataset.nav).toBeUndefined();
  });
  it("the browser's Back (popstate) from a detail page reads back", async () => {
    window.history.replaceState({ idx: 0 }, "", "/rule/rules");
    stop = watchNavDirection(isTab);
    window.history.pushState({ idx: 1 }, "", "/rule/rules/abc");
    const popped = new Promise((r) => window.addEventListener("popstate", r, { once: true }));
    window.history.back();
    await popped;
    expect(window.location.pathname).toBe("/rule/rules");
    expect(document.documentElement.dataset.nav).toBe("back");
  });
});

// Shell.navKind's address rule (two or more parts and not a tab page = a push)
const navKind = (p: string): "tab" | "push" => (!TABS.has(p) && p.split("/").filter(Boolean).length >= 2 ? "push" : "tab");

describe("mainNav: the page area's entrance where there are no View Transitions", () => {
  afterEach(() => { delete document.documentElement.dataset.nav; });
  it("before any navigation it follows the address (a cold start at a detail page slides in as before)", () => {
    expect(mainNav("/positions/12", navKind)).toBe("push");
    expect(mainNav("/safety", navKind)).toBe("tab");
  });
  it("after one it follows the history: Back from /rule/rules/x is 'back', not a push from the right", () => {
    document.documentElement.dataset.nav = "back";
    expect(mainNav("/rule/rules", navKind)).toBe("back");
    document.documentElement.dataset.nav = "forward";
    expect(mainNav("/rule/rules/x", navKind)).toBe("push");
    document.documentElement.dataset.nav = "none";
    expect(mainNav("/positions", navKind)).toBe("none");
  });
});
