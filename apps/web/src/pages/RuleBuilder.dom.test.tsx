// @vitest-environment jsdom
// Decision 25 (#1341): R3 Rules, R4 New rule and R5 Freeze and test, mounted in jsdom against a store of kb_rule*
// answers, and with the storage missing (main today).
// - R3: the live rule first, the budget always visible, groups in order; without the storage: said so, no count.
// - R4: five fields, no Run button and no number about the future; a draft saves by itself (device when no storage).
// - R5: two ticks before "Lock and run the test"; freezing sends one key; the budget line names 1 of 3.
import { act } from "react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { useLocation, useNavigate } from "react-router-dom";
import { mount, reducedMotionOn, unmount } from "../a11y/dom";
import { ctxFor, paperRun } from "./testkit";
import { Rules } from "./Rules";
import { RuleScreen } from "./RuleScreen";
import { RuleBuilder } from "./RuleBuilder";
import { TEMPLATES } from "../lib/ruleTemplates";

const db = vi.hoisted(() => ({ missing: false, saves: [] as unknown[], freezes: [] as unknown[], rules: [] as Record<string, unknown>[],
  lists: [] as { name: string; symbols: string[]; updated_at: string }[], preview: null as unknown, previews: [] as unknown[], hold: null as Promise<void> | null }));
// The builder's functions live in lib/rulesRpc.ts (out of the first load); the rest of the API is the testkit's.
vi.mock("../lib/api", async () => {
  const kit = await import("./testkit-api");
  return { ...kit, api: { tickerLists: async () => ({ max_tickers: 40, max_lists: 20, min_only: 5, lists: db.lists }),
    checkTicker: async (symbol: string) => ({ symbol, status: "accepted", reason: null }) } };
});
vi.mock("../lib/rulesRpc", () => {
  const budget = () => ({ limit: 3, used: 1, left: 2, resets_on: "2027-01-01" });
  return { rulesRpc: {
    rules: async () => (db.missing ? null : { budget: budget(), ideas_tested: 4, rules: db.rules }),
    rule: async (id: string) => (db.missing ? null : { rule: db.rules.find((r) => r.id === id) ?? null, plan_text: "# Plan", result: null }),
    saveRule: async (id: string | null, rule: Record<string, unknown>) => {
      db.saves.push({ id, rule });
      if (db.hold) await db.hold;
      if (db.missing) return null;
      const r = { id: id ?? "9", name: rule.name, fields: rule, state: "draft", plan_sha256: "b".repeat(64), can_freeze: !!rule.why, plan_text: "# Plan" };
      db.rules = [...db.rules.filter((x) => x.id !== r.id), r];
      return r;
    },
    preview: async (rule: unknown) => { db.previews.push(rule); return db.preview; },
    retireRule: async (id: string) => {
      db.rules = db.rules.map((x) => (x.id === id ? { ...x, state: "retired" } : x));
      return db.rules.find((x) => x.id === id);
    },
    freezeRule: async (id: string, sha: string) => {
      db.freezes.push({ id, sha });
      const r = { ...db.rules.find((x) => x.id === id)!, state: "frozen", test: { state: "queued", idea_no: 5 } };
      db.rules = db.rules.map((x) => (x.id === id ? r : x));
      return { rule: r, budget: { limit: 3, used: 2, left: 1 } };
    },
  } };
});

const ctx = ctxFor(paperRun({ level: "balanced" }));
const page = () => (document.body.textContent ?? "").replace(/\s+/g, " ");
const button = (name: string | RegExp) => [...document.querySelectorAll("button")].find((b) => (typeof name === "string" ? b.textContent === name : name.test(b.textContent ?? "")));
const settle = (ms = 0) => act(async () => { await new Promise((r) => setTimeout(r, ms)); });
const draft = { id: "5", name: "Low-volatility leaders", state: "draft", plan_sha256: "a".repeat(64), can_freeze: true, blocked_by: [],
  fields: { universe: { kind: "sp500" }, signals: ["calm"], holds: { top: 30, keep_until_rank: 54 }, cadence: { every: "week", day: "tue" }, filter: "none",
    why: "Calm leaders keep leading." } };

