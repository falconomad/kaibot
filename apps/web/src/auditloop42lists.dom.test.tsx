// @vitest-environment jsdom
// Round 42: a list opened in Stock lists, changed elsewhere (the rule builder, the phone), opened again from its row.
import { act } from "react";
import { afterEach, beforeEach, expect, it, vi } from "vitest";
import { client, mount, reducedMotionOn, unmount } from "./a11y/dom";
import { ctxFor, paperRun } from "./pages/testkit";
import { Route, useNavigate } from "react-router-dom";
import { StockLists } from "./pages/StockLists";
import { Rules } from "./pages/Rules";
import { KeptPages } from "./components/KeptPages";
type L = { id: number; name: string; symbols: { symbol: string; status: string; in_catalogue?: boolean }[]; updated_at: string };
const db = vi.hoisted(() => ({ lists: [] as L[], saves: [] as { name: string; symbols: string[] }[], reads: 0, saveMs: 0, readMs: 0, rulesMs: 0, readFails: false }));
const put = (name: string, symbols: string[]) => { const old = db.lists.find((l) => l.name === name); db.lists = [...db.lists.filter((l) => l.name !== name), { id: old?.id ?? 100 + db.lists.length, name, updated_at: `t${Math.random()}`, symbols: symbols.map((s) => ({ symbol: s, status: "accepted", in_catalogue: true })) }]; };
vi.mock("./lib/api", async () => {
  const kit = await import("./pages/testkit-api"); const never = () => new Promise<never>(() => {});
  const api = { getConfig: async () => ({}), tickerLists: async () => { await new Promise((r) => setTimeout(r, db.readMs)); if (db.readFails) throw new Error("Failed to fetch"); return ({ max_tickers: 40, max_lists: 20, min_only: 5, lists: db.lists.map(({ id: _i, ...l }) => l) }); },
    checkTicker: async (symbol: string) => ({ symbol, status: "accepted", reason: null, in_catalogue: true }), runTickerCheck: async () => null,
    saveTickerList: async (name: string, symbols: string[]) => { db.saves.push({ name, symbols }); await new Promise((r) => setTimeout(r, db.saveMs)); const old = db.lists.find((l) => l.name === name); db.lists = [...db.lists.filter((l) => l.name !== name), { id: old?.id ?? 9, name, updated_at: `s${db.saves.length}`, symbols: symbols.map((s) => ({ symbol: s, status: "accepted", in_catalogue: true })) }]; return { ok: true, name, symbols }; }, historyStatus: async () => null };
  return { ...kit, api: new Proxy(api, { get: (t, k) => (k in t ? t[k as keyof typeof t] : never) }) };
});
vi.mock("./lib/rulesRpc", () => ({ rulesRpc: { rules: async () => { db.reads++; await new Promise((r) => setTimeout(r, db.rulesMs)); return { budget: { limit: 3, used: 0, left: 3 }, rules: [], lists: db.lists.map((l) => ({ id: l.id, name: l.name, size: l.symbols.length, usable: true })) }; } } }));
vi.mock("./profiles/rpc", async (orig) => { const { builderCaps } = await import("./profiles/builder/testkit-builder"); return { ...(await orig<object>()), profilesRpc: { list: async () => [], capabilities: async () => builderCaps(), sides: async () => [] } }; });
vi.mock("./profiles/custom/profilesRpc", async () => { const { builderCaps } = await import("./profiles/builder/testkit-builder"); return { profilesRpc: { capabilities: async () => builderCaps() } }; });
const { NewRule } = await import("./profiles/builder/index");

const ctx = ctxFor(paperRun({ level: "balanced" }));
let nav: (to: string) => void = () => {};
const Shell = () => { nav = useNavigate(); return <KeptPages context={ctx} />; };
const wait = (ms = 30) => act(async () => { await new Promise((r) => setTimeout(r, ms)); });
const to = async (p: string) => { await act(async () => { nav(p); }); await wait(60); };
const vis = (e: Element) => !e.closest('[style*="display: none"]');
const btn = (t: RegExp) => [...document.querySelectorAll<HTMLButtonElement>("button")].filter(vis).find((b) => t.test(b.textContent ?? ""));
const chips = () => [...document.querySelectorAll('[aria-label="Tickers in this list"] li .kb-chip-sym')].filter(vis).map((e) => e.textContent);
const show = async (path: string) => { await mount(<Shell />, { ctx, path, route: "/", children: <><Route path="rule/lists" element={<StockLists />} /><Route path="rule/rules" element={<Rules />} /><Route path="rule/rules/new" element={<NewRule />} /></> }); await wait(); };
beforeEach(() => { reducedMotionOn(); localStorage.clear(); db.lists = []; db.saves = []; db.reads = 0; db.saveMs = db.readMs = db.rulesMs = 0; db.readFails = false; });
afterEach(async () => { await unmount(); });

