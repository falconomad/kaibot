// @vitest-environment jsdom
// M37 (audit 7 area B, 17 Dec 2026): the rule builder's polish, mounted in jsdom against the same stand-in store as
// RuleBuilder.dom.test.tsx. B7-6 pictures, B7-7 two signals, B7-12 discard / duplicate / no empty draft, B7-13 the idea
// first, B7-17 no library reload per save, B7-18 the monthly lock and the save clock, W6-25 a lost lock answer, W6-27
// the drafter's link kept on the device, B7-5 the minute poll while a test waits.
import { act } from "react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { mount, reducedMotionOn, unmount } from "../a11y/dom";
import { ctxFor, paperRun } from "./testkit";
import { Rules } from "./Rules";
import { RuleScreen } from "./RuleScreen";
import { RuleBuilder } from "./RuleBuilder";
import { SIGNALS } from "../lib/rules";
import { SIGNAL_PICS } from "../components/SignalPic";
import { rulePollMs } from "./RuleScreen";
import { ruleFrom } from "../lib/rules";

const db = vi.hoisted(() => ({ missing: false, saves: [] as unknown[], freezes: [] as unknown[], rules: [] as Record<string, unknown>[],
  lists: [] as { name: string; symbols: string[]; updated_at: string }[], preview: null as unknown, previews: [] as unknown[],
  reads: [] as string[], retired: [] as string[], links: [] as { id: string; lid: string }[], libs: 0, lostLock: false }));
