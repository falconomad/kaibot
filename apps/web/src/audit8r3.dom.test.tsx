// @vitest-environment jsdom
// Audit 8, round 3 (W10-1): Pause buying and Sell everything stand on Safety for the run in progress, by its name, whatever
// run the owner is looking at elsewhere. The newest paper run that is scheduled, running or paused is the one Safety must
// name; the sale and Resume carry its name (migration 0110), and only a pause acts on whatever run is in progress.
import { act } from "react";
import { Link } from "react-router-dom";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { client, mount, reducedMotionOn, settle, unmount } from "./a11y/dom";
import { Shell, useRunCtx } from "./components/Shell";
import "./components/TradingState";
import { liveRun } from "./lib/derive";
import { noteRunGone } from "./lib/rungone";
import { Health } from "./pages/Safety";
import { emptyOverview, paperRun } from "./pages/testkit";
import type { Run } from "./lib/api";

const net = vi.hoisted(() => ({ runs: [] as unknown[], broken: false, hang: null as Promise<unknown> | null, sent: [] as string[], payloads: [] as unknown[], keys: [] as string[], refuse: false, result: { state: "waiting" } as unknown }));
vi.mock("./lib/api", async () => {
  const kit = await import("./pages/testkit-api") as Record<string, unknown> & { api: Record<string, unknown> };
  return { ...kit, api: new Proxy({}, { get: (_t, k: string) => k === "runs" ? async () => { if (net.hang) await net.hang; if (net.broken) throw new Error("boom"); return net.runs; }
    : k === "overview" ? async (id: number) => emptyOverview((net.runs as Run[]).find((r) => r.id === id) ?? paperRun({ id }))
    : k === "command" ? async (kind: string, payload: { expected_run?: number }, key: string) => { net.sent.push(kind); net.payloads.push(payload); net.keys.push(key);
      if (net.refuse && payload.expected_run) throw Object.assign(new Error("server words"), { code: "KB412", hint: "run_changed" }); return { queued: true }; }
    : k === "commandResult" ? async () => net.result : kit.api[k] }) };
});

const ended = paperRun({ id: 1, label: "Paper 1", status: "ended", end_reason: "ended by user", ended_on: "2026-12-21" });
const second = paperRun({ id: 2, label: "Paper 2", status: "running", started_on: "2026-12-22" });
const third = paperRun({ id: 3, label: "Paper 3", status: "scheduled", started_on: "2026-12-24" });
const Elsewhere = () => <p id="seen">Home shows {useRunCtx().run.label}<Link to="/safety">to Safety</Link></p>;
const open = async (runs: Run[], path = "/safety") => {
  net.runs = runs;
  await mount(<Shell tabs={{ "/": <Elsewhere />, "/safety": <Health /> }} />, { path, route: "*", seeds: [{ key: ["runs"], data: runs }] });
  await settle(30);
};
const reread = async () => { await act(async () => { await client.refetchQueries({ queryKey: ["runs"] }).catch(() => {}); }); await settle(30); };
const button = (t: string) => [...document.querySelectorAll<HTMLButtonElement>("button")].find((b) => (b.querySelector(".lc-words b") ?? b).textContent === t);
const tap = async (b: HTMLElement | null | undefined) => { if (!b) throw new Error(`no such button in: ${document.body.textContent}`); await act(async () => { b.click(); }); await settle(10); };
const controls = () => document.querySelector(".safety-controls")!.textContent!;
const dialog = () => document.querySelector('[role="dialog"]');
/** the sheet leaves the page a moment after it closed */
const closed = async () => { for (let i = 0; i < 100 && dialog(); i++) await settle(20); expect(dialog()).toBeNull(); };
const SELL = "Sell everything and end the run…";

beforeEach(() => { reducedMotionOn(); net.broken = false; Object.assign(net, { hang: null, sent: [], payloads: [], keys: [], refuse: false, result: { state: "waiting" } }); localStorage.clear(); });
afterEach(async () => { await unmount(); });

describe("liveRun: the run a command acts on", () => {
  it("is the newest paper run that is scheduled, running or paused, in any order of the list", () => {
    const replay = paperRun({ id: 9, kind: "replay", status: "running" });
    expect(liveRun([replay, third, second, ended])?.id).toBe(3);
    expect(liveRun([ended, second, replay])?.id).toBe(2);
    expect(liveRun([paperRun({ id: 4, status: "halted" }), paperRun({ id: 2, status: "paused" })])?.id).toBe(2);
    expect(liveRun([ended, replay])).toBeUndefined();
  });
});

