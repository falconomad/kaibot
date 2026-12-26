// @vitest-environment jsdom
// Audit loop, round 8 (the phones': apps/mobile/src/__tests__/auditloop8.test.tsx).
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { all, doing, mount, q, reducedMotionOn, settle, unmount } from "./a11y/dom";
import { Shell } from "./components/Shell";
import { sheetOf } from "./lib/activityview";
import { useLiveRun } from "./lib/commandstore";
import { labelNow, levelPlan, runAsked } from "./lib/derive";
import { parsePlan } from "./lib/multiday";
import { lastPlan } from "./lib/plantoday";
import { notSent } from "./lib/planwords";
import { nextClose, noTrades } from "./lib/portfolioview";
import { runSentence } from "./lib/settingsview";
import { weekTicks } from "./lib/weekticks";
import { emptyOverview, paperRun, replayRun } from "./pages/testkit";
import { Settings } from "./pages/Settings";
import { RunSwitch } from "./profiles/RunSwitch";
import { SideRunPage } from "./profiles/SideRunPage";
import { sideEnd } from "./profiles/side";
import type { SideRun } from "./profiles/types";

const net = vi.hoisted(() => ({ answers: {} as Record<string, unknown>, asked: [] as string[] }));
vi.mock("./lib/api", async () => {
  const kit = await import("./pages/testkit-api") as Record<string, unknown> & { api: Record<string, unknown> };
  const ask = (k: string) => async () => { net.asked.push(k); const a = net.answers[k]; if (a instanceof Error) throw a; return a; };
  return { ...kit, api: new Proxy({}, { get: (_t, k: string) => (k in net.answers ? ask(k) : kit.api[k]) }), optionalRpc: (k: string) => ask(k)() };
});
const page = () => (document.body.textContent ?? "").replace(/\s+/g, " ");
beforeEach(() => { reducedMotionOn(); localStorage.clear(); net.answers = {}; net.asked = []; });
afterEach(async () => { await unmount(); vi.useRealTimers(); });

const run = paperRun({ id: 7, amount_usd: 10_000, level: "balanced", started_on: "2026-12-07", status: "running" });

// ---------------------------------------------------------------- R8-APP-4
const side = (o: Partial<SideRun> = {}): SideRun => ({ id: 5, role: "side", simulated: true, label: "Side run: simulated, not sent to Alpaca", status: "ended", end_reason: "run_end", amount_usd: 10_000, created_at: "2026-12-01T20:00:00Z",
  finished_at: "2026-12-17T01:30:00Z", profile: { id: 8, kind: "custom", name: "Wild one", started_version: 1, current_version: 1 }, level: "aggressive", nets_off: [], market_filter_off: false, not_tested: true, last_session: "2026-12-16",
  equity: 7_875, day_change_pct: -4, total_change_pct: -21.25, positions: 0, note: null, note_at: null, ...o });
const SIDES = [side({ id: 3, status: "stopped", end_reason: "stopped by you", finished_at: "2026-12-10T15:00:00Z", profile: { id: 9, kind: "guided", name: "Try two", started_version: 1, current_version: 1 } }), side()];
const caps = { version: 1, kinds: [], fields: [], always_on: [], side_runs: true };
const day = (session: string, start_equity: number, close_equity: number) => ({ session, profile_version: 1, start_equity, close_equity, cash: 0, exposure: 1, costs: 0, positions: 0 });