beforeEach(() => { db.hold = null; db.preview = null; db.previews = []; db.lists = []; db.missing = false; db.saves = []; db.freezes = []; db.rules = [draft, { ...draft, id: "2", name: "Quality dip", state: "frozen", test: { state: "queued", idea_no: 4 } }]; reducedMotionOn(); localStorage.clear(); });
afterEach(async () => { await unmount(); });

describe("R3 Rules", () => {
  it("shows the live rule first, the budget and the groups", async () => {
    await mount(<Rules />, { ctx, path: "/rule/rules", route: "/rule/rules" });
    await settle();
    const t = page();
    expect(t).toContain("2 of 3 tests left");
    expect(document.querySelectorAll(".rv-dots i.on")).toHaveLength(2);
    expect(t.indexOf("Trend momentum")).toBeLessThan(t.indexOf("Quality dip"));
    expect(t.indexOf("Quality dip")).toBeLessThan(t.indexOf("Drafts"));
    expect(t).toContain("Not locked yet · free until tested");
    expect(document.querySelector('button[aria-label="Why tests are limited"]')).not.toBeNull();
  });
  it("without the storage: says so and invents no count", async () => {
    db.missing = true;
    await mount(<Rules />, { ctx, path: "/rule/rules", route: "/rule/rules" });
    await settle();
    expect(page()).toMatch(/Tests left this month ?Not available yet/);
    expect(document.querySelector(".rv-dots")).toBeNull();
    expect(page()).toContain("Rule storage is not ready yet");
  });
});

describe("C7-4 (#1613): the road in each row and on a first visit", () => {
  it("each library row says where its rule stands, in words", async () => {
    await mount(<Rules />, { ctx, path: "/rule/rules", route: "/rule/rules" });
    await settle();
    const row = (id: string) => document.querySelector(`a[href="/rule/rules/${id}"]`)!.textContent;
    expect(row("5")).toMatch(/^Low-volatility leaders ?Not locked yet · free until tested$/);
    expect(row("2")).toMatch(/^Quality dip ?Waiting for its test/);
  });
  it("shows the way in three marks on the first visit only, in full in its sheet, until Got it", async () => {
    await mount(<Rules />, { ctx, path: "/rule/rules", route: "/rule/rules" });
    await settle();
    expect(document.querySelectorAll(".pm-step")).toHaveLength(3);
    await act(async () => { document.querySelector<HTMLButtonElement>("button.pm-card")!.click(); });
    expect(page()).toContain("That uses 1 of 3 tests a month");
    await act(async () => { button("Got it")!.click(); });
    expect(document.querySelector(".pm-card")).toBeNull();
    await unmount();
    await mount(<Rules />, { ctx, path: "/rule/rules", route: "/rule/rules" });
    await settle();
    expect(document.querySelector(".pm-card")).toBeNull();
  });
});

describe("C7-11, C7-12 (#1676): a draft's menu; the budget's new count", () => {
  it("says when the count starts again", async () => {
    await mount(<Rules />, { ctx, path: "/rule/rules", route: "/rule/rules" });
    await settle();
    expect(page()).toMatch(/2 of 3 tests left ?New count on Fri 1 Jan( 2027)?/);
  });
  it("duplicates a draft into a new draft, and deletes one after a confirm (it leaves the list)", async () => {
    await mount(<Rules />, { ctx, path: "/rule/rules", route: "/rule/rules" });
    await settle();
    expect(button("…")?.getAttribute("aria-label")).toBe("More for “Low-volatility leaders”");
    expect([...document.querySelectorAll("button")].filter((b) => b.textContent === "…")).toHaveLength(1); // drafts only
    await act(async () => { button("…")!.click(); });
    await act(async () => { button("Duplicate as a new draft")!.click(); });
    await settle(); await settle();
    expect(db.saves.at(-1)).toMatchObject({ id: null, rule: { name: "Low-volatility leaders (copy)", why: "Calm leaders keep leading." } });
    await unmount();
    db.rules = [draft];
    await mount(<Rules />, { ctx, path: "/rule/rules", route: "/rule/rules" });
    await settle();
    await act(async () => { button("…")!.click(); });
    await act(async () => { button("Delete draft…")!.click(); });
    expect(page()).toContain("It was never tested, so no test is given back or used.");
    await act(async () => { button("Delete the draft")!.click(); });
    await settle(); await settle();
    expect(db.rules[0].state).toBe("retired");
    expect(page()).not.toContain("Low-volatility leaders");
  });
});