describe("W10-1: Safety is always about the run in progress", () => {
  it("a remembered pick of a run that ended: both controls, for the run that trades, by its name", async () => {
    localStorage.setItem("kb.run", "1");
    await open([second, ended]);
    expect(controls()).toContain("Paper 2, the run in progress");
    expect(controls()).toContain("The other pages show Paper 1.");
    await tap(button("Pause buying"));
    await tap(button(SELL));
    expect(dialog()!.textContent).toContain("This ends Paper 2");
    await tap(dialog()!.querySelector<HTMLElement>("button.danger"));
    expect(net.sent).toEqual(["pause", "flatten_and_stop"]);
  });
  it("the deliberate look at the old run stays on the other pages, there and back", async () => {
    localStorage.setItem("kb.run", "1");
    await open([second, ended], "/");
    expect(document.querySelector("#seen")!.textContent).toContain("Home shows Paper 1");
    await tap(document.querySelector<HTMLElement>("#seen a"));
    expect(controls()).toContain("Paper 2, the run in progress");
    await tap(document.querySelector<HTMLElement>(".brand"));
    expect(document.querySelector("#seen")!.textContent).toContain("Home shows Paper 1");
    expect(localStorage.getItem("kb.run")).toBe("1");
  });
  it("a new run that waits for its start is the one a command hits, also with no pick", async () => {
    await open([third, ended]);
    expect(controls()).toContain("Paper 3, the run that starts next");
    expect(button("Pause buying")).toBeTruthy();
    expect(button(SELL)).toBeTruthy();
  });
  it("no pick: the run on the screen is named too, and nothing is said of other pages", async () => {
    await open([second, ended]);
    expect(controls()).toContain("Paper 2, the run in progress");
    expect(controls()).not.toContain("other pages");
  });
  it("an ended pick and no run in progress: no button that would do nothing, and the page says why", async () => {
    localStorage.setItem("kb.run", "1");
    await open([ended]);
    expect(button("Pause buying")).toBeUndefined();
    expect(button(SELL)).toBeUndefined();
    expect(controls()).toContain("No run is in progress now.");
  });
  it("the list can't be read again and the last one has only ended runs: a new run may trade, so both controls stand", async () => {
    localStorage.setItem("kb.run", "1");
    await open([ended]);
    net.broken = true; await reread();
    expect(controls()).toContain("a new run may be in progress");
    await tap(button("Sell everything…"));
    expect(controls()).toContain("the run in progress now");
    // the question stays while it is open, also when the list is back
    net.broken = false; net.runs = [second, ended]; await reread();
    await tap(button("Sell everything and end the run"));
    expect(net.sent).toEqual(["flatten_and_stop"]);
    expect(controls()).toContain("Paper 2, the run in progress");
  });
  it("the list can't be read again: the run it last named, and what each command would do with a newer one", async () => {
    localStorage.setItem("kb.run", "1");
    await open([second, ended]);
    net.broken = true; await reread();
    expect(controls()).toContain("Paper 2, the run in progress");
    expect(controls()).toContain("Your runs couldn't be read again. If a new run has started since, Pause buying acts on that one, but Resume buying and Sell everything are only for Paper 2.");
    await tap(button(SELL));
    expect(dialog()!.textContent).toContain("Your runs couldn't be read again. This sale is only for Paper 2: if a new run has started since, nothing is sold and this page tells you.");
    expect(document.body.textContent).not.toContain("they act on that one");
  });
  const GONE = "Your command for Paper 2 was not carried out: that run is no longer in progress. Your runs couldn't be read again, so these two controls are for the run in progress now.";
  it("the list can't be read and the sale is refused, another run is in progress: the second press goes through, without a name and under its own question", async () => {
    await open([second, ended]);
    net.broken = true; net.refuse = true; await reread();
    await tap(button(SELL)); await tap(dialog()!.querySelector<HTMLElement>("button.danger")); await settle(30);
    // nothing asks for "the run in progress now" before the owner has read that question
    expect(dialog()).toBeNull(); expect(net.payloads).toEqual([{ expected_run: 2 }]);
    expect(controls()).toContain(GONE); expect(controls()).not.toContain("Paper 2, the run in progress");
    await tap(button("Sell everything…"));
    expect(controls()).toContain("It is for the run in progress now: it sells everything that run holds and ends it.");
    await tap(button("Sell everything and end the run"));
    expect(net.sent).toEqual(["flatten_and_stop", "flatten_and_stop"]); expect(net.payloads[1]).toEqual({}); expect(net.keys[1]).not.toBe(net.keys[0]);
    expect(controls()).toContain("Sell everything is sent.");
    // the list reads again: the normal controls, for the run it names now
    net.broken = false; net.runs = [{ ...third, status: "running" }, { ...second, status: "ended" }, ended]; await reread();
    expect(controls()).toContain("Paper 3, the run in progress"); expect(controls()).not.toContain("was not carried out");
    // and with the list lost once more they stay: that refusal was for another run
    net.broken = true; await reread(); expect(controls()).toContain("Paper 3, the run in progress");
  });
  it("a refusal for one run says nothing about another that is on the screen while the list can't be read", async () => {
    await open([second, ended]); net.broken = true; await reread();
    await act(async () => { noteRunGone(client, 1); });
    expect(controls()).toContain("Paper 2, the run in progress"); expect(controls()).not.toContain("was not carried out");
  });
  it("the same when the engine refuses the sale later", async () => {
    await open([second, ended]);
    net.broken = true; net.result = { state: "refused", kind: "flatten_and_stop", reason: "run_changed", expected_run: 2 }; await reread();
    await tap(button(SELL)); await tap(dialog()!.querySelector<HTMLElement>("button.danger")); await settle(60);
    expect(controls()).toContain(GONE);
    await tap(button("Sell everything…")); await tap(button("Sell everything and end the run"));
    expect(net.payloads).toEqual([{ expected_run: 2 }, {}]);
  });
  it("the list hangs longer than the open question asks for it: the slow read still gets to fail, and the sale is not stuck", async () => {
    await open([second, ended]); net.refuse = true;
    vi.useFakeTimers({ toFake: ["setInterval", "clearInterval"] });
    try {
      let fail!: (e: Error) => void; net.hang = new Promise((_, no) => { fail = no; });
      const slow = net.hang;
      await tap(button(SELL)); net.hang = new Promise(() => {}); // a read started from here on never answers
      await tap(dialog()!.querySelector<HTMLElement>("button.danger")); await settle(30);
      for (let i = 0; i < 2; i++) { await act(async () => { vi.advanceTimersByTime(5_000); }); await settle(10); }
      expect(net.payloads).toEqual([{ expected_run: 2 }]);
      await act(async () => { fail(new Error("timeout")); await slow.catch(() => {}); }); await settle(30);
      expect(controls()).toContain(GONE); expect(dialog()).toBeNull();
      await tap(button("Sell everything…")); await tap(button("Sell everything and end the run"));
      expect(net.payloads).toEqual([{ expected_run: 2 }, {}]);
    } finally { vi.useRealTimers(); }
  });
  it("refused while the list can be read: the name stays", async () => {
    await open([second, ended]); net.refuse = true;
    await tap(button(SELL)); await tap(dialog()!.querySelector<HTMLElement>("button.danger")); await settle(30);
    expect(controls()).toContain("Paper 2, the run in progress"); expect(dialog()).not.toBeNull();
    await tap(dialog()!.querySelector<HTMLElement>("button.danger"));
    expect(net.payloads).toEqual([{ expected_run: 2 }, { expected_run: 2 }]);
  });
  it.each(["at once", "later, by the engine"])("a sale for the run before is refused %s, and the next run is shown by then: the words are for the run it named", async (when) => {
    await open([second, ended]);
    if (when === "at once") net.refuse = true; else net.result = { state: "refused", kind: "flatten_and_stop", reason: "run_changed", expected_run: 2 };
    await tap(button(SELL)); net.runs = [{ ...third, status: "running" }, { ...second, status: "ended" }, ended];
    await tap(dialog()!.querySelector<HTMLElement>("button.danger")); await settle(60); await closed();
    expect(controls()).toContain("Paper 3, the run in progress");
    expect(controls()).toContain("Not done: this was for the run before the one shown now, and that run is over. Press again if you want it for this run.");
    expect(controls()).not.toContain("no longer the one in progress");
  });
  it.each([["with an old pick", "1"], ["with no pick", null]])("a new run starts while the question is open, %s: it closes, nothing is sent, the page says so", async (_t, pick) => {
    if (pick) localStorage.setItem("kb.run", pick);
    await open([second, ended]);
    await tap(button(SELL));
    expect(dialog()!.textContent).toContain("This ends Paper 2");
    net.runs = [{ ...third, status: "running" }, { ...second, status: "ended" }, ended]; await reread();
    await closed();
    expect(net.sent).toEqual([]);
    expect(controls()).toContain("Paper 3, the run in progress");
    expect(controls()).toContain("Another run is on the screen now (Paper 3), so the question was closed. Nothing was sent.");
    await tap(button(SELL));
    expect(dialog()!.textContent).toContain("This ends Paper 3");
  });
  it("an open question asks for the list again by itself", async () => {
    await open([second, ended]);
    net.runs = [{ ...third, status: "running" }, { ...second, status: "ended" }];
    await tap(button(SELL)); await settle(30);
    await closed();
    expect(controls()).toContain("Paper 3, the run in progress");
  });
  it("the run switcher on Safety can bring the other pages back to the run in progress", async () => {
    localStorage.setItem("kb.run", "1");
    await open([second, ended]);
    await tap(document.querySelector<HTMLElement>(".kb-runsw"));
    for (let i = 0; i < 50 && !document.querySelector('[data-testid="run-row"]'); i++) await settle(20);
    const row = [...document.querySelectorAll<HTMLElement>('[data-testid="run-row"]')].find((r) => r.textContent!.includes("Paper 2"))!;
    await tap(row.matches("button") ? row : row.querySelector<HTMLElement>("button") ?? row);
    expect(localStorage.getItem("kb.run")).toBe("2");
    expect(controls()).not.toContain("other pages");
  });
});
