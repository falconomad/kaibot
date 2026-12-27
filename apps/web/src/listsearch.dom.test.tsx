// @vitest-environment jsdom
// M37 (audit 7 area B): Stock lists. B7-10 / C7-8 a stock is added by its company's name (the shipped names), with
// suggestions to tap; B7-11 lists as rows with their fit for a rule, the editor says which list it edits, and a saved
// list offers "Use in a new rule"; B7-12 a removed ticker can be put back for 5 seconds.
import { act } from "react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { client, mount, reducedMotionOn, unmount } from "./a11y/dom";
import { ctxFor, paperRun } from "./pages/testkit";
import { StockLists } from "./pages/StockLists";
import { searchCompanies } from "./lib/companies";
import { fitShort, resolveTyped } from "./lib/hooks/useLists";
import { SP500 } from "./profiles/custom/universe";

const THEMES = {
  chips: { label: "AI chips", symbols: ["NVDA", "AMD", "AVGO", "QCOM", "TXN", "INTC", "MU", "ARM", "BADX"] },
  cloud: { label: "Cloud", symbols: ["MSFT", "AMZN", "GOOGL", "ORCL", "CRM", "NOW", "SNOW", "DDOG", "NET", "MDB", "ZS", "NVDA"] },
  banks: { label: "Banks", symbols: ["JPM", "BAC"] },
};

const db = vi.hoisted(() => ({
  lists: [] as { id: number; name: string; symbols: { symbol: string; status: string; in_catalogue?: boolean }[]; updated_at: string }[],
  fail: false, saves: [] as { name: string; symbols: string[] }[], rules: [] as Record<string, unknown>[], ruleSaves: [] as Record<string, unknown>[],
}));
vi.mock("./lib/api", async () => {
  const kit = await import("./pages/testkit-api");
  const never = () => new Promise<never>(() => {});
  const api = {
    getConfig: async () => ({ themes: THEMES }),
    tickerLists: async () => { if (db.fail) throw Object.assign(new Error("canceling statement due to statement timeout"), { code: "57014" }); return { max_tickers: 40, max_lists: 20, min_only: 5, lists: db.lists.map(({ id: _id, ...l }) => l) }; },
    checkTicker: async (symbol: string) => (symbol === "BADX"
      ? { symbol, status: "refused", reason: "not tradable at the broker" }
      : { symbol, status: "accepted", reason: null, in_catalogue: true }),
    runTickerCheck: async () => null,
    saveTickerList: async (name: string, symbols: string[]) => {
      db.saves.push({ name, symbols });
      const old = db.lists.find((l) => l.name === name);
      const row = { id: old?.id ?? 100 + db.lists.length, name, updated_at: `t${db.saves.length}`,
        symbols: symbols.map((s) => ({ symbol: s, status: "accepted", in_catalogue: true })) };
      db.lists = [...db.lists.filter((l) => l.name !== name), row];
      return { ok: true, name, symbols };
    },
    deleteTickerList: never,
    historyStatus: async () => null,
  };
  return { ...kit, api: new Proxy(api, { get: (t, k) => (k in t ? t[k as keyof typeof t] : never) }) };
});
vi.mock("./lib/rulesRpc", () => ({ rulesRpc: {
  rules: async () => ({ budget: { limit: 3, used: 0, left: 3 }, rules: db.rules, lists: db.lists.map((l) => ({ id: l.id, name: l.name, size: l.symbols.length })) }),
  rule: async (id: string) => ({ rule: db.rules.find((r) => r.id === id) ?? null, plan_text: "# Plan", result: null }),
  saveRule: async (id: string | null, rule: Record<string, unknown>) => {
    db.ruleSaves.push(rule);
    const r = { id: id ?? "9", name: rule.name, fields: rule, state: "draft", plan_sha256: "b".repeat(64), can_freeze: false, plan_text: "# Plan" };
    db.rules = [...db.rules.filter((x) => x.id !== r.id), r];
    return r;
  },
  freezeRule: async () => null, retireRule: async () => null,
} }));

const ctx = ctxFor(paperRun({ level: "balanced" }));
const page = () => (document.body.textContent ?? "").replace(/\s+/g, " ");
const button = (text: string | RegExp) => [...document.querySelectorAll("button")].find((b) => (typeof text === "string" ? b.textContent?.trim() === text : text.test(b.textContent ?? "")));
const settle = (ms = 0) => act(async () => { await new Promise((r) => setTimeout(r, ms)); });
const click = (el: HTMLElement | undefined) => act(async () => { if (!el) throw new Error("not found"); el.click(); });

