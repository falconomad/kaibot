// @vitest-environment jsdom
// Signing in and out as one movement (lib/door.ts): the change is always made, with or without the motion.
import { afterEach, describe, expect, it, vi } from "vitest";
import css from "../navtransitions.css?raw";
import { through } from "./door";

type Fake = { run: () => void; end: () => void; skip: () => void };
const started: Fake[] = [];
const withTransitions = () => { (document as unknown as { startViewTransition: unknown }).startViewTransition = (run: () => void) => {
  let end = () => {}, skip = () => {};
  const finished = new Promise<void>((r) => { end = r; }), ready = new Promise<void>((_r, no) => { skip = () => no(new Error("skipped")); });
  started.push({ run, end, skip });
  return { finished, ready };
}; };
const way = () => document.documentElement.dataset.door;
afterEach(() => { delete (document as unknown as { startViewTransition?: unknown }).startViewTransition; delete document.documentElement.dataset.door; started.length = 0; vi.unstubAllGlobals(); });

describe("through", () => {
  it("a browser without view transitions, and reduced motion: at once, nothing moves", () => {
    const change = vi.fn();
    through("out", change);
    expect(change).toHaveBeenCalledTimes(1);
    withTransitions();
    vi.stubGlobal("matchMedia", (q: string) => ({ matches: q.includes("reduce") }));
    through("out", change);
    expect(change).toHaveBeenCalledTimes(2);
    expect([started.length, way()]).toEqual([0, undefined]);
  });

  it("names the way while it runs; an older one that ends does not end the newer; a skipped one is no error", async () => {
    withTransitions();
    const a = vi.fn(), b = vi.fn();
    through("in", a);
    expect(way()).toBe("in");
    through("out", b);
    started[0].run(); started[0].skip(); started[0].end();
    await Promise.resolve(); await Promise.resolve();
    expect(way()).toBe("out");
    started[1].run(); started[1].end();
    await vi.waitFor(() => expect(way()).toBeUndefined());
    expect([a.mock.calls.length, b.mock.calls.length]).toEqual([1, 1]);
  });

  it("only transform and opacity move", () => {
    const frames = [...css.matchAll(/@keyframes kb-door-\w+ \{ \w+ \{([^}]*)\}/g)].flatMap((m) => [...m[1].matchAll(/([a-z-]+):/g)].map((x) => x[1]));
    expect(new Set(frames)).toEqual(new Set(["opacity", "transform"]));
  });
});
