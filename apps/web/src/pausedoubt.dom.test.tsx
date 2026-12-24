// @vitest-environment jsdom
// #2119: while a resume may still apply, no page calls the run paused for certain: the header, the strip under it, Home,
// Portfolio, Activity, Settings and Safety all follow the one flag of the two controls (lib/commandstore usePauseUnsure).
import { act, type ReactElement } from "react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { client, mount, q, reducedMotionOn, settle, unmount } from "./a11y/dom";
import { Shell } from "./components/Shell";
import "./components/TradingState";
import type { Overview, Run } from "./lib/api";
import { usePauseUnsure } from "./lib/commandstore";
import { flattenWords } from "./lib/controlwords";
import { riskStatus } from "./lib/derive";
import { homeNext, nextAction } from "./lib/nextaction";
import { runStateSentence, runTile } from "./lib/settingsview";
import { tradingLine, tradingState } from "./lib/tradingstate";
import { Tape as Activity } from "./pages/Activity";
import { Live as Home, loadLow } from "./pages/Home";
import { Health } from "./pages/Safety";
import { Settings } from "./pages/Settings";
import { emptyOverview, paperRun } from "./pages/testkit";

const net = vi.hoisted(() => ({ overview: null as unknown, sent: [] as string[] }));
vi.mock("./lib/api", async () => {
  const kit = await import("./pages/testkit-api") as Record<string, unknown> & { api: Record<string, unknown> };
  return { ...kit, api: new Proxy({}, { get: (_t, k: string) => k === "overview" && net.overview ? async () => net.overview
    : k === "command" ? async (kind: string) => { net.sent.push(kind); return { queued: true }; } : kit.api[k] }) };
});

/** Every line that says it for certain. */
const CERTAIN = /Buying paused|paused by you|run is paused|run paused|It is paused|paused \(no new entries\)|Paused ·|will not buy/;
const paused = paperRun({ id: 1, label: "Paper 1", status: "paused" }), old = paperRun({ id: 9, label: "Old", kind: "replay", status: "ended" });
const NOON = Date.parse("2026-12-23T17:00:00Z");
const beat = (d: object = {}) => ({ process: "engine", ts: new Date().toISOString(), detail: { state: "managing", lease: "held", trading_state: "active", entry_block: null, account_clean: true,
  multi_day: { book: "open", rules: { trend_momentum: { standing: { state: "met", decided: "2026-12-15", fill_session: "2026-12-16", sent_on: "2026-12-16" }, last_decision: "2026-12-15" } } }, ...d } as never });
const ov = (run: Run, d?: object): Overview => ({ ...emptyOverview(run), heartbeat: [beat(d)] });
const PAGES: Record<string, ReactElement> = { "/": <Home />, "/activity": <Activity />, "/settings": <Settings />, "/safety": <Health /> };
const open = async (at: string, runs = [paused, old]) => {
  const path = at.split("?")[0], now = new Date().toISOString();
  await mount(<Shell tabs={{ [path]: PAGES[path] }} />, { path: at, route: "*", seeds: [{ key: ["runs"], data: runs }, { key: ["overview", 1], data: ov(paused) }, { key: ["overview", 9], data: emptyOverview(old) },
    { key: ["book", 1], data: null }, { key: ["equity_series", 1], data: [] },
    { key: ["health"], data: { now, heartbeat: [beat()], halts: [], events: [], pending_commands: [], deadman: { armed: true, jobs: [], runs: [] } } }] });
  await settle(40);
};
const page = () => (document.body.textContent ?? "").replace(/\s+/g, " ");
const chip = () => q(".ts-chip")!, strip = () => document.querySelector(".riskstrip")?.textContent ?? "";
const resume = async () => { await open("/safety"); vi.setSystemTime(Date.now() + 2_000); await act(async () => { q<HTMLButtonElement>(".ctl-main")!.click(); }); await settle(20); expect(net.sent).toEqual(["resume"]); await unmount(); };

beforeEach(async () => { await loadLow(); reducedMotionOn(); vi.useFakeTimers({ toFake: ["Date"], now: NOON }); net.overview = null; net.sent = []; localStorage.clear(); });
afterEach(async () => { await unmount(); vi.useRealTimers(); });

