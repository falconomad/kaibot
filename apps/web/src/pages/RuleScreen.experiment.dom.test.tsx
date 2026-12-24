// @vitest-environment jsdom
// #1582 (W6-20) and #1702: the result page says a paper-experiment request is only a request (nothing runs it yet),
// shows it, and lets the owner cancel it; a hand-picked list is labelled exploratory only, with the reasons it cannot pass.
import { act } from "react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { mount, reducedMotionOn, unmount } from "../a11y/dom";
import { ctxFor, paperRun } from "./testkit";
import { RuleScreen } from "./RuleScreen";

const db = vi.hoisted(() => ({ experiment: null as Record<string, unknown> | null, cancels: [] as string[], list: false, retire: null as unknown, state: "tested", reads: 0 }));
vi.mock("../lib/api", async () => ({ ...(await import("./testkit-api")) }));
vi.mock("../lib/rulesRpc", () => ({ rulesRpc: {
  retireRule: async () => { throw db.retire; },
  rule: async (id: string) => (db.reads++, { rule: { id, name: "Calm leaders", state: db.state,
    fields: { universe: db.list ? { kind: "list", list_id: 3, list_name: "AI" } : { kind: "sp500" }, signals: ["calm"], holds: { top: 20, keep_until_rank: 40 },
      cadence: { every: "month" }, filter: "none", why: "Calm leaders keep leading." },
    test: { state: "done", verdict: db.list ? "did_not_pass" : "passed", exploratory_only: db.list, may_experiment: !db.list && !db.experiment },
    experiment: db.experiment },
  result: { verdict: db.list ? "did_not_pass" : "passed", exploratory_only: db.list,
    cannot_pass_because: db.list ? ["The list was picked by hand today, with hindsight."] : [] } }),
  cancelRuleExperiment: async (id: string) => {
    db.cancels.push(id);
    db.experiment = { ...db.experiment, state: "stopped" };
    return { experiment: db.experiment };
  },
} }));

const ctx = ctxFor(paperRun({ level: "balanced" }));
const page = () => (document.body.textContent ?? "").replace(/\s+/g, " ");
const button = (t: string) => [...document.querySelectorAll("button")].find((b) => b.textContent === t);
const settle = (ms = 0) => act(async () => { await new Promise((r) => setTimeout(r, ms)); });
const open = async () => { await mount(<RuleScreen />, { ctx, path: "/rule/rules/3", route: "/rule/rules/:id" }); await settle(); await settle(); };

beforeEach(() => { db.experiment = null; db.cancels = []; db.list = false; db.reads = 0; reducedMotionOn(); });
afterEach(async () => { await unmount(); });

describe("#1582: the experiment request", () => {
  it("says it is requested and nothing runs it, shows it, and cancels it after a second tap", async () => {
    db.experiment = { id: 1, rule_id: 3, state: "requested", ends_on: "2027-04-05", confirm_first: 4, requested_at: "2026-12-17T20:00:00Z", runs_on_paper: false };
    await open();
    expect(page()).toContain("Paper experiment requested: nothing runs it yet");
    expect(page()).toContain("nothing in kaibo runs a paper experiment yet");
    expect(page()).toContain("the first 4 weekly order lists");
    expect(page()).not.toContain("Run as a paper experiment…");
    await act(async () => { button("Cancel the request…")!.click(); });
    expect(db.cancels).toHaveLength(0);
    await act(async () => { button("Cancel the request")!.click(); });
    await settle(); await settle();
    expect(db.cancels).toEqual(["3"]);
    expect(page()).toContain("You cancelled the request. Nothing ran.");
  });
  it("a passed rule with no request still offers the start", async () => {
    await open();
    expect(page()).toContain("Run as a paper experiment…");
  });
});

describe("Retire", () => {
  const retire = async (e: unknown) => {
    db.retire = e; await open();
    await act(async () => { [...document.querySelectorAll<HTMLElement>("button")].find((b) => /^Retire…/.test(b.textContent ?? ""))!.click(); });
    await act(async () => { button("Retire the rule")!.click(); }); await settle(); await settle();
  };
  it("a lost answer: it may have arrived, and the rule is read again", async () => {
    await retire(new TypeError("Failed to fetch"));
    expect(page()).toContain("No answer came, and it may have arrived: check what is shown here before you try again.");
    expect(page()).not.toMatch(/Not done|Failed to fetch/);
    expect(db.reads).toBe(2);
  });
  it("a refusal says so, without \"Error:\"", async () => {
    await retire(Object.assign(new Error("a retired rule stays retired"), { code: "55000" }));
    expect(page()).toContain("Not done: a retired rule stays retired.");
  });
});

describe("#1702: exploratory only", () => {
  it("labels a hand-picked list and lists why it cannot pass", async () => {
    db.list = true;
    await open();
    expect(page()).toMatch(/Exploratory only ?A rule on a hand-picked list cannot pass/);
    expect(page()).toContain("Why it cannot pass");
    expect(page()).toContain("The list was picked by hand today, with hindsight.");
    expect(page()).not.toContain("Run as a paper experiment…");
  });
});
