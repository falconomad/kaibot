// @vitest-environment jsdom
// #1984, #1999: every command names the run the owner is looking at (migrations 0110, 0111), so a stale screen can never sell,
// stop or change another run. The controls, what stands in for them, the start of a run, a side run made the main one, and
// the level change: what is sent, what a refusal says, that the run is read again, and that the next press has a new key.
import { act } from "react";
import { useQuery } from "@tanstack/react-query";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { client, doing, mount, q, reducedMotionOn, settle, unmount } from "./a11y/dom";
import { SafetyFallback } from "./components/SafetyFallback";
import { api, type Overview } from "./lib/api";
import { useLevelChange } from "./lib/useLevelChange";
import { Controls } from "./pages/Controls";
import { emptyOverview, paperRun, type Seed } from "./pages/testkit";
import { useSideRun } from "./profiles/useSideRun";
import { useProfileStart } from "./profiles/useStart";

type Sent = [string, ...unknown[]];
const net = vi.hoisted(() => ({ sent: [] as unknown[][], runs: [] as unknown[], reads: 0, fail: null as unknown, runsFail: false, result: { state: "waiting" } as unknown, asked: [] as string[], list: null as unknown, overview: null as unknown, saved: {} as Record<string, unknown> }));
vi.mock("./lib/api", async () => {
  const kit = await import("./pages/testkit-api") as Record<string, unknown> & { api: Record<string, unknown> };
  const does = async (...a: unknown[]) => { net.sent.push(a); if (net.fail) { const e = net.fail; net.fail = null; throw e; } return { queued: true }; };
  const mine: Record<string, unknown> = {
    command: (kind: string, payload: unknown, idem: string) => does(kind, payload, idem),
    newRun: (amount: number, level: string, idem: string, replaces: unknown) => does("new_run", { amount, level, replaces }, idem),
    commandResult: async (idem: string) => { net.asked.push(idem); return net.result; },
    runs: async () => { net.reads++; if (net.runsFail) throw new Error("down"); return net.runs; },
  };
  return { ...kit, api: new Proxy({}, { get: (_t, k: string) => (k === "overview" && net.overview ? async () => net.overview : mine[k] ?? kit.api[k]) }),
    optionalRpc: async (fn: string, a: Record<string, unknown>) => {
      if (fn === "kb_profile_list") { if (net.list instanceof Error) throw net.list; return net.list; }
      if (fn === "kb_profile_save") { net.sent.push([fn, a, a.p_idem]); return net.saved; }
      return /^kb_(new_run|side_run_promote|side_run_start)$/.test(fn) ? does(fn, a, a.p_idem) : null;
    } };
});

const no = (hint: string) => Object.assign(new Error("server words"), { code: "KB412", hint });
const CHANGED = "Not done: the run on this screen is no longer the one in progress. Check the run shown now, then press again if you still want this.";
const five = paperRun({ id: 5, label: "Paper 5" }), six = paperRun({ id: 6, label: "Paper 6" });
const page = () => (document.body.textContent ?? "").replace(/\s+/g, " ");
const button = (t: string) => [...document.querySelectorAll<HTMLButtonElement>("button")].find((b) => ((b.querySelector(".lc-words b") ?? b).textContent ?? "") === t);
const tap = async (b: HTMLElement | null | undefined) => {
  if (!b) throw new Error(`no such button in: ${page().slice(0, 400)}`);
  await act(async () => { b.dispatchEvent(new Event("pointerdown", { bubbles: true })); b.click(); }); await settle(5);
};
const keys = () => net.sent.map((x) => x[2]), sent = () => net.sent as Sent[];
const SELL = "Sell everything and end the run…", yes = () => q<HTMLButtonElement>('[role="dialog"] button.danger');
const ov = (run = five, over: Partial<Overview> = {}): Overview => ({ ...emptyOverview(run), ...over });
/** the frame of the page asks for the runs (components/Shell.tsx) */
const Frame = () => { useQuery({ queryKey: ["runs"], queryFn: api.runs }); return null; };
const controls = (run = five) => mount(<><Frame /><Controls run={run} overview={ov(run)} /></>, { seeds: [{ key: ["runs"], data: [run] }] });

