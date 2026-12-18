// @vitest-environment jsdom
// D7-19 (#1680, docs/design/polish_p3_v5.md): the toast and the one optimistic path (list edits, sent after 6 s of Undo).
import { act } from "react";
import { createRoot, type Root } from "react-dom/client";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { TOAST_ACTION_MS, TOAST_MS, Toaster, dismissToast, toast } from "./components/Toast";
import { sendAfterUndo } from "./lib/optimistic";
import css from "./components/toast.css?raw";
import tokens from "./v4tokens.css?raw";

(globalThis as { IS_REACT_ACT_ENVIRONMENT?: boolean }).IS_REACT_ACT_ENVIRONMENT = true;
let root: Root | null = null;
const region = () => document.querySelector<HTMLElement>(".toast-region")!;
const shown = () => document.querySelector(".toast:not(.leaving) .toast-text")?.textContent ?? null;
beforeEach(async () => {
  vi.useFakeTimers();
  document.body.innerHTML = '<div id="r"></div>';
  root = createRoot(document.getElementById("r")!);
  await act(async () => root!.render(<Toaster />));
});
afterEach(async () => { await act(async () => { dismissToast(); vi.runAllTimers(); root?.unmount(); }); root = null; vi.useRealTimers(); });
const wait = async (ms: number) => { await act(async () => { vi.advanceTimersByTime(ms); }); };

describe("the toast", () => {
  it("its polite live region is in the page before any toast, so the words are read", () => {
    expect(region().getAttribute("role")).toBe("status");
    expect(region().getAttribute("aria-live")).toBe("polite");
    expect(region().children).toHaveLength(0);
  });

  it("stays 3 s, then fades out over --d-fast and goes", async () => {
    await act(async () => { toast("List saved"); });
    expect(shown()).toBe("List saved");
    await wait(TOAST_MS - 1);
    expect(shown()).toBe("List saved");
    await wait(1);
    expect(shown()).toBeNull();
    expect(document.querySelector(".toast.leaving")?.getAttribute("aria-hidden")).toBe("true");
    await wait(120);
    expect(region().children).toHaveLength(0);
  });

  it("one at a time: a new one replaces the shown one", async () => {
    await act(async () => { toast("List saved"); toast("Theme set to Light"); });
    expect([...document.querySelectorAll(".toast:not(.leaving)")]).toHaveLength(1);
    expect(shown()).toBe("Theme set to Light");
  });

  it("with an action it stays 6 s, and waits while a pointer or focus is on it", async () => {
    const run = vi.fn();
    await act(async () => { toast("NVDA removed from AI infrastructure", { label: "Undo", run }); });
    await wait(TOAST_MS + 100);
    expect(shown()).not.toBeNull();
    const t = document.querySelector<HTMLElement>(".toast")!;
    await act(async () => { t.dispatchEvent(new Event("pointerover", { bubbles: true })); t.querySelector("button")!.focus(); });
    await wait(TOAST_ACTION_MS * 3);
    expect(shown()).not.toBeNull();
    await act(async () => { (document.activeElement as HTMLElement).blur(); });
    await wait(TOAST_ACTION_MS);
    expect(shown()).toBeNull();
    expect(run).not.toHaveBeenCalled();
  });

  it("Escape dismisses it", async () => {
    await act(async () => { toast("List saved", { label: "Undo", run: () => {} }); });
    const b = document.querySelector<HTMLButtonElement>(".toast-act")!;
    await act(async () => { b.dispatchEvent(new KeyboardEvent("keydown", { key: "Escape", bubbles: true })); });
    expect(shown()).toBeNull();
  });

  it("its layer is above a sheet, its hairline and fill are tokens, and it moves only by transform and opacity", () => {
    expect(tokens).toMatch(/--z-toast: 60;/);
    expect(css).toMatch(/z-index: var\(--z-toast\)/);
    expect(css).toMatch(/background: var\(--surface-2\); border: 1px solid var\(--line-strong\); border-radius: var\(--r-row\); box-shadow: var\(--elev-sheet\)/);
    for (const m of css.matchAll(/@keyframes [\w-]+ \{(.*)\}/g)) {
      for (const p of m[1].matchAll(/([a-z-]+)\s*:/g)) expect(["opacity", "transform"]).toContain(p[1]);
    }
  });
});

describe("a list edit shown first and sent after Undo's 6 s", () => {
  it("is sent once when the 6 s are over", async () => {
    const send = vi.fn(() => Promise.resolve()), revert = vi.fn();
    await act(async () => { sendAfterUndo("NVDA removed from AI infrastructure", send, revert); });
    expect(document.querySelector(".toast-act")!.textContent).toBe("Undo");
    await wait(TOAST_ACTION_MS - 1);
    expect(send).not.toHaveBeenCalled();
    await wait(1);
    expect(send).toHaveBeenCalledTimes(1);
    expect(revert).not.toHaveBeenCalled();
  });

  it("Undo puts the page back and nothing is ever sent", async () => {
    const send = vi.fn(() => Promise.resolve()), revert = vi.fn();
    await act(async () => { sendAfterUndo("NVDA removed from AI infrastructure", send, revert); });
    await act(async () => { document.querySelector<HTMLButtonElement>(".toast-act")!.click(); });
    expect(revert).toHaveBeenCalledTimes(1);
    expect(shown()).toBeNull();
    await wait(TOAST_ACTION_MS * 2);
    expect(send).not.toHaveBeenCalled();
  });

  it("a refused send puts the page back and says so", async () => {
    const send = vi.fn(() => Promise.reject(new Error("no"))), revert = vi.fn();
    await act(async () => { sendAfterUndo("List renamed", send, revert).flush(); });
    expect(revert).toHaveBeenCalledTimes(1);
    expect(shown()).toBe("Not saved: the change was put back");
  });
});

// Only the actions Design listed may update first (polish_p3_v5.md): the safety and engine controls never import the
// toast or the optimistic helper, so their confirmation stays the server's answer at the control.
describe("what never updates first", () => {
  const SRC = import.meta.glob<string>(["./**/*.tsx", "./**/*.ts", "!./**/*.test.*"], { query: "?raw", import: "default", eager: true });
  const ALLOWED = new Set(["./components/Toast.tsx", "./lib/optimistic.ts", "./components/Shell.tsx", "./pages/StockLists.tsx",
    "./components/ListEditor.tsx", "./pages/MyLists.tsx", "./pages/RuleBuilder.tsx", "./pages/Settings.tsx", "./components/ThemeCard.tsx", "./lib/lists.ts"]);
  it("only list edits, rule drafts and Settings' local switches use the toast or the optimistic path", () => {
    const users = Object.entries(SRC).filter(([, s]) => /from "[./]*(components\/)?Toast"|from "[./]*(lib\/)?optimistic"/.test(s)).map(([f]) => f);
    expect(users.filter((f) => !ALLOWED.has(f))).toEqual([]);
  });
});
