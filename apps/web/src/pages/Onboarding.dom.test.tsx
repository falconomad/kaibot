// @vitest-environment jsdom
// F1 (#1911, decision 31, profiles_v1.md 3.1-3.2): the start page is the profile picker. Four cards left to right,
// kaibo default pre-selected; its sheet names every setting and safety net; starting saves (or reuses) the kaibo
// default profile and queues kb_new_run with p_profile. Without the profiles API (migration 0103 not applied) the
// picker is read-only and kaibo default starts with the 3-argument kb_new_run at Balanced, as before.
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { all, client, doing, mount, press, q, reducedMotionOn, settle, type, unmount } from "../a11y/dom";
import { useEffect } from "react";
import { Route, Routes, useLocation, useNavigate, useNavigationType } from "react-router-dom";
import { Onboarding } from "./Onboarding";
import { paperRun } from "./testkit";
import { RAW_BOOK as BOOK } from "./testkit-book";
import { parseBook } from "../lib/book";
import { NO_ANSWER, NOT_SENT } from "../lib/writes";
import { ALWAYS_ON, ROWS } from "../lib/safetynets";
import { ProfilePicker } from "../profiles/Picker";
import type { Capabilities, Profile } from "../profiles/types";

// #1971: a book whose close is the newest there is, whatever day the test runs (the kit's own date is March 2027)
const RAW_BOOK = { ...BOOK, session: "2099-12-31" };

const rec = vi.hoisted(() => ({
  list: { now: [] as unknown[] }, sides: { now: [] as unknown[] },
  newRun: vi.fn(async (..._a: unknown[]) => ({ queued: true })),
  save: vi.fn(async (a: Record<string, unknown>) => ({ id: 7, kind: a.kind, name: a.name, version: 1, settings: a.settings, saved: true })),
  pNewRun: vi.fn(async (..._a: unknown[]) => ({ queued: true, profile_id: 7, profile_version: 1, level: "balanced" })),
  sideStart: vi.fn(async (..._a: unknown[]) => ({ id: 3, role: "side" })),
}));
vi.mock("../lib/api", async () => {
  const kit = await import("./testkit-api");
  const never = () => new Promise<never>(() => {});
  return { ...kit, optionalRpc: never, api: new Proxy({}, { get: (_t, k) => (k === "newRun" ? rec.newRun : k === "commandResult" ? async () => null : never) }) };
});
vi.mock("../profiles/rpc", async (orig) => {
  const real = await orig<typeof import("../profiles/rpc")>();
  const never = () => new Promise<never>(() => {});
  return { ...real, profilesRpc: { capabilities: never, list: async () => rec.list.now, sideList: async () => rec.sides.now, runProfile: never, save: rec.save, newRun: rec.pNewRun, sideStart: rec.sideStart } };
});

const CAPS: Capabilities = { version: 1, fields: [], always_on: [], kinds: [
  { kind: "default", order: 1, title: "Kaibo default", blurb: "", editable: [] },
  { kind: "guided", order: 2, title: "Guided", blurb: "", editable: ["level"] },
  { kind: "flexible", order: 3, title: "Flexible", blurb: "", editable: ["level", "market_filter"] },
  { kind: "custom", order: 4, title: "Custom", blurb: "", editable: [] }] };
const DEFAULT_PROFILE: Profile = { id: 3, kind: "default", name: "kaibo default", version: 1, settings: {}, effective: {}, nets_off: [],
  market_filter_off: false, active_run_id: null, created_at: "2026-12-22T08:00:00Z", updated_at: "2026-12-22T08:00:00Z" };

const page = () => (document.body.textContent ?? "").replace(/\s+/g, " ").trim();
const button = (label: string | RegExp) => all<HTMLButtonElement>("button").find((b) => (typeof label === "string" ? b.textContent === label || !!b.textContent?.startsWith(`${label} · $`) : label.test(b.textContent ?? "")));
const click = async (label: string | RegExp) => {
  const b = button(label);
  if (!b) throw new Error(`no button "${label}" in: ${page().slice(0, 300)}`);
  await doing(() => { b.click(); });
  await settle();
};
const at = { path: "/start", route: "/start" };
const running = paperRun({ id: 1, label: "Paper 1", started_on: "2026-11-16" });
const seedsOf = (o: { runs?: unknown[]; caps?: Capabilities | null; list?: Profile[]; book?: boolean; health?: unknown } = {}) => [
  { key: ["runs"], data: o.runs ?? [] }, { key: ["profileCaps"], data: o.caps === undefined ? CAPS : o.caps },
  { key: ["profiles"], data: o.list ?? [] }, { key: ["health"], data: o.health ?? { heartbeat: [], pending_commands: [] } },
  ...(o.book ? [{ key: ["book", 1], data: parseBook(RAW_BOOK, 1) }] : [])];

