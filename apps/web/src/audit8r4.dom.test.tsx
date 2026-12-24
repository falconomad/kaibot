// @vitest-environment jsdom
// Audit 8, round 4 (W11-*): what Home, the header, Safety and Results say while an answer is missing, while "Sell everything" is
// pending, after the run, and at a small phone's width. The phone app shares the words; its own tests are in
// apps/mobile/src/__tests__/audit8r4.test.tsx.
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { act } from "react";
import { client, mount, reducedMotionOn, settle, unmount } from "./a11y/dom";
import { Shell } from "./components/Shell";
import "./components/TradingState";
import type { Heartbeat, Overview, Run } from "./lib/api";
import { parseBook, potNow } from "./lib/book";
import { nextAction } from "./lib/nextaction";
import { runDay } from "./lib/runday";
import { heroFacts } from "./lib/safetycards";
import { fromHealth, pageLink, shellFacts, toldBoth } from "./lib/shellstate";
import { Live } from "./pages/Home";
import { Member } from "./pages/Member";
import { OpenLink, browser } from "./pages/OpenLink";
import { Register } from "./pages/Register";
import { Results } from "./pages/Results";
import { Health } from "./pages/Safety";
import { MfaCode, NotOwner, SignIn } from "./pages/SignIn";
import { boom, ctxFor, emptyOverview, paperRun, render } from "./pages/testkit";

const net = vi.hoisted(() => ({ runs: [] as unknown[], overview: null as unknown, health: null as unknown }));
vi.mock("./lib/api", async () => {
  const kit = await import("./pages/testkit-api") as Record<string, unknown> & { api: Record<string, unknown> };
  const answer = (v: unknown) => async () => { if (v instanceof Error) throw v; return v; };
  return { ...kit, optionalRpc: async () => null, api: new Proxy({}, { get: (_t, k: string) => k === "runs" ? answer(net.runs) : k === "overview" ? () => answer(net.overview)() : k === "health" ? () => answer(net.health)() : kit.api[k] }) };
});

const NOW = new Date("2026-12-28T16:00:00Z"); // Mon 11:00 ET: the next decision is after Tuesday's close
const DETAIL = { state: "managing", lease: "held", trading_state: "active", entry_block: null, account_clean: true, reconcile: { ok: true },
  multi_day: { book: "open", rules: { trend_momentum: { standing: { state: "sent", decided: "2026-12-22", fill_session: "2026-12-23" } } } } };
const beat = (): Heartbeat[] => [{ process: "engine", ts: new Date(Date.now() - 5_000).toISOString(), detail: DETAIL } as unknown as Heartbeat];
const SALE = [{ kind: "flatten_and_stop", ts: "2026-12-28T15:59:30Z", payload: {} }];
const run = paperRun({ amount_usd: 95_000, started_on: "2026-11-24" }), ended: Run = { ...run, status: "ended", end_reason: "ended by user" };
const over = (r: Run, o: Partial<Overview> = {}): Overview => ({ ...emptyOverview(r), heartbeat: beat(), ...o });
const health = (o: object = {}) => ({ now: new Date().toISOString(), heartbeat: beat(), halts: [], events: [], deadman: { armed: true, jobs: [], runs: [] }, pending_commands: [], ...o });
const LEDGER = { ts: "2026-12-28T15:59:30Z", cash: 48_000, positions: {}, equity_venue: 111_619.75, equity_shadow: 111_617.35 } as never;
const BOOK = parseBook({ run_id: 1, session: "2026-12-24", mtm: { cash: 48_000, invested: 63_407.35, equity: 111_407.35, equity_reported: 111_407.35, prev_close_equity: 111_000 }, positions: [] }, 1);
const header = () => document.querySelector("header .engine-chip")!.textContent!, nextFact = () => /Next decision(.*?)Last check-in/.exec(document.querySelector(".safety-state")!.textContent!)?.[1].trim();
const page = async (path: string, r: Run, o: unknown, h: unknown) => {
  net.runs = [r]; net.overview = o; net.health = h;
  await mount(<Shell tabs={{ "/": <Live />, "/safety": <Health /> }} />, { path, route: "*", seeds: [{ key: ["runs"], data: [r] }] });
  await settle(40);
};

