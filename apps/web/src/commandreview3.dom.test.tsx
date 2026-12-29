// @vitest-environment jsdom
// The third independent review of #2073 (#2097), its tests taken over: what is said when nothing was read, a second quick tap in
// the stand-in, a question that must not open by itself; and the words of a page that takes the stand-in's place.
import { act } from "react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { client, mount, q, reducedMotionOn, settle, unmount } from "./a11y/dom";
import { Health } from "./pages/Safety";
import { NOT_SENT } from "./lib/writes";
import { emptyOverview, paperRun } from "./pages/testkit";
import type { Overview } from "./lib/api";

type Net = { runs: () => Promise<unknown>; overview: () => Promise<unknown>; command: () => Promise<unknown>; sent: { kind: string; idem: string }[] };
const net = vi.hoisted(() => ({}) as Net);
vi.mock("./lib/api", async () => {
  const kit = await import("./pages/testkit-api") as Record<string, unknown> & { api: Record<string, unknown> };
  return { ...kit, api: new Proxy({}, { get: (_t, k: string) => k === "runs" ? () => net.runs() : k === "overview" ? () => net.overview()
    : k === "command" ? (kind: string, _p: unknown, idem: string) => { net.sent.push({ kind, idem }); return net.command(); } : kit.api[k] }) };
});

const never = () => new Promise<never>(() => {});
const run = paperRun({ id: 1 }), ov = (over: Partial<Overview> = {}): Overview => ({ ...emptyOverview(run), ...over });
const button = (t: string | RegExp) => [...document.querySelectorAll<HTMLButtonElement>("button")].find((b) => { const x = (b.querySelector(".lc-words b") ?? b).textContent ?? ""; return typeof t === "string" ? x === t : t.test(x); });
const tap = async (b: HTMLElement | undefined) => {
  if (!b) throw new Error("no such button in: " + document.body.textContent?.slice(0, 400));
  await act(async () => { b.dispatchEvent(new Event("pointerdown", { bubbles: true })); b.click(); });
  await settle(5);
};
const page = () => document.body.textContent ?? "";
const kinds = () => net.sent.map((x) => x.kind);
const SELL = "Sell everything and end the run…";
const confirmSale = () => tap(document.querySelector<HTMLButtonElement>('[role="dialog"] button.danger') ?? undefined);

beforeEach(async () => {
  reducedMotionOn(); vi.useRealTimers(); net.sent = []; net.runs = never; net.overview = never; net.command = async () => ({ queued: true });
  localStorage.clear();
});
afterEach(async () => { vi.useRealTimers(); await unmount(); });

const safety = (over: Partial<Overview> = {}, r = run) => mount(<Health />, { ctx: { run: r, runs: [r], overview: ov(over) } as never });

const later = (ms: number) => { vi.restoreAllMocks(); const n = Date.now(); vi.spyOn(Date, "now").mockReturnValue(n + ms); };
afterEach(() => { vi.restoreAllMocks(); });
const AGAIN = "Send it again: sell everything and end the run…";
const row = () => button(AGAIN) ?? button(SELL);
const note = () => /already sent at/.test(q('[role="dialog"]')?.textContent ?? "");
const standIn = async () => { const { SafetyFallback } = await import("./components/SafetyFallback"); await mount(<SafetyFallback retry={() => {}} />, {}); };
let to = (_: any) => {};
const host = async (first: any = {}) => {
  const { Controls } = await import("./pages/Controls"), { useState } = await import("react");
  const Host = () => { const [s, set] = useState<any>({ status: "running", ...first }); to = (x) => set((o: any) => ({ ...o, ...x })); const r = paperRun({ id: 1, status: s.status }); return <Controls run={r} overview={{ ...ov({ pending_commands: s.pending ?? [] }), run: { ...r, status: s.told ?? s.status } }} />; };
  await mount(<Host />, {});
};
const main = () => document.querySelector<HTMLButtonElement>(".ctl-main")!;
const back = () => document.querySelector<HTMLButtonElement>(".ctl-back")!;