const seeds = (o: Parameters<typeof seedsOf>[0] = {}) => { rec.list.now = o.list ?? []; return seedsOf(o); };

beforeEach(() => { reducedMotionOn(); rec.sides.now = []; rec.newRun.mockClear(); rec.save.mockClear(); rec.pNewRun.mockClear(); rec.sideStart.mockClear(); });
afterEach(async () => { await unmount(); });

describe("the picker", () => {
  it("four cards left to right in one radiogroup, kaibo default pre-selected, the first run's heading", async () => {
    await mount(<Onboarding />, { ...at, seeds: seeds() });
    await settle();
    const group = q('[role="radiogroup"][aria-labelledby="pf-h"]')!;
    const cards = [...group.querySelectorAll<HTMLButtonElement>('[role="radio"]')];
    expect(cards.map((c) => c.querySelector(".pf-name")!.textContent)).toEqual(["kaibo default", "Guided", "Flexible", "Custom"]);
    expect(cards.map((c) => c.getAttribute("aria-checked"))).toEqual(["true", "false", "false", "false"]);
    expect(cards.map((c) => c.querySelectorAll(".pf-meter i.on").length)).toEqual([1, 2, 3, 4]);
    expect(cards.map((c) => c.querySelectorAll(".pf-shield").length)).toEqual([12, 12, 12, 12]);
    expect(cards.map((c) => c.querySelectorAll(".pf-shield.on").length)).toEqual([12, 12, 11, 0]);
    expect(cards[1].getAttribute("aria-label")).toMatch(/^Guided. Pick how bold. kaibo does the rest. You choose 1 thing: the level. All 12 safety nets on and locked./);
    expect(page()).toContain("Start your first paper run");
    expect(page()).toContain("Results are labelled Custom paper run: not tested.");
    expect(document.querySelector(".bk")).toBeNull(); // the first run: nowhere to go back to
  });

  it("arrow keys move and select, skipping a card that cannot be chosen; one tab stop", async () => {
    const picked: string[] = [];
    let sel = "default";
    const draw = () => <ProfilePicker selected={sel as "default"} onSelect={(k) => { sel = k; picked.push(k); }} unavailable={{ flexible: "Arrives with the next kaibo release." }} labelledBy="x" />;
    await mount(draw());
    const radios = all<HTMLButtonElement>('[role="radio"]');
    expect(radios.map((r) => r.tabIndex)).toEqual([0, -1, -1, -1]);
    radios[0].focus();
    await press("ArrowRight");
    expect(picked).toEqual(["guided"]);
    expect(document.activeElement).toBe(radios[1]);
    await press("ArrowDown"); // Guided -> Custom: Flexible is skipped
    expect(picked.at(-1)).toBe("custom");
    expect(document.activeElement).toBe(radios[3]);
    await press("Home");
    expect(picked.at(-1)).toBe("default");
    await press("ArrowLeft"); // wraps round to the last card
    expect(picked.at(-1)).toBe("custom");
    expect(radios[2].getAttribute("aria-disabled")).toBe("true");
  });

  it("without the profiles API the other three cards say they are coming, and kaibo default still starts", async () => {
    await mount(<Onboarding />, { ...at, seeds: seeds({ caps: null }) });
    await settle();
    expect(page()).toContain("Guided, Flexible and Custom arrive with the next kaibo release. kaibo default can start now.");
    expect(all('[role="radio"][aria-disabled="true"]').length).toBe(3);
    await click("Next");
    await type("#pf-pot", "5000");
    await click("Start as the main run");
    expect(rec.newRun).toHaveBeenCalledTimes(1);
    expect(rec.newRun.mock.calls[0].slice(0, 2)).toEqual([5000, "balanced"]);
    expect(rec.save).not.toHaveBeenCalled();
    expect(rec.pNewRun).not.toHaveBeenCalled();
  });
});