beforeEach(() => { reducedMotionOn(); localStorage.clear(); Object.assign(net, { sent: [], runs: [five], reads: 0, fail: null, runsFail: false, result: { state: "waiting" }, asked: [], list: null, overview: null, saved: {} }); });
afterEach(async () => { await unmount(); });

describe("the two controls", () => {
  it("pause, resume and the sale name the run on the screen", async () => {
    await controls(); await tap(button("Pause buying")); await tap(button("Keep buying (take back the pause)"));
    await tap(button(SELL)); await tap(yes());
    expect(sent().map((x) => x.slice(0, 2))).toEqual([["pause", { expected_run: 5 }], ["resume", { expected_run: 5 }], ["flatten_and_stop", { expected_run: 5 }]]);
  });
  it("no run could be read: Pause and the sale go without a name", async () => {
    await mount(<SafetyFallback retry={() => {}} />, {});
    await tap(button("Pause buying")); await tap(button("Sell everything…")); await tap(button("Sell everything and end the run"));
    expect(sent().map((x) => x.slice(0, 2))).toEqual([["pause", {}], ["flatten_and_stop", {}]]);
  });
  it("the sale is refused, another run is in progress: said in words, the runs are read again, and the next press has a new key", async () => {
    await controls(); net.runs = [six]; net.fail = no("run_changed");
    await tap(button(SELL)); const before = net.reads; await tap(yes()); await settle(20);
    expect(page()).toContain(CHANGED);
    expect(page()).not.toMatch(/KB412|run_changed|server words|Sell everything is sent/);
    expect(net.reads).toBeGreaterThan(before);
    await tap(yes());
    expect(keys()[1]).not.toBe(keys()[0]);
  });
  it("a try without an answer, then a refusal: the third press has a new key", async () => {
    await controls(); net.fail = new Error("lost");
    await tap(button(SELL)); await tap(yes()); net.fail = no("key_used"); await tap(yes()); await tap(yes());
    expect(keys()[1]).toBe(keys()[0]); expect(keys()[2]).not.toBe(keys()[0]);
  });
  it("queued, and the engine refuses it later: the page that sent it says so, and it can be sent again at once", async () => {
    net.result = { state: "refused", kind: "flatten_and_stop", reason: "too_old" };
    await controls(); const before = net.reads; await tap(button(SELL)); await tap(yes()); await settle(30);
    expect(net.asked).toContain(keys()[0]);
    expect(page()).toContain("Not done: it waited too long before kaibo could take it. Press again if you still want this.");
    expect(page()).not.toContain("Sell everything is sent");
    expect(net.reads).toBeGreaterThan(before);
    net.result = { state: "waiting" };
    await tap(button(SELL)); expect(page()).not.toContain("Not done:"); await tap(yes()); await settle(20);
    expect(keys()[1]).not.toBe(keys()[0]);
    expect(page()).toContain("Sell everything is sent");
  });
  it("a pause that was done on another run is said", async () => {
    net.result = { state: "done", kind: "pause", run_changed: true };
    await controls(); await tap(button("Pause buying")); await settle(30);
    expect(page()).toContain("Buying was paused, but for another run than the one this page showed.");
  });
  it("still waiting: nothing is said of it", async () => {
    await controls(); await tap(button("Pause buying")); await settle(30);
    expect(net.asked).toContain(keys()[0]); expect(page()).not.toMatch(/Not done|another run/);
  });
  it("what stands in for them says a refusal in the same words and reads the runs again", async () => {
    await mount(<SafetyFallback retry={() => {}} />, { seeds: [{ key: ["runs"], data: [] }] });
    const spy = vi.spyOn(client, "invalidateQueries"); net.fail = no("key_used");
    await tap(button("Pause buying"));
    expect(page()).toContain("Not done: this press was mixed up with an earlier one.");
    expect(spy).toHaveBeenCalledWith({ queryKey: ["runs"] });
    await tap(button("Pause buying")); expect(keys()[1]).not.toBe(keys()[0]);
  });
});