const standInSell = async () => { await tap(button("Sell everything…")); };
const yes = () => button("Sell everything and end the run");
describe("wiring", () => {
  it("W1 no overview read: the sent text keeps its condition", async () => {
    await mount(<Health />, { ctx: { run, runs: [run], overview: undefined } as never }); await tap(button(SELL)); await confirmSale();
    expect(page()).toContain("Sell everything is sent. kaibo picks it up within about 10 seconds while it runs");
  });
  it("W2 stand-in: two quick taps on the confirm: one sale, and the question stays while it is sent", async () => {
    let go = () => {}; net.command = () => new Promise((ok) => { go = () => ok({}); });
    await standIn(); await standInSell(); const b = yes()!; await act(async () => { b.click(); b.click(); }); await settle(20);
    const open = !!document.querySelector('[role="group"]'); await act(async () => { go(); }); await settle(10);
    expect({ sent: kinds(), open }).toEqual({ sent: ["flatten_and_stop"], open: true });
  });
  it("W3 offline: not sent, nothing remembered; an earlier one stays", async () => {
    net.command = async () => { throw new Error(NOT_SENT); }; await safety(); await tap(button(SELL)); await confirmSale();
    expect(page()).not.toMatch(/was sent at/); await unmount();
    net.command = async () => ({}); await safety(); await tap(button(SELL)); await confirmSale(); await unmount(); later(180_000);
    net.command = async () => { throw new Error(NOT_SENT); }; await safety(); await tap(button(AGAIN)); await confirmSale(); expect(note()).toBe(true); expect(page()).toMatch(/Sell everything was sent at/); expect(row()?.textContent).toContain("Send it again");
  });
  it("W4 server says no (code): as before it was asked", async () => {
    net.command = async () => { throw Object.assign(new Error("not authorised"), { code: "42501" }); }; await safety(); await tap(button(SELL)); await confirmSale();
    expect(page()).toContain("this sign-in isn't allowed"); expect(page()).not.toMatch(/may have arrived/); net.command = async () => ({}); await confirmSale(); expect(kinds().length).toBe(2);
  });
  it("W5 the sale is on its way in the stand-in, Safety is drawn beside it: no second one", async () => {
    let go = () => {}; net.command = () => new Promise((ok) => { go = () => ok({}); });
    const { SafetyFallback } = await import("./components/SafetyFallback");
    await mount(<><SafetyFallback retry={() => {}} /><Health /></>, { ctx: { run, runs: [run], overview: ov() } as never });
    await standInSell(); await tap(yes()); expect(main().disabled).toBe(true); expect(row()).toBeUndefined();
    await act(async () => { go(); }); await settle(10); expect(row()).toBeUndefined(); expect(main().disabled).toBe(false); expect(kinds().length).toBe(1);
  });
  it("W6 her question is open, a sale from the phone is listed; 3 minutes later the question does not come by itself", async () => {
    await host(); await tap(button(SELL)); const p = { kind: "flatten_and_stop", ts: new Date().toISOString(), payload: {} };
    await act(async () => { to({ pending: [p] }); }); await settle(20); expect(q('[role="dialog"] button.danger')).toBeNull(); later(180_000); await act(async () => { to({}); }); await settle(20);
    expect({ open: !!q('[role="dialog"] button.danger'), note: note() }).toEqual({ open: false, note: false });
  });
  it("W7 listed and waiting for 3 minutes, read well: can be sent again with the note, words", async () => {
    await host({ pending: [{ kind: "flatten_and_stop", ts: new Date(Date.now() - 180_000).toISOString(), payload: {} }] }); expect(row()?.textContent).toContain("Send it again"); await tap(row()); expect(note()).toBe(true);
  });
  it("W8 the pause waits 10 minutes in a list that is read: take-back works and sends a resume", async () => {
    await host({ pending: [{ kind: "pause", ts: new Date(Date.now() - 600_000).toISOString(), payload: {} }] }); later(5_000); expect(main().textContent).toBe("Pause sent"); expect(back().disabled).toBe(false); await tap(back()); expect(kinds()).toEqual(["resume"]);
  });
  it("W9 the run ends on the screen while the sale's answer is out, a new run comes: its sale is free and named", async () => {
    await safety(); await tap(button(SELL)); await confirmSale(); await unmount(); const next = paperRun({ id: 2 }); await safety({ run: next }, next); expect(row()?.textContent).toContain(SELL); await tap(row()); expect(note()).toBe(true); await confirmSale(); expect(net.sent[1].idem).not.toBe(net.sent[0].idem);
  });

  it("W10 the stand-in's second quick tap, then no answer: the failure is said and it can be sent again", async () => {
    let no = () => {}; net.command = () => new Promise((_ok, bad) => { no = () => bad(new Error("x")); });
    await standIn(); await standInSell(); const b = yes()!; await act(async () => { b.click(); b.click(); }); await act(async () => { no(); }); await settle(10);
    expect(page()).toContain("No answer came: the command may have arrived"); expect(page()).toContain("It may have arrived"); expect(yes()!.disabled).toBe(false); // the question stays, with its failure
  });

  it("a sale that waits in the list: the question says so (#2097, 7)", async () => {
    await host({ pending: [{ kind: "flatten_and_stop", ts: new Date(Date.now() - 180_000).toISOString(), payload: {} }] }); await tap(row());
    expect(q('[role="dialog"]')?.textContent).toMatch(/already sent at [^.]* and is still waiting\. This one is only for the run shown here: a run started since is not touched\./);
  });
  it("Safety takes the stand-in's place with Resume buying: a second tap meant for Pause buying sends nothing for a second (#2097, 8)", async () => {
    await standIn(); await tap(button("Pause buying")); await unmount();
    const paused = paperRun({ id: 1, status: "paused" }); await safety({ run: paused }, paused); expect(main().textContent).toBe("Resume buying");
    await tap(main()); expect(kinds()).toEqual(["pause"]);
    later(1_500); await tap(main()); expect(kinds()).toEqual(["pause", "resume"]);
  });
});

