// @vitest-environment jsdom
// R9 "Describe an idea" (#1457, decision 25 point 7): the drafter fills R4 as a draft with "suggested" tags, or says
// one sentence; it adds no Run button and no figure; a drafted rule cannot be frozen until its test plan says the
// drafter was used; while the drafter is not deployed the sheet says so and nothing changes.
import { act } from "react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { mount, reducedMotionOn, unmount } from "../a11y/dom";
import { ctxFor, paperRun } from "./testkit";
import { Rules } from "./Rules";
import { RuleScreen } from "./RuleScreen";

const db = vi.hoisted(() => ({
  drafter: "draft" as "draft" | "refused" | "missing" | "stop" | "capped" | "down", link: true, asks: [] as string[], links: [] as unknown[], saves: [] as unknown[],
  rules: [] as Record<string, unknown>[],
}));
// the drafter is the Edge Function rule-draft (PR #1505): supabase.functions.invoke is mocked, rulesRpc.draftRule is real
const card = { name: "Steady risers", universe: { kind: "sp500" }, signals: ["trend_90"], holds: { top: 20, keep_until_rank: 40 },
  cadence: { every: "month" }, filter: "index_trend", why: "Steady risers keep rising." };
const httpError = (status: number, body: unknown) =>
  Object.assign(new Error("Edge Function returned a non-2xx status code"), { name: "FunctionsHttpError", context: new Response(JSON.stringify(body), { status }) });
