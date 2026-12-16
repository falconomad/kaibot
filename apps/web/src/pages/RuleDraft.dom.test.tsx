// @vitest-environment jsdom
// R9 "Describe an idea" (#1457, decision 25 point 7): the drafter fills R4 as a draft with "suggested" tags, or says
// one sentence; it adds no Run button and no figure; a drafted rule cannot be frozen until its test plan says the
// drafter was used; while the drafter is not in the database the sheet says so and nothing changes.
import { act } from "react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { mount, reducedMotionOn, unmount } from "../a11y/dom";
import { ctxFor, paperRun } from "./testkit";
import { Rules } from "./Rules";
import { RuleScreen } from "./RuleResult";

const db = vi.hoisted(() => ({
  drafter: "draft" as "draft" | "refused" | "missing" | "stop", link: true, asks: [] as string[], links: [] as unknown[], saves: [] as unknown[],
  rules: [] as Record<string, unknown>[],
}));
vi.mock("../lib/api", async () => {
  const kit = await import("./testkit-api");
  return { ...kit, api: { tickerLists: async () => ({ max_tickers: 40, max_lists: 20, min_only: 5, lists: [] }) } };
});
vi.mock("../lib/rulesRpc", () => {
  const card = { name: "Steady risers", universe: { kind: "sp500" }, signals: ["trend_90"], holds: { top: 20, keep_until_rank: 40 },
    cadence: { every: "month" }, filter: "index_trend", why: "Steady risers keep rising." };
  return { rulesRpc: {
    rules: async () => ({ budget: { limit: 3, used: 0, left: 3, resets_on: "2027-01-01" }, rules: db.rules, lists: [] }),
    rule: async (id: string) => ({ rule: db.rules.find((r) => r.id === id) ?? null, plan_text: "# Plan", result: null }),
    saveRule: async (id: string | null, rule: Record<string, unknown>) => {
      db.saves.push({ id, rule });
      const r = { id: id ?? "9", name: rule.name, fields: rule, state: "draft", plan_sha256: "b".repeat(64), can_freeze: !!rule.why, plan_text: "# Plan" };
      db.rules = [...db.rules.filter((x) => x.id !== r.id), r];
      return r;
    },
    freezeRule: async () => null,
    draftRule: async (text: string) => {
      db.asks.push(text);
      if (db.drafter === "missing") return null;
      if (db.drafter === "refused") return { draft: null, suggested: [], refused: "That needs something kaibo does not have: options prices", logged_id: 2 };
      if (db.drafter === "stop") return { draft: { ...card, stop: 0.08 }, suggested: ["stop"], refused: null, logged_id: 3 };
      return { draft: card, suggested: Object.keys(card), refused: null, logged_id: 7 };
    },
    linkDraft: async (id: string, logged: string) => {
      db.links.push({ id, logged });
      if (!db.link) return null;
      const r = { ...db.rules.find((x) => x.id === id)!, plan_sha256: "c".repeat(64), plan_text: "# Plan\nDrafted by the rule drafter" };
      db.rules = db.rules.map((x) => (x.id === id ? r : x));
      return { rule: r, plan_text: r.plan_text };
    },
  } };
});

const ctx = ctxFor(paperRun({ level: "balanced" }));
const page = () => (document.body.textContent ?? "").replace(/\s+/g, " ");
const button = (name: string | RegExp) => [...document.querySelectorAll("button")].find((b) => (typeof name === "string" ? b.textContent === name : name.test(b.textContent ?? "")));
const settle = (ms = 0) => act(async () => { await new Promise((r) => setTimeout(r, ms)); });
const type = async (el: HTMLTextAreaElement, v: string) => act(async () => {
  Object.getOwnPropertyDescriptor(Object.getPrototypeOf(el), "value")!.set!.call(el, v);
  el.dispatchEvent(new Event("input", { bubbles: true }));
});
const draftRow = { id: "5", name: "Mine", state: "draft", plan_sha256: "a".repeat(64), can_freeze: true, blocked_by: [],
  fields: { universe: { kind: "sp500" }, signals: ["calm"], holds: { top: 30, keep_until_rank: 54 }, cadence: { every: "week", day: "tue" }, filter: "none", why: "Calm." } };