describe("the app around a resume that may still apply", () => {
  it.each(["/", "/activity", "/settings?s=runs", "/safety"])("%s: paused for certain before it, not known after it, also three minutes on", async (at) => {
    await open(at);
    expect(chip().title).toContain("Selling only — paused by you"); expect(page()).toMatch(CERTAIN);
    await unmount(); await resume();
    for (const ms of [1_000, 180_000]) {
      vi.setSystemTime(Date.now() + ms); await open(at);
      expect(page()).not.toMatch(CERTAIN); expect(chip().title).not.toMatch(CERTAIN);
      expect(chip().title).toContain("Not known yet — buying may be paused or on"); expect(chip().textContent).toContain(" — buying may be paused or on"); expect(chip().querySelector(".trading-tl")!.textContent).toBe("Not known");
      await unmount();
    }
  });
  it("in words: the strip, Home's next step and What to know, Safety's Weekly decision and its sheet, Settings", async () => {
    await resume();
    await open("/"); expect(page()).toContain("Next: buying may be paused or on"); expect(page()).toContain("A resume was asked for: buying may be paused or on"); await unmount();
    await open("/activity"); expect(strip()).toContain("Heads up: A resume was asked for: buying may be paused or on"); await unmount();
    await open("/settings?s=runs"); expect(page()).toContain("A resume was asked for: buying may be paused or on; no level change is scheduled."); await unmount();
    await open("/safety");
    const row = [...document.querySelectorAll("button")].find((b) => b.textContent!.includes("Weekly decision"))!;
    expect(row.textContent).toContain("Next: buying may be paused or on; sales still go out");
    await act(async () => { row.click(); }); await settle(20);
    expect(q('[role="dialog"]')!.textContent).toContain("Nextbuying may be paused or on; sales still go out");
  });
  it("the list in Settings keeps the doubt while another run is on the screen", async () => {
    await resume(); localStorage.setItem("kb.run", "9");
    await open("/settings?s=runs"); expect(page()).not.toMatch(CERTAIN); expect(page()).toContain("buying may be paused or on");
  });
  it("an overview of a shape nobody can read does not take the frame down, and the doubt stays", async () => {
    await resume();
    const Probe = () => <p id="probe">{String(usePauseUnsure(paused, { ...ov(paused), pending_commands: 5 } as never))}</p>;
    await mount(<Probe />); expect(q("#probe")!.textContent).toBe("true");
  });
  it("an overview asked for after it shows the run paused and nothing waiting: certain again", async () => {
    await resume(); vi.setSystemTime(Date.now() + 5_000); net.overview = ov(paused);
    await open("/activity"); expect(strip()).not.toMatch(CERTAIN); vi.setSystemTime(Date.now() + 5_000);
    await act(async () => { await client.refetchQueries({ queryKey: ["overview", 1] }); }); await settle(40);
    expect(chip().title).toContain("Selling only — paused by you"); expect(strip()).toContain("Buying paused");
  });
});

describe("the words", () => {
  const maybe: Run = { ...paused, unsure: true }, o = (d?: object) => { vi.setSystemTime(NOON); return ov(maybe, d); };
  const next = (run: Run) => ({ run, detail: beat().detail, engine: { live: true, asleep: false }, now: NOON });
  it("follow the flag, and only for a paused run", () => {
    expect(riskStatus(maybe, o(), 0, 0).items).toEqual(["A resume was asked for: buying may be paused or on"]);
    expect(riskStatus(paused, o(), 0, 0).items).toEqual(["Buying paused"]);
    expect(nextAction(next(maybe))).toBe("Next: buying may be paused or on; sales still go out");
    expect(homeNext(next(maybe))!.short).toBe("Next: buying may be paused or on");
    expect(homeNext(next(paused))!.short).toBe("Next: sales only, run paused");
    expect(runStateSentence(maybe, null)).toBe("A resume was asked for: buying may be paused or on; no level change is scheduled.");
    expect([runTile(maybe).state, runTile(paused).state]).toEqual(["buying may be paused or on", "paused (no new entries)"]);
    expect(tradingState({ ...maybe, status: "running" }, o()).kind).toBe("running");
  });
  it("the header: amber, nobody's fault; three daily stops as well; a red state and an engine that is off come first", () => {
    const s = tradingState(maybe, o());
    expect([tradingLine(s), s.tone, s.needsYou]).toEqual(["Not known yet — buying may be paused or on", "warn", false]);
    expect(tradingState(maybe, { ...o(), halts_today: [{ kind: "three_stops", ts: new Date(NOON).toISOString(), run_id: 1 } as never] }).kind).toBe("unsure");
    expect(tradingState(maybe, o({ account_clean: false })).tone).toBe("red");
    expect(tradingState(maybe, o({ state: "stopped" })).kind).toBe("not_running");
  });
  it("Sell everything's question still knows that the engine runs", () => {
    const w = (run: Run) => flattenWords({ stocks: 2, value: null, started: null, now: new Date(NOON), beat: beat(), state: tradingState(run, o()) }).when;
    expect(w(maybe)).toBe(w(paused)); expect(w(maybe)).toContain("The market is open");
  });
});