const invoke = async (fn: string, opts: { body: { text: string } }) => {
  if (fn !== "rule-draft") throw new Error(`unexpected function ${fn}`);
  db.asks.push(opts.body.text);
  if (db.drafter === "missing") return { data: null, error: httpError(404, { code: "NOT_FOUND", message: "Requested function was not found" }) };
  if (db.drafter === "capped") return { data: null, error: httpError(429, { code: "KB429", message: "the drafter's 20 drafts for today are used", hint: "again tomorrow (New York time)" }) };
  if (db.drafter === "down") return { data: null, error: httpError(502, { code: "KB503", message: "the drafter could not answer just now", logged_id: 9 }) };
  if (db.drafter === "refused") return { data: { draft: null, suggested: [], refused: "That needs something kaibo does not have: options prices", logged_id: 2 }, error: null };
  if (db.drafter === "stop") return { data: { draft: { ...card, stop: 0.08 }, suggested: ["stop"], refused: null, logged_id: 3 }, error: null };
  return { data: { draft: card, suggested: Object.keys(card), refused: null, logged_id: 7 }, error: null };
};
vi.mock("../lib/api", async () => {
  const kit = await import("./testkit-api");
  return { ...kit, supa: { ...kit.supa, functions: { invoke: (fn: string, o: { body: { text: string } }) => invoke(fn, o) } },
    optionalRpc: async () => { throw new Error("no RPC in this test"); },
    api: { tickerLists: async () => ({ max_tickers: 40, max_lists: 20, min_only: 5, lists: [] }) } };
});
vi.mock("../lib/rulesRpc", async (importOriginal) => {
  const real = (await importOriginal<typeof import("../lib/rulesRpc")>()).rulesRpc;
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
    draftRule: real.draftRule,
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
    expect(button(/^Describe an idea/)).toBeDefined();
    // as drawn (Product, 22 Dec): New rule first, then Describe an idea
    const t = document.body.textContent!;
    expect(t.indexOf("+New rule")).toBeGreaterThan(-1);
    expect(t.indexOf("+New rule")).toBeLessThan(t.indexOf("Describe an idea"));
  });

  it("fills R4 as a draft with suggested tags, adds no Run button and no figure, and links the plan before freezing", async () => {
    await mount(<RuleScreen />, { ctx, path: "/rule/rules/5", route: "/rule/rules/:id" });
    await settle(); await settle();
    await describeIdea("Steady risers in the S&P 500, monthly, out when the market is weak");
    expect(db.asks).toEqual(["Steady risers in the S&P 500, monthly, out when the market is weak"]);
    expect(page()).toContain("Drafted from your words: “Steady risers in the S&P 500, monthly, out when the market is weak”");
    // 7 on the fields and the name, and 5 more on the summary's lines (B7-13: the summary marks what was suggested)
    expect(document.querySelectorAll(".rules-suggested").length).toBe(12);
    expect(button(/run/i)).toBeUndefined();
    expect(page()).not.toMatch(/a year|trades a month|estimated|expected return/i);
    expect((document.querySelector<HTMLTextAreaElement>("#rule-why"))!.value).toBe("Steady risers keep rising.");
    // saves by itself, then writes the drafter's use into the test plan (new plan hash)
    await settle(1000); await settle();
    expect(db.saves).toHaveLength(1);
    expect(db.links).toEqual([{ id: "5", logged: "7" }]);
    expect(button("Lock and test…")!.disabled).toBe(false);
    // changing a field takes its tag away
    await act(async () => { document.querySelector<HTMLButtonElement>(`button[aria-label="Fewer: Buys from the top"]`)!.click(); });
    expect(document.querySelectorAll(".rules-suggested").length).toBe(10);
  });

  it("a drafted rule does not freeze while the server cannot record that the drafter was used", async () => {
    db.link = false;
    await mount(<RuleScreen />, { ctx, path: "/rule/rules/5", route: "/rule/rules/:id" });
    await settle(); await settle();
    await describeIdea("steady risers");
    await settle(1000); await settle();
    expect(button("Lock and test…")!.disabled).toBe(true);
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

  it("while the drafter is capped: its hint, nothing changes", async () => {
    db.drafter = "capped";
    await mount(<RuleScreen />, { ctx, path: "/rule/rules/5", route: "/rule/rules/:id" });
    await settle(); await settle();
    await describeIdea("steady risers");
    expect(page()).toContain("Couldn't draft this: The drafter's 20 drafts for today are used. Try again tomorrow (New York time), or fill in the five fields yourself. Nothing was saved.");
    expect(db.saves).toHaveLength(0);
  });

  it("when the model could not answer: said so, nothing changes", async () => {
    db.drafter = "down";
    await mount(<RuleScreen />, { ctx, path: "/rule/rules/5", route: "/rule/rules/:id" });
    await settle(); await settle();
    await describeIdea("steady risers");
    expect(page()).toContain("Couldn't draft this: the drafter could not answer just now. Nothing was saved.");
    expect(db.saves).toHaveLength(0);
  });

describe("C7-9 (#1617): a short conversation", () => {
  it("example chips fill the box; an answer that is not a draft stays in the sheet with what was asked", async () => {
    db.drafter = "refused";
    await mount(<RuleScreen />, { ctx, path: "/rule/rules/5", route: "/rule/rules/:id" });
    await settle(); await settle();
    await act(async () => { button(/Describe an idea/)!.click(); });
    for (let i = 0; i < 100 && !document.querySelector("#idea-text"); i++) await settle(20);
    const chips = [...document.querySelectorAll<HTMLButtonElement>(".idea-chip")];
    expect(chips.length).toBeGreaterThanOrEqual(4);
    await act(async () => { chips[0].click(); });
    expect(document.querySelector<HTMLTextAreaElement>("#idea-text")!.value).toBe(chips[0].textContent);
    expect(db.asks).toHaveLength(0);  // a chip only fills the box
    await act(async () => { button("Draft the rule")!.click(); });
    await settle(); await settle();
    const turns = [...document.querySelectorAll(".idea-turns li")].map((li) => li.textContent);
    expect(turns).toEqual([`You: ${chips[0].textContent}kaibo: That needs something kaibo does not have: options prices.`]);
    expect(page()).toContain("Try again, or say it another way");
  });

  it("while the drafter is off: said in the sheet, no example to tap, and the fields stay editable", async () => {
    db.drafter = "missing";
    await mount(<RuleScreen />, { ctx, path: "/rule/rules/5", route: "/rule/rules/:id" });
    await settle(); await settle();
    await describeIdea("steady risers");
    expect(page()).toContain("The drafter is not switched on yet. You can fill in the five fields yourself.");
    expect(document.querySelectorAll(".idea-chip")).toHaveLength(0);
    expect(button("Draft the rule")!.disabled).toBe(true);
    await act(async () => { button("Fill in the fields myself")!.click(); });
    await settle(400);
    expect(document.querySelector("#idea-text")).toBeNull();
    expect(button("Lock and test…")).toBeDefined();
  });

  it("after a draft, 'Change something…' sends the card in words and the change; only what it fills changes", async () => {
    await mount(<RuleScreen />, { ctx, path: "/rule/rules/5", route: "/rule/rules/:id" });
    await settle(); await settle();
    await describeIdea("steady risers");
    for (let i = 0; i < 100 && !document.querySelector("#idea-change"); i++) await settle(20);
    const box = document.querySelector<HTMLInputElement>("#idea-change")!;
    await type(box as unknown as HTMLTextAreaElement, "make it weekly on Friday");
    await act(async () => { box.form!.requestSubmit(); });
    await settle(); await settle();
    expect(db.asks).toHaveLength(2);
    expect(db.asks[1]).toMatch(/^The rule now: Each month after its first session, from the S&P 500, hold the 20 stocks with .* Change: make it weekly on Friday$/);
    expect(page()).toContain("Changed. Check the fields marked suggested.");
    expect(page()).toContain("“steady risers · then: make it weekly on Friday”");
  });
});
});