const typeIn = async (el: HTMLInputElement, value: string) => act(async () => {
  Object.getOwnPropertyDescriptor(HTMLInputElement.prototype, "value")!.set!.call(el, value);
  el.dispatchEvent(new Event("input", { bubbles: true }));
});
const box = () => document.querySelector<HTMLInputElement>("#ml-add")!;
const chips = () => [...document.querySelectorAll(".kb-chips > li")].map((li) => li.querySelector(".kb-chip-sym")?.textContent);

beforeEach(() => { db.fail = false; db.lists = []; db.saves = []; db.rules = []; db.ruleSaves = []; reducedMotionOn(); localStorage.clear(); });
afterEach(async () => { await unmount(); vi.useRealTimers(); });

describe("B7-10 / C7-8: a company by its name", () => {
  it("finds by name or ticker, best first", () => {
    expect(searchCompanies("nvidia")[0].symbol).toBe("NVDA");
    expect(searchCompanies("AAPL")[0].symbol).toBe("AAPL");
    expect(searchCompanies("general mo").map((h) => h.symbol)).toContain("GM");
    expect(searchCompanies("")).toEqual([]);
    expect(resolveTyped("Nvidia")).toBe("NVDA");
    expect(resolveTyped("aapl")).toBe("AAPL");
    expect(resolveTyped("NBIS")).toBeNull(); // not shipped: goes to the ticker check as typed
    expect(resolveTyped("ARM")).toBeNull();  // short and ticker-shaped: never read as a name
  });
  it("shows suggestions while typing; a tap adds the ticker; Enter on a name adds its ticker", async () => {
    await mount(<StockLists />, { ctx, path: "/rule/lists?new=1", route: "/rule/lists" });
    await settle();
    await typeIn(box(), "nvid");
    const row = document.querySelector<HTMLButtonElement>('button[aria-label^="Add NVDA"]');
    expect(row).not.toBeNull();
    await click(row!);
    await settle();
    expect(chips()).toEqual(["NVDA"]);
    expect(box().value).toBe("");
    await typeIn(box(), "general motors");
    expect(box().value).toBe("general motors"); // the space did not cut the name into two tickers
    await act(async () => { box().dispatchEvent(new KeyboardEvent("keydown", { key: "Enter", bubbles: true })); });
    await settle();
    expect(chips()).toEqual(["NVDA", "GM"]);
    await typeIn(box(), "NBIS, CRWV, ");
    await settle();
    expect(chips()).toEqual(["NVDA", "GM", "NBIS", "CRWV"]); // pasting many still works
  });
});

describe("B7-12: Undo for a removed ticker", () => {
  it("says Removed X with Undo, which puts it back in its place; it goes after 5 s", async () => {
    await mount(<StockLists />, { ctx, path: "/rule/lists?new=1", route: "/rule/lists" });
    await settle();
    await typeIn(box(), "AAPL MSFT AMZN ");
    await settle();
    expect(chips()).toEqual(["AAPL", "MSFT", "AMZN"]);
    await click(document.querySelector<HTMLButtonElement>('button[aria-label="Remove MSFT"]')!);
    expect(page()).toContain("Removed MSFT");
    await click(button("Undo"));
    expect(chips()).toEqual(["AAPL", "MSFT", "AMZN"]);
    vi.useFakeTimers();
    await click(document.querySelector<HTMLButtonElement>('button[aria-label="Remove AAPL"]')!);
    expect(page()).toContain("Removed AAPL");
    await act(async () => { vi.advanceTimersByTime(5100); });
    expect(page()).not.toContain("Removed AAPL");
  });
});

describe("B7-11: lists as rows, the editor named, the next step", () => {
  it("says each list's fit for a rule and which list is being edited; after a save offers a rule from it", async () => {
    expect(fitShort(SP500.slice(0, 3))).toBe("needs 2 more for a rule");
    expect(fitShort(SP500.slice(0, 24))).toBe("ready for a rule (up to 24)");
    db.lists = [{ id: 1, name: "Small", updated_at: "t", symbols: ["A", "C", "D"].map((s) => ({ symbol: s, status: "accepted", in_catalogue: true })) }];
    await mount(<StockLists />, { ctx, path: "/rule/lists", route: "/rule/lists" });
    await settle(); await settle();
    expect(page()).toContain("3 stocks · needs 2 more for a rule");
    await click([...document.querySelectorAll("a")].find((a) => a.textContent === "New list"));
    await settle();
    expect(page()).toContain("0 of 40 tickers");
    expect(document.querySelector("h1")?.textContent).toBe("New list");
    await typeIn(document.querySelector<HTMLInputElement>("#ml-name")!, "Five");
    await typeIn(box(), "AAPL MSFT AMZN NVDA GOOGL ");
    await settle(); await settle();
    await click(button("Save list"));
    await settle(); await settle();
    expect(document.querySelector("h1")?.textContent).toBe("Five");
    const go = [...document.querySelectorAll("a")].find((a) => a.textContent?.includes("Use in a new rule"));
    expect(go?.getAttribute("href")).toBe("/rule/rules/new?list=Five");
  });
});