describe("the kaibo default sheet", () => {
  it("names every setting and safety net with its value at Balanced, the nets as On · locked, and Always on", async () => {
    await mount(<Onboarding />, { ...at, seeds: seeds() });
    await settle();
    await click("Next");
    const sheet = q('[role="dialog"]')!;
    const t = (sheet.textContent ?? "").replace(/\s+/g, " ");
    expect(t).toContain("kaibo does it all.");
    expect(t).toContain("Every safety net is on and cannot be switched off in this profile.");
    for (const r of ROWS) expect(t).toContain(r.name);
    for (const a of ALWAYS_ON) expect(t).toContain(a);
    expect(t).toContain("21% below peak");
    expect(t).toContain("60%");
    expect(sheet.querySelectorAll(".pf-tag").length).toBe(5);
  });

  it("starting saves the kaibo default profile (no settings) and queues the run with it", async () => {
    await mount(<Onboarding />, { ...at, seeds: seeds() });
    await settle();
    await click("Next");
    expect(button("Side run")).toBeUndefined(); // no run in progress and no side runs here: only the main run is possible
    await type("#pf-pot", "5000");
    await click("Start as the main run");
    expect(rec.save).toHaveBeenCalledTimes(1);
    expect(rec.save.mock.calls[0][0]).toMatchObject({ id: null, kind: "default", name: "kaibo default", settings: {} });
    expect(String(rec.save.mock.calls[0][0].idem).length).toBeGreaterThanOrEqual(8);
    expect(rec.pNewRun).toHaveBeenCalledTimes(1);
    const [amount, level, idem, profile] = rec.pNewRun.mock.calls[0];
    expect([amount, level, profile]).toEqual([5000, null, 7]);
    expect(String(idem).length).toBeGreaterThanOrEqual(8);
    expect(rec.newRun).not.toHaveBeenCalled();
  });

  it("an existing kaibo default profile is reused, not saved again", async () => {
    await mount(<Onboarding />, { ...at, seeds: seeds({ list: [DEFAULT_PROFILE] }) });
    await settle();
    await click("Next");
    await type("#pf-pot", "5000");
    await click("Start as the main run");
    expect(rec.save).not.toHaveBeenCalled();
    expect(rec.pNewRun.mock.calls[0][3]).toBe(3);
  });

  it.each([NOT_SENT, NO_ANSWER])("a new run: only %j", async (words) => {
    rec.pNewRun.mockImplementationOnce(async () => { throw new Error(words); });
    await mount(<Onboarding />, { ...at, seeds: seeds({ list: [DEFAULT_PROFILE] }) });
    await settle();
    await click("Next");
    await type("#pf-pot", "5000");
    await click("Start as the main run");
    expect(all('[role="alert"]').map((x) => x.textContent)).toContain(words);
    expect(page()).not.toContain("was not confirmed");
  });
  it("a retry after a lost answer sends the same keys", async () => {
    rec.pNewRun.mockImplementationOnce(async () => { throw new Error("network down"); });
    await mount(<Onboarding />, { ...at, seeds: seeds({ list: [DEFAULT_PROFILE] }) });
    await settle();
    await click("Next");
    await type("#pf-pot", "5000");
    await click("Start as the main run");
    expect(page()).toContain("The new run was not confirmed: network down");
    await click("Start as the main run");
    expect(rec.pNewRun).toHaveBeenCalledTimes(2);
    expect(rec.pNewRun.mock.calls[1][2]).toBe(rec.pNewRun.mock.calls[0][2]);
  });

  it("with a run in progress: Side run is greyed until side runs exist; Main run warns and its red button names the count", async () => {
    await mount(<Onboarding />, { ...at, seeds: seeds({ runs: [running], book: true }) });
    await settle();
    expect(page()).toContain("How much do you want to choose?");
    await click("Next");
    expect(button("Side run")!.disabled).toBe(true);
    expect(button("Main run")!.getAttribute("aria-checked")).toBe("true");
    expect(page()).toContain("This sells all 4 stocks of your current run (about $3,051.70) as soon as the market is open, and ends that run for good.");
    expect(q<HTMLInputElement>("#pf-pot")!.value).toBe("$4,500"); // from the pot ($4,500.40)
    const last = button("Sell 4 stocks and start the new run")!;
    expect(last.className).toBe("destructive");
    await doing(() => { last.click(); });
    await settle();
    expect(rec.pNewRun).toHaveBeenCalledTimes(1);
    expect(rec.pNewRun.mock.calls[0][0]).toBe(4500);
  });

  it("#1971: no run in progress: the pot is empty, says what to type, and nothing starts until it is typed", async () => {
    await mount(<Onboarding />, { ...at, seeds: seeds({ list: [DEFAULT_PROFILE] }) });
    await settle();
    await click("Next");
    expect(q<HTMLInputElement>("#pf-pot")!.value).toBe("");
    expect(page()).toContain("Type the pot to start with: $1,000 to $100,000.");
    expect(button("Start as the main run")!.disabled).toBe(true);
    await type("#pf-pot", "20000");
    expect(q<HTMLInputElement>("#pf-pot")!.value).toBe("$20,000");
    expect(page()).not.toContain("Type the pot to start with");
    await type("#pf-pot", ""); // emptied again: never back to a number of its own
    expect(q<HTMLInputElement>("#pf-pot")!.value).toBe("");
    expect(button("Start as the main run")!.disabled).toBe(true);
    await type("#pf-pot", "20000");
    await click("Start as the main run");
    expect(rec.pNewRun.mock.calls[0][0]).toBe(20000);
  });

  it("#1971: no close booked yet: the pot is the amount the run started with, and it is never said to hold no stocks", async () => {
    const big = paperRun({ id: 1, label: "Paper 1", started_on: "2026-12-22", amount_usd: 95000 });
    const empty = { key: ["book", 1], data: parseBook({ run_id: 1, session: null, mtm: null, positions: [], exposure: null, reconciled: null }, 1) };
    await mount(<Onboarding />, { ...at, seeds: [...seeds({ runs: [big], list: [DEFAULT_PROFILE] }), empty] });
    await settle();
    await click("Next");
    expect(q<HTMLInputElement>("#pf-pot")!.value).toBe("$95,000");
    expect(page()).toContain("kaibo can't read what your current run holds right now. Starting sells everything it holds and ends that run for good.");
    expect(page()).not.toContain("holds no stocks");
    await click("End this run and start the new one");
    expect(rec.pNewRun.mock.calls[0][0]).toBe(95000);
  });

  it("#1971: the warning names the last close: no stocks then, or a count that today's orders may have changed", async () => {
    const cash = { key: ["book", 1], data: parseBook({ ...RAW_BOOK, positions: [], mtm: { equity: 5000, cash: 5000, invested: 0 } }, 1) };
    await mount(<Onboarding />, { ...at, seeds: [...seeds({ runs: [running] }), cash] });
    await settle();
    await click("Next");
    expect(page()).toContain("This ends your current run for good. At the last close it held no stocks. Anything bought since is sold too.");
    await unmount();
    const old = { key: ["book", 1], data: parseBook({ ...RAW_BOOK, session: "2026-01-05" }, 1) }; // closes since then are not booked
    await mount(<Onboarding />, { ...at, seeds: [...seeds({ runs: [running] }), old] });
    await settle();
    await click("Next");
    expect(page()).toContain("This sells everything your current run holds as soon as the market is open, and ends that run for good. At the last close it held 4 stocks (about $3,051.70).");
    expect(button("Sell everything and start the new run")).toBeTruthy();
  });

  it("#1971: while the current run's pot loads the field is empty and nothing can start; a typed amount is kept", async () => {
    await mount(<Onboarding />, { ...at, seeds: seeds({ runs: [running] }) });
    await settle();
    await click("Next");
    expect(q<HTMLInputElement>("#pf-pot")!.value).toBe("");
    expect(page()).toContain("Loading what your current run holds…");
    await type("#pf-pot", "30000");
    await doing(() => { client.setQueryData(["book", 1], parseBook(RAW_BOOK, 1)); });
    await settle();
    expect(q<HTMLInputElement>("#pf-pot")!.value).toBe("$30,000");
  });

  it("a new run already waiting: the sheet says so and does not send a second", async () => {
    await mount(<Onboarding />, { ...at, seeds: seeds({ runs: [running], book: true, health: { heartbeat: [], pending_commands: [{ kind: "new_run", ts: "2026-12-12T02:00:00Z" }] } }) });
    await settle();
    await click("Next");
    expect(page()).toContain("A new run is already waiting for kaibo");
    expect(button(/and start the new/)!.disabled).toBe(true);
  });

  it("side runs live: Side run is chosen first, says simulated, and starts kb_side_run_start; the main run is left alone", async () => {
    await mount(<Onboarding />, { ...at, seeds: seeds({ runs: [running], book: true, caps: { ...CAPS, side_runs: true }, list: [DEFAULT_PROFILE] }) });
    await settle();
    await click("Next");
    expect(button("Side run")!.getAttribute("aria-checked")).toBe("true");
    expect(page()).toContain("Simulated, not sent to Alpaca, not tested. Your main run stays as it is.");
    expect(page()).not.toContain("This sells all");
    await click("Start as a side run");
    expect(rec.sideStart).toHaveBeenCalledTimes(1);
    expect(rec.sideStart.mock.calls[0].slice(0, 2)).toEqual([3, 4500]);
    expect(rec.pNewRun).not.toHaveBeenCalled();
  });

  it("REGRESSION: a side run while the main run plays kaibo default saves its own profile, never the main run's", async () => {
    const mainOn: Profile = { ...DEFAULT_PROFILE, active_run_id: 1 };
    await mount(<Onboarding />, { ...at, seeds: seeds({ runs: [running], book: true, caps: { ...CAPS, side_runs: true }, list: [mainOn] }) });
    await settle();
    await click("Next");
    await click("Start as a side run");
    expect(rec.save).toHaveBeenCalledTimes(1);
    expect(rec.save.mock.calls[0][0]).toMatchObject({ id: null, name: "kaibo default 2" });
    expect(rec.sideStart.mock.calls[0][0]).toBe(7); // the new profile, not the main run's 3
  });
});