describe("R8-APP-4: a side run that is over stays, with why and when", () => {
  it("the switcher lists it and leads to it", async () => {
    await mount(<RunSwitch run={run} runs={[run]} />, { seeds: [{ key: ["runProfile", 7], data: { run_id: 7, profile: null } }, { key: ["profileCaps"], data: caps }, { key: ["sideRuns"], data: SIDES }] });
    await doing(() => { q<HTMLButtonElement>("button.kb-runsw")!.click(); });
    for (let i = 0; i < 60 && !q("[data-testid='run-row']"); i++) await settle(50);
    expect(page()).toContain("Side runs that ended"); expect(page()).toContain("Ended at its end line on Wed 16 Dec"); expect(page()).toContain("−21.3% in all"); expect(page()).not.toContain("coming soon");
  });
  it("the evening job idle for a week: not 'coming soon' beside one that ended", async () => {
    await mount(<RunSwitch run={run} runs={[run]} />, { seeds: [{ key: ["runProfile", 7], data: { run_id: 7, profile: null } }, { key: ["profileCaps"], data: { ...caps, side_runs: false } }, { key: ["sideRuns"], data: SIDES }] });
    await doing(() => { q<HTMLButtonElement>("button.kb-runsw")!.click(); });
    for (let i = 0; i < 60 && !q("[data-testid='run-row']"); i++) await settle(50);
    expect(page()).not.toContain("coming soon"); expect(page()).toContain("The evening simulation has not run for a week.");
  });
  it("Settings, Runs lists every side run, the stopped one too; an older database has none and shows the page", async () => {
    const seeds = [{ key: ["runs"], data: [run] }, { key: ["overview", 7], data: emptyOverview(run) }, { key: ["profileCaps"], data: caps }, { key: ["runProfile", 7], data: { run_id: 7, profile: null } }, { key: ["runProfiles"], data: [] }];
    await mount(<Settings />, { path: "/settings?s=runs", route: "/settings", ctx: { run, runs: [run], overview: emptyOverview(run) }, seeds: [...seeds, { key: ["sideRuns"], data: SIDES }] } as never); await settle();
    const rows = all('[aria-label="Side runs"] [data-testid="run-row"]').map((r) => r.textContent);
    expect(rows[0]).toContain("Ended at its end line on Wed 16 Dec"); expect(rows[1]).toContain("Stopped by you on Thu 10 Dec");
    await unmount();
    await mount(<Settings />, { path: "/settings?s=runs", route: "/settings", ctx: { run, runs: [run], overview: emptyOverview(run) }, seeds: [...seeds, { key: ["sideRuns"], data: null }] } as never); await settle();
    expect(page()).toContain("This run started on"); expect(q('[aria-label="Side runs"]')).toBeNull();
  });
  it("its page says what happened, and how far below its peak it closed", async () => {
    const days = [day("2026-12-15", 10_000, 10_500), day("2026-12-16", 10_500, 7_875)];
    await mount(<SideRunPage />, { path: "/side/5", route: "/side/:id", seeds: [{ key: ["sideRun", 5], data: { label: "", run: side(), days, positions: [], ledger: [] } }, { key: ["runs"], data: [run] }] }); await settle();
    expect(page()).toContain("Ended at its end line on Wed 16 Dec, 25.0% below its peak."); expect(page()).not.toContain("has ended");
  });
  it("every end has its words", () => {
    expect([side({ status: "active", end_reason: null }), side({ status: "promoted", end_reason: "made the main run" }), side({ end_reason: null, finished_at: null })].map(sideEnd))
      .toEqual([null, "Became the main run on Wed 16 Dec", "Ended"]);
  });
});

