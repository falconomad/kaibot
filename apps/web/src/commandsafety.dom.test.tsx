// @vitest-environment jsdom
// Audit 8, the web's commands: one failed read of the runs never takes the app away (W8-1); a second tap on "Pause buying"
// never sends a resume (W8-2); Safety's controls work while the runs or the overview hang (W8-6); a sale has its own
// receipt, and an unknown state never sends a second one (W8-7).
import { act } from "react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { client, mount, q, reducedMotionOn, settle, unmount } from "./a11y/dom";
import { Shell } from "./components/Shell";
import { Health } from "./pages/Safety";
import { emptyOverview, paperRun, type Seed } from "./pages/testkit";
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
const shell = (seeds: Seed[], path = "/safety") => mount(<Shell />, { path, route: "*", seeds, children: undefined });
const page = () => document.body.textContent ?? "";
const kinds = () => net.sent.map((x) => x.kind);
const SELL = "Sell everything and end the run…";
const confirmSale = () => tap(document.querySelector<HTMLButtonElement>('[role="dialog"] button.danger') ?? undefined);
/** the page is gone and drawn again; what it knew of the sale is in the browser's storage */
const reload = async () => { await unmount(); };

beforeEach(async () => {
  reducedMotionOn(); vi.useRealTimers(); net.sent = []; net.runs = never; net.overview = never; net.command = async () => ({ queued: true });
  localStorage.clear();
});
afterEach(async () => { vi.useRealTimers(); await unmount(); });

describe("W8-1: a failed read of the runs", () => {
  it("with the list in memory the app stays, Pause and Sell everything among it", async () => {
    await shell([{ key: ["runs"], data: [run] }, { key: ["overview", 1], data: ov() }]);
    net.runs = async () => { throw new Error("boom"); };
    await act(async () => { await client.refetchQueries({ queryKey: ["runs"] }).catch(() => {}); });
    await settle(20);
    expect(client.getQueryState(["runs"])!.status).toBe("error");
    expect(page()).not.toContain("Your runs couldn't load");
    expect(q("header.top")).not.toBeNull();
    expect(page()).toContain("Your runs couldn't be read again: the figures below may be behind.");
  });
  it("with no list at all Safety still has both controls, and says what is missing", async () => {
    net.runs = async () => { throw new Error("boom"); };
    await shell([]);
    for (let i = 0; i < 60 && !button("Pause buying"); i++) await settle(20);
    expect(page()).toContain("Your runs couldn't load");
    await tap(button("Pause buying"));
    expect(kinds()).toEqual(["pause"]);
    await tap(button("Pause buying"));
    expect(kinds()).toEqual(["pause"]);
  });
});