it("1: opened, left untouched, changed elsewhere, opened again", async () => {
  put("Mine", ["KO", "PEP", "MCD", "WMT", "COST"]);
  await show("/rule/lists"); await to("/rule/lists?list=Mine");
  await to("/rule/lists"); await to("/rule/rules");
  put("Mine", ["KO", "PEP", "MCD", "WMT", "COST", "NVDA", "AAPL"]); // the builder's "Save list and use it", or the phone
  await act(async () => { await client.invalidateQueries({ queryKey: ["tickerLists"] }); });
  await to("/rule/lists");
  await to("/rule/lists?list=Mine");
  expect(btn(/^Save changes$/)).toBeUndefined();
  expect(chips()).toContain("NVDA");
});
it("2: a new list, saved within half a minute, then Use in a new rule", async () => {
  await show("/rule/lists"); await to("/rule/lists?new=1");
  const set = (id: string, v: string) => act(async () => { const e = document.getElementById(id) as HTMLInputElement; Object.getOwnPropertyDescriptor(HTMLInputElement.prototype, "value")!.set!.call(e, v); e.dispatchEvent(new Event("input", { bubbles: true })); });
  await set("ml-name", "Drinks"); await set("ml-add", "KO, PEP, MCD, WMT, COST, "); await wait(100);
  await act(async () => { btn(/^Save list$/)?.click(); }); await wait(80);
  const a = [...document.querySelectorAll<HTMLAnchorElement>("a")].find((x) => /Use in a new rule/.test(x.textContent ?? ""))!;
  await act(async () => { a.click(); }); await wait(150);
  await act(async () => { btn(/An empty rule/)!.click(); }); await wait(60);
  expect(localStorage.getItem("kb.builder.drafts.v1")).toContain("universe_list_id");
});
it("4: a new list, then the Rules page", async () => {
  await show("/rule/lists"); await to("/rule/lists?new=1");
  const set = (id: string, v: string) => act(async () => { const e = document.getElementById(id) as HTMLInputElement; Object.getOwnPropertyDescriptor(HTMLInputElement.prototype, "value")!.set!.call(e, v); e.dispatchEvent(new Event("input", { bubbles: true })); });
  await set("ml-name", "Drinks"); await set("ml-add", "KO, PEP, MCD, WMT, COST, "); await wait(100);
  await act(async () => { btn(/^Save list$/)?.click(); }); await wait(80);
  await to("/rule/rules"); await wait(200);
  const card = [...document.querySelectorAll('[aria-label="My stock lists"]')].filter(vis).map((e) => e.textContent).join("|");
  expect(card).toContain("Drinks");
});
it("3: what was typed here stays when the list changes elsewhere", async () => {
  put("Mine", ["KO", "PEP", "MCD", "WMT", "COST"]);
  await show("/rule/lists"); await to("/rule/lists?list=Mine");
  await act(async () => { document.querySelector<HTMLButtonElement>('[aria-label="Remove KO"]')!.click(); });
  await to("/rule/lists"); put("Mine", ["KO", "PEP", "MCD", "WMT", "COST", "NVDA"]);
  await act(async () => { await client.invalidateQueries({ queryKey: ["tickerLists"] }); });
  await to("/rule/lists?list=Mine");
  expect(chips()).toEqual(["PEP", "MCD", "WMT", "COST"]);
});
const FIVE = ["KO", "PEP", "MCD", "WMT", "COST"];
const set = (id: string, v: string) => act(async () => { const e = document.getElementById(id) as HTMLInputElement; Object.getOwnPropertyDescriptor(HTMLInputElement.prototype, "value")!.set!.call(e, v); e.dispatchEvent(new Event("input", { bubbles: true })); });
const open = async () => { put("Mine", FIVE); await show("/rule/lists"); await to("/rule/lists?list=Mine"); };
const add = async (t: string) => { await set("ml-add", t + ", "); await wait(60); };
const click = (t: RegExp) => act(async () => { btn(t)!.click(); });
it("A: save under way, another page, back: the stocks saved are still there", async () => {
  await open(); await add("NVDA"); db.saveMs = 150; await click(/^Save changes$/);
  await to("/rule/rules"); await wait(200); // its answer came while the page was hidden
  db.readMs = 400; await to("/rule/lists?list=Mine");
  const seen = chips(); await wait(500);
  expect(seen).toContain("NVDA");
});
it("A2: the same, and one more stock is added at once and saved", async () => {
  await open(); await add("NVDA"); db.saveMs = 150; await click(/^Save changes$/);
  await to("/rule/rules"); await wait(200);
  db.readMs = 400; await to("/rule/lists?list=Mine"); await add("AAPL"); await wait(500);
  const b = btn(/^Save changes$/); await act(async () => { b?.click(); }); await wait(300);
  expect(db.saves.at(-1)!.symbols).toContain("NVDA");
});
it("A3: saved, the list's re-read fails, another page and back", async () => {
  await open(); await add("NVDA"); db.readFails = true; await click(/^Save changes$/); await wait(1500);
  await to("/rule/rules"); await to("/rule/lists?list=Mine"); await wait(100);
  expect(chips()).toContain("NVDA");
});
it("B: rules answer slowly after a save; another stock added and saved", async () => {
  await open(); db.rulesMs = 3000; await add("NVDA"); await click(/^Save changes$/); await wait(200);
  const n = db.saves.length; await add("AAPL"); const b = btn(/^Save changes$/);
  await act(async () => { b?.click(); }); await wait(100);
  expect(db.saves.length).toBe(n + 1);
});
it("C: a second save under way keeps its hold when the first one's reading ends: no third save overtakes it", async () => {
  await open(); await add("NVDA"); db.rulesMs = 300; await click(/^Save changes$/); await wait(60);
  db.saveMs = 1200; await add("AAPL"); await click(/^Save changes$/); await wait(400);
  await add("TSLA"); const n = db.saves.length; await act(async () => { btn(/^Save changes$/)?.click(); }); await wait(50);
  expect(db.saves).toHaveLength(n);
  await wait(1100); db.saveMs = 0; await click(/^Save changes$/); await wait(400);
  expect(db.saves.at(-1)!.symbols).toEqual([...FIVE, "NVDA", "AAPL", "TSLA"]);
});