beforeEach(() => { reducedMotionOn(); localStorage.clear(); vi.useFakeTimers({ now: NOW, toFake: ["Date"] }); });
afterEach(async () => { await unmount(); vi.useRealTimers(); vi.restoreAllMocks(); });

describe("W11-1: no change of the day until the book is read", () => {
  const o = over(run, { ledger: LEDGER });
  it("not read: the pot, but neither the whole run's gain nor a percentage as today's", () => {
    for (const b of [undefined, null]) {
      expect(potNow(run, o, b)).toMatchObject({ pot: 111_617.35, dayPnl: null, dayPct: null });
      expect(shellFacts({ run, o, book: b, link: { offline: false, dbDown: false, since: null }, stored: false, failed: false }).dayPct).toBe(0);
      expect(runDay(run, o, b)).toBeNull();
    }
    expect(potNow(run, o, BOOK).dayPnl).toBeCloseTo(210, 2);
  });
  it("on Home: loading, failed, then read", () => {
    const home = (seeds: Parameters<typeof render>[1]) => render(<Live />, { ctx: ctxFor(run, { overview: o }), ...seeds });
    for (const html of [home({}), home({ seeds: [{ key: ["book", 1], error: boom() }] })]) {
      expect(html).toContain("+$16,617.35 all time");
      expect(html).not.toMatch(/\$[\d,.]+ today/);
    }
    // while the live prices are on their way, the change of the day has its place and no figure
    expect(home({ seeds: [{ key: ["book", 1], data: BOOK }] })).toContain('class="sk home-day"');
    expect(home({ seeds: [{ key: ["book", 1], data: BOOK }, { key: ["marks"], data: null }] })).toContain("+$210.00 today");
  });
  it("a new run without a close yet has its own change", () => {
    expect(potNow(run, o, parseBook({ run_id: 1, session: null, positions: [] }, 1)).dayPnl).toBeCloseTo(16_617.35, 2);
  });
});

describe("W11-4, W11-5: no next decision while everything is being sold, nor after the run", () => {
  it("Home's sentence names the sale, not weekly orders, and never says it is done", () => {
    const base = { run, detail: DETAIL, engine: { live: true, asleep: false }, now: NOW.getTime(), tz: "America/New_York" };
    expect(nextAction(base)).toBe("Next: weekly orders on Wed 30 Dec at 15:50 ET");
    expect(nextAction({ ...base, pending: SALE })).toBe("Next: the sale of everything, as you asked");
    expect(nextAction({ ...base, pending: [{ kind: "new_run" }] })).toBe("Next: the sale of everything, for the new run");
    expect(nextAction({ ...base, pending: [{ kind: "pause" }] })).toMatch(/weekly orders/);
    expect(nextAction({ ...base, pending: SALE, engine: { live: false, asleep: false } })).toBe("Next: nothing new until the engine runs again");
  });
  it.each([["running", run, () => over(run), [], /^Tue after/, true], ["sale pending", run, () => over(run, { pending_commands: SALE as never }), SALE, /^None$/, false], ["ended", ended, () => over(ended), [], /^None$/, false]] as const)("%s: Safety and the header", async (_name, r, o, pending, card, named) => {
    await page("/safety", r, o(), health({ pending_commands: pending }));
    expect(nextFact()).toMatch(card);
    expect(header(), header()).toMatch(named ? /next decision Tue/ : /^(?!.*next decision)/);
  });
  it("a pause still says Paused", () => {
    expect(heroFacts({ run: { ...run, status: "paused" }, chip: { live: true, asleep: false, sub: "" }, beat: undefined, lost: false, tone: "amber" })[1].value).toBe("Paused");
  });
});