const safety = (over: Partial<Overview> = {}, r = run) => mount(<Health />, { ctx: { run: r, runs: [r], overview: ov(over) } as never });
describe("W8-2: a tap does what its words said when the finger went down", () => {
  it("a second tap on Pause buying sends nothing; taking it back has its own button", async () => {
    await safety();
    const b = button("Pause buying")!;
    await tap(b); await tap(b); await tap(b);
    expect(kinds()).toEqual(["pause"]);
    expect(b.textContent).toBe("Pause sent");
    const back = button("Keep buying (take back the pause)")!;
    expect(back).not.toBe(b);
    await tap(back);
    expect(kinds()).toEqual(["pause", "resume"]);
  });
  it("the engine pauses the run while the finger is down: it sends the pause it said; right after the change a tap is not taken", async () => {
    const { Controls } = await import("./pages/Controls");
    let to = (_: string) => {};
    const { useState } = await import("react");
    const Host = () => { const [status, set] = useState("running"); to = set; const r = paperRun({ id: 1, status: status as never }); return <Controls run={r} overview={{ ...ov(), run: r }} />; };
    await mount(<Host />, {});
    const b = button("Pause buying")!;
    await act(async () => { b.dispatchEvent(new Event("pointerdown", { bubbles: true })); to("paused"); });
    expect(b.textContent).toBe("Resume buying");
    await act(async () => { b.click(); }); await settle(5);
    expect(kinds()).toEqual(["pause"]);
  });
  it("right after the words changed a tap is not taken; a moment later it is", async () => {
    const { Controls } = await import("./pages/Controls");
    let to = (_: string) => {};
    const { useState } = await import("react");
    const Host = () => { const [status, set] = useState("running"); to = set; const r = paperRun({ id: 1, status: status as never }); return <Controls run={r} overview={{ ...ov(), run: r }} />; };
    await mount(<Host />, {});
    await act(async () => { to("paused"); });
    await tap(button("Resume buying"));
    expect(kinds()).toEqual([]);
    const at = Date.now(); vi.spyOn(Date, "now").mockReturnValue(at + 1_500);
    await tap(button("Resume buying"));
    vi.restoreAllMocks();
    expect(kinds()).toEqual(["resume"]);
  });
  it("the page rests before the answer comes: both controls work when it is back", async () => {
    const { Activity, useState } = await import("react");
    let show = (_: boolean) => {}, answer = () => {};
    net.command = () => new Promise((ok) => { answer = () => ok({ queued: true }); });
    const { Controls } = await import("./pages/Controls");
    const Host = () => { const [on, set] = useState(true); show = set; return <Activity mode={on ? "visible" : "hidden"}><Controls run={run} overview={ov()} /></Activity>; };
    await mount(<Host />, {});
    await tap(button("Pause buying"));
    await act(async () => { show(false); });
    await act(async () => { answer(); }); await settle(5);
    await act(async () => { show(true); }); await settle(5);
    net.command = async () => ({ queued: true });
    await tap(button(SELL)); await confirmSale();
    expect(kinds()).toEqual(["pause", "flatten_and_stop"]);
  });
});

describe("W8-6: the runs or the overview hang", () => {
  it("the overview hangs: both controls are on Safety", async () => {
    await mount(<Shell tabs={{ "/safety": <Health /> }} />, { path: "/safety", route: "*", seeds: [{ key: ["runs"], data: [run] }] });
    await settle(20);
    expect(button("Pause buying")).toBeTruthy();
    expect(button(SELL)).toBeTruthy();
  });
  it("the runs hang: after a moment the two controls stand in; an open question stays when the list comes", async () => {
    let come = (_: unknown) => {};
    net.runs = () => new Promise((ok) => { come = ok; });
    await shell([]);
    expect(button("Pause buying")).toBeUndefined();
    for (let i = 0; i < 80 && !button("Sell everything…"); i++) await settle(50);
    await tap(button("Sell everything…"));
    await act(async () => { come([run]); }); await settle(20);
    await tap(button("Sell everything and end the run"));
    expect(kinds()).toEqual(["flatten_and_stop"]);
  }, 15_000);
});

describe("W8-7: Sell everything has its own receipt", () => {
  it("the overview can't be read after the sale: it is not offered again, also after a reload", async () => {
    await safety();
    await tap(button(SELL)); await confirmSale();
    expect(page()).toContain("Sell everything is sent.");
    expect(button(SELL)).toBeUndefined();
    await reload();
    await safety();
    expect(button(SELL)).toBeUndefined();
    const at = Date.now(); vi.spyOn(Date, "now").mockReturnValue(at + 60_000);
    await reload(); await safety();
    expect(page()).toMatch(/Sell everything was sent at .* could not be read yet\./);
    vi.restoreAllMocks();
    expect(kinds()).toEqual(["flatten_and_stop"]);
  });
  it("no answer: a second try, also after a reload, sends the same key", async () => {
    net.command = async () => { throw new Error("no answer"); };
    await safety();
    await tap(button(SELL)); await confirmSale();
    await reload(); await safety();
    await tap(button(SELL)); await confirmSale();
    expect(net.sent).toHaveLength(2);
    expect(net.sent[1].idem).toBe(net.sent[0].idem);
  });
  it("asked for after the sale, the list no longer has it and the run goes on: it can be asked again, with a new key", async () => {
    await safety();
    await tap(button(SELL)); await confirmSale();
    await unmount(); await settle(5);
    const { noteRead } = await import("./lib/readfrom");
    await noteRead(1, async () => ov());
    await mount(<Health />, { ctx: { run, runs: [run], overview: ov() } as never, seeds: [{ key: ["overview", 1], data: ov() }] });
    await settle(5);
    await tap(button(SELL)); await confirmSale();
    expect(net.sent[1].idem).not.toBe(net.sent[0].idem);
  });
  it("another run: the receipt of the old one does not hold its sale back", async () => {
    await safety();
    await tap(button(SELL)); await confirmSale();
    await unmount();
    const next = paperRun({ id: 2 });
    await safety({ run: next }, next);
    expect(button(SELL)).toBeTruthy();
  });
});