const caps: Seed = { key: ["profileCaps"], data: { version: 1, kinds: [], fields: [], always_on: [], side_runs: true } };
let s!: ReturnType<typeof useProfileStart>;
const Start = () => { s = useProfileStart(() => {}); return null; };
const start = async (amount: number) => { await doing(() => { s.start.mutate({ kind: "custom", settings: {}, amount, role: "main", profileId: 42 }); }); await settle(10); };
const replaces = () => sent().map((x) => (x[1] as { p_replaces?: unknown }).p_replaces);
describe("a new main run names the one it replaces", () => {
  it("the run in progress", async () => {
    await mount(<Start />, { seeds: [caps, { key: ["runs"], data: [five] }] }); await start(5001);
    expect(sent()[0][1]).toEqual({ p_amount: 5001, p_level: null, p_idem: keys()[0], p_profile: 42, p_replaces: 5 });
  });
  it("\"none\" when the list shows none", async () => {
    net.runs = []; await mount(<Start />, { seeds: [caps, { key: ["runs"], data: [] }] }); await start(5002);
    expect(replaces()).toEqual(["none"]);
  });
  it("the runs could not be read: nothing is sent, and it is said", async () => {
    net.runsFail = true; await mount(<Start />, { seeds: [caps] }); await settle(20); await start(5003);
    expect(net.sent).toEqual([]);
    expect((s.start.error as Error).message).toBe("kaibo could not tell which run this is for. Check the run shown now, then press again");
  });
  it("refused: the runs are read again, and the next press is a new one, for the run shown then", async () => {
    await mount(<Start />, { seeds: [caps, { key: ["runs"], data: [five] }] }); net.runs = [six]; net.fail = no("run_changed"); await start(5004); await settle(20);
    expect((s.start.error as Error & { code?: string }).code).toBe("refused");
    await start(5004);
    expect(replaces()).toEqual([5, 6]); expect(keys()[1]).not.toBe(keys()[0]);
  });
  it("no answer, then the runs can't be read: nothing is sent, it is not said that nothing started, and the key is kept", async () => {
    net.runs = []; await mount(<Start />, { seeds: [caps, { key: ["runs"], data: [] }] }); net.fail = new Error("lost"); await start(5006);
    net.runsFail = true; await act(async () => { await client.refetchQueries({ queryKey: ["runs"] }).catch(() => {}); }); await settle(10); await start(5006);
    expect(net.sent.length).toBe(1); expect((s.start.error as Error & { code?: string }).code).toBeUndefined();
    net.runsFail = false; await act(async () => { await client.refetchQueries({ queryKey: ["runs"] }); }); await settle(10); await start(5006);
    expect(keys()[1]).toBe(keys()[0]);
  });
  it("no answer, then another run is shown: the retry keeps its key and its name, so it can never end the run it started itself", async () => {
    await mount(<Start />, { seeds: [caps, { key: ["runs"], data: [five] }] }); net.fail = new Error("lost"); await start(5005);
    await doing(() => { client.setQueryData(["runs"], [six]); }); await settle(5); await start(5005);
    expect(replaces()).toEqual([5, 5]); expect(keys()[1]).toBe(keys()[0]);
  });
});

describe("a side run made the main one names the run it replaces", () => {
  let x!: ReturnType<typeof useSideRun>;
  const Use = () => { x = useSideRun(3, () => {}); return null; };
  const go = async () => { await doing(() => { x.promote.mutate("replace main run"); }); await settle(10); };
  it("by its id; refused: in words, and a new key for the run shown then", async () => {
    await mount(<Use />, { seeds: [{ key: ["runs"], data: [five] }] }); net.runs = [six]; net.fail = no("run_waiting"); await go(); await settle(20);
    expect(x.promoteError).toBe("Not done: another new run is already waiting to start. Wait until it has started, then decide again.");
    await go();
    expect(replaces()).toEqual([5, 6]); expect(keys()[1]).not.toBe(keys()[0]);
  });
  it("the runs could not be read: nothing is sent, also not later with that key", async () => {
    net.runsFail = true; await mount(<Use />, {}); await settle(20); await go();
    expect(net.sent).toEqual([]);
    expect(x.promoteError).toBe("Not done: kaibo could not tell which run this is for. Check the run shown now, then press again.");
    await doing(() => { client.setQueryData(["runs"], [five]); }); await settle(5); await go();
    expect(replaces()).toEqual([5]);
  });
});

