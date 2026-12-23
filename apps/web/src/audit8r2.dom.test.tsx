// @vitest-environment jsdom
// Audit 8, round 2: a page that could not read again never says that kaibo is not running, whatever the error's code (W9-5);
// offline, Safety's weekly row says nothing about "until the engine runs again" (W9-3).
import { act } from "react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { client, mount, reducedMotionOn, settle, unmount } from "./a11y/dom";
import { Shell } from "./components/Shell";
import "./components/TradingState";
import { Health } from "./pages/Safety";
import { emptyOverview, paperRun } from "./pages/testkit";

const net = vi.hoisted(() => ({ error: null as null | (Error & { code?: string }), only: null as null | string }));
vi.mock("./lib/api", async () => {
  const kit = await import("./pages/testkit-api") as Record<string, unknown> & { api: Record<string, unknown> };
  return { ...kit, api: new Proxy({}, { get: (_t, k: string) => async (...a: unknown[]) => {
    if (net.error && (net.only ? k === net.only : ["overview", "health", "runs"].includes(k))) throw net.error;
    return (kit.api[k] as (...x: unknown[]) => unknown)(...a);
  } }) };
});

const NOW = new Date("2026-12-23T17:40:00Z"); // Wed, 12:40 in New York
const run = paperRun({ id: 1 });
const beats = (age: number) => [{ process: "engine", ts: new Date(NOW.getTime() - age * 1000).toISOString(), detail: { state: "managing", lease: "held", trading_state: "active", entry_block: null, account_clean: true,
  multi_day: { book: "open", rules: { trend_momentum: { last_decision: "2026-12-15", standing: { state: "met", decided: "2026-12-15", fill_session: "2026-12-16" } } } } } },
  { process: "watchdog", ts: new Date(NOW.getTime() - age * 1000).toISOString(), detail: { state: "watching" } }] as never[];
const health = (age: number) => ({ now: NOW.toISOString(), heartbeat: beats(age), halts: [], events: [], pending_commands: [], deadman: { armed: true, jobs: [], runs: [] } });
const page = () => document.body.textContent ?? "";
/** Safety in the shell: healthy answers of `age` seconds ago in hand, then every read fails. */
async function open(age: number) {
  await mount(<Shell tabs={{ "/safety": <Health /> }} />, { path: "/safety", route: "*", seeds: [{ key: ["runs"], data: [run] }, { key: ["overview", 1], data: { ...emptyOverview(run), heartbeat: beats(age) } }, { key: ["health"], data: health(age) }] });
  await settle(30);
}
const refetch = async () => { await act(async () => { await Promise.all([["overview", 1], ["health"]].map((queryKey) => client.refetchQueries({ queryKey }).catch(() => {}))); }); await settle(30); };
const fail = (code: string, message: string) => { net.error = Object.assign(new Error(message), { code }); };

beforeEach(() => { reducedMotionOn(); vi.useFakeTimers({ toFake: ["Date"], now: NOW }); net.error = null; net.only = null; localStorage.clear(); });
afterEach(async () => { await unmount(); vi.useRealTimers(); vi.restoreAllMocks(); });

