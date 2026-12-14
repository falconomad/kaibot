// #1443: the Safety page's chunk is fetched in the background after the first screen, and tried again after a failure,
// so Pause and Sell everything never wait on the network. lib/prefetch.ts.
import main from "./main.tsx?raw";
import { beforeEach, describe, expect, it, vi } from "vitest";
import { IDLE_TIMEOUT_MS, RETRY_MS, importWithRetry, prefetchSafetyWhenIdle, resetSafetyWarm, safetyWarmState, warmSafety } from "./lib/prefetch";

beforeEach(() => resetSafetyWarm());
const flush = () => new Promise((r) => setTimeout(r, 0));

describe("Safety chunk warm-up", () => {
  it("waits for an idle moment after the first screen, then loads the chunk once", async () => {
    const load = vi.fn(() => Promise.resolve({}));
    let run: (() => void) | null = null;
    const idle = vi.fn((cb: () => void, o?: { timeout: number }) => { run = cb; expect(o?.timeout).toBe(IDLE_TIMEOUT_MS); return 1; });
    expect(prefetchSafetyWhenIdle({ load, idle })).toBe(true);
    expect(load).not.toHaveBeenCalled();           // nothing on the first screen's critical path
    expect(prefetchSafetyWhenIdle({ load, idle })).toBe(false); // once per page load
    run!();
    await flush();
    expect(load).toHaveBeenCalledTimes(1);
    expect(safetyWarmState()).toBe("ready");
    await expect(warmSafety({ load })).resolves.toBe(true); // already in memory: no second fetch
    expect(load).toHaveBeenCalledTimes(1);
  });

  it("a failed fetch tries again (on the next wait or when the connection is back), a bounded number of times", async () => {
    let fails = 2;
    const load = vi.fn(() => (fails-- > 0 ? Promise.reject(new Error("offline")) : Promise.resolve({})));
    const waits: number[] = [];
    const wait = (ms: number, go: () => void) => { waits.push(ms); go(); };
    await expect(warmSafety({ load, wait })).resolves.toBe(true);
    expect(load).toHaveBeenCalledTimes(3);
    expect(waits).toEqual([RETRY_MS[0], RETRY_MS[1]]);
    expect(safetyWarmState()).toBe("ready");
  });

  it("gives up after the last retry and says so (the route's own import and fallback take over)", async () => {
    const load = vi.fn(() => Promise.reject(new Error("offline")));
    await expect(warmSafety({ load, wait: (_ms, go) => go() })).resolves.toBe(false);
    expect(load).toHaveBeenCalledTimes(RETRY_MS.length + 1);
    expect(safetyWarmState()).toBe("failed");
  });

  it("the route's import tries a second time after one dropped request", async () => {
    vi.useFakeTimers();
    let n = 0;
    const load = () => (n++ === 0 ? Promise.reject(new Error("dropped")) : Promise.resolve("module"));
    const p = importWithRetry(load, 1000);
    await vi.advanceTimersByTimeAsync(1000);
    await expect(p).resolves.toBe("module");
    vi.useRealTimers();
  });

  it("main.tsx starts the warm-up for the owner and gives Safety its inline fallback", () => {
    expect(main).toMatch(/prefetchSafetyWhenIdle\(\)/);
    expect(main).toMatch(/importWithRetry\(\(\) => load\["\/safety"\]\(\)\)/);
    expect(main).toMatch(/<SafetyFallback retry=\{retry\} \/>/);
  });
});