describe("W10-6: a lost answer is over once an overview asked for after it shows the command; a refusal never", () => {
  const LOST = "No answer to the command";
  const lose = () => { net.command = async () => { throw new TypeError("Failed to fetch"); }; };
  const cmd = (kind: string) => ({ kind, ts: new Date().toISOString(), payload: {} });
  /** The page reads the overview, as Shell does. */
  const reads = async (x: { status?: string; pending?: unknown[] }) => {
    const { noteRead } = await import("./lib/commandstore"), r = paperRun({ id: 1, status: x.status ?? "running" } as never);
    const o = await noteRead(1, async () => ({ ...ov({ pending_commands: (x.pending ?? []) as never }), run: r }));
    await act(async () => { client.setQueryData(["overview", 1], o); to({ status: "running", pending: [], ...x }); }); await settle(5);
  };
  it("a pause whose answer was lost: said while nothing is known, gone once the run is paused, and it does not come back", async () => {
    await host(); lose();
    await tap(main());
    expect(page()).toContain(LOST);
    await reads({ status: "paused" });
    expect(page()).not.toContain(LOST);
    await reads({ status: "running" });
    expect(page()).not.toContain(LOST);
  });
  it("gone as well once the server lists it", async () => {
    await host(); lose();
    await tap(main());
    await reads({ pending: [cmd("pause")] });
    expect(page()).toContain("Pause sent");
    expect(page()).not.toContain(LOST);
  });
  it("another command in the list is not this one: the error stays", async () => {
    await host(); lose();
    await tap(main());
    await reads({ pending: [cmd("set_level")] });
    expect(page()).toContain(LOST);
  });
  it("taking a pause back failed while the pause still waits: the error stays", async () => {
    await host({ pending: [cmd("pause")] }); lose();
    await tap(back());
    await reads({ pending: [cmd("pause")] });
    expect(page()).toContain(LOST);
  });
  /** Paused; Resume is answered, and the overview on the screen is still the one from before it. */
  const resumed = async () => {
    await host({ status: "paused" }); await reads({ status: "paused" });
    later(1_500); await tap(main()); expect(kinds()).toEqual(["resume"]);
    later(5_000);
  };
  it("Resume answered, then Stay paused gets no answer: an overview from before says nothing about it", async () => {
    await resumed(); lose();
    await tap(back());
    expect(kinds()).toEqual(["resume", "pause"]);
    expect(page()).toContain(LOST);
    await reads({ status: "paused", pending: [cmd("resume")] }); // only the resume arrived: buying will start again
    expect(page()).toContain(LOST);
    await reads({ status: "paused", pending: [cmd("resume"), cmd("pause")] });
    expect(page()).not.toContain(LOST);
  });
  it("Resume answered, then Stay paused is refused: the refusal stays, whatever is read later", async () => {
    await resumed(); net.command = async () => { throw Object.assign(new Error("not authorised"), { code: "42501" }); };
    await tap(back());
    expect(page()).toContain("The command was refused: this sign-in isn't allowed");
    await reads({ status: "paused" });
    expect(page()).toContain("The command was refused: this sign-in isn't allowed");
  });
  it("a sale: listed before it was sent again proves nothing, listed after it does", async () => {
    const old = { ...cmd("flatten_and_stop"), ts: new Date(Date.now() - 180_000).toISOString() };
    await host({ pending: [old] }); await reads({ pending: [old] }); lose();
    await tap(row()); await confirmSale();
    expect(page()).toContain(LOST);
    await reads({ pending: [old, cmd("flatten_and_stop")] });
    expect(page()).not.toContain(LOST);
  });
});