describe("R4 New rule and R5 Freeze and test", () => {
  it("has no Run button and no number about the future", async () => {
    await mount(<RuleScreen />, { ctx, path: "/rule/rules/new", route: "/rule/rules/:id" });
    await settle();
    expect(button(/run/i)).toBeUndefined();
    expect(page()).not.toMatch(/a year|trades a month|estimated|expected return/i);
    for (const h of ["Picks from", "Looks for", "Holds", "Decides", "Stays out when", "Why should this work?", "Your rule in words", "kaibo sets these"]) expect(page()).toContain(h);
    expect(button("Lock and test…")?.disabled).toBe(true);
    expect(page()).toContain("Choose what the rule looks for first.");
  });
  it("a draft saves by itself; on the device while the storage is missing", async () => {
    db.missing = true;
    await mount(<RuleScreen />, { ctx, path: "/rule/rules/new", route: "/rule/rules/:id" });
    await settle();
    await act(async () => { button(/Strongest 12-month trend/)!.click(); });
    await settle(1000);
    expect(db.saves).toHaveLength(1);
    expect(page()).toMatch(/Draft saved on this device at \d\d:\d\d\. Rule storage is not ready yet\./);
    expect(JSON.parse(localStorage.getItem("kb.rules.drafts.v1")!)[0].fields.signals).toEqual(["mom_12_1"]);
  });
  it("freezes only after both ticks, with one key, and opens the queued result", async () => {
    await mount(<RuleScreen />, { ctx, path: "/rule/rules/5", route: "/rule/rules/:id" });
    await settle(); await settle();
    const go = button("Lock and test…")!;
    expect(go.disabled).toBe(false);
    await act(async () => { go.click(); });
    await settle();
    expect(page()).toContain("This uses 1 of my 3 tests this month (2 left). It is your idea number 5");
    expect(page()).toContain("The written test plan, as it will be locked");
    const confirm = button("Lock without holding")!;
    expect(confirm.disabled).toBe(true);
    const ticks = [...document.querySelectorAll<HTMLInputElement>(".rules-ticks input")];
    await act(async () => { ticks[0].click(); });
    expect(button("Lock without holding")!.disabled).toBe(true);
    await act(async () => { ticks[1].click(); });
    await act(async () => { button("Lock without holding")!.click(); });
    await settle(); await settle();
    expect(db.freezes).toEqual([{ id: "5", sha: "a".repeat(64) }]);
    // #1943: sealed first, with what is left of the month; the rule's own page after "Follow its test"
    expect(page()).toContain("Locked. Its test is next.");
    expect(document.activeElement?.className).toBe("lk-done"); // the message, not a button: a held key presses nothing
    await act(async () => { button("Follow its test")!.click(); });
    await settle(); await settle();
    expect(document.querySelector("[role=dialog]")).toBeNull();
  });
  it("#1943: a hold of 0.9 s locks once; letting go early, or no ticks, locks nothing; Space works as the finger does", async () => {
    await mount(<RuleScreen />, { ctx, path: "/rule/rules/5", route: "/rule/rules/:id" });
    await settle(); await settle();
    await act(async () => { button("Lock and test…")!.click(); });
    await settle();
    const ring = () => document.querySelector<HTMLButtonElement>('button[aria-label="Hold to lock and run the test"]')!;
    const press = (type: string) => act(async () => { ring().dispatchEvent(new MouseEvent(type, { bubbles: true, button: 0 })); });
    const key = (type: string, repeat = false) => act(async () => { ring().dispatchEvent(new KeyboardEvent(type, { key: " ", bubbles: true, cancelable: true, repeat })); });
    expect(ring().disabled).toBe(true);
    for (const t of document.querySelectorAll<HTMLInputElement>(".rules-ticks input")) await act(async () => { t.click(); });
    await press("pointerdown"); await settle(300); await press("pointerup"); await settle(900);
    expect(db.freezes).toHaveLength(0);
    await act(async () => { ring().click(); }); await settle(50); // a plain tap on the ring is not a hold
    expect(db.freezes).toHaveLength(0);
    await key("keydown"); await key("keydown", true); await settle(1000);
    await settle(); await settle();
    expect(db.freezes).toHaveLength(1);
    expect(page()).toContain("Locked. Its test is next.");
  });
});