// ---------------------------------------------------------------- R8-APP-2
const old = paperRun({ id: 3, label: "Old run", status: "ended", started_on: "2026-11-16", ended_on: "2026-12-07" }), now = paperRun({ id: 7, label: "New run", status: "running", started_on: "2026-12-07" });
const shell = async (path: string, runs = [now, old]) => {
  Object.assign(net.answers, { runs, overview: emptyOverview(now), health: { now: new Date().toISOString(), heartbeat: [], halts: [], events: [], pending_commands: [], deadman: { armed: true, jobs: [], runs: [] } } });
  await mount(<Shell />, { path, route: "*", seeds: [{ key: ["runs"], data: runs }]}); await settle(40);
};
describe("R8-APP-2: a notification opens the run it is about", () => {
  it("the address says which; the old pick of this device does not win, and the next start follows the run in progress", async () => {
    localStorage.setItem("kb.run", "3");
    await shell("/activity"); expect(document.querySelector("header")!.textContent).toContain("Old run"); await unmount();
    await shell("/activity?run=7"); expect(document.querySelector("header")!.textContent).toContain("New run"); expect(localStorage.getItem("kb.run")).toBeNull(); await unmount();
    localStorage.setItem("kb.run", "3");
    await shell("/activity?run=live"); expect(document.querySelector("header")!.textContent).toContain("New run");
  });
  it("one about the run that ended shows that run, and is not kept as the pick", async () => {
    await shell("/activity?run=3"); expect(document.querySelector("header")!.textContent).toContain("Old run"); expect(localStorage.getItem("kb.run")).toBeNull();
  });
  it("a run it does not know, or a text that is no run, changes nothing", async () => {
    await shell("/activity?run=99"); expect(document.querySelector("header")!.textContent).toContain("New run");
    expect([runAsked("/activity?run=3", [now, old]), runAsked("?show=orders&run=live", [now, old]), runAsked("?run=", [now, old]), runAsked("/activity", [now, old]), runAsked("?run=x7", [now, old])]).toEqual([{ said: "3", id: 3 }, { said: "live", id: null }, null, null, null]);
  });
});

// ---------------------------------------------------------------- R8-APP-3
describe("R8-APP-3: a buy that was not sent says why, and a day that is over plans nothing", () => {
  const raw = (o: object, fills = "2026-12-30") => ({ rules: [{ rule: "trend_momentum", decided_after_close_of: "2026-12-29", decided_at: "2026-12-30T02:56:12Z", fills_at_close_of: fills, decides: true, sell: [], buy_candidates: ["NEE"],
    orders: [{ symbol: "NEE", shares_now: 0, shares_target: 6, action: "buy", why: "rank", coid: null, state: "planned", ...o }], skipped: 0, note: null }] });
  const said = (o: object, now: string) => {
    const [p] = parsePlan(raw(o)), at = new Date(now), s = sheetOf({ kind: "plan", p, ts: p.decidedAt! }, at);
    const n = nextClose(p.orders.map((x) => ({ ...x, rule: p.rule, fillsAt: p.fillsAt })), [], "2026-12-30", at);
    return { sheet: s.list!.items[0][2], tag: n.rows[0].tag, text: s.text[0].t };
  };
  const DURING = "2026-12-30T20:52:00Z", CLOSED = "2026-12-30T21:05:00Z", NEXT = "2026-12-31T15:00:00Z", PAUSE = { held: "entries blocked: the run is paused" };
  it("held back by a pause", () => {
    expect(said(PAUSE, DURING)).toMatchObject({ sheet: "not sent so far: buying is paused", tag: "not sent so far: buying is paused" });
    for (const t of [CLOSED, NEXT]) expect(said(PAUSE, t)).toMatchObject({ sheet: "not sent: buying was paused", tag: "not sent: buying was paused" });
    expect(said(PAUSE, NEXT).text).toContain("its orders were due at the close of Wed 30 Dec");
    expect(said(PAUSE, DURING).text).toContain("its orders go out at the close of Wed 30 Dec");
  });
  it("a halt, another reason, and an older database without one", () => {
    expect(said({ held: "entries blocked: halted: drift" }, NEXT).sheet).toBe("not sent: buying was stopped"); expect(said({ held: "sector cap" }, NEXT).sheet).toBe("not sent");
    expect(said({}, DURING).sheet).toBe("planned"); expect(said({}, CLOSED).sheet).toBe("not filled"); expect(said({ state: "working" }, NEXT).tag).toBe("not filled");
    expect(said({ state: "working" }, CLOSED).tag).toBe("waiting for the close"); expect(said({ ...PAUSE, state: "filled" }, NEXT).sheet).toBe("filled");
  });
  it("Activity's line about the last plan", () => {
    const line = (o: object) => lastPlan(parsePlan(raw(o)), [], null, "2026-12-31")!.text;
    expect(line(PAUSE)).toBe("Last plan (Wed 30 Dec): 0 of 1 buy filled, 1 not sent: buying was paused");
    expect(line({})).toBe("Last plan (Wed 30 Dec): 0 of 1 buy filled, rest not filled");
  });
});