describe("W11-7: the first read of the overview fails", () => {
  it("Results: Home's error card with Try again, never a skeleton for ever", () => {
    const retry = vi.fn(), html = render(<Results />, { ctx: ctxFor(run, { overview: undefined, overviewError: boom(), retryOverview: retry }), seeds: [{ key: ["equity_series", 1], data: [] }] });
    expect(html).toContain("The run overview");
    expect(html).toContain("Try again");
    expect(html).not.toContain("Loading results");
  });
  it("the header says what Safety says, from the health answer", async () => {
    await page("/safety", run, boom(), health());
    expect(document.querySelector(".safety-state")!.textContent).toContain("All good. New buys allowed.");
    expect(header()).toContain("Running");
    expect(header()).not.toContain("State unknown");
  });
  it("a halt that only the health answer tells is on both", async () => {
    const halts = [{ kind: "daily_stop", reason: "x", ts: "2026-12-28T15:00:00Z", session: "2026-12-28", run_id: 1 }];
    await page("/safety", run, boom(), health({ halts }));
    expect(document.querySelector(".safety-state")!.textContent).not.toContain("All good");
    expect(header()).toContain("Selling only");
    expect(fromHealth(health({ halts: [...halts, { ...halts[0], run_id: 9 }, { ...halts[0], session: "2026-12-24" }] }) as never, run).halts_today).toEqual(halts);
  });
  it("both fail: unknown in the header, and Safety does not say Running", async () => {
    await page("/safety", run, boom(), boom());
    expect(header()).toContain("State unknown");
    expect(document.querySelector(".safety-state")!.textContent).toContain("Not known");
  });
  it("the link: without an overview the health answer decides whether anything is read", () => {
    const h = { data: health() as never, isError: false, error: null, dataUpdatedAt: 5 }, x = { online: true, failed: true, error: boom(), since: 0, read: false };
    expect(pageLink({ ...x, health: h })).toMatchObject({ dbDown: false, since: 5 });
    expect(pageLink({ ...x, health: { ...h, isError: true, error: boom() } })).toMatchObject({ dbDown: true, answered: true });
    expect(pageLink({ ...x, read: true, since: 7, health: h })).toMatchObject({ dbDown: true, answered: true, since: 7 });
  });
});

describe("the overview fails after a good read, or lags behind the health answer: a sale or halt is never missed", () => {
  const card = () => document.querySelector(".safety-state")!.textContent!, all = () => document.body.textContent!;
  const HALT = [{ kind: "daily_stop", reason: "x", ts: "2026-12-28T15:00:00Z", session: "2026-12-28", run_id: 1 }];
  const again = async (o: unknown, h: unknown) => { net.overview = o; net.health = h; await act(async () => { await Promise.all([["overview", 1], ["health"]].map((queryKey) => client.refetchQueries({ queryKey }).catch(() => {}))); }); await settle(40); };
  it.each([["a sale", { pending_commands: SALE }, /Selling everything, as you asked/], ["a halt", { halts: HALT }, /Halted/]] as const)("%s that only the health answer lists", async (_n, more, words) => {
    await page("/safety", run, over(run), health());
    expect(card()).toContain("All good. New buys allowed.");
    await again(boom(), health(more));
    expect(card()).toMatch(words);
    expect(card()).not.toContain("All good");
    expect(header()).toContain("Selling only");
    expect(header()).not.toContain("next decision");
    if ("pending_commands" in more) expect(nextFact()).toBe("None");
  });
  it.each([["the overview", SALE, []], ["the health answer", [], SALE]])("only %s lists the sale: the card and the weekly row agree", async (_n, o, h) => {
    await page("/safety", run, over(run, { pending_commands: o as never }), health({ pending_commands: h }));
    expect(nextFact()).toBe("None");
    expect(all()).toContain("the sale of everything, as you asked");
    expect(all()).not.toContain("weekly orders on");
    expect(card()).not.toContain("New buys allowed");
  });
  it("a halt that was cleared later is over on the card too, not only in the header", async () => {
    const events = [{ id: 1, run_id: 1, ts: "2026-12-28T15:10:00Z", type: "halt_cleared", payload: { kind: "daily_stop" } }];
    await page("/safety", run, over(run), health());
    await again(boom(), health({ halts: HALT, events }));
    expect(card()).not.toContain("Halted");
    expect(header()).toContain("Running");
    await again(over(run, { halts_today: HALT }), health({ halts: HALT, events }));
    expect(card()).toContain("All good. New buys allowed.");
    await again(over(run, { halts_today: HALT }), health({ halts: HALT }));
    expect(card()).toContain("Halted");
  });
  it("a health answer that cannot be read again does not keep a sale waiting that the overview no longer lists", async () => {
    await page("/safety", run, over(run), health({ pending_commands: SALE }));
    expect(nextFact()).toBe("None");
    await again(over(run), boom());
    expect(nextFact()).toMatch(/^Tue after/);
    expect(all()).not.toContain("the sale of everything");
  });
  it("what is taken over: nothing while the overview is read, no commands from an older health answer, nothing twice", () => {
    const o = over(run), h = health({ pending_commands: SALE, halts: HALT }) as never;
    expect(toldBoth(o, false, 5, h, 9)).toBe(o);
    expect(toldBoth(o, true, 5, undefined, 0)).toBe(o);
    const older = toldBoth(o, true, 9, h, 5)!;
    expect([older.pending_commands, older.halts_today]).toEqual([o.pending_commands, o.halts_today]);
    expect(toldBoth(o, true, 5, h, 9)).toMatchObject({ pending_commands: SALE, halts_today: HALT });
    expect(toldBoth({ ...o, pending_commands: SALE as never, halts_today: HALT }, true, 5, h, 9)).toMatchObject({ pending_commands: SALE, halts_today: HALT });
    expect(toldBoth({ ...o, pending_commands: SALE as never }, true, 5, health() as never, 9)!.pending_commands).toEqual(SALE);
  });
});

