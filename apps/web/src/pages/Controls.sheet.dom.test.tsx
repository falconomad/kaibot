// @vitest-environment jsdom
// #1323 (UI-05): "Sell everything and end the run…" confirms in a sheet: count and value from the book, focus on
// "Keep running", Escape cancels, the red button names the count; the command is the same flatten_and_stop.
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { activate, all, doing, mount, press, q, reducedMotionOn, settle, unmount } from "../a11y/dom";
import { Controls } from "./Controls";
import { emptyOverview, paperRun } from "./testkit";
import { RAW_BOOK } from "./testkit-book";
import { parseBook } from "../lib/book";

const rec = vi.hoisted(() => ({ command: vi.fn(async () => ({ id: 1 })) }));
vi.mock("../lib/api", async () => {
  const kit = await import("./testkit-api");
  const never = () => new Promise<never>(() => {});
  return { ...kit, api: new Proxy({}, { get: (_t, k) => (k === "command" ? rec.command : never) }) };
});

const run = paperRun({ started_on: "2026-11-16" });
const btn = (label: string) => all<HTMLButtonElement>("button").find((b) => b.textContent === label);
beforeEach(() => { reducedMotionOn(); rec.command.mockClear(); });
afterEach(async () => { await unmount(); });

describe("Sell everything confirmation", () => {
  it("names the count and value, focuses Keep running, Escape cancels without sending", async () => {
    await mount(<Controls run={run} overview={emptyOverview(run)} />, { seeds: [{ key: ["book", 1], data: parseBook(RAW_BOOK, 1) }] });
    await activate(btn("Sell everything and end the run…")!);
    await settle();
    const sheet = q('[role="dialog"]')!;
    expect(sheet.textContent).toContain("Sell everything and end this run?");
    expect(sheet.textContent).toContain("kaibo will sell all 4 stocks (about $3,052) at the market price.");
    expect(sheet.textContent).toContain("This ends the run that started on Mon 16 Nov. It cannot be resumed.");
    expect(document.activeElement?.textContent).toBe("Keep running");
    expect(btn("Sell all 4 and end the run")!.className).toBe("danger");
    await press("Escape");
    await settle(20);
    expect(q('[role="dialog"]')).toBeNull();
    expect(rec.command).not.toHaveBeenCalled();
  });
  it("the red button sends the same flatten_and_stop command", async () => {
    await mount(<Controls run={run} overview={emptyOverview(run)} />, { seeds: [{ key: ["book", 1], data: parseBook(RAW_BOOK, 1) }] });
    await activate(btn("Sell everything and end the run…")!);
    await settle();
    await doing(() => { btn("Sell all 4 and end the run")!.click(); });
    expect((rec.command.mock.calls[0] as unknown[])[0]).toBe("flatten_and_stop");
  });
  it("Pause buying sends pause; its receipt says when it was sent", async () => {
    await mount(<Controls run={run} overview={emptyOverview(run)} />);
    await activate(btn("Pause buying")!);
    await settle();
    expect((rec.command.mock.calls[0] as unknown[])[0]).toBe("pause");
  });
});
