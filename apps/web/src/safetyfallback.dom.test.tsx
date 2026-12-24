// @vitest-environment jsdom
// #1443: when the Safety chunk cannot load, the Safety route still offers "Pause buying" (components/SafetyFallback.tsx),
// which sends the same kb_command as the Safety page's button, one key per press until it is answered.
import { act } from "react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { PageBoundary } from "./components/ErrorBoundary";
import { SAFETY_FALLBACK_TEXT, SafetyFallback } from "./components/SafetyFallback";
import { mount, unmount } from "./a11y/dom";

const cmd = vi.hoisted(() => ({ fn: (() => Promise.resolve({ queued: true })) as (...a: unknown[]) => Promise<unknown> }));
vi.mock("./lib/api", () => ({ api: { command: (...a: unknown[]) => cmd.fn(...a) } }));

let errors: ReturnType<typeof vi.spyOn>;
beforeEach(() => { localStorage.clear(); errors = vi.spyOn(console, "error").mockImplementation(() => {}); });
afterEach(async () => { await unmount(); errors.mockRestore(); vi.restoreAllMocks(); });

function ChunkFailed(): never { throw new TypeError("Failed to fetch dynamically imported module"); }
const button = (label: string) => [...document.querySelectorAll("button")].find((b) => b.textContent === label) as HTMLButtonElement | undefined;
const page = () => <PageBoundary name="Safety" fallback={(retry) => <SafetyFallback retry={retry} />}><ChunkFailed /></PageBoundary>;

describe("Safety fallback", () => {
  it("a failed chunk shows Pause buying and Retry instead of the short message", async () => {
    const body = await mount(page(), { path: "/safety", route: "/safety" });
    expect(body.textContent).toContain(SAFETY_FALLBACK_TEXT);
    expect(button("Pause buying")).toBeTruthy();
    expect(button("Retry")).toBeTruthy();
  });

  it("Pause buying sends kb_command pause once and says it is sent", async () => {
    const spy = vi.fn((..._a: unknown[]) => Promise.resolve({ queued: true })); cmd.fn = spy;
    const body = await mount(page(), { path: "/safety", route: "/safety" });
    await act(async () => { button("Pause buying")!.click(); });
    await act(async () => { button("Pause buying")?.click(); });
    expect(spy).toHaveBeenCalledTimes(1);
    expect(spy.mock.calls[0][0]).toBe("pause");
    expect(body.textContent).toContain("Pause is sent.");
  });

  it("a failed send says so and a second press reuses the same key", async () => {
    const spy = vi.fn((..._a: unknown[]) => Promise.resolve({})).mockRejectedValueOnce(new Error("offline")).mockResolvedValueOnce({ queued: true }); cmd.fn = spy;
    const body = await mount(page(), { path: "/safety", route: "/safety" });
    await act(async () => { button("Pause buying")!.click(); });
    expect(body.textContent).toContain("No answer came: the command may have arrived.");
    await act(async () => { button("Pause buying")!.click(); });
    expect(spy).toHaveBeenCalledTimes(2);
    expect(spy.mock.calls[1][2]).toBe(spy.mock.calls[0][2]);
    expect(body.textContent).toContain("Pause is sent.");
  });

  it("Sell everything asks first, sends flatten_and_stop once, and a second try after a failure keeps the key", async () => {
    const spy = vi.fn((..._a: unknown[]) => Promise.resolve({})).mockRejectedValueOnce(new Error("offline")).mockResolvedValueOnce({ queued: true }); cmd.fn = spy;
    const body = await mount(page(), { path: "/safety", route: "/safety" });
    await act(async () => { button("Sell everything…")!.click(); });
    expect(spy).not.toHaveBeenCalled();
    expect(body.textContent).toContain("It cannot be resumed.");
    await act(async () => { button("Keep running")!.click(); });
    expect(spy).not.toHaveBeenCalled();
    await act(async () => { button("Sell everything…")!.click(); });
    await act(async () => { button("Sell everything and end the run")!.click(); });
    expect(body.textContent).toContain("No answer came: the command may have arrived.");
    await act(async () => { button("Sell everything and end the run")!.click(); });
    expect(spy.mock.calls.map((c) => c[0])).toEqual(["flatten_and_stop", "flatten_and_stop"]);
    expect(spy.mock.calls[1][2]).toBe(spy.mock.calls[0][2]);
    // with the key of a try that got no answer the server may have done it long ago (#2097, 5): sent, and no more is claimed
    expect(body.textContent).toContain("Sell everything was sent at");
  });
});
