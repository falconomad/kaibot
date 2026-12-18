// @vitest-environment jsdom
// M37 (audit 7 area B): Stock lists. B7-10 / C7-8 a stock is added by its company's name (the shipped names), with
// suggestions to tap; B7-11 lists as rows with their fit for a rule, the editor says which list it edits, and a saved
// list offers "Use in a new rule"; B7-12 a removed ticker can be put back for 5 seconds.
import { Toaster } from "./components/Toast";
import { act } from "react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { mount, reducedMotionOn, unmount } from "./a11y/dom";
import { ctxFor, paperRun } from "./pages/testkit";
import { StockLists } from "./pages/StockLists";
import { searchCompanies } from "./lib/companies";
import { fitShort, resolveTyped } from "./pages/MyLists";

const THEMES = {
  chips: { label: "AI chips", symbols: ["NVDA", "AMD", "AVGO", "QCOM", "TXN", "INTC", "MU", "ARM", "BADX"] },
  cloud: { label: "Cloud", symbols: ["MSFT", "AMZN", "GOOGL", "ORCL", "CRM", "NOW", "SNOW", "DDOG", "NET", "MDB", "ZS", "NVDA"] },
  banks: { label: "Banks", symbols: ["JPM", "BAC"] },
};

const db = vi.hoisted(() => ({
  lists: [] as { id: number; name: string; symbols: { symbol: string; status: string; in_catalogue?: boolean }[]; updated_at: string }[],
  saves: [] as { name: string; symbols: string[] }[], rules: [] as Record<string, unknown>[], ruleSaves: [] as Record<string, unknown>[],
}));
vi.mock("./lib/api", async () => {
  const kit = await import("./pages/testkit-api");
  const never = () => new Promise<never>(() => {});
  const api = {
    getConfig: async () => ({ themes: THEMES }),
    tickerLists: async () => ({ max_tickers: 40, max_lists: 20, min_only: 5, lists: db.lists.map(({ id: _id, ...l }) => l) }),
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

beforeEach(() => { db.lists = []; db.saves = []; db.rules = []; db.ruleSaves = []; reducedMotionOn(); localStorage.clear(); });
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
    await mount(<StockLists />, { ctx, path: "/rule/lists", route: "/rule/lists" });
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

describe("B7-12, D7-19 (#1680): Undo for a removed ticker, in the toast", () => {
  it("says 'X removed' with Undo, which puts it back in its place; it goes after 6 s", async () => {
    await mount(<><StockLists /><Toaster /></>, { ctx, path: "/rule/lists", route: "/rule/lists" });
    await settle();
    await typeIn(box(), "AAPL MSFT AMZN ");
    await settle();
    expect(chips()).toEqual(["AAPL", "MSFT", "AMZN"]);
    await click(document.querySelector<HTMLButtonElement>('button[aria-label="Remove MSFT"]')!);
    expect(document.querySelector(".toast-region")?.textContent).toContain("MSFT removed");
    await click(button("Undo"));
    expect(chips()).toEqual(["AAPL", "MSFT", "AMZN"]);
    vi.useFakeTimers();
    await click(document.querySelector<HTMLButtonElement>('button[aria-label="Remove AAPL"]')!);
    expect(document.querySelector(".toast-region")?.textContent).toContain("AAPL removed");
    await act(async () => { vi.advanceTimersByTime(6000 + 10); });
    await act(async () => { vi.advanceTimersByTime(200); }); // its 120 ms fade
    expect(document.querySelector(".toast-region")?.textContent).not.toContain("AAPL removed");
    expect(chips()).toEqual(["MSFT", "AMZN"]);
  });
});

describe("B7-11: lists as rows, the editor named, the next step", () => {
  it("says each list's fit for a rule and which list is being edited; after a save offers a rule from it", async () => {
    expect(fitShort(3)).toBe("needs 2 more for a rule");
    expect(fitShort(24)).toBe("ready for a rule (up to 24)");
    db.lists = [{ id: 1, name: "Small", updated_at: "t", symbols: ["A", "B", "C"].map((s) => ({ symbol: s, status: "accepted", in_catalogue: true })) }];
    await mount(<StockLists />, { ctx, path: "/rule/lists", route: "/rule/lists" });
    await settle(); await settle();
    expect(page()).toContain("3 stocks · needs 2 more for a rule");
    expect(page()).toContain("0 of 40 tickers");
    expect(document.querySelector(".kb-ml-editing")?.textContent).toBe("New list");
    await typeIn(document.querySelector<HTMLInputElement>("#ml-name")!, "Five");
    await typeIn(box(), "AAPL MSFT AMZN NVDA GOOGL ");
    await settle(); await settle();
    await click(button("Save list"));
    await settle(); await settle();
    expect(document.querySelector(".kb-ml-editing")?.textContent).toBe("Editing “Five”");
    const go = [...document.querySelectorAll("a")].find((a) => a.textContent?.includes("Use in a new rule"));
    expect(go?.getAttribute("href")).toBe("/rule/rules/new?list=Five");
  });
});