describe("W11-13: the pages outside the frame have a main landmark", () => {
  const mains = () => document.querySelectorAll('[role="main"]').length;
  it.each([["sign-in", <SignIn key="a" />], ["the second factor", <MfaCode key="b" session={{ user: {} } as never} />], ["not the owner", <NotOwner key="c" failed={false} retry={() => {}} />], ["register", <Register key="d" search="?code=ABCD-EFGH-JKLM-NPQR" />]])("%s", async (_n, ui) => {
    await mount(ui); await settle(); expect(mains()).toBe(1);
  });
  it("a member's page and /open", async () => {
    await mount(<Member name="Ann" canInvite={false} />); await settle(30); expect(document.querySelector("#mem-h")).toBeTruthy(); expect(mains()).toBe(1);
    vi.spyOn(browser, "go").mockImplementation(() => {});
    vi.spyOn(navigator, "userAgent", "get").mockReturnValue("Mozilla/5.0 (iPhone; CPU iPhone OS 26_1 like Mac OS X) AppleWebKit/605.1.15 Mobile/15E148 Safari/604.1");
    window.history.replaceState(null, "", "/open?error=x");
    await mount(<OpenLink />); await settle(); expect(mains()).toBe(1);
    window.history.replaceState(null, "", "/");
  });
});

describe("the stylesheet (measured in Chromium by scripts/mobile_check.py)", () => {
  const read = async () => ({ app: (await import("./app.css?raw")).default, strip: (await import("./components/tradingstate.css?raw")).default, badge: (await import("./profiles/badge.css?raw")).default, book: (await import("./components/book.css?raw")).default });
  it("W11-2: the chart's legend may wrap and is never cut", async () => {
    const rule = /\.potchart\.compact \.chart-legend \{([^}]*)\}/.exec((await read()).app)![1];
    expect(rule).not.toMatch(/nowrap;.*overflow|flex-wrap: nowrap|overflow: hidden/);
  });
  it("W11-9: up to 360 px the line gives its icon's room to the words, and the strip hides one word, for the eye only", async () => {
    const c = await read();
    expect(c.app).toMatch(/@media \(max-width: 360px\) \{ \.home-next \{[^}]*\} \.home-next > svg:first-child \{ display: none; \} \}/);
    expect(c.strip).toMatch(/@media \(max-width: 360px\) \{ header\.top \.ts-chip \.strip-word \{[^}]*clip-path/);
  });
  it("W11-11, W11-12: the run's name has no fixed width; the tick never shrinks", async () => {
    const c = await read();
    expect(/\.kb-runsw-name \{([^}]*)\}/.exec(c.badge)![1]).not.toContain("max-width");
    expect(c.book).toMatch(/\.book-check svg \{ flex: none; \}/);
  });
});