describe("X7-1 (#1671): the why and the name are one plain line", () => {
  const type = async (el: HTMLInputElement | HTMLTextAreaElement, v: string) => {
    const set = Object.getOwnPropertyDescriptor(Object.getPrototypeOf(el), "value")!.set!;
    await act(async () => { set.call(el, v); el.dispatchEvent(new Event("input", { bubbles: true })); });
  };
  it("says << >> before a test is spent and does not send it; a pasted line break becomes a space", async () => {
    await mount(<RuleScreen />, { ctx, path: "/rule/rules/5", route: "/rule/rules/:id" });
    await settle(); await settle();
    const why = document.querySelector<HTMLTextAreaElement>("#rule-why")!;
    await type(why, "Momentum >> value");
    await settle(1000);
    expect(db.saves).toHaveLength(0);
    expect(button("Lock and test…")!.disabled).toBe(true);
    expect(page()).toContain("“Why should this work?” must be without << or >>.");
    expect(page()).toContain("Not saved: “Why should this work?” must be without << or >>.");
    await type(document.querySelector<HTMLTextAreaElement>("#rule-why")!, "Leaders keep leading.\n\n## How it is judged");
    expect(document.querySelector<HTMLTextAreaElement>("#rule-why")!.value).toBe("Leaders keep leading. ## How it is judged");
    await settle(1000);
    expect(db.saves).toHaveLength(1);
    expect((db.saves[0] as { rule: { why: string } }).rule.why).toBe("Leaders keep leading. ## How it is judged");
  });
});

