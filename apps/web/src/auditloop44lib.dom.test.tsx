// @vitest-environment jsdom
// Audit round 44: the rule library (kb_rules) not read yet, or not readable, on New rule and on Rules.
import { act } from "react";
import { afterEach, beforeEach, expect, it, vi } from "vitest";
import { mount, reducedMotionOn, unmount } from "./a11y/dom";
import { ctxFor, paperRun } from "./pages/testkit";
import { Route } from "react-router-dom";
import { StockLists } from "./pages/StockLists";
import { Rules } from "./pages/Rules";
import { KeptPages } from "./components/KeptPages";
type L = { id: number; name: string; symbols: { symbol: string; status: string; in_catalogue?: boolean }[]; updated_at: string };
const db = vi.hoisted(() => ({ lists: [] as L[], saves: [] as { name: string; symbols: string[] }[], reads: 0, down: false, slow: 0 }));
const put = (name: string, symbols: string[]) => { const old = db.lists.find((l) => l.name === name); db.lists = [...db.lists.filter((l) => l.name !== name), { id: old?.id ?? 100 + db.lists.length, name, updated_at: `t${Math.random()}`, symbols: symbols.map((s) => ({ symbol: s, status: "accepted", in_catalogue: true })) }]; };
vi.mock("./lib/api", async () => {
  const kit = await import("./pages/testkit-api"); const never = () => new Promise<never>(() => {});
  const api = { getConfig: async () => ({}), tickerLists: async () => ({ max_tickers: 40, max_lists: 20, min_only: 5, lists: db.lists.map(({ id: _i, ...l }) => l) }),
    checkTicker: async (symbol: string) => ({ symbol, status: "accepted", reason: null, in_catalogue: true }), runTickerCheck: async () => null,
    saveTickerList: async (name: string, symbols: string[]) => { db.saves.push({ name, symbols }); const old = db.lists.find((l) => l.name === name); db.lists = [...db.lists.filter((l) => l.name !== name), { id: old?.id ?? 9, name, updated_at: `s${db.saves.length}`, symbols: symbols.map((s) => ({ symbol: s, status: "accepted", in_catalogue: true })) }]; return { ok: true, name, symbols }; }, historyStatus: async () => null };
  return { ...kit, api: new Proxy(api, { get: (t, k) => (k in t ? t[k as keyof typeof t] : never) }) };
});
vi.mock("./lib/rulesRpc", () => ({ rulesRpc: { rules: async () => { db.reads++; if (db.down) throw Object.assign(new Error('canceling statement due to statement timeout'), { code: '57014' }); if (db.slow) await new Promise((r) => setTimeout(r, db.slow)); return { budget: { limit: 3, used: 0, left: 3 }, rules: [], lists: db.lists.map((l) => ({ id: l.id, name: l.name, size: l.symbols.length, usable: true })) }; } } }));
vi.mock("./profiles/rpc", async (orig) => { const { builderCaps } = await import("./profiles/builder/testkit-builder"); return { ...(await orig<object>()), profilesRpc: { list: async () => [], capabilities: async () => builderCaps(), sides: async () => [] } }; });
vi.mock("./profiles/custom/profilesRpc", async () => { const { builderCaps } = await import("./profiles/builder/testkit-builder"); return { profilesRpc: { capabilities: async () => builderCaps() } }; });
const { NewRule } = await import("./profiles/builder/index");

const ctx = ctxFor(paperRun({ level: "balanced" }));

const Shell = () => <KeptPages context={ctx} />;
const wait = (ms = 30) => act(async () => { await new Promise((r) => setTimeout(r, ms)); });
const vis = (e: Element) => !e.closest('[style*="display: none"]');
const btn = (t: RegExp) => [...document.querySelectorAll<HTMLButtonElement>("button")].filter(vis).find((b) => t.test(b.textContent ?? ""));
const show = async (path: string) => { await mount(<Shell />, { ctx, path, route: "/", children: <><Route path="rule/lists" element={<StockLists />} /><Route path="rule/rules" element={<Rules />} /><Route path="rule/rules/new" element={<NewRule />} /></> }); await wait(); };
beforeEach(() => { reducedMotionOn(); localStorage.clear(); db.lists = []; db.saves = []; db.reads = 0; db.down = false; db.slow = 0; });
afterEach(async () => { await unmount(); });


const draft = () => JSON.stringify(JSON.parse(localStorage.getItem("kb.builder.drafts.v1") ?? "[]"), ["settings", "universe", "universe_list_id", "name"]);
for (const [how, set] of [["cannot be read", () => { db.down = true; }], ["is on its way (3 s)", () => { db.slow = 3000; }]] as const)
  it(`"Use in a new rule" for the list Drinks while the library ${how}`, async () => {
    put("Drinks", ["KO", "PEP", "MCD", "WMT", "COST"]); set();
    await show("/rule/rules/new?list=Drinks"); await wait(1300);
    const b = btn(/An empty rule/); await act(async () => { b?.click(); }); await wait(60);
    expect(b && !b.disabled && !draft().includes("universe_list_id")).toBeFalsy();
  });
it("Rules: the library cannot be read", async () => {
  put("Drinks", ["KO", "PEP", "MCD", "WMT", "COST"]); db.down = true;
  await show("/rule/rules"); await wait(1500);
  const card = [...document.querySelectorAll('[aria-label="My stock lists"]')].filter(vis).map((e) => e.textContent).join("|");
  expect(card).not.toContain("Make a list");
});
