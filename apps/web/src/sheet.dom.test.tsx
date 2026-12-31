// @vitest-environment jsdom
// #1662 (audit 7, D7-3): the bottom sheet behaves like a native one. The sheet follows the finger; the scrim fades
// with the drag; release closes past a quarter of the height OR on a flick faster than 0.5 px/ms, otherwise it
// springs back; the page behind is inert while a sheet is open; Escape, the scrim, the X and the focus trap keep
// working. A drag only closes: in the Sell everything sheet it is "Keep running", never the confirmation.
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { useState } from "react";
import { doing, mount, press, reducedMotionOn, unmount } from "./a11y/dom";
import { lockScroll, Sheet, sheetRelease, CLOSE_SHARE, CLOSE_SPEED } from "./components/Sheet";
import css from "./app.css?raw";
import late from "./navtransitions.css?raw";
import tokens from "./v4tokens.css?raw";

let clock = 0;
beforeEach(() => { clock = 0; vi.spyOn(performance, "now").mockImplementation(() => clock); reducedMotionOn(); });
afterEach(async () => { vi.restoreAllMocks(); await unmount(); });

const H = 400;
function Harness({ onClose: spy, keep = false }: { onClose?: () => void; keep?: boolean }) {
  const [open, setOpen] = useState(true);
  return (<>
    <button type="button" id="opener" onClick={() => setOpen(true)}>open</button>
    <Sheet open={open} onClose={() => { spy?.(); if (!keep) setOpen(false); }} title="Sell everything and end the run?">
      <p>Body</p>
      <button type="button" data-autofocus>Keep running</button>
      <button type="button" id="confirm">Sell everything</button>
    </Sheet>
  </>);
}
const q = <T extends Element = HTMLElement>(s: string) => document.querySelector<T>(s);
const panel = () => q(".sheet")!;
const scrim = () => q(".sheet-scrim")!;
/** Pointer drag on the title bar: `path` is [ms, y] after a start at y=100. */
async function drag(path: [number, number][], opts: { lift?: number } = {}) {
  const head = q(".sheet-head")!;
  const ev = (type: string, y: number) => {
    const e = new MouseEvent(type, { bubbles: true, cancelable: true, clientY: y, button: 0 });
    Object.assign(e, { pointerId: 1, pointerType: "touch" });
    head.dispatchEvent(e);
  };
  vi.spyOn(panel(), "getBoundingClientRect").mockReturnValue({ height: H } as DOMRect);
  await doing(() => ev("pointerdown", 100));
  for (const [t, y] of path) { clock = t; await doing(() => ev("pointermove", y)); }
  clock += opts.lift ?? 0;
  const last = path.at(-1)?.[1] ?? 100;
  await doing(() => ev("pointerup", last));
}

