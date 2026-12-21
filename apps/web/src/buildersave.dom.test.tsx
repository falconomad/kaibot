// @vitest-environment jsdom
// m37-a (#1772 follow-up): the builder's first save turns /rule/rules/new into /rule/rules/<id> (replace). Inside the
// shell's kept pages (components/KeptPages.tsx) that address change must not remount the builder: the name typed stays,
// the field keeps focus, and the save state stays "Saved". The rule storage is the stocklists test's in-memory mock.
import { act } from "react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { Route, useLocation } from "react-router-dom";
import { mount, reducedMotionOn, unmount } from "./a11y/dom";
import { ctxFor, paperRun } from "./pages/testkit";
import { RuleScreen } from "./pages/RuleScreen";
import { KeptPages } from "./components/KeptPages";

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
const settle = (ms = 0) => act(async () => { await new Promise((r) => setTimeout(r, ms)); });
let where = "";
function Where() { where = useLocation().pathname; return null; }

beforeEach(() => { db.lists = []; db.saves = []; db.rules = []; db.ruleSaves = []; reducedMotionOn(); localStorage.clear(); });
afterEach(async () => { await unmount(); });

describe("the builder's first save inside the kept pages", () => {
  it("/rule/rules/new becomes the rule's address with the same builder: name, focus and 'Saved' kept", async () => {
    await mount(<><Where /><KeptPages context={ctx} /></>, { ctx, path: "/rule/rules/new", route: "/rule",
      children: <Route path="rules/:id" element={<RuleScreen />} /> });
    await settle(20);
    const input = document.getElementById("rule-name") as HTMLInputElement;
    expect(input).not.toBeNull();
    input.focus();
    await act(async () => {
      const set = Object.getOwnPropertyDescriptor(HTMLInputElement.prototype, "value")!.set!;
      set.call(input, "My momentum");
      input.dispatchEvent(new Event("input", { bubbles: true }));
    });
    // B7-12 (#1629): a new rule is stored only once it says what it looks for; a click() keeps the focus in the name
    await act(async () => { [...document.querySelectorAll("button")].find((b) => /Calmest/.test(b.textContent ?? ""))!.click(); });
    expect(document.activeElement).toBe(input);
    for (let i = 0; i < 20 && where !== "/rule/rules/9"; i++) await settle(200);
    expect(where).toBe("/rule/rules/9");
    await settle(50);
    const after = document.getElementById("rule-name") as HTMLInputElement;
    expect(after).toBe(input);                       // not remounted
    expect(after.value).toBe("My momentum");
    expect(document.activeElement).toBe(after);      // focus stays in the field
    expect(document.body.textContent).toMatch(/✓ Saved \d\d:\d\d/);  // (B7-19 words) the save state was not reset to a fresh draft
  });
});