describe("the level change names its run", () => {
  let x!: ReturnType<typeof useLevelChange>;
  const Use = ({ run = five }) => { x = useLevelChange({ run, overview: ov(run), offline: false, onSent: () => {} }); return null; };
  const old: Seed = { key: ["runProfile", 5], data: { run_id: 5, profile: null } };
  const own: Seed = { key: ["runProfile", 5], data: { run_id: 5, profile: { id: 8, kind: "guided", name: "Guided", archived: false, started_version: 1, current_version: 2, pending: false, current: { settings: { level: "balanced" }, effective: {}, nets_off: [], market_filter_off: false } } } };
  const go = async () => { await doing(() => { x.cmd.mutate("conservative"); }); await settle(10); };
  it("the command; refused: in words, and a new key", async () => {
    await mount(<Use />, { seeds: [old] }); net.fail = no("run_changed"); await go();
    expect(x.failed).toBe(CHANGED.replace("Not done", "Not sent"));
    await go();
    expect(sent().map((y) => y[1])).toEqual([{ level: "conservative", expected_run: 5 }, { level: "conservative", expected_run: 5 }]);
    expect(keys()[1]).not.toBe(keys()[0]);
  });
  it("the engine refuses it later: that takes the place of the receipt, until the next change", async () => {
    net.result = { state: "refused", kind: "set_level", reason: "run_changed" };
    await mount(<Use />, { seeds: [old] }); await go(); await settle(20);
    expect([x.failed, x.receipt]).toEqual([CHANGED, null]);
    net.result = { state: "waiting" }; await go(); await settle(20);
    expect(x.failed).toBeNull(); expect(x.receipt).toMatch(/^Sent at /);
  });
  it("through its profile: asked for by the key the server gave", async () => {
    net.list = [{ id: 8, kind: "guided", active_run_id: 5 }]; net.saved = { id: 8, saved: true, level_command: "profile:abc" }; net.result = { state: "refused", reason: "too_old" };
    await mount(<Use />, { seeds: [own] }); await go(); await settle(20);
    expect(sent().map((y) => y[0])).toEqual(["kb_profile_save"]); expect(net.asked[0]).toBe("profile:abc");
    expect(x.failed).toMatch(/^Not done: it waited too long/);
  });
  describe("R1-DATABASE-2: the save answers that no level change was queued", () => {
    beforeEach(() => { net.list = [{ id: 8, kind: "guided", active_run_id: 5 }]; net.saved = { id: 8, saved: false, level_change_queued: false }; net.result = { state: "unknown" }; net.overview = ov(five); });
    it("the run is not at the level: never \"Sent\", and the next press is a new save", async () => {
      await mount(<Use />, { seeds: [own] }); await go();
      expect([x.receipt, x.sent]).toEqual([null, null]);
      expect(x.failed).toBe("Not sent: this level is saved in the rule, but the run is not at it. Choose another level first, then this one again.");
      await go(); expect(keys()[1]).not.toBe(keys()[0]);
    });
    it("an earlier try of the same press did queue it: sent, and its outcome is asked for", async () => {
      net.result = { state: "waiting" }; await mount(<Use />, { seeds: [own] }); await go();
      expect(x.failed).toBeNull(); expect(x.receipt).toMatch(/^Sent at /); expect(net.asked[0]).toBe(`profile:${keys()[0]}`);
    });
    it("the run is at the level by now, or a change waits: no error", async () => {
      net.overview = { ...ov(five), segments: [{ level: "conservative", from_session: "2026-01-02" }] }; await mount(<Use />, { seeds: [own] }); await go();
      expect(x.failed).toBeNull();
      net.overview = { ...ov(five), pending_commands: [{ kind: "set_level", ts: "2026-12-10T15:00:00Z", payload: { level: "conservative" } }] }; await go(); expect(x.failed).toBeNull();
    });
  });
  it.each([[[{ id: 8, kind: "guided", active_run_id: 6 }], CHANGED], [[{ id: 8, kind: "guided", active_run_id: null }], CHANGED], [new Error("down"), "Not done: kaibo could not tell which run this is for. Check the run shown now, then press again."]])
  ("its profile plays another run by now, or that can't be read: nothing is saved (%#)", async (list, words) => {
    net.list = list; await mount(<Use />, { seeds: [own] }); await go();
    expect(net.sent).toEqual([]); expect(x.failed).toBe(words.replace("Not done", "Not sent"));
  });
});