describe("the page behind stays where it is (31 Dec 2026)", () => {
  const { style } = document.body, page = document.documentElement;
  /** a browser whose scrollbar takes `bar` px of a 1,440 px window until the page is locked */
  const width = (bar: number) => Object.defineProperty(page, "clientWidth", { configurable: true, get: () => (style.overflow === "hidden" ? 1440 : 1440 - bar) });
  afterEach(() => { delete (page as { clientWidth?: number }).clientWidth; });

  it("the scrollbar's room is kept while it is hidden, and given back", () => {
    width(15);
    const free = lockScroll();
    expect([style.overflow, style.paddingRight]).toEqual(["hidden", "15px"]);
    free();
    expect([style.overflow, style.paddingRight]).toEqual(["", ""]);
  });
  it("a scrollbar that takes no room (phones) leaves the page as it is", () => {
    width(0);
    const free = lockScroll();
    expect([style.overflow, style.paddingRight]).toEqual(["hidden", ""]);
    free();
  });
  it("two sheets share one lock, whichever goes first", () => {
    width(15);
    const a = lockScroll(), b = lockScroll();
    a();
    expect([style.overflow, style.paddingRight]).toEqual(["hidden", "15px"]);
    b();
    expect([style.overflow, style.paddingRight]).toEqual(["", ""]);
  });
  it("the sign-out line's styles, which load later, never name a leaving sheet's class", () => {
    expect(late.replace(/\/\*[\s\S]*?\*\//g, "")).not.toMatch(/\.leaving(?![\w-])/);
  });
});

describe("release rule", () => {
  it("closes past a quarter of the height, or on a downward flick over 0.5 px/ms; otherwise springs back", () => {
    expect(CLOSE_SHARE).toBe(0.25); expect(CLOSE_SPEED).toBe(0.5);
    expect(sheetRelease({ dy: 101, v: 0, h: 400 })).toBe("close");
    expect(sheetRelease({ dy: 99, v: 0, h: 400 })).toBe("back");
    expect(sheetRelease({ dy: 40, v: 0.9, h: 400 })).toBe("close");   // a quick short flick
    expect(sheetRelease({ dy: 40, v: 0.3, h: 400 })).toBe("back");
    expect(sheetRelease({ dy: 6, v: 2, h: 400 })).toBe("back");       // a twitch on a tap
    expect(sheetRelease({ dy: -10, v: -1, h: 400 })).toBe("back");
  });
});

describe("drag (#1662)", () => {
  it("the sheet follows the finger and the scrim fades with it", async () => {
    await mount(<Harness />);
    const head = q(".sheet-head")!;
    vi.spyOn(panel(), "getBoundingClientRect").mockReturnValue({ height: H } as DOMRect);
    const ev = (type: string, y: number) => { const e = new MouseEvent(type, { bubbles: true, clientY: y, button: 0 }); head.dispatchEvent(e); };
    await doing(() => ev("pointerdown", 100));
    clock = 50; await doing(() => ev("pointermove", 200));
    expect(panel().style.transform).toBe("translateY(100px)");
    expect(Number(scrim().style.opacity)).toBeCloseTo(0.75);
    expect(q(".sheet-root")!.hasAttribute("data-dragging")).toBe(true);
    clock = 60; await doing(() => ev("pointermove", 40));   // above the start: a little give, at most 24 px
    expect(panel().style.transform).toBe("translateY(-20px)");
    clock = 400; await doing(() => ev("pointerup", 40));
  });
  it("a slow short pull springs back and stays open", async () => {
    const spy = vi.fn();
    await mount(<Harness onClose={spy} />);
    await drag([[100, 120], [300, 150], [500, 160]], { lift: 200 });
    expect(spy).not.toHaveBeenCalled();
    expect(panel().style.transform).toBe("");
    expect(scrim().style.opacity).toBe("");
    expect(q("[role=dialog]")).not.toBeNull();
  });
  it("a quick short flick closes", async () => {
    const spy = vi.fn();
    await mount(<Harness onClose={spy} />);
    await drag([[10, 110], [20, 125], [30, 140]]);   // 40 px in 30 ms: 1.5 px/ms
    expect(spy).toHaveBeenCalledTimes(1);
  });
  it("a long slow pull past a quarter closes, and the slide finishes from where the finger left it", async () => {
    const spy = vi.fn();
    await mount(<Harness onClose={spy} keep />);
    await drag([[200, 160], [600, 230]], { lift: 300 });
    expect(spy).toHaveBeenCalledTimes(1);
    expect(panel().style.transform).toBe("translateY(100%)");
    expect(q(".sheet-root")!.getAttribute("data-drag")).toBe("out");
  });
  it("a sheet whose opener keeps it open comes back after a drag-close", async () => {
    vi.useFakeTimers({ toFake: ["setTimeout", "clearTimeout"] });
    try {
      await mount(<Harness keep />);
      await drag([[200, 160], [600, 230]], { lift: 300 });
      await doing(() => { vi.advanceTimersByTime(400); });
      expect(panel().style.transform).toBe("");
      expect(q(".sheet-root")!.hasAttribute("data-drag")).toBe(false);
    } finally { vi.useRealTimers(); }
  });
  it("the X does not start a drag, so its click still closes", async () => {
    const spy = vi.fn();
    await mount(<Harness onClose={spy} />);
    const x = q<HTMLButtonElement>(".sheet-x")!;
    await doing(() => { x.dispatchEvent(new MouseEvent("pointerdown", { bubbles: true, clientY: 10 })); });
    expect(q(".sheet-root")!.hasAttribute("data-dragging")).toBe(false);
    await doing(() => x.click());
    expect(spy).toHaveBeenCalledTimes(1);
  });
});

describe("what keeps working", () => {
  it("focus goes in, Tab stays inside, Escape closes and focus returns to the opener", async () => {
    await mount(<Harness />);
    await doing(() => q<HTMLButtonElement>(".sheet-x")!.click());
    await doing(() => new Promise((r) => setTimeout(r, 10)));
    q<HTMLButtonElement>("#opener")!.focus();
    await doing(() => q<HTMLButtonElement>("#opener")!.click());
    expect(document.activeElement?.textContent).toBe("Keep running");
    q<HTMLButtonElement>("#confirm")!.focus();
    await press("Tab"); expect(document.activeElement?.className).toBe("sheet-x");   // wraps to the first
    await doing(() => { document.activeElement!.dispatchEvent(new KeyboardEvent("keydown", { key: "Tab", shiftKey: true, bubbles: true, cancelable: true })); });
    expect(document.activeElement?.id).toBe("confirm");                               // and back to the last
    await press("Escape");
    await doing(() => new Promise((r) => setTimeout(r, 10)));
    expect(q("[role=dialog]")).toBeNull();
    expect(document.activeElement?.id).toBe("opener");
  });
  it("the page behind is inert while a sheet is open, and not after", async () => {
    await mount(<Harness />);
    await doing(() => q<HTMLButtonElement>(".sheet-x")!.click());
    await doing(() => new Promise((res) => setTimeout(res, 10)));
    // the opener lives in the page (#root), as in the app
    const page = document.createElement("div"); page.id = "root"; document.body.prepend(page); page.append(q("#app")!);
    q<HTMLButtonElement>("#opener")!.focus();
    await doing(() => q<HTMLButtonElement>("#opener")!.click());
    expect(page.hasAttribute("inert")).toBe(true);
    await press("Escape");
    await doing(() => new Promise((res) => setTimeout(res, 10)));
    expect(page.hasAttribute("inert")).toBe(false);
    // with reduced motion the sheet goes at once: the page is let go first, so focus can return to the opener
    expect(document.activeElement?.id).toBe("opener");
  });
});

describe("motion tokens and CSS", () => {
  it("the sheet opens on --ease-spring, a linear() spring that overshoots under 3% (the strip under it covers 24 px)", () => {
    expect(css).toMatch(/\.sheet \{[^}]*animation: kb-sheet-in var\(--d-spring\) var\(--ease-spring\) both/);
    const lin = /--ease-spring: linear\(([^)]*)\)/.exec(tokens)![1].split(",").map(Number);
    expect(lin[0]).toBe(0); expect(lin.at(-1)).toBe(1);
    expect(Math.max(...lin)).toBeGreaterThan(1.01);
    expect(Math.max(...lin)).toBeLessThan(1.03);
    expect(tokens).toMatch(/--ease-spring: var\(--ease\);/);          // fallback before @supports
    expect(tokens).toMatch(/@supports \(animation-timing-function: linear\(0, 1\)\)/);
  });
  it("once moved the open animation stays off, and a drag-close does not replay the leave animation", () => {
    expect(css).toContain(".sheet-root[data-moved]:not(.leaving) .sheet, .sheet-root[data-moved]:not(.leaving) .sheet-scrim { animation: none; }");
    expect(css).toContain(".sheet-root.leaving[data-drag=out] .sheet, .sheet-root.leaving[data-drag=out] .sheet-scrim { animation: none; }");
  });
  it("reduced motion still turns every animation and transition off (inline transitions included, by !important)", () => {
    expect(css).toMatch(/@media \(prefers-reduced-motion: reduce\) \{\s*\*, \*::before, \*::after \{ animation: none !important; transition: none !important; \}/);
  });
});
