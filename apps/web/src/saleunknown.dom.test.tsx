// @vitest-environment jsdom
// Audit 8, W8-3 (review of #2075): what the page does not know reads as not known. The sale's question says "kaibo is not
// running" only when a reading that is still good says so; and the caption under "Pause buying" says that nothing can be
// sent only when this device is offline.
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { activate, all, client, doing, mount, q, reducedMotionOn, settle, unmount } from "./a11y/dom";
import type { Heartbeat, Overview } from "./lib/api";
import { Health } from "./pages/Safety";
import { emptyOverview, paperRun, type Seed } from "./pages/testkit";
import { SafetyFallback } from "./components/SafetyFallback";

vi.mock("./lib/api", () => import("./pages/testkit-api"));

const NOON = Date.parse("2026-12-22T17:40:00Z"); // Tuesday 12:40 in New York: the market is open
const run = paperRun({ id: 1 }), CANT = "This page can't tell whether kaibo is running. The orders go out once it runs and the market is open.";
const beat = (minutes: number): Heartbeat => ({ process: "engine", ts: new Date(NOON - minutes * 60_000).toISOString(), detail: { state: "trading", lease: "held", trading_state: "active", entry_block: null } }) as never;
const seen = (minutes: number): Overview => ({ ...emptyOverview(run), heartbeat: [beat(minutes)] });
const button = (name: string) => all<HTMLButtonElement>("button").find((b) => (b.querySelector(".lc-words b") ?? b).textContent === name)!;
const safety = (ctx: object, seeds: Seed[] = []) => mount(<Health />, { ctx: { run, runs: [run], retryOverview: () => {}, ...ctx } as never, seeds });
const ask = async () => { await activate(button("Sell everything and end the run…")); await settle(); return q('[role="dialog"]')!.textContent!; };
const link = (over: object) => ({ offline: false, dbDown: false, since: null, ...over });
beforeEach(() => { reducedMotionOn(); localStorage.clear(); vi.useFakeTimers({ now: NOON, toFake: ["Date"] }); });
afterEach(async () => { await unmount(); vi.useRealTimers(); });

describe("the sale's question while the engine's state is not known", () => {
  const unknown = (t: string) => { expect(t).toContain(CANT); expect(t).not.toMatch(/is not running now|go out now/); expect(button("Sell everything and end the run").disabled).toBe(false); };
  it("the overview has not come yet", async () => { await safety({ overview: undefined }); unknown(await ask()); });
  it("the overview failed", async () => { await safety({ overview: undefined, overviewError: new Error("HTTP 500") }); unknown(await ask()); });
  it("the database does not answer and the last check-in is 5 minutes old", async () => {
    await safety({ overview: seen(5), link: link({ dbDown: true, since: NOON - 290_000 }) }); unknown(await ask());
  });
  it("the overview was read, but its last reads failed with another error, or it is minutes old", async () => {
    await safety({ overview: seen(5) });
    client.setQueryData(["overview", 1], seen(5), { updatedAt: NOON - 290_000 });
    unknown(await ask());
    await unmount();
    await safety({ overview: seen(2) });
    client.setQueryData(["overview", 1], seen(2), { updatedAt: NOON - 40_000 });
    client.getQueryCache().find({ queryKey: ["overview", 1] })!.setState({ status: "error", error: new Error("HTTP 500") } as never);
    unknown(await ask());
  });
  it("what a good reading says is still said: not running, and running", async () => {
    await safety({ overview: seen(5), link: link({}) }, [{ key: ["overview", 1], data: seen(5) }]);
    expect(await ask()).toContain("kaibo is not running now.");
    await unmount();
    await safety({ overview: seen(0), link: link({}) }, [{ key: ["overview", 1], data: seen(0) }]);
    expect(await ask()).toContain("the orders go out now");
  });
  it("the stand-in for the page says it too", async () => {
    await mount(<SafetyFallback retry={() => {}} />, {});
    await doing(() => { button("Sell everything…").click(); });
    expect(q('[role="group"]')!.textContent).toContain(CANT);
  });
});

describe("the caption under Pause buying", () => {
  const health = (minutes: number) => [{ key: ["health"], data: { now: new Date(NOON).toISOString(), heartbeat: [beat(minutes)], events: [], halts: [], pending_commands: [], deadman: { armed: true, jobs: [], runs: [] } } }];
  it("only the overview fails: a command may still arrive, so nothing says that none can be sent", async () => {
    await safety({ overview: seen(5), link: link({ dbDown: true }) }, health(5));
    const t = document.body.textContent!;
    expect(t).toContain("The connection is unsteady: a command may not arrive. Watch for its receipt.");
    expect(t).not.toContain("cannot be sent");
    expect(button("Pause buying").disabled).toBe(false);
  });
  it("a fresh check-in elsewhere: the ordinary words; nothing read yet: '10 seconds' only while it runs", async () => {
    await safety({ overview: seen(5), link: link({ dbDown: true }) }, health(0));
    expect(document.body.textContent).toContain("kaibo still sells. It applies a command within about 10 seconds; nothing");
    await unmount();
    await safety({ overview: undefined });
    expect(document.body.textContent).toContain("It applies a command within about 10 seconds while it runs; nothing");
  });
  it("this device is offline: that it cannot be sent, however fresh the last check-in and also before any answer", async () => {
    await safety({ overview: seen(0), link: link({ offline: true }) }, health(0));
    expect(document.body.textContent).toContain("a command cannot be sent from here until it is back");
    await unmount();
    await safety({ overview: undefined, link: link({ offline: true }) });
    expect(document.body.textContent).toContain("a command cannot be sent from here until it is back");
  });
});