describe("audit loop, round 33", () => {
  const WHY = "kaibo does not trade NBIS and CRWV: a rule takes S&P 500 stocks only, one share class of each company. Take them off: a rule with them cannot be saved.";
  const list = (name: string, symbols: string[]) => ({ id: 1, name, updated_at: "t", symbols: symbols.map((s) => ({ symbol: s, status: "accepted", etf: "XLK", in_catalogue: true })) });
  it("R33-APP-1: a list with a stock no rule can have is not ready, and says which; without it, it is", async () => {
    await mount(<StockLists />, { ctx, path: "/rule/lists?new=1", route: "/rule/lists" }); await settle();
    await typeIn(document.querySelector<HTMLInputElement>("#ml-name")!, "Mixed");
    await typeIn(box(), "AAPL MSFT AMZN NVDA GOOGL NBIS CRWV "); await settle(); await settle();
    expect(page()).toContain("7 accepted · take 2 off for a rule"); expect(page()).toContain(WHY);
    await click(button("Save list")); await settle(); await settle(); // a list may hold them
    expect(db.saves.at(-1)?.symbols).toHaveLength(7); expect(page()).not.toContain("Use in a new rule"); expect(page()).toContain(WHY);
    await click(document.querySelector<HTMLButtonElement>('button[aria-label="Remove NBIS"]')!); await click(document.querySelector<HTMLButtonElement>('button[aria-label="Remove CRWV"]')!);
    expect(page()).toContain("5 accepted · a rule from it can hold up to 5"); expect(page()).not.toContain("does not trade");
    await click(button("Save changes")); await settle(); await settle(); expect(page()).toContain("Use in a new rule");
  });
  it("R33-APP-1: the row of such a list says it too", async () => {
    db.lists = [list("Mixed", ["AAPL", "MSFT", "AMZN", "NVDA", "NBIS"])];
    await mount(<StockLists />, { ctx, path: "/rule/lists", route: "/rule/lists" }); await settle(); await settle();
    expect(page()).toContain("5 stocks · take 1 off for a rule"); expect(page()).not.toContain("ready for a rule (up to 5)");
  });
  it("R33-APP-2: no test is promised that a start does not ask for", async () => {
    await mount(<StockLists />, { ctx, path: "/rule/lists", route: "/rule/lists" }); await settle();
    expect(page()).toContain("Nothing trades from a list by itself: kaibo buys only after you start a rule that picks from it."); expect(page()).not.toContain("must first pass");
  });
  it("R33-APP-3: a list whose read failed is not called deleted; Try again opens it", async () => {
    db.lists = [list("Five", ["AAPL", "MSFT", "AMZN", "NVDA", "GOOGL"])]; db.fail = true;
    await mount(<StockLists />, { ctx, path: "/rule/lists?list=Five", route: "/rule/lists" }); await settle(1100); await settle(50);
    expect(page()).toContain("Couldn't load your saved lists"); expect(page()).not.toContain("This list is not saved here");
    db.fail = false; await click(button("Try again")); await settle(); await settle();
    expect(page()).toContain("5 of 40 tickers"); expect(document.querySelector("h1")?.textContent).toBe("Five");
  });
  it("nor is one that an older copy of the lists does not hold", async () => {
    db.lists = [list("Five", ["AAPL", "MSFT", "AMZN", "NVDA", "GOOGL"])]; db.fail = true;
    await mount(<StockLists />, { ctx, path: "/rule/lists?list=Five", route: "/rule/lists", seeds: [{ key: ["tickerLists"], data: { lists: [list("Old", ["AAPL"])] } }] });
    await act(async () => { void client.refetchQueries({ queryKey: ["tickerLists"] }); }); await settle(1200);
    expect(page()).toContain("Couldn't load your saved lists"); expect(page()).not.toContain("This list is not saved here");
  });
  it("a list that is really gone is still said to be gone", async () => {
    db.lists = [list("Five", ["AAPL", "MSFT", "AMZN", "NVDA", "GOOGL"])];
    await mount(<StockLists />, { ctx, path: "/rule/lists?list=Six", route: "/rule/lists" }); await settle(); await settle();
    expect(page()).toContain("This list is not saved here");
  });
});