describe("the words around the controls", () => {
  it("W8-20: while the overview loads Safety says that both controls work already", async () => {
    await mount(<Shell tabs={{ "/safety": <Health /> }} />, { path: "/safety", route: "*", seeds: [{ key: ["runs"], data: [run] }] });
    await settle(20);
    expect(page()).toContain("Loading the run's figures. Both controls work already.");
  });
  it("W8-12: the overview says paused, the list of runs does not yet: the list is asked again at once", async () => {
    let asked = 0; net.runs = async () => { asked++; return [run]; };
    const { useQuery } = await import("@tanstack/react-query"), { api } = await import("./lib/api");
    const Asker = () => { useQuery({ queryKey: ["runs"], queryFn: api.runs }); return <Health />; };
    await mount(<Asker />, { ctx: { run, runs: [run], overview: ov({ run: { ...run, status: "paused" } }) } as never, seeds: [{ key: ["runs"], data: [run] }] });
    await settle(20);
    expect(asked).toBeGreaterThan(0);
  });
});

// The independent review of #2073: its failing tests, taken over.
describe("the review of #2073", () => {
  const later = (ms: number) => { const n = Date.now(); vi.spyOn(Date, "now").mockReturnValue(n + ms); };
  afterEach(() => { vi.restoreAllMocks(); });
  let to = (_: string) => {};
  const host = async (o: Partial<Overview> = {}) => {
    const { Controls } = await import("./pages/Controls"), { useState } = await import("react");
    const Host = () => { const [s, set] = useState({ status: "running" }); to = (status) => set({ status }); const r = paperRun({ id: 1, status: s.status as never }); return <Controls run={r} overview={{ ...ov(o), run: r }} />; };
    await mount(<Host />, {});
  };
  const main = () => document.querySelector<HTMLButtonElement>(".ctl-main")!;

  it("1: taken back on another device, or not applied: Pause buying is there again after two minutes, whatever is known", async () => {
    await host(); await tap(main()); expect(main().textContent).toBe("Pause sent");
    later(119_000); await act(async () => { to("running"); }); expect(main().disabled).toBe(true);
    vi.restoreAllMocks(); later(121_000); await act(async () => { to("running"); });
    expect(main().textContent).toBe("Pause buying"); expect(main().disabled).toBe(false);
  });
  it("1: and at once when an overview asked for after the pause has no such command", async () => {
    await shell([{ key: ["runs"], data: [run] }], "/x");
    await unmount();
    net.runs = async () => [run]; net.overview = async () => ov();
    await mount(<Shell tabs={{ "/safety": <Health /> }} />, { path: "/safety", route: "*", seeds: [{ key: ["runs"], data: [run] }] });
    await settle(20);
    net.overview = never;
    await tap(main()); await settle(10);
    expect(main().textContent).toBe("Pause sent");
    net.overview = async () => ov();
    await act(async () => { await client.refetchQueries({ queryKey: ["overview"] }); }); await settle(10);
    expect(main().textContent).toBe("Pause buying");
  });
  it("2: the engine applies the pause while a finger is down on Pause sent: nothing is sent", async () => {
    await host(); await tap(main()); later(5_000);
    main().dispatchEvent(new Event("pointerdown", { bubbles: true }));
    await act(async () => { to("paused"); });
    vi.restoreAllMocks(); later(20_000);
    await act(async () => { main().click(); }); await settle(5);
    expect(kinds()).toEqual(["pause"]);
  });
  it("2: a whole tap right after Pause sent became Resume buying: nothing is sent", async () => {
    await host(); await tap(main()); later(5_000);
    await act(async () => { to("paused"); }); await tap(main());
    expect(kinds()).toEqual(["pause"]);
  });
  it("3: a later pause has a new key, after a pause nobody answered and a resume in between", async () => {
    let n = 0; net.command = async () => { if (!n++) throw new Error("No answer"); return { queued: true }; };
    await host(); await tap(main());
    await act(async () => { to("paused"); }); later(60_000); await tap(main());
    await act(async () => { to("running"); }); vi.restoreAllMocks(); later(3_600_000); await tap(main());
    expect(kinds()).toEqual(["pause", "resume", "pause"]);
    expect(net.sent[2].idem).not.toBe(net.sent[0].idem);
  });
  it("3: a retry of the same pause keeps its key", async () => {
    let n = 0; net.command = async () => { if (!n++) throw new Error("No answer"); return { queued: true }; };
    await host(); await tap(main()); await tap(main());
    expect(net.sent[1]).toEqual(net.sent[0]);
  });
  const AGAIN = "Send it again: sell everything and end the run…";
  it("4: nothing known of the sale for two minutes, after a reload: it can be sent again with a new key, and the question says so", async () => {
    await safety(); await tap(button(SELL)); await confirmSale();
    await reload(); later(119_000); await safety();
    expect(button(AGAIN)).toBeUndefined();
    await reload(); vi.restoreAllMocks(); later(121_000); await safety();
    await tap(button(AGAIN));
    expect(q('[role="dialog"]')!.textContent).toMatch(/already sent at .*If a new run was started since, this ends that one\./);
    await confirmSale();
    expect(kinds()).toEqual(["flatten_and_stop", "flatten_and_stop"]);
    expect(net.sent[1].idem).not.toBe(net.sent[0].idem);
    expect(button(AGAIN)).toBeUndefined();
  });
  it("4: the last overview listed the sale and none can be read since: it can be sent again too", async () => {
    const listed = ov({ pending_commands: [{ kind: "flatten_and_stop", ts: new Date().toISOString(), payload: {} }] });
    await mount(<Health />, { ctx: { run, runs: [run], overview: listed } as never, seeds: [{ key: ["overview", 1], data: listed }] });
    expect(button(SELL)).toBeUndefined();
    await unmount();
    const at = Date.now();
    await mount(<Health />, { ctx: { run, runs: [run], overview: listed } as never, seeds: [{ key: ["overview", 1], data: listed }] });
    vi.spyOn(Date, "now").mockReturnValue(at + 125_000);
    for (let i = 0; i < 120 && !button(AGAIN); i++) await settle(50);
    expect(button(AGAIN)).toBeTruthy();
  }, 15_000);
  it("4: a sale of run 1 does not hold back the stand-in's for run 2; the question names the earlier one", async () => {
    const { SafetyFallback } = await import("./components/SafetyFallback");
    await safety(); await tap(button(SELL)); await confirmSale();
    await unmount(); later(1_800_000);
    await mount(<SafetyFallback retry={() => {}} />, {});
    expect(button("Sell everything…")!.disabled).toBe(false);
    await tap(button("Sell everything…"));
    expect(page()).toContain("already sent at");
  });
  it("5: a read that began before the sale and landed after it clears nothing; nor does one while a try is on its way", async () => {
    const { noteRead, readFrom } = await import("./lib/readfrom"), { isOver, sendSale } = await import("./lib/salereceipt");
    let land = () => {};
    const read = noteRead(1, () => new Promise<void>((ok) => { land = ok; }));
    await settle(5);
    await sendSale(1, async () => 1);
    const receipt = JSON.parse(localStorage.getItem("kb.sale")!);
    land(); await read;
    expect(isOver(receipt, readFrom(1, Date.now()), false)).toBe(false);
    await settle(5); await noteRead(1, async () => {});
    expect(isOver(receipt, readFrom(1, Date.now()), false)).toBe(true);
    let answer = () => {};
    const second = sendSale(1, () => new Promise<void>((ok) => { answer = ok; }));
    expect(isOver(receipt, readFrom(1, Date.now()), false)).toBe(false);
    answer(); await second;
  });
  it("5: a pause sent from the stand-in is said on Safety", async () => {
    const { SafetyFallback } = await import("./components/SafetyFallback");
    await mount(<SafetyFallback retry={() => {}} />, {});
    await tap(button("Pause buying")); await unmount();
    await safety();
    expect(main().textContent).toBe("Pause sent");
  });
});