describe("W9-5: every failed re-read is 'not known'", () => {
  it.each([["53300", "sorry, too many clients already"], ["PGRST301", "JWT expired"], ["", "429 Too Many Requests"], ["PGRST202", "Could not find the function in the schema cache"], ["42501", "permission denied"]])("%s %s", async (code, message) => {
    await open(4); vi.setSystemTime(NOW.getTime() + 100_000); // the last good answers were fine, 100 s ago
    fail(code, message);
    await refetch();
    expect(page()).not.toMatch(/Not running|needs you|Not reporting|until the engine runs again|It cannot send orders/);
    expect(page()).toContain("kaibo's database answered with an error: the figures below may be behind.");
    expect(page()).toContain("State unknown");
    expect(page()).toContain("Not known now");
    await act(async () => { document.querySelector<HTMLButtonElement>(".safety-state button")!.click(); }); await settle(10); // kaibo's own sheet
    expect(document.querySelector('[role="dialog"]')!.textContent).toContain("State unknown");
    expect(document.querySelector('[role="dialog"]')!.textContent).not.toContain("Not running");
  });
  it("a lost connection keeps its own words", async () => {
    await open(4); vi.setSystemTime(NOW.getTime() + 100_000); // the last good answers were fine, 100 s ago
    fail("", "TypeError: Failed to fetch");
    await refetch();
    expect(page()).toContain("Can't reach kaibo's database: the figures below may be behind.");
    expect(page()).toContain("Connection lost");
    expect(page()).not.toMatch(/Not running|answered with an error/);
  });
  // one read fails, the other answers: the header and Safety say the same (QA's second remark on #2102)
  const header = () => document.querySelector(".engine-chip")!.textContent!, card = () => document.querySelector(".safety-state")!.textContent!;
  const only = async (key: "overview" | "health", now: { overview?: number; health?: number }) => {
    net.only = key; fail("53300", "sorry, too many clients already");
    await act(async () => {
      if (now.overview !== undefined) client.setQueryData(["overview", 1], { ...emptyOverview(run), heartbeat: beats(now.overview).slice(0, 1) });
      if (now.health !== undefined) client.setQueryData(["health"], health(now.health));
      await client.refetchQueries({ queryKey: key === "health" ? ["health"] : ["overview", 1] }).catch(() => {});
    });
    await settle(30);
  };
  it("only the overview fails, kaibo runs: both say Running", async () => {
    await open(100); await only("overview", { health: 4 });
    expect(header()).toContain("Running"); expect(card()).toContain("All good. New buys allowed.");
    expect(page()).toContain("kaibo's database answered with an error"); // the figures may still be behind
  });
  it("only the overview fails, kaibo is off: both say Not running", async () => {
    await open(400); await only("overview", {});
    expect(header()).toContain("Not running"); expect(card()).toContain("Not running");
  });
  it("only the overview fails and the health answer is old too: both say not known", async () => {
    await open(100); vi.setSystemTime(NOW.getTime() + 100_000); await only("overview", {});
    expect(header()).toContain("State unknown"); expect(card()).toContain("Not known");
  });
  it("only kaibo's health fails, kaibo runs: both say Running; the backup guard, which only health tells, is not known", async () => {
    await open(100); await only("health", { overview: 4 });
    expect(header()).toContain("Running"); expect(card()).toContain("All good. New buys allowed.");
    expect(document.querySelector('[data-testid="check-guard"]')!.textContent).toContain("Not known now");
    expect(document.querySelector('[data-testid="check-account"]')!.textContent).toContain("Clean");
  });
  it("only kaibo's health fails, kaibo is off: both say Not running", async () => {
    await open(400); await only("health", { overview: 420 });
    expect(header()).toContain("Not running"); expect(card()).toContain("Not running");
    expect(document.querySelector('[data-testid="check-guard"]')!.textContent).toContain("Not known now");
  });
  it("between 60 and 90 seconds the header and the card still say the same, and the backup guard is not known, never at fault", async () => {
    await open(75); fail("53300", "sorry, too many clients already"); await refetch();
    expect(document.querySelector(".engine-chip")!.textContent).toContain("Running");
    expect(document.querySelector(".safety-state")!.textContent).toContain("All good. New buys allowed.");
    expect(document.querySelector('[data-testid="check-guard"]')!.textContent).toContain("Not known now");
    expect(page()).not.toContain("Not reporting");
  });
  it("a fresh check-in in hand still counts", async () => {
    await open(5);
    fail("53300", "sorry, too many clients already");
    await refetch();
    expect(document.querySelector(".safety-state")!.textContent).toContain("All good. New buys allowed.");
  });
});

describe("W9-3: this device is offline", () => {
  it("the weekly row says the last decision, never 'until the engine runs again'", async () => {
    vi.spyOn(navigator, "onLine", "get").mockReturnValue(false);
    await open(200);
    expect(page()).toContain("Connection lost");
    expect(page()).not.toContain("until the engine runs again");
    expect(page()).toContain("Last: after the close of");
  });
});