// ---------------------------------------------------------------- R9-APP-1
describe("R9-APP-1: every reason the engine writes, whole, as its own functions gave it", () => {
  it.each([
    ["entries blocked: the run is paused", "buying was paused"],
    ["entries blocked: no running run", "buying was paused"], // engines up to 56f27e22, for a pause (0124 tells an ended run apart)
    ["the run was paused or had ended", "the run was paused or had ended"], // 0124's words for that one
    ["entries blocked: halted: drift", "buying was stopped"], ["entries blocked: halted: engine_errors", "buying was stopped"], ["entries blocked: daily stop", "buying was stopped"],
    ["entries blocked: flatten and stop pending", "the holdings were being sold"], ["entries blocked: new run pending: the old book is being sold", "the holdings were being sold"],
    ["entries blocked: new run pending: an earlier flatten waits", "the holdings were being sold"], ["entries blocked: flatten and stop failed and is tried again", "the holdings were being sold"],
    ["entries blocked: config refused: max_names 40 is above 20", "a saved setting was refused"],
    ["entries blocked: lease unverified", "an engine check was not passed"], ["entries blocked: session start incomplete: tried again every minute", "an engine check was not passed"],
    ["entries blocked: clock skew: this machine's clock is 7 s behind the broker's", "an engine check was not passed"], ["entries blocked: clock skew: the broker's clock gave no timestamp to compare with", "an engine check was not passed"],
    ["withheld: the book's equity or limits cannot be read (ValueError: the equity read is nan): no value cap and no cash floor, so no buy this pass", "an engine check was not passed"],
    ["entries blocked: data check benchmark_bar_missing SPY: no daily bar for 2026-12-29 after its deadline 2026-12-29 20:15 ET", "a data check was not passed"], ["entries blocked: data checks failed (TimeoutError)", "a data check was not passed"],
    ["entries blocked: market data: NEE stale (no bar for 9 minutes)", "a data check was not passed"], ["entries blocked: no fresh price for KO: the daily loss stop cannot see them, no new buys", "a data check was not passed"],
    ["entries blocked: the price of KO moved by a split's factor and no split is booked: the daily loss stop does not count it, no new buys", "a data check was not passed"],
    ["entries blocked: the corporate actions of 2026-12-30 are unread (BrokerError): no add to a held stock until a read succeeds", "a split or dividend was not booked"], ["entries blocked: a split of NEE is not booked (2:1)", "a split or dividend was not booked"], ["entries blocked: Alpaca has not credited the new shares yet: NEE", "a split or dividend was not booked"],
    ["entries blocked: a corporate action could not be booked: BrokerError: 503", "a split or dividend was not booked"],
    ["entries blocked: account could not be read: BrokerError: 503", "the account was not confirmed"], ["entries blocked: account not clean", "the account was not confirmed"],
    ["entries blocked: broker positions unreadable (TimeoutError: x): no new buys", "the account was not confirmed"], ["entries blocked: the paper account is restricted (status INACTIVE)", "the account was not confirmed"],
    ["open orders unreadable: buys wait (sales go out)", "the account was not confirmed"], ["shorting is on at the paper account (or unread): run ./scripts/alpaca_no_shorting.sh", "the account was not confirmed"],
    ["entries blocked: ledger and broker differ (reconciliation)", "the books were not confirmed"], ["ledger and broker differ (reconciliation)", "the books were not confirmed"],
    ["not reconciled yet", "the books were not confirmed"], ["unresolved unbooked difference in NEE", "the books were not confirmed"], ["an open share difference caps sales of NEE at 4: this pass already sold them", "the books were not confirmed"],
    ["a fill the venue reported is not booked yet: waiting", "another order was not settled"], ["order kb1-t-NEE-20261230-buy-1 is unknown: look it up by its client order id first", "another order was not settled"],
    ["order kb1-t-NEE-20261230-buy-1 was called lost today and may still be at the venue: no second buy on its day", "another order was not settled"], ["unconfirmed order", "another order was not settled"],
    ["order kb1-t-NEE-20261230-buy-1 is unconfirmed (a restart): waiting for its lookup by client order id", "another order was not settled"],
    ["an unread buy and an unread sale of NEE from an earlier session: waiting until one is read", "another order was not settled"],
    ["an order of an earlier session in NEE is still unread: the accepted difference may be its fill: waiting until the order is read", "another order was not settled"],
    ["an open sell market or stop order in NEE (Alpaca refuses a wash trade): waiting", "another order was not settled"],
    ["NEE: only a fraction of a share (-0.4) to sell: its split_fraction sale sells it", "only part of a share was left"],
    ["withheld: the send window is over (16:00:00 ET, the window ended at 15:59:00 ET)", "the send time was over"], ["NEE: near-close orders go in from 15:50 until the close (16:00 ET)", "the send time was over"],
    ["withheld: the pass cap is reached: 1 orders sent this pass (cap 1)", "the order limit was reached"], ["withheld: the pass cap is reached: $480 of orders this pass (cap $10)", "the order limit was reached"],
    ["withheld: the stock is halted", "trading in the stock was halted"], ["held: the stock is halted (the sale goes out once it trades again; never forced)", "trading in the stock was halted"],
    ["withheld: no price quote: the feed has no ask for the stock", "there was no fresh price"], ["withheld: no price: no quote and no sizing close to check the buy against", "there was no fresh price"],
    ["withheld: no fresh quote (900 s old, limit 300 s): halted or not trading", "there was no fresh price"], ["withheld: cash: no price to value the buy against the cash", "there was no fresh price"], ["withheld: cash: a working buy has no price, so the room is unknown", "there was no fresh price"],
    ["withheld: moved +18.8% since the sizing close (80.00 -> 95.00; collar 10%)", "its price was too far off"],
    ["withheld: cash: 6 shares at 80.00 cost $480, the certain room is $40; waiting until the working sales fill ($9,000 unfilled)", "the sales were not filled yet"],
    ["withheld: cash: 6 shares at 80.00 cost $480, the room is $40 (cash $50 with the working orders, less the floor $10)", "the cash was not enough"],
    ["withheld: order value $480 is above the cap $100", "a holding limit was reached"], ["withheld: name ceiling: 6 shares at 80.00 would take the name past the book's limit (room $10)", "a holding limit was reached"],
    ["withheld: name ceiling: 6 shares at 80.00 would take the name past the hard ceiling (room $10)", "a holding limit was reached"], ["withheld: sector limit: no room for 6 shares until the working sales fill (room $0 now)", "a holding limit was reached"],
  ])("%s", (held, words) => {
    expect(words.length).toBeLessThan(36); // it stands at the end of a stock's row, also on a phone
    expect(notSent(held.slice(0, 160))).toBe(`not sent: ${words}`);
    const now = notSent(held.slice(0, 160), false); expect(now).toMatch(/^not sent so far: .*\b(is|are)\b/); expect(now).not.toMatch(/\b(was|were|had)\b/);
  });
  it("two verbs in one reason: both change (review of 0124)", () => { expect(notSent("the run was paused or had ended", false)).toBe("not sent so far: the run is paused or has ended"); });
  it("a reason nobody knows yet: only what is true", () => { for (const t of ["a new reason of 2027", "entries blocked: something new", ""]) { expect(notSent(t)).toBe("not sent"); expect(notSent(t, false)).toBe("not sent so far"); } });
});