describe("B7-3 (#1620): the phone builder", () => {
  const phoneOn = () => {
    window.matchMedia = ((query: string) => ({ matches: /prefers-reduced-motion|max-width: 760px/.test(query), media: query, onchange: null,
      addEventListener() {}, removeEventListener() {}, addListener() {}, removeListener() {}, dispatchEvent: () => false })) as typeof window.matchMedia;
  };
  it("has one header line, six tappable step dots, and Back / Next in the sticky bar with the rule's sentence", async () => {
    phoneOn();
    await mount(<RuleScreen />, { ctx, path: "/rule/rules/5", route: "/rule/rules/:id" });
    await settle(); await settle();
    expect(document.querySelector(".rules-top-title")?.textContent).toBe("Draft rule: Low-volatility leaders");
    expect(document.querySelector("#rule-name")).toBeNull(); // the name moves to the last step
    const dots = [...document.querySelectorAll<HTMLButtonElement>(".rules-dots button")];
    expect(dots.map((d) => d.getAttribute("aria-label"))[1]).toBe("Step 2 of 6: Looks for");
    expect(dots[0].getAttribute("aria-current")).toBe("step");
    const bar = document.querySelector(".rules-stepbar")!;
    expect([...bar.querySelectorAll("button")].map((b) => b.textContent)).toEqual(["Back", "Next: Looks for"]);
  });
  it("C7-3 (#1612): keeps the rule's sentence on every step; each phrase opens its step", async () => {
    phoneOn();
    window.scrollTo = vi.fn() as unknown as typeof window.scrollTo;
    await mount(<RuleScreen />, { ctx, path: "/rule/rules/5", route: "/rule/rules/:id" });
    await settle(); await settle();
    const said = () => document.querySelector(".rules-stepsentence")!;
    const phrase = (t: string) => [...said().querySelectorAll<HTMLElement>(".rules-phrase[role=button]")].find((b) => b.textContent!.startsWith(t))!;
    expect(said().textContent).toBe("Each week after Tuesday's close, from the S&P 500, hold the 30 stocks with the calmest (the smallest daily swings); keep each while it stays in the top 54. No market filter.");
    expect(phrase("from the S&P 500").getAttribute("aria-current")).toBe("step");
    await act(async () => { phrase("the 30 stocks").click(); });
    expect(page()).toContain("Step 3 of 6: Holds");
    await act(async () => { phrase("No market filter").click(); });
    expect(page()).toContain("Step 5 of 6: Stays out when");
    expect(said().textContent).toContain("Each week after Tuesday's close");  // still in view
    await act(async () => { phrase("Each week").click(); });
    expect(page()).toContain("Step 4 of 6: Decides");
    await act(async () => { document.querySelectorAll<HTMLButtonElement>(".rules-dots button")[5].click(); });
    expect(said()).not.toBeNull();
  });
  it("opens each step at its top and lets a dot jump straight to a step", async () => {
    phoneOn();
    const to = vi.fn();
    window.scrollTo = to as unknown as typeof window.scrollTo;
    await mount(<RuleScreen />, { ctx, path: "/rule/rules/5", route: "/rule/rules/:id" });
    await settle(); await settle();
    await act(async () => { button("Next: Looks for")!.click(); });
    expect(to).toHaveBeenCalledTimes(1);
    expect(document.activeElement?.textContent).toBe("Step 2 of 6: Looks for");
    await act(async () => { document.querySelectorAll<HTMLButtonElement>(".rules-dots button")[5].click(); });
    expect(page()).toContain("Step 6 of 6");
    expect(document.querySelector("#rule-name")).not.toBeNull();
    // on the last step the bar holds "Lock and test…"; the card keeps the line that says what blocks it
    expect([...document.querySelector(".rules-stepbar")!.querySelectorAll("button")].map((b) => b.textContent)).toEqual(["Back", "Lock and test…"]);
    expect(document.querySelectorAll("button.rules-cta")).toHaveLength(1);
  });
  it("N7-10 (#1609): the step is in the address; back goes one step back; a reload keeps the place", async () => {
    phoneOn();
    const at = { search: "", back: (() => {}) as () => void };
    function Probe() { const l = useLocation(); const n = useNavigate(); at.search = l.search; at.back = () => n(-1); return null; }
    await mount(<><RuleScreen /><Probe /></>, { ctx, path: "/rule/rules/5", route: "/rule/rules/:id" });
    await settle(); await settle();
    expect(at.search).toBe("");
    await act(async () => { button("Next: Looks for")!.click(); });
    expect(at.search).toBe("?step=2");
    await act(async () => { button("Next: Holds")!.click(); });
    expect(at.search).toBe("?step=3");
    expect(page()).toContain("Step 3 of 6: Holds");
    await act(async () => { at.back(); });
    expect(page()).toContain("Step 2 of 6: Looks for");
    await act(async () => { button("Back")!.click(); });
    expect(at.search).toBe("");
    expect(page()).toContain("Step 1 of 6");
    await unmount();
    await mount(<RuleScreen />, { ctx, path: "/rule/rules/5?step=4", route: "/rule/rules/:id" });
    await settle(); await settle();
    expect(page()).toContain("Step 4 of 6: Decides");
    await unmount();
    await mount(<RuleScreen />, { ctx, path: "/rule/rules/5?step=99", route: "/rule/rules/:id" });
    await settle(); await settle();
    expect(page()).toContain("Step 1 of 6");
  });
});