async function describeIdea(words: string) {
  await act(async () => { button(/Describe an idea/)!.click(); });
  // the sheet is its own chunk: wait for it to load (the first time takes longer on a cold runner)
  for (let i = 0; i < 100 && !document.querySelector("#idea-text"); i++) await settle(20);
  await type(document.querySelector<HTMLTextAreaElement>("#idea-text")!, words);
  await act(async () => { button("Draft the rule")!.click(); });
  await settle(); await settle();
}

beforeEach(() => { db.drafter = "draft"; db.link = true; db.asks = []; db.links = []; db.saves = []; db.rules = [draftRow]; reducedMotionOn(); localStorage.clear(); });
afterEach(async () => { await unmount(); });

describe("R9 Describe an idea", () => {
  it("R3 has the entry next to New rule", async () => {
    await mount(<Rules />, { ctx, path: "/rule/rules", route: "/rule/rules" });
    await settle();
    expect(button("Describe an idea")).toBeDefined();
  });

  it("fills R4 as a draft with suggested tags, adds no Run button and no figure, and links the plan before freezing", async () => {
    await mount(<RuleScreen />, { ctx, path: "/rule/rules/5", route: "/rule/rules/:id" });
    await settle(); await settle();
    await describeIdea("Steady risers in the S&P 500, monthly, out when the market is weak");
    expect(db.asks).toEqual(["Steady risers in the S&P 500, monthly, out when the market is weak"]);
    expect(page()).toContain("Drafted from your words: “Steady risers in the S&P 500, monthly, out when the market is weak”");
    expect(document.querySelectorAll(".rules-suggested").length).toBe(7);
    expect(button(/run/i)).toBeUndefined();
    expect(page()).not.toMatch(/a year|trades a month|estimated|expected return/i);
    expect((document.querySelector<HTMLTextAreaElement>("#rule-why"))!.value).toBe("Steady risers keep rising.");
    // saves by itself, then writes the drafter's use into the test plan (new plan hash)
    await settle(1000); await settle();
    expect(db.saves).toHaveLength(1);
    expect(db.links).toEqual([{ id: "5", logged: "7" }]);
    expect(button("Freeze and test…")!.disabled).toBe(false);
    // changing a field takes its tag away
    await act(async () => { document.querySelector<HTMLButtonElement>(`button[aria-label="Fewer: Buys from the top"]`)!.click(); });
    expect(document.querySelectorAll(".rules-suggested").length).toBe(6);
  });

  it("a drafted rule does not freeze while the server cannot record that the drafter was used", async () => {
    db.link = false;
    await mount(<RuleScreen />, { ctx, path: "/rule/rules/5", route: "/rule/rules/:id" });
    await settle(); await settle();
    await describeIdea("steady risers");
    await settle(1000); await settle();
    expect(button("Freeze and test…")!.disabled).toBe(true);
    expect(page()).toContain("The written test plan must say the drafter was used");
  });

  it("the drafter's refusal is one sentence and changes nothing", async () => {
    db.drafter = "refused";
    await mount(<RuleScreen />, { ctx, path: "/rule/rules/5", route: "/rule/rules/:id" });
    await settle(); await settle();
    await describeIdea("sell puts when volatility is high");
    expect(page()).toContain("That needs something kaibo does not have: options prices.");
    expect(document.querySelectorAll(".rules-suggested").length).toBe(0);
    expect(db.saves).toHaveLength(0);
  });

  it("an answer with a stop (not a field of the card) fills nothing", async () => {
    db.drafter = "stop";
    await mount(<RuleScreen />, { ctx, path: "/rule/rules/5", route: "/rule/rules/:id" });
    await settle(); await settle();
    await describeIdea("steady risers with an 8% stop");
    expect(page()).toContain("did not fit the rule card, so nothing was filled");
    expect(document.querySelectorAll(".rules-suggested").length).toBe(0);
    await settle(1000);
    expect(db.saves).toHaveLength(0);
  });

  it("while the drafter is not in the database: said so, nothing changes", async () => {
    db.drafter = "missing";
    await mount(<RuleScreen />, { ctx, path: "/rule/rules/5", route: "/rule/rules/:id" });
    await settle(); await settle();
    await describeIdea("steady risers");
    expect(page()).toContain("The drafter is not switched on yet.");
    expect(db.saves).toHaveLength(0);
  });
});