describe("#2119: a resume that may still apply: Safety is not certain that buying is paused", () => {
  const paused = paperRun({ id: 1, status: "paused" } as never), CERTAIN = /Paused ·|Buying paused|paused by you|will not buy/;
  const open = async () => { const o = { ...ov(), run: paused }; client.setQueryData(["overview", 1], o); await mount(<Health />, { ctx: { run: paused, runs: [paused], overview: o, risk: { severity: "warn", items: ["Buying paused"] } } as never }); await settle(20); };
  const resume = async () => { await open(); later(5_000); await tap(main()); };
  it("before it, the page says it plainly", async () => { await open(); expect(page()).toMatch(CERTAIN); expect(back()).toBeNull(); });
  it("answered, then 130 s of silence, and a day: the whole page keeps its doubt, and Stay paused sends a pause", async () => {
    await resume(); await unmount();
    for (const ms of [130_000, 86_400_000]) {
      later(ms); await open();
      expect(page()).not.toMatch(CERTAIN); expect(page()).toContain("not known yet if buying is paused or on"); expect(back().textContent).toContain("Stay paused");
      await unmount();
    }
    await open(); await tap(back()); expect(kinds()).toEqual(["resume", "pause"]);
  });
  it("its answer is lost: at once; and still when the answer to Stay paused is lost too", async () => {
    net.command = async () => { throw new TypeError("Failed to fetch"); };
    await resume(); expect(page()).not.toMatch(CERTAIN); expect(back().disabled).toBe(false);
    await tap(back()); expect(kinds()).toEqual(["resume", "pause"]); expect(page()).not.toMatch(CERTAIN); expect(back().textContent).toContain("Stay paused");
  });
  it("refused: said as such, and paused is certain", async () => {
    net.command = async () => { throw Object.assign(new Error("not authorised"), { code: "42501" }); };
    await resume(); expect(page()).toContain("The command was refused"); expect(page()).toMatch(CERTAIN); expect(back()).toBeNull();
  });
});