// Audit loop round 3 (R3-APP-6): Home sends an account without a run back here, so this page says what became of the start
const beatNow = () => ({ process: "engine", ts: new Date().toISOString(), detail: { state: "idle" } });
const queued = (heartbeat: unknown[], ts = new Date(Date.now() - 5_000).toISOString()) => ({ heartbeat, pending_commands: [{ kind: "new_run", ts }] });
describe("the first run, started", () => {
  const Homes = () => <Routes><Route path="/start" element={<Onboarding />} /><Route path="/" element={<p>HOME</p>} /></Routes>;
  const any = { path: "/start", route: "*" };
  it("it is queued: said in place of the cards, with what the engine does about it", async () => {
    await mount(<Onboarding />, { ...at, seeds: seeds({ health: queued([beatNow()]) }) });
    expect(q("h1")?.textContent).toBe("Your first run is queued");
    expect(all('[role="radio"]')).toHaveLength(0); expect(button("Next")).toBeUndefined();
    expect(page()).toContain("The engine is running and picks it up in a moment."); expect(page()).toContain("You sent it on");
    await mount(<Onboarding />, { ...at, seeds: seeds({ health: queued([]) }) });
    expect(page()).toContain("The engine is not running now"); expect(page()).not.toContain("in a moment");
  });
  it("Start, and back here: queued at once, before the server was asked again", async () => {
    await mount(<Homes />, { ...any, seeds: seeds({ list: [DEFAULT_PROFILE] }) });
    await click("Next"); await type("#pf-pot", "5000"); await click("Start as the main run");
    expect(rec.pNewRun).toHaveBeenCalledTimes(1); expect(page()).toContain("HOME");
    const c = client; await unmount(); await mount(<Homes />, { ...any, seeds: [...seeds(), { key: ["newRunSent"], data: c.getQueryData(["newRunSent"]) }] });
    // (the cache of the first page, with the answer from before the start)
    await doing(() => { client.setQueryData(["health"], { heartbeat: [], pending_commands: [] }, { updatedAt: 1 }); }); await settle();
    expect(q("h1")?.textContent).toBe("Your first run is queued");
  });
  it("the run is there: Home opens", async () => {
    await mount(<Homes />, { ...any, seeds: seeds({ health: queued([beatNow()]) }) });
    await doing(() => { client.setQueryData(["runs"], [running]); client.setQueryData(["health"], { heartbeat: [], pending_commands: [] }); });
    await settle();
    expect(page()).toBe("HOME");
  });
  it("the page opened again with that run in progress: the cards, never thrown back to Home", async () => {
    await mount(<Homes />, { ...any, seeds: [...seeds({ runs: [running], book: true }), { key: ["newRunSent"], data: { ts: new Date().toISOString(), at: Date.now() } }] }); await settle();
    expect(page()).not.toContain("HOME"); expect(all('[role="radio"]')).toHaveLength(4);
  });
  it("no longer waiting: still queued until the runs were asked after it, then said, with the cards again", async () => {
    await mount(<Homes />, { ...any, seeds: seeds({ health: queued([beatNow()]) }) });
    const t = Date.now();
    await doing(() => { client.setQueryData(["health"], { heartbeat: [], pending_commands: [] }, { updatedAt: t }); client.setQueryData(["runs"], [], { updatedAt: t + 100 }); }); await settle();
    expect(q("h1")?.textContent).toBe("Your first run is queued");
    await doing(() => { client.setQueryData(["runs"], [], { updatedAt: t + 15_000 }); }); await settle();
    expect(q("h1")?.textContent).toBe("Start your first paper run");
    expect(page()).toContain("is no longer waiting, and there is no run"); expect(all('[role="radio"]')).toHaveLength(4);
  });
  const no = (payload: object, ts = "2026-12-21T14:31:00Z") => ({ heartbeat: [], pending_commands: [], events: [{ type: "command_rejected", ts: "2026-12-14T14:31:00Z", run_id: null, payload: { kind: "new_run", code: "run_changed" } }, { type: "command_rejected", ts, run_id: null, payload: { kind: "new_run", ...payload } }, { type: "command_rejected", ts: "2026-12-22T14:31:00Z", run_id: null, payload: { kind: "pause", code: "too_old" } }] });
  it.each([["too old", { code: "too_old", reason: "expired after 24 h" }, /^Your run was not started\. kaibo refused it on .*21 Dec.*: it waited too long before kaibo could take it\. Press again if you still want this\.$/],
    ["no code: the engine's own words", { reason: "amount_usd 5 is outside the limits (100 to 100,000 dollars)" }, /refused it on .*21 Dec.*: amount_usd 5 is outside the limits \(100 to 100,000 dollars\)\.$/],
    ["an error", { failed: true, reason: "the command failed: KeyError: x" }, /^Your run was not started: kaibo had a problem with it on .*21 Dec.*\. You can start it again\.$/]])("R5-APP-4: the engine refused it, and the page is opened afresh: that and why, over the cards (%s)", async (_n, payload, words) => {
    await mount(<Onboarding />, { ...at, seeds: seeds({ health: no(payload) }) }); await settle();
    expect(q('p[role="status"]')?.textContent).toMatch(words); expect(all('[role="radio"]')).toHaveLength(4);
  });
  it("R5-APP-4: refused while the page was open; an older refusal says nothing of a start sent after it", async () => {
    await mount(<Homes />, { ...any, seeds: seeds({ health: { ...no({ code: "too_old" }), ...queued([beatNow()]) } }) });
    expect(q("h1")?.textContent).toBe("Your first run is queued");
    const t = Date.now(), gone = async (health: object) => { await doing(() => { client.setQueryData(["health"], health, { updatedAt: t }); client.setQueryData(["runs"], [], { updatedAt: t + 15_000 }); }); await settle(); };
    await gone(no({ code: "too_old" }));
    expect(page()).toContain("is no longer waiting, and there is no run"); expect(page()).not.toContain("refused it on");
    await gone(no({ code: "too_old" }, new Date().toISOString()));
    expect(page()).toContain("it waited too long before kaibo could take it"); expect(page()).not.toContain("is no longer waiting");
  });
  it("only a side run: the page says that it is there", async () => {
    rec.sides.now = [{ id: 3, status: "active", profile: { kind: "guided", name: "Guided" } }];
    await mount(<Onboarding />, { ...at, seeds: seeds({ caps: { ...CAPS, side_runs: true } }) }); await settle();
    expect(page()).toContain("Your side run Guided is started. You can open it once you have a main run.");
  });
});

it("two clicks on Next in the same moment put the page in the history once, and Next works again after Back (audit loop 3)", async () => {
  let depth = 0;
  const Home = () => { const l = useLocation(), nav = useNavigate(), t = useNavigationType(); useEffect(() => { if (t === "PUSH") depth++; }, [l.key]); return <><button type="button" onClick={() => nav(-1)}>back one</button><Onboarding /></>; }; // eslint-disable-line react-hooks/exhaustive-deps
  await mount(<Home />, { ...at, seeds: seeds() });
  const pick = (name: string) => doing(() => { all<HTMLElement>('[role="radio"]').find((r) => r.textContent?.includes(name))!.click(); });
  await pick("Guided");
  await doing(() => { const b = button("Next")!; b.click(); b.click(); });
  expect(depth).toBe(1); expect(q("h1")?.textContent).toBe("How bold?");
  await click("back one"); expect(q("h1")?.textContent).toBe("Start your first paper run");
  await click("Next"); expect(depth).toBe(2); expect(q("h1")?.textContent).toBe("How bold?");
});
