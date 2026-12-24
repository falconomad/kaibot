// @vitest-environment jsdom
// #1474 (decision 25, owner 14 Dec): R7 Start a paper experiment, mounted in jsdom against a stand-in for
// kb_rule_result and kb_rule_start_experiment (migration 0083).
// - A rule that has not passed: no form at all when the page is opened by its address, and no start button.
// - A passed rule: the form; starting sends the rule's id as a number, the 4 confirmation weeks and one key that stays
//   the same across a retry.
// - Every refusal of the server is one plain sentence on the page; the raw error never shows.
import { act } from "react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { mount, reducedMotionOn, unmount } from "../a11y/dom";
import { ctxFor, paperRun } from "./testkit";
import { RuleExperiment } from "./RuleExperiment";

type Call = { id: string; endsOn: string; idem: string };
const db = vi.hoisted(() => ({ state: "tested", verdict: "passed" as string | null, calls: [] as Call[], answers: [] as unknown[],
  experiment: null as unknown, may: undefined as boolean | undefined, whyNot: null as string | null }));
vi.mock("../lib/api", async () => ({ ...(await import("./testkit-api")) }));
vi.mock("../lib/rulesRpc", () => ({ rulesRpc: {
  rule: async (id: string) => ({ rule: { id, name: "Calm leaders", state: db.state, fields: { why: "Calm leaders keep leading." },
    test: { state: db.state === "tested" ? "done" : "queued", finished_at: "2027-03-03T21:00:00Z", may_experiment: db.may, why_not_experiment: db.whyNot },
    experiment: db.experiment },
    result: db.verdict ? { verdict: db.verdict } : null }),
  startRuleExperiment: async (id: string, endsOn: string, idem: string) => {
    db.calls.push({ id, endsOn, idem });
    const a = db.answers.shift();
    if (a instanceof Error) throw a;
    return a ?? { experiment: { id: 1, rule_id: Number(id), state: "requested", paper_only: true }, rule: { id, state: "tested" } };
  },
} }));

const ctx = ctxFor(paperRun({ level: "balanced" }));
const page = () => (document.body.textContent ?? "").replace(/\s+/g, " ");
const startBtn = () => [...document.querySelectorAll("button")].find((b) => /^(Request it|Requesting)/.test(b.textContent ?? ""));
const settle = (ms = 0) => act(async () => { await new Promise((r) => setTimeout(r, ms)); });
const err = (code: string, message: string, hint?: string) => Object.assign(new Error(message), { code, hint });
const open = async () => { await mount(<RuleExperiment />, { ctx, path: "/rule/rules/7/experiment", route: "/rule/rules/:id/experiment" }); await settle(); };
const tickAndStart = async () => {
  const box = document.querySelector<HTMLInputElement>('input[type="checkbox"]')!;
  if (!box.checked) await act(async () => { box.click(); });
  await act(async () => { startBtn()!.click(); });
  await settle();
};

beforeEach(() => { db.experiment = null; db.may = undefined; db.whyNot = null; db.state = "tested"; db.verdict = "passed"; db.calls = []; db.answers = []; reducedMotionOn(); });
afterEach(async () => { await unmount(); });

describe("R7 for a rule that has not passed", () => {
  it.each([
    ["did_not_pass", "tested", "did_not_pass"],
    ["queued", "frozen", null],
    ["draft", "draft", null],
    ["retired", "retired", null],
  ])("%s: no form and no start button when opened by its address", async (_name, state, verdict) => {
    db.state = state; db.verdict = verdict;
    await open();
    expect(page()).toContain("Only a rule that passed its own test can run as a paper experiment.");
    expect(document.querySelector("form, input, .rules-form")).toBeNull();
    expect(startBtn()).toBeUndefined();
    expect(db.calls).toHaveLength(0);
  });
});

describe("R7 for a passed rule", () => {
  it("shows the form and starts with the rule's id, the end date and one key", async () => {
    await open();
    expect(document.querySelector(".rules-form")).not.toBeNull();
    await tickAndStart();
    expect(db.calls).toHaveLength(1);
    expect(db.calls[0].id).toBe("7");
    expect(db.calls[0].endsOn).toMatch(/^\d{4}-\d{2}-\d{2}$/);
    expect(db.calls[0].idem).toMatch(/^[A-Za-z0-9_-]{8,64}$/);
    // #1582: nothing runs an experiment yet; the page never says "Started"
    expect(page()).toContain("Requested. Nothing runs it yet");
    expect(page()).toContain("Paper experiments are not switched on yet.");
    expect(page()).not.toContain("Started.");
  });
  it("a lost answer: it may have arrived, and the rule is read again; the request that did arrive is shown", async () => {
    db.answers = [new Error("Failed to fetch")];
    await open();
    db.experiment = { id: 1, rule_id: 7, state: "requested", ends_on: "2027-04-05", confirm_first: 4, requested_at: "2026-12-17T20:00:00Z", runs_on_paper: false };
    await tickAndStart(); await settle(20);
    expect(page()).toContain("Paper experiment requested");
    expect(page()).not.toContain("Nothing was started");
  });
  it("a retry after a lost answer sends the same key", async () => {
    db.answers = [new Error("Failed to fetch")];
    await open();
    await tickAndStart();
    expect(page()).toContain("No answer came, and it may have arrived: check what is shown here before you try again.");
    await tickAndStart();
    expect(db.calls).toHaveLength(2);
    expect(db.calls[1].idem).toBe(db.calls[0].idem);
  });
  it.each([
    [err("KB412", "only a rule that passed … (this rule: did_not_pass)", "did_not_pass"), "This rule didn't pass its test, so it can't run as a paper experiment."],
    [err("KB412", "only a rule that passed … (this rule: retired)", "retired"), "This rule is retired, so it can't run as a paper experiment."],
    [err("KB412", "only a rule that passed … (this rule: testing)", "testing"), "This rule's test is still running, so it can't run as a paper experiment yet."],
    [err("55000", "this rule already has a paper experiment"), "This rule already has a paper experiment."],
    [err("P0002", "no such rule"), "This rule isn't saved under your account, so nothing was started."],
    [err("22023", "p_ends_on: a date after today and at most a year ahead"), "Choose an end date after today and at most a year ahead."],
    [err("42501", "not authorised"), "Only the owner can start a paper experiment. Sign in again and retry."],
  ])("a refusal (%s) is one sentence, never the raw error", async (e, sentence) => {
    db.answers = [e];
    await open();
    await tickAndStart();
    const alert = document.querySelector('[role="alert"]');
    expect(alert?.textContent).toBe(sentence);
    expect(page()).not.toContain(e.message);
    expect(page()).not.toMatch(/KB412|55000|P0002|22023|42501|Error/);
  });
});

describe("#1582 (0087): the request as it is", () => {
  it("a rule with a request shows it, with the way to the rule's page, and no second form", async () => {
    db.experiment = { id: 1, rule_id: 7, state: "requested", ends_on: "2027-04-05", confirm_first: 4, requested_at: "2026-12-17T20:00:00Z", runs_on_paper: false };
    await open();
    expect(page()).toContain("Paper experiment requested · nothing runs it yet. See or cancel the request on the rule's page");
    expect(startBtn()).toBeUndefined();
  });
  it("a passed rule on a hand-picked list gets the server's reason, no form", async () => {
    db.may = false; db.whyNot = "hand_picked";
    await open();
    expect(page()).toContain("A rule on a hand-picked list is exploratory only: it cannot run as a paper experiment.");
    expect(startBtn()).toBeUndefined();
  });
});
