// @vitest-environment jsdom
// D7-1 (#1660): the browser's Back is held for one task so the router updates as a transition and the page slides.
import { afterEach, describe, expect, it, vi } from "vitest";
import { deferPopstate } from "./lib/popTransition";

const doc = document as unknown as { startViewTransition?: unknown };

describe("deferPopstate", () => {
  let stop: (() => void) | null = null;
  afterEach(() => { stop?.(); stop = null; delete doc.startViewTransition; vi.useRealTimers(); });

  it("with view transitions: the router hears Back one task later, once, with the history's state", () => {
    vi.useFakeTimers();
    doc.startViewTransition = () => undefined;
    stop = deferPopstate();
    const heard: unknown[] = [];
    const router = (e: PopStateEvent) => heard.push(e.state);
    window.addEventListener("popstate", router);
    window.dispatchEvent(new PopStateEvent("popstate", { state: { idx: 1 } }));
    expect(heard).toEqual([]);
    vi.runAllTimers();
    expect(heard).toEqual([{ idx: 1 }]);
    window.removeEventListener("popstate", router);
  });

  it("without view transitions, or when the browser animates Back itself (a swipe), nothing is held", () => {
    stop = deferPopstate();
    const heard: unknown[] = [];
    const router = (e: PopStateEvent) => heard.push(e.state);
    window.addEventListener("popstate", router);
    window.dispatchEvent(new PopStateEvent("popstate", { state: 1 }));
    expect(heard).toEqual([1]);
    doc.startViewTransition = () => undefined;
    const swipe = Object.assign(new PopStateEvent("popstate", { state: 2 }), { hasUAVisualTransition: true });
    window.dispatchEvent(swipe);
    expect(heard).toEqual([1, 2]);
    window.removeEventListener("popstate", router);
  });
});