// The builder's functions live in lib/rulesRpc.ts (out of the first load); the rest of the API is the testkit's.
vi.mock("../lib/api", async () => {
  const kit = await import("./testkit-api");
  return { ...kit, api: { tickerLists: async () => ({ max_tickers: 40, max_lists: 20, min_only: 5, lists: db.lists }),
    checkTicker: async (symbol: string) => ({ symbol, status: "accepted", reason: null }) } };
});
vi.mock("../lib/rulesRpc", () => {
  const budget = () => ({ limit: 3, used: 1, left: 2, resets_on: "2027-01-01" });
  return { rulesRpc: {
    rules: async () => { db.libs += 1; return db.missing ? null : { budget: budget(), ideas_tested: 4, rules: db.rules }; },
    rule: async (id: string) => { db.reads.push(id); return db.missing ? null : { rule: db.rules.find((r) => r.id === id) ?? null, plan_text: "# Plan", result: null,
      result_note: "not run yet: the request waits in the queue for the test runner's next run" }; },
    retireRule: async (id: string) => { db.retired.push(id); db.rules = db.rules.map((x) => (x.id === id ? { ...x, state: "retired" } : x)); return db.rules.find((x) => x.id === id); },
    linkDraft: async (id: string, lid: string) => { db.links.push({ id, lid }); return { ...db.rules.find((x) => x.id === id)!, plan_sha256: "c".repeat(64) }; },
    saveRule: async (id: string | null, rule: Record<string, unknown>) => {
      db.saves.push({ id, rule });
      if (db.missing) return null;
      const r = { id: id ?? "9", name: rule.name, fields: rule, state: "draft", plan_sha256: "b".repeat(64), can_freeze: !!rule.why, plan_text: "# Plan" };
      db.rules = [...db.rules.filter((x) => x.id !== r.id), r];
      return r;
    },
    preview: async (rule: unknown) => { db.previews.push(rule); return db.preview; },
    freezeRule: async (id: string, sha: string) => {
      db.freezes.push({ id, sha });
      if (db.lostLock) { db.rules = db.rules.map((x) => (x.id === id ? { ...x, state: "frozen", frozen_at: "2026-12-17T21:30:00Z", test: { state: "queued", idea_no: 5 } } : x));
        throw Object.assign(new Error("no longer a draft"), { code: "55000" }); }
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

beforeEach(() => { db.reads = []; db.retired = []; db.links = []; db.libs = 0; db.lostLock = false; db.preview = null; db.previews = []; db.lists = []; db.missing = false; db.saves = []; db.freezes = []; db.rules = [draft, { ...draft, id: "2", name: "Quality dip", state: "frozen", test: { state: "queued", idea_no: 4 } }]; reducedMotionOn(); localStorage.clear(); });
afterEach(async () => { await unmount(); });


const phoneOn = () => {
  window.matchMedia = ((query: string) => ({ matches: /prefers-reduced-motion|max-width: 760px/.test(query), media: query, onchange: null,
    addEventListener() {}, removeEventListener() {}, addListener() {}, removeListener() {}, dispatchEvent: () => false })) as typeof window.matchMedia;
};

describe("B7-6 (#1623): every 'Looks for' tile has its picture", () => {
  it("has a picture for each menu id, and draws one on each tile", async () => {
    for (const s of SIGNALS) expect(SIGNAL_PICS[s.id], s.id).toBeDefined();
    await mount(<RuleScreen />, { ctx, path: "/rule/rules/5", route: "/rule/rules/:id" });
    await settle(); await settle();
    const tiles = [...document.querySelectorAll(".rules-tile")];
    expect(tiles).toHaveLength(SIGNALS.length);
    for (const t of tiles) expect(t.querySelector("svg")?.childElementCount ?? 0).toBeGreaterThan(0);
  });
});

describe("B7-7 (#1624): two signals at most, counted equally", () => {
  it("a third tap changes nothing and says why; the two are said to count equally", async () => {
    await mount(<RuleScreen />, { ctx, path: "/rule/rules/5", route: "/rule/rules/:id" });
    await settle(); await settle();
    await act(async () => { button(/Strongest 12-month trend/)!.click(); });
    const third = button(/Nearest its 52-week high/)!;
    expect(third.getAttribute("aria-disabled")).toBe("true");
    await act(async () => { third.click(); });
    const on = [...document.querySelectorAll('.rules-tile[aria-pressed="true"]')].map((b) => b.querySelector("b")?.textContent);
    expect(on).toEqual(["Strongest 12-month trend", "Calmest"]);
    expect(page()).toContain("Two at most: remove one first to choose another.");
    expect(page()).toContain("the two ranks count equally, so the order does not matter");
    expect(page()).not.toMatch(/keeps only stocks that also pass/);
  });
});

describe("B7-9 / B7-18: plain words, the monthly day, the save clock", () => {
  it("names the button Lock and test, explains it, and draws the rank lines", async () => {
    await mount(<RuleScreen />, { ctx, path: "/rule/rules/5", route: "/rule/rules/:id" });
    await settle(); await settle();
    expect(button("Lock and test…")).toBeDefined();
    expect(button(/^Freeze/)).toBeUndefined();
    await act(async () => { (document.querySelector('button[aria-label="What locking means"]') as HTMLButtonElement).click(); });
    expect(page()).toContain("A test is fair only if the rule was fixed before anyone saw how it did.");
    expect(document.querySelector(".rules-rankpic")).not.toBeNull();
    expect(page()).toContain("A new rule starts its sell line at 2 times the number it buys");
  });
  it("a monthly rule says kaibo sets its day, and a save shows one local clock", async () => {
    await mount(<RuleScreen />, { ctx, path: "/rule/rules/5", route: "/rule/rules/:id" });
    await settle(); await settle();
    await act(async () => { ([...document.querySelectorAll('[role="radio"]')].find((r) => r.textContent === "Monthly") as HTMLElement).click(); });
    expect(page()).toContain("After the close of the first trading day of each month. kaibo sets this day.");
    await settle(1000);
    expect(page()).toMatch(/✓ Saved \d\d:\d\d/);
    expect(page()).not.toMatch(/Saved[^.]*ET/);
  });
});

describe("B7-12 (#1629): no empty drafts; discard and duplicate from the builder", () => {
  it("a look at New rule and a change of a number store nothing until a signal is chosen", async () => {
    await mount(<RuleScreen />, { ctx, path: "/rule/rules/new", route: "/rule/rules/:id" });
    await settle();
    await act(async () => { (document.querySelector('button[aria-label="Fewer: Buys from the top"]') as HTMLButtonElement).click(); });
    await settle(1000);
    expect(db.saves).toHaveLength(0);
    await act(async () => { button(/Calmest/)!.click(); });
    await settle(1000);
    expect(db.saves).toHaveLength(1);
  });
  it("Discard draft asks once, retires the draft and leaves it out of the library", async () => {
    await mount(<RuleScreen />, { ctx, path: "/rule/rules/5", route: "/rule/rules/:id" });
    await settle(); await settle();
    await act(async () => { button("Discard draft…")!.click(); });
    expect(page()).toContain("A draft has used no test");
    await act(async () => { button("Discard draft")!.click(); });
    await settle();
    expect(db.retired).toEqual(["5"]);
    await mount(<Rules />, { ctx, path: "/rule/rules", route: "/rule/rules" });
    await settle();
    expect(page()).not.toContain("Low-volatility leaders");
  });
  it("Duplicate stores a copy as a new draft", async () => {
    await mount(<RuleScreen />, { ctx, path: "/rule/rules/5", route: "/rule/rules/:id" });
    await settle(); await settle();
    await act(async () => { button("Duplicate")!.click(); });
    await settle();
    expect(db.saves.at(-1)).toMatchObject({ id: null, rule: { name: "Low-volatility leaders (copy)", signals: ["calm"] } });
  });
});

describe("B7-13 (#1630): the idea first", () => {
  it("a new, empty rule starts with 'Start from your words'", async () => {
    await mount(<RuleScreen />, { ctx, path: "/rule/rules/new", route: "/rule/rules/:id" });
    await settle();
    const card = document.querySelector(".rules-idea")!;
    expect(card.textContent).toContain("Start from your words");
    expect(card.textContent).toContain("it never sets a price, an amount, a stop or an exit");
    expect(document.querySelector(".rules-idea")!.compareDocumentPosition(document.querySelector(".rules-field")!) & Node.DOCUMENT_POSITION_FOLLOWING).toBeTruthy();
  });
  it("on a phone a drafted rule opens on the summary with Change buttons", async () => {
    phoneOn();
    const d = { name: "Calm", fields: { signals: ["calm"] }, suggested: ["signals"], text: "calm stocks", loggedId: "77" };
    await mount(<RuleBuilder rule={null} draft={d as never} />, { ctx, path: "/rule/rules/new", route: "/rule/rules/:id" });
    await settle();
    expect(page()).toContain("Step 6 of 6");
    expect(document.querySelector('button[aria-label="Change: Looks for"]')).not.toBeNull();
    await act(async () => { (document.querySelector('button[aria-label="Change: Looks for"]') as HTMLButtonElement).click(); });
    expect(page()).toContain("Step 2 of 6");
  });
});

describe("B7-17 (#1677): a save does not reload the whole library", () => {
  it("three changes ask kb_rules no more than at the start", async () => {
    await mount(<RuleScreen />, { ctx, path: "/rule/rules/5", route: "/rule/rules/:id" });
    await settle(); await settle();
    const before = db.libs;
    for (const n of ["Fewer: Buys from the top", "Fewer: Buys from the top", "Holds longer: Keeps it until rank"]) {
      await act(async () => { (document.querySelector(`button[aria-label="${n}"]`) as HTMLButtonElement).click(); });
      await settle(1000);
    }
    expect(db.saves.length).toBeGreaterThanOrEqual(3);
    expect(db.libs).toBe(before);
  });
});

describe("W6-25 (#1599): a lock whose answer was lost", () => {
  it("reads the rule again and says it was already locked, not 'nothing was used'", async () => {
    db.lostLock = true;
    await mount(<RuleScreen />, { ctx, path: "/rule/rules/5", route: "/rule/rules/:id" });
    await settle(); await settle();
    await act(async () => { button("Lock and test…")!.click(); });
    await settle();
    for (const t of document.querySelectorAll<HTMLInputElement>(".rules-ticks input")) await act(async () => { t.click(); });
    await act(async () => { button("Lock without holding")!.click(); });
    await settle(); await settle(); await settle();
    expect(page()).toContain("It was already locked: your first press went through and used 1 test.");
    expect(page()).not.toContain("Nothing was used");
  });
});

describe("W6-27 (#1599): the drafter's link is kept with the draft", () => {
  it("a draft opened again with a link still owed tries it at once", async () => {
    localStorage.setItem("kb.rules.drafterPending.v1", JSON.stringify({ 5: "77" }));
    await mount(<RuleScreen />, { ctx, path: "/rule/rules/5", route: "/rule/rules/:id" });
    await settle(); await settle(); await settle();
    expect(db.links).toEqual([{ id: "5", lid: "77" }]);
    expect(JSON.parse(localStorage.getItem("kb.rules.drafterPending.v1")!)).toEqual({});
  });
});

describe("B7-5 (#1622): a waiting test is read again every minute", () => {
  it("polls a queued or testing rule, and nothing else", () => {
    const r = (state: string, test?: unknown) => ruleFrom({ id: 1, name: "x", state, test, fields: {} });
    expect(rulePollMs(r("frozen", { state: "queued" }))).toBe(60_000);
    expect(rulePollMs(r("frozen", { state: "running" }))).toBe(60_000);
    expect(rulePollMs(r("tested", { state: "done", verdict: "passed" }))).toBe(false);
    expect(rulePollMs(undefined)).toBe(false);
  });
  it("shows the queue's own line on a waiting rule", async () => {
    vi.setSystemTime(new Date("2026-12-18T15:00:00Z")); // the day it is expected by; later it says "later than expected"
    db.rules = [{ ...draft, id: "2", name: "Quality dip", state: "frozen", frozen_at: "2026-12-17T21:30:00Z", test: { state: "queued", idea_no: 4 } }];
    await mount(<RuleScreen />, { ctx, path: "/rule/rules/2", route: "/rule/rules/:id" });
    await settle(); await settle();
    expect(page()).toMatch(/Waiting for its test ?Expected by Fri 18 Dec\./);
    expect(page()).toContain("kaibo's queue says: Not run yet: the request waits in the queue for the test runner's next run.");
    vi.useRealTimers();
  });
});

describe("B7-11 (#1628): a new rule from a saved list", () => {
  it("/rule/rules/new?list=Five opens the builder with that list chosen", async () => {
    db.lists = [{ name: "Five", symbols: ["AAPL", "MSFT", "AMZN", "NVDA", "GOOGL"], updated_at: "2026-12-01T00:00:00Z" }];
    await mount(<RuleScreen />, { ctx, path: "/rule/rules/new?list=Five", route: "/rule/rules/:id" });
    await settle(); await settle();
    expect([...document.querySelectorAll('[role="radio"]')].find((r) => r.textContent?.startsWith("One of my lists"))?.getAttribute("aria-checked")).toBe("true");
    expect(page()).toContain("stocks of your list “Five”");
  });
});