describe("B7-4 (#1621): the list-size rule, said where the list is chosen", () => {
  it("brings 'Buys from the top' down to a 24-stock list at once and says why; the stepper cannot go above it", async () => {
    const syms = Array.from({ length: 24 }, (_, i) => `S${String.fromCharCode(65 + i)}`);
    db.lists = [{ name: "Big 24", symbols: syms, updated_at: "2026-12-01T00:00:00Z" }];
    db.rules = [{ ...draft, fields: { ...draft.fields, universe: { kind: "list", list_id: 3, list_name: "Big 24" } } }];
    await mount(<RuleScreen />, { ctx, path: "/rule/rules/5", route: "/rule/rules/:id" });
    await settle(); await settle(); await settle();
    expect(page()).toContain("Your list “Big 24” has 24 stocks, so the rule can hold at most 24. “Buys from the top” went from 30 to 24 to fit it.");
    const slider = () => document.querySelector<HTMLInputElement>('input[type="range"][aria-label="Buys from the top"]')!;
    expect([slider().value, slider().min, slider().max, slider().getAttribute("aria-valuetext")]).toEqual(["24", "5", "24", "24 stocks"]);
    expect(page()).toContain("Your list has 24 stocks, so a line at rank 54 never sells one.");  // the server takes it (0073); said, not changed
    expect((document.querySelector('button[aria-label="More: Buys from the top"]') as HTMLButtonElement).disabled).toBe(true);
    await act(async () => { (document.querySelector('button[aria-label="Fewer: Buys from the top"]') as HTMLButtonElement).click(); });
    expect(slider().value).toBe("23");
    // the sell line cannot go above the number it buys, or past the menu's 100
    const keep = document.querySelector<HTMLInputElement>('input[type="range"][aria-label="Keeps it until rank"]')!;
    expect([keep.min, keep.max]).toEqual(["23", "100"]);
    await act(async () => { button("Keep twice as many as it buys")!.click(); });
    expect(keep.value).toBe("46");
    expect(button("Keep twice as many as it buys")).toBeUndefined();
    expect(page()).not.toMatch(/at least 20/);
  });
});

describe("C7-2 (#1611): Start from", () => {
  it("R3 shows the examples in words with no figure, and 'Copy into a draft' for the live rule", async () => {
    await mount(<Rules />, { ctx, path: "/rule/rules", route: "/rule/rules" });
    await settle();
    const list = document.querySelector('ul[aria-label="Examples to start from"]')!, rows = [...list.querySelectorAll("button")];
    expect(rows.length).toBe(TEMPLATES.length);
    expect(rows[0].getAttribute("aria-label")).toBeNull(); // named by the words on it
    expect(rows[0].textContent).toMatch(/^Like the rule that trades today ?Weekly · 30 stocks · market filter$/);
    // the whole text, the note and the start are in the row's sheet
    await act(async () => { rows[0].click(); });
    expect(page()).toContain(TEMPLATES[0].idea);
    expect(button("Start from this")).toBeDefined();
    expect(list.textContent! + document.querySelector('[role="dialog"]')!.textContent).not.toMatch(/a year|return|beat|backtest/i);
    expect(page()).toContain("no example has been tested for you, and testing one uses one of your tests");
    expect(button("Copy into a draft")).toBeDefined();
  });
  it("a new rule from an example has its fields, each marked suggested, and no reason written for her", async () => {
    await mount(<RuleBuilder rule={null} template={TEMPLATES[1]} />, { ctx, path: "/rule/rules/new", route: "/rule/rules/:id" });
    await settle(1000);
    expect(page()).toContain("Started from the example “12-month leaders, monthly”");
    expect(document.querySelectorAll(".rules-suggested").length).toBeGreaterThanOrEqual(5);
    expect((document.querySelector("#rule-why") as HTMLTextAreaElement).value).toBe("");
    expect(db.saves).toHaveLength(1);
    expect((db.saves[0] as { rule: { signals: string[]; cadence: unknown } }).rule).toMatchObject({ signals: ["mom_12_1"], cadence: { every: "month" } });
  });
  it("the builder's sheet replaces the card with an example", async () => {
    await mount(<RuleScreen />, { ctx, path: "/rule/rules/5", route: "/rule/rules/:id" });
    await settle(); await settle();
    await act(async () => { button("Start from an example…")!.click(); });
    await act(async () => { ([...document.querySelectorAll("button.rules-starter")].find((b) => b.textContent!.startsWith("Near their highs")) as HTMLButtonElement).click(); });
    await settle();
    expect(page()).toContain("Started from the example “Near their highs”");
    expect((document.querySelector("#rule-name") as HTMLInputElement).value).toBe("Near their highs");
    expect((document.querySelector("#rule-why") as HTMLTextAreaElement).value).toBe("Calm leaders keep leading.");
  });
});

