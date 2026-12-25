// @vitest-environment jsdom
// Audit loop, round 1 (the phones': apps/mobile/src/__tests__/auditloop1.test.tsx).
import { act } from "react";
import { afterEach, beforeEach, expect, it, vi } from "vitest";
import { client, mount, reducedMotionOn, settle, unmount } from "./a11y/dom";
import { RuleExperiment } from "./pages/RuleExperiment";
import { Rule } from "./pages/Rule";
import { Rules } from "./pages/Rules";
import { ctxFor, paperRun, replayRun } from "./pages/testkit";

const db = vi.hoisted(() => ({ list: null as unknown, rule: null as unknown, runProfile: null as unknown }));
const said = async (x: unknown) => { if (x instanceof Error) throw x; return x; };
vi.mock("./lib/api", async () => ({ ...(await import("./pages/testkit-api")),
  optionalRpc: (fn: string) => said(fn === "kb_profile_list" ? db.list : fn === "kb_run_profile" ? db.runProfile : null) }));
vi.mock("./lib/rulesRpc", () => ({ rulesRpc: { rule: () => said(db.rule), rules: async () => ({ rules: [], budget: null, menu: null, lists: [], max_rules: 50 }), tickerLists: async () => null } }));
const page = () => (document.body.textContent ?? "").replace(/\s+/g, " ");
const again = () => [...document.querySelectorAll("button")].find((b) => b.textContent === "Try again");
const LOST = new Error("statement timeout");

beforeEach(() => { reducedMotionOn(); localStorage.clear(); Object.assign(db, { list: [], rule: null, runProfile: null }); });
afterEach(async () => { await unmount(); });

const steady = { id: 3, name: "Steady growers", kind: "custom", version: 2, active_run_id: null as number | null, nets_off: [], market_filter_off: false, settings: {}, effective: { level: "balanced" } };
it("R1-PHONE-3: one failed re-read keeps the saved rules on the page", async () => {
  db.list = [steady];
  await mount(<Rules />, {}); await settle(30);
  expect(page()).toContain("Steady growers");
  db.list = LOST;
  await act(async () => { await client.refetchQueries({ queryKey: ["profiles"] }); }); await settle(20);
  expect(client.getQueryState(["profiles"])?.status).toBe("error");
  expect(page()).toContain("Steady growers"); expect(page()).not.toContain("Couldn't load your rules");
});

it("R1-PHONE-4: a rule that could not be read is not \"not saved here\", and can be read again", async () => {
  db.rule = LOST;
  await mount(<RuleExperiment />, { path: "/rule/rules/7/experiment", route: "/rule/rules/:id/experiment" }); await settle(20);
  expect(page()).toContain("Couldn't load this rule. kaibo keeps trading."); expect(page()).not.toContain("not saved here");
  db.rule = null;
  await act(async () => { again()!.click(); }); await settle(20);
  expect(page()).toContain("This rule is not saved here.");
});

const rp = (name: string | null, kind = "custom") => ({ run_id: 1, profile: name === null ? null : { id: 9, kind, name, archived: false, started_version: 1, current_version: 1, pending: false, current: { settings: {}, effective: {}, nets_off: [], market_filter_off: false } } });
const card = () => (document.querySelector('[aria-label="Current rule"]')?.textContent ?? "").replace(/\s+/g, " ");
it.each([
  ["a run in progress", paperRun(), null, /^Running on paperTrend momentum/],
  ["a run that ended", paperRun({ status: "ended" }), null, /^EndedTrend momentum/],
  ["an ended run of an own rule", paperRun({ status: "ended" }), rp("My energy rule"), /^EndedMy energy rule Your own rule/],
  ["a replay", replayRun(), null, /^ReplayTrend momentum On past data, not paper trading/],
  ["a run whose rule could not be read", paperRun(), LOST, /^Running on paperYour main run/],
])("R1-WEBSITE-2: the card of the Rules page, %s", async (_n, run, profile, words) => {
  db.runProfile = profile;
  await mount(<Rules />, { ctx: ctxFor(run) }); await settle(30);
  expect(card()).toMatch(words);
});
it("R1-WEBSITE-2: an own rule that another run plays now is running, also while an ended run is on the screen", async () => {
  db.list = [{ ...steady, active_run_id: 8 }];
  await mount(<Rules />, { ctx: ctxFor(paperRun({ status: "ended" })) }); await settle(30);
  expect(card()).toMatch(/^Running on paperSteady growers Version 2/);
});
it.each([[paperRun(), "Running on paper"], [paperRun({ status: "stopped" }), "Ended"], [replayRun(), "Replay"]])("R1-WEBSITE-2: the rule's own page says the same (%#)", async (run, word) => {
  await mount(<Rule />, { ctx: ctxFor(run) }); await settle(30);
  expect(document.querySelector(".lc-words .lc-sub")?.textContent).toBe(word);
  expect(page().includes("On paper so far")).toBe(word === "Running on paper");
});
it("a rule at its own end line has ended, and its record is not \"so far\", while the run goes on", async () => {
  const run = paperRun(), o = ctxFor(run).overview!;
  const ended = { ...o, heartbeat: [{ process: "engine", ts: new Date().toISOString(), detail: { multi_day: { book: "ended", rules: {}, book_line: { run_id: run.id, equity: 7300, peak: 10_000, drawdown_pct: 27, end_pct: 27, ended: true } } } }] } as unknown as typeof o;
  await mount(<Rule />, { ctx: ctxFor(run, { overview: ended }) }); await settle(30);
  expect(document.querySelector(".lc-words .lc-sub")?.textContent).toBe("Ended");
  expect(page()).toContain("On paper"); expect(page()).not.toContain("On paper so far");
});

it("R4-APP-5: an own rule whose run has ended is not running; the list never says that it was not started", async () => {
  db.list = [steady]; db.runProfile = rp("Steady growers");
  await mount(<Rules />, { ctx: ctxFor(paperRun({ status: "ended" })) }); await settle(30);
  expect(card()).toMatch(/^EndedSteady growers/); expect(page()).toContain("Not running · version 2"); expect(page()).not.toMatch(/not started/i);
});