// ---------------------------------------------------------------- R8-APP-7
describe("R8-APP-7: the dates under the chart never touch", () => {
  const sessions = (n: number) => { const out: { session: string }[] = []; for (let d = Date.UTC(2026, 7, 14); out.length < n; d += 86_400_000) if (![0, 6].includes(new Date(d).getUTCDay())) out.push({ session: new Date(d).toISOString().slice(0, 10) }); return out; };
  it.each([[66, 280], [100, 280], [165, 280], [296, 280], [500, 280], [66, 1000], [165, 1000], [296, 1000]])("%i sessions on %i px", (n, w) => {
    const data = sessions(n), x = (i: number) => 8 + (i / (n - 1)) * w, first = "Fri 14 Aug 2026", last = "Mon 25 Jan 2027";
    const at = weekTicks(data, x, first, last).map((t) => [x(t.i) - t.label.length * 3.5, x(t.i) + t.label.length * 3.5]);
    const boxes = [[8, 8 + first.length * 7], ...at, [8 + w - last.length * 7, 8 + w]];
    boxes.slice(1).forEach((b, i) => expect(b[0] - boxes[i][1]).toBeGreaterThan(3));
    if (w === 1000) expect(at.length).toBeGreaterThan(4);
  });
  it("three weeks: every Monday, as before", () => { const d = sessions(15); expect(weekTicks(d, (i) => i * 60, "Fri 14 Aug", "now")).toHaveLength(2); });
});

