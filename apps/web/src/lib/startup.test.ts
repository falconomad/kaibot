// P7-1 (#1632): the shell's first questions go out beside the ownership check, under the keys the shell reads.
import { QueryClient } from "@tanstack/react-query";
import { beforeEach, describe, expect, it, vi } from "vitest";

const calls = vi.hoisted(() => [] as string[]);
vi.mock("./api", () => ({ api: new Proxy({}, { get: (_t, k) => (...a: unknown[]) => { calls.push(`${String(k)}(${a.filter((x) => typeof x !== "object").join(",")})`); return k === "runs"
  ? Promise.resolve([{ id: 4, kind: "paper" }, { id: 5, kind: "replay" }]) : Promise.resolve({ ok: k }); } }) }));

const store = new Map<string, string>();
vi.stubGlobal("localStorage", { getItem: (k: string) => store.get(k) ?? null, setItem: (k: string, v: string) => { store.set(k, v); } });

import { SEEN_KEY, prefetchStart, rememberSeen, routeFor, startRun } from "./startup";

beforeEach(() => { calls.length = 0; store.clear(); });

describe("lib/startup", () => {
  it("with nothing remembered asks for the runs, then at once for the run the shell will show", async () => {
    prefetchStart(new QueryClient());
    expect(calls).toEqual(["runs()"]);
    await vi.waitFor(() => expect(calls).toEqual(["runs()", "overview(4)", "book(4)", "equitySeries(4)", "health()"]));
  });

  it("for the paper run shown last asks the runs, overview, book, pot line and health at once", async () => {
    store.set(SEEN_KEY, JSON.stringify({ id: 4, paper: true }));
    const qc = new QueryClient();
    prefetchStart(qc);
    expect(calls).toEqual(["runs()", "overview(4)", "book(4)", "equitySeries(4)", "health()"]);
    await vi.waitFor(() => expect(qc.getQueryData(["overview", 4])).toEqual({ ok: "overview" }));
    expect(qc.getQueryData(["book", 4])).toBeDefined();
    expect(qc.getQueryData(["equity_series", 4])).toBeDefined();
  });

  it("a run picked in the menu wins; its kind unknown, only its overview is asked", () => {
    store.set(SEEN_KEY, JSON.stringify({ id: 4, paper: true }));
    store.set("kb.run", "5");
    expect(startRun()).toEqual({ id: 5, paper: false });
    prefetchStart(new QueryClient());
    expect(calls).toEqual(["runs()", "overview(5)"]);
  });

  it("a damaged record is treated as none", () => {
    store.set(SEEN_KEY, "{oops");
    expect(startRun()).toBeNull();
  });

  it("remembers the run whose overview arrived, and whether it is paper", async () => {
    const qc = new QueryClient();
    rememberSeen(qc);
    await qc.fetchQuery({ queryKey: ["runs"], queryFn: async () => [{ id: 5, kind: "replay" }] });
    await qc.fetchQuery({ queryKey: ["overview", 5], queryFn: async () => ({}) });
    expect(JSON.parse(store.get(SEEN_KEY)!)).toEqual({ id: 5, paper: false });
  });
});

describe("P7-6: the lazy route an address opens", () => {
  it("maps addresses to their route, exact first, and nothing for Home or an unknown address", () => {
    expect(routeFor("/positions")).toBe("/positions");
    expect(routeFor("/positions/")).toBe("/positions");
    expect(routeFor("/positions/12")).toBe("/positions/:id");
    expect(routeFor("/rule/rules")).toBe("/rule/rules");
    expect(routeFor("/rule/rules/new")).toBe("/rule/rules/:id");
    expect(routeFor("/safety")).toBe("/safety");
    for (const p of ["/", "/nope", "/positions/12/x", "/register", ""]) expect(routeFor(p), p).toBeNull();
  });
});
