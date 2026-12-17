// P7-5 (#1636): the worker waits for the first screen's data.
import { QueryClient } from "@tanstack/react-query";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { afterFirstData } from "./after";

beforeEach(() => { vi.useFakeTimers(); });
afterEach(() => { vi.useRealTimers(); });

describe("afterFirstData", () => {
  it("runs once, when the overview first answers, not before and not for other answers", async () => {
    const qc = new QueryClient(), cb = vi.fn();
    afterFirstData(qc, cb);
    await qc.fetchQuery({ queryKey: ["runs"], queryFn: async () => [] });
    expect(cb).not.toHaveBeenCalled();
    await qc.fetchQuery({ queryKey: ["overview", 1], queryFn: async () => ({}) });
    expect(cb).toHaveBeenCalledTimes(1);
    await qc.fetchQuery({ queryKey: ["overview", 2], queryFn: async () => ({}) });
    vi.advanceTimersByTime(10_000);
    expect(cb).toHaveBeenCalledTimes(1);
  });
  it("signed out or refused: runs after the fallback time", () => {
    const cb = vi.fn();
    afterFirstData(new QueryClient(), cb, 6_000);
    vi.advanceTimersByTime(5_999);
    expect(cb).not.toHaveBeenCalled();
    vi.advanceTimersByTime(1);
    expect(cb).toHaveBeenCalledTimes(1);
  });
});