// ---------------------------------------------------------------- R8-APP-5
const seg = (level: "conservative" | "balanced" | "aggressive", from_session: string) => ({ level, from_session });
describe("R8-APP-5: a run that changed its level", () => {
  const own = paperRun({ id: 7, amount_usd: 10_000, level: "balanced", label: "Paper · Balanced · $10,000", started_on: "2026-11-16", status: "running" });
  const UP = [seg("balanced", "2026-11-16"), seg("aggressive", "2026-11-30")];
  it("Settings' sentence says the level it started at, and when it moved", () => {
    const said = (segments: typeof UP, o: Partial<typeof own> = {}, now: "balanced" | "aggressive" = "aggressive") => runSentence({ ...own, ...o }, now, segments);
    expect(said(UP)).toBe("This run started on Mon 16 Nov with $10,000.00 at Balanced and moved to Hunter on Mon 30 Nov.");
    expect(said(UP.slice(1))).toBe(said(UP)); // a list without the first one: the run itself says it
    expect(said(UP, { status: "ended", ended_on: "2026-12-17" })).toBe("This run started on Mon 16 Nov with $10,000.00 at Balanced, moved to Hunter on Mon 30 Nov and ended on Thu 17 Dec.");
    expect(said([...UP, seg("balanced", "2026-12-07")], {}, "balanced")).toBe("This run started on Mon 16 Nov with $10,000.00 at Balanced and moved back to Balanced on Mon 7 Dec.");
    expect(said([UP[0], seg("aggressive", "2999-01-04")], {}, "balanced")).toBe("This run started on Mon 16 Nov with $10,000.00 at Balanced."); // still to come
  });
  // R9-APP-2: the engine sets the run's own level to the new one at the session start (core.py _start_day), so that is the row a page reads
  it("the run's own level is already the new one: the first session's segment says the start", () => {
    const say = (level: typeof own.level, segments: { level: NonNullable<typeof own.level>; from_session: string }[], o: Partial<typeof own> = {}) => { const r = { ...own, level, ...o }; return [runSentence(r, levelPlan(r, segments).current, segments), labelNow(r, levelPlan(r, segments).current)]; };
    const S = "This run started on Mon 16 Nov with $10,000.00", H = "Paper · Hunter · $10,000", B = "Paper · Balanced · $10,000", early = seg("balanced", "2026-11-14"); // a run is made on the weekend before its first session
    expect(say("aggressive", [early, UP[1]])).toEqual([`${S} at Balanced and moved to Hunter on Mon 30 Nov.`, H]);
    expect(say("balanced", [early, UP[1], seg("balanced", "2026-12-07")])).toEqual([`${S} at Balanced and moved back to Balanced on Mon 7 Dec.`, B]);
    expect(say("conservative", [early, UP[1], seg("conservative", "2026-12-07")])).toEqual([`${S} at Balanced and moved to Steady on Mon 7 Dec.`, "Paper · Steady · $10,000"]);
    expect(say("balanced", [early, seg("aggressive", "2026-11-30"), seg("balanced", "2026-11-30")])).toEqual([`${S} at Balanced.`, B]); // taken back before its session
    expect(say("aggressive", [early, seg("aggressive", "2026-11-16")])).toEqual([`${S} at Hunter.`, H]); // changed before the first session
    expect(say("balanced", [early, seg("aggressive", "2999-01-04")])).toEqual([`${S} at Balanced.`, B]); // still to come
    expect(say("balanced", [early, seg("aggressive", "2026-12-18")], { status: "ended", ended_on: "2026-12-17" })).toEqual([`${S} at Balanced and ended on Thu 17 Dec.`, B]); // it never came
    expect(say("aggressive", [])).toEqual([`${S} at Hunter.`, H]); // no segments at all: the level it has is all that is known
    expect(say("aggressive", UP.slice(1))).toEqual([`${S} and moved to Hunter on Mon 30 Nov.`, H]); // the first one missing: no start is made up
    expect([labelNow({ label: null }, "aggressive"), labelNow({ label: "Side run: simulated, not sent to Alpaca" }, "aggressive"), labelNow({ label: "My Balanced run" }, "aggressive")]).toEqual([null, "Side run: simulated, not sent to Alpaca", "My Balanced run"]);
  });
  it("with the engine's row: the header, and in the list also a run that is not on the screen", async () => {
    const at = { ...own, level: "aggressive" as const }, old = paperRun({ id: 3, level: "conservative", label: "Paper · Balanced · $5,000", status: "ended", started_on: "2026-10-05", ended_on: "2026-11-13" }), o = { ...emptyOverview(at), segments: UP };
    net.answers = { runs: [at, old], overview: o, book: null, health: { events: [], heartbeat: [], pending_commands: [] } };
    await mount(<Shell />, { path: "/settings?s=runs", route: "/settings", seeds: [{ key: ["runs"], data: [at, old] }, { key: ["overview", 7], data: o }, { key: ["runProfile", 7], data: { run_id: 7, profile: null } }] }); await settle();
    expect(q(".kb-runsw-name")!.textContent).toBe("Paper · Hunter"); expect(page()).not.toContain("Paper · Balanced");
    await unmount();
    const got: [unknown[], unknown][] = [], Probe = ({ runs }: { runs: (typeof own)[] }) => { const [list, r] = useLiveRun(runs, runs[0], o, 0); got.push([list, r]); return <p>{list.map((x) => x.label).join("|")}</p>; };
    await mount(<Probe runs={[at, old]} />); expect(page()).toBe("Paper · Hunter · $10,000|Paper · Steady · $5,000"); await unmount();
    const same = [{ ...at, label: "Paper · Hunter · $10,000" }]; await mount(<Probe runs={same} />); expect(got.at(-1)![0]).toBe(same); // nothing to change: the same list, so no page draws again
  });
  it("the header's name and the list of runs name the level it is at now", async () => {
    net.answers = { runs: [own], overview: { ...emptyOverview(own), segments: UP }, book: null, health: { events: [], heartbeat: [], pending_commands: [] } };
    await mount(<Shell />, { path: "/settings", route: "/settings", seeds: [{ key: ["runs"], data: [own] }, { key: ["overview", 7], data: { ...emptyOverview(own), segments: UP } }, { key: ["runProfile", 7], data: { run_id: 7, profile: null } }] }); await settle();
    expect(q(".kb-runsw-name")!.textContent).toBe("Paper · Hunter"); expect(page()).not.toContain("Paper · Balanced");
  });
});

// ---------------------------------------------------------------- R8-APP-6
it("R8-APP-6: an empty Closed list says nothing was sold, not that nothing was traded", () => {
  expect(noTrades(run)).toBe("Nothing sold yet. A stock shows here once it is sold; what kaibo holds is under Open.");
  expect(noTrades({ kind: "paper", status: "ended" })).toBe("Nothing was sold in this run."); expect(noTrades(replayRun())).toBe("No trades in this replay.");
});
