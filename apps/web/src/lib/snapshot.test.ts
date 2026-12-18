// P7-2 (#1633): the stored last-visit figures are the owner's only, dated, at most 24 h old, and gone at sign-out.
import { QueryClient } from "@tanstack/react-query";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

const store = new Map<string, string>();
vi.stubGlobal("localStorage", { getItem: (k: string) => store.get(k) ?? null, setItem: (k: string, v: string) => { store.set(k, v); },
  removeItem: (k: string) => { store.delete(k); } });
vi.mock("../pwa/logobucket", () => ({ dropLogoBucket: async () => {} }));

import { SNAP_KEY, asOfLine, keepSnapshot, readSnapshot, takeSnapshot } from "./snapshot";
import { resetUserData } from "./session";

const run = { id: 7, kind: "paper" };
const filled = (owner: unknown = true) => {
  const qc = new QueryClient();
  qc.setQueryData(["owner", "u1"], owner);
  qc.setQueryData(["runs"], [run]);
  qc.setQueryData(["overview", 7], { daily: [1] }, { updatedAt: 1_000_000 });
  qc.setQueryData(["book", 7], { b: 1 });
  qc.setQueryData(["marks"], { by: { XOM: 1 } });
  return qc;
};

beforeEach(() => { store.clear(); vi.useFakeTimers({ now: 1_000_000 }); });
afterEach(() => { vi.useRealTimers(); });

describe("lib/snapshot", () => {
  it("takes the owner's runs, overview (with its time), book and line; never live prices", () => {
    const s = takeSnapshot(filled(), 7)!;
    expect(s).toMatchObject({ uid: "u1", at: 1_000_000, runId: 7, runs: [run], overview: { daily: [1] }, book: { b: 1 }, series: null });
    expect(JSON.stringify(s)).not.toContain("XOM");
  });

  it("takes nothing for an account that is not the owner, or before the check answered", () => {
    expect(takeSnapshot(filled(false), 7)).toBeNull();
    const qc = filled(); qc.removeQueries({ queryKey: ["owner"] });
    expect(takeSnapshot(qc, 7)).toBeNull();
  });

  it("is read back only for the same account and only within 24 hours", () => {
    store.set(SNAP_KEY, JSON.stringify(takeSnapshot(filled(), 7)));
    expect(readSnapshot("u1", 1_000_000 + 60_000)?.runId).toBe(7);
    expect(readSnapshot("someone-else", 1_000_000)).toBeNull();
    expect(readSnapshot(null, 1_000_000)).toBeNull();
    expect(readSnapshot("u1", 1_000_000 + 24 * 3600_000 + 1)).toBeNull();
    store.set(SNAP_KEY, "{broken");
    expect(readSnapshot("u1", 1_000_000)).toBeNull();
  });

  it("is written from the cache's answers, at most every 15 s", async () => {
    const qc = new QueryClient();
    const stop = keepSnapshot(qc, 15_000);
    qc.setQueryData(["owner", "u1"], true);
    qc.setQueryData(["runs"], [run]);
    await qc.fetchQuery({ queryKey: ["overview", 7], queryFn: async () => ({ daily: [2] }) });
    await vi.advanceTimersByTimeAsync(1);
    expect(JSON.parse(store.get(SNAP_KEY)!).overview).toEqual({ daily: [2] });
    await qc.fetchQuery({ queryKey: ["overview", 7], queryFn: async () => ({ daily: [3] }), staleTime: 0 });
    await vi.advanceTimersByTimeAsync(5_000);
    expect(JSON.parse(store.get(SNAP_KEY)!).overview).toEqual({ daily: [2] });
    await vi.advanceTimersByTimeAsync(10_001);
    expect(JSON.parse(store.get(SNAP_KEY)!).overview).toEqual({ daily: [3] });
    stop();
  });

  it("is deleted at sign-out with the rest of the account's data", () => {
    store.set(SNAP_KEY, JSON.stringify(takeSnapshot(filled(), 7)));
    resetUserData(new QueryClient(), () => {});
    expect(store.has(SNAP_KEY)).toBe(false);
  });

  it("is never shown without its time", () => {
    expect(asOfLine(new Date("2026-12-16T21:50:00").getTime(), true)).toMatch(/^as of .*50.* · updating$/);
    expect(asOfLine(new Date("2026-12-16T21:50:00").getTime(), false)).toMatch(/^offline · as of .*50.*$/);
  });
});
