// @vitest-environment jsdom
// The second independent review of #2073, its tests taken over. The first lines are those of commandsafety.dom.test.tsx.
// Audit 8, the web's commands: one failed read of the runs never takes the app away (W8-1); a second tap on "Pause buying"
// never sends a resume (W8-2); Safety's controls work while the runs or the overview hang (W8-6); a sale has its own
// receipt, and an unknown state never sends a second one (W8-7).
import { act } from "react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { mount, q, reducedMotionOn, settle, unmount } from "./a11y/dom";
import { Health } from "./pages/Safety";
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
const down = (b: HTMLElement) => act(async () => { b.dispatchEvent(new Event("pointerdown", { bubbles: true })); });
const click = async (b: HTMLElement) => { await act(async () => { b.click(); }); await settle(5); };

describe("sale", () => {
  it("S1 first sale got no answer (may have arrived); 3 min later a NEW key: the question must say it", async () => {
    net.command = async () => { throw new Error("no answer"); };
    await safety(); await tap(button(SELL)); await confirmSale(); await unmount();
    later(180_000); await safety(); await tap(row()); const said = note(); await confirmSale();
    expect(net.sent[1].idem).not.toBe(net.sent[0].idem);
    expect(said).toBe(true);
  });
  it("S1b the same in the stand-in", async () => {
    net.command = async () => { throw new Error("no answer"); };
    await standIn(); await tap(button("Sell everything…")); await tap(button("Sell everything and end the run")); await unmount();
    later(180_000); await standIn(); await tap(button("Sell everything…")); 
    expect(page()).toMatch(/sent at/);
  });
  it("S2 answered sale, sent again without an answer: the receipt of the first and the warning stay", async () => {
    await safety(); await tap(button(SELL)); await confirmSale(); await unmount();
    later(180_000); await safety(); net.command = async () => { throw new Error("no answer"); };
    await tap(button(AGAIN)); expect(note()).toBe(true); await confirmSale();
    const dlg = note(), text = /Sell everything was sent at/.test(page());
    await unmount(); await safety(); const r = row()?.textContent; await tap(row());
    expect({ dlg, text, r, after: note() }).toMatchObject({ dlg: true, text: true, after: true });
  });
  it("S3 stand-in's sale answered; Safety back after 3 min, overview unreadable: says it was sent", async () => {
    await standIn(); await tap(button("Sell everything…")); await tap(button("Sell everything and end the run")); await unmount();
    later(180_000); await safety(); const text = /Sell everything was sent at/.test(page()); await tap(row());
    expect({ text, note: note() }).toEqual({ text: true, note: true });
  });
  it("S4 overview says run over, list of runs cannot be read: 10 min later the sale can be sent again", async () => {
    await host(); await tap(button(SELL)); await confirmSale();
    await act(async () => { to({ told: "stopped" }); }); later(600_000); await act(async () => { to({}); });
    expect(row()?.textContent ?? page()).toContain("Send it again");
  });
});
describe("tap", () => {
  const p = (kind: string) => ({ kind, ts: new Date(Date.now() - 60_000).toISOString(), payload: {} });
  it("T1 finger down on 'Stay paused (take back the resume)', it turns into 'Keep buying': no resume", async () => {
    // run paused + resume waits -> Stay paused; engine applies it and a pause waits from the phone -> Keep buying
    await host({ status: "paused", pending: [p("resume")] });
    expect(back().textContent).toContain("Stay paused"); await down(back());
    await act(async () => { to({ status: "running", pending: [p("pause")] }); });
    expect(back().textContent).toContain("Keep buying"); await click(back());
    expect(kinds()).not.toContain("resume");
  });
  it("T2 slid off Resume buying, later an assistive click (no pointerdown) on Pause buying: no resume", async () => {
    await host({ status: "paused" }); later(5_000); await down(main()); // finger slides off: no click
    await act(async () => { to({ status: "running" }); }); later(60_000);
    expect(main().textContent).toBe("Pause buying"); await click(main());
    expect(kinds()).toEqual(["pause"]);
  });
});
describe("pause", () => {
  it("P1 pause waits for a dead engine and the overview dies: alive after 2 min; second pause has new key", async () => {
    await host(); await tap(main()); for (const s of [60_000, 121_000, 7_200_000]) { later(s); await act(async () => { to({}); }); }
    expect(main().disabled).toBe(false); await tap(main());
    expect(net.sent[1]?.idem).not.toBe(net.sent[0].idem);
  });
  it("P2 clock set back an hour after the pause: alive again", async () => {
    await host(); await tap(main()); await unmount(); later(-3_600_000); await host(); 
    await act(async () => { to({}); }); expect(main().disabled).toBe(false);
  });
  it("P3 unanswered pause from the stand-in, applied and resumed elsewhere, again within a minute", async () => {
    let n = 0; net.command = async () => { if (!n++) throw new Error("x"); return {}; };
    await standIn(); await tap(button("Pause buying")); await tap(button("Pause buying"));
    expect(net.sent[1].idem).toBe(net.sent[0].idem);
  });
});

describe("more", () => {
  it("S6 storage full with an older receipt in it: the new receipt still holds", async () => {
    localStorage.setItem("kb.sale", JSON.stringify({ run: 9, key: "old-old-old", made: 1, at: 1 }));
    const sp = vi.spyOn(Storage.prototype, "setItem").mockImplementation(() => { throw new Error("quota"); });
    await safety(); await tap(button(SELL)); await confirmSale(); const r = row()?.textContent; sp.mockRestore();
    expect(r).toBeUndefined();
  });
});