describe("B7-2 (#1619): what it would pick today", () => {
  it("lists the stocks from the last close with no figure about returns, and asks with the five fields only", async () => {
    db.preview = { as_of: "2026-12-16", universe_size: 493, note: "Market filter today: buying.",
      picks: Array.from({ length: 12 }, (_, i) => ({ symbol: `S${String.fromCharCode(65 + i)}`, name: `Company ${i + 1}`, rank: i + 1, ret: 12.3 })) };
    await mount(<RuleScreen />, { ctx, path: "/rule/rules/5", route: "/rule/rules/:id" });
    await settle(); await settle(800); await settle(); await settle();
    const card = document.querySelector(".rules-preview")!;
    expect(card.textContent).toContain("What it would pick today");
    expect(card.textContent).toContain("From the close of Wed 16 Dec · 12 stocks of 493");
    expect(card.querySelectorAll(".rules-picks li")).toHaveLength(10);
    expect(card.textContent).toContain("Market filter today: buying.");
    expect(card.textContent).toContain("no returns, no test used");
    expect(card.textContent).not.toMatch(/12\.3|%/);
    expect(Object.keys(db.previews[0] as object).sort()).toEqual(["cadence", "filter", "holds", "signals", "universe"]);
    expect(db.freezes).toHaveLength(0);
  });
  it("says it is not switched on yet while the function is missing", async () => {
    await mount(<RuleScreen />, { ctx, path: "/rule/rules/5", route: "/rule/rules/:id" });
    await settle(); await settle(800); await settle(); await settle();
    expect(document.querySelector(".rules-preview")!.textContent).toContain("Not switched on yet.");
  });
});

describe("W6-22 (#1584): one save at a time", () => {
  it("a change made while the first save is slow waits for it: one draft, the newest fields last", async () => {
    let release = () => {};
    db.hold = new Promise<void>((r) => { release = r; });
    await mount(<RuleScreen />, { ctx, path: "/rule/rules/new", route: "/rule/rules/:id" });
    await settle();
    await act(async () => { button(/Strongest 12-month trend/)!.click(); });
    await settle(1000);
    expect(db.saves).toHaveLength(1); // the first save is in flight
    await act(async () => { button(/Calmest/)!.click(); });
    await settle(1000);
    expect(db.saves).toHaveLength(1); // the second waits behind it: no second draft with no id
    expect(page()).toContain("Saving…");
    db.hold = null;
    await act(async () => { release(); });
    await settle(); await settle(); await settle();
    expect(db.saves).toHaveLength(2);
    const [a, b] = db.saves as { id: string | null; rule: { signals: string[] } }[];
    expect(a.id).toBeNull();
    expect(b.id).toBe("9"); // the same draft, updated
    expect(b.rule.signals).toEqual(["mom_12_1", "calm"]);
    expect(db.rules.filter((r) => r.id === "9")).toHaveLength(1);
  });
});
