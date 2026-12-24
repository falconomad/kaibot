// @vitest-environment jsdom
// Audit 8, round 10: the list editor saves by name, so a save must never land on another list, nor swallow what was typed while
// its answer was on the way.
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { Activity, act } from "react";
import { createRoot, type Root } from "react-dom/client";
import { afterEach, beforeEach, expect, it } from "vitest";
import type { SavedList, TickerCheck } from "../tickers";
import { NEW_LIST, makeListHooks, nameTaken, type ListEditor, type ListsApi } from "./useLists";

const row = (name: string, s: string[]) => ({ name, updated_at: name + s.join(), symbols: s.map((symbol) => ({ symbol, status: "accepted", in_catalogue: true })) }) as unknown as SavedList;
const db = { lists: [] as SavedList[], saves: [] as [string, string[]][], slow: false, lose: false, unread: false, go: () => {} };
const api: ListsApi = {
  tickerLists: async () => { if (db.unread) throw new Error("canceling statement"); return { lists: db.lists }; },
  saveTickerList: async (n, s) => {
    db.saves.push([n, s]);
    if (db.slow) await new Promise<void>((r) => { db.go = r; });
    db.lists = [...db.lists.filter((l) => l.name !== n), row(n, s)];
    if (db.lose) { db.lose = false; throw new TypeError("Failed to fetch"); }
    return { ok: true };
  },
  deleteTickerList: async (n) => { if (db.slow) await new Promise<void>((r) => { db.go = r; }); if (db.lose) { db.lose = false; throw new TypeError("Failed to fetch"); } db.lists = db.lists.filter((l) => l.name !== n); return {}; },
  checkTicker: async (symbol) => ({ symbol, status: "accepted", reason: null, in_catalogue: true }) as unknown as TickerCheck,
  runTickerCheck: async () => null,
};
const hooks = makeListHooks(api, async () => ({ rules: [] }) as never), { useListEditor } = hooks;
let ed: ListEditor, root: Root;
const Editor = () => { ed = useListEditor(); return null; };
const doing = async (fn: () => unknown) => { await act(async () => { await fn(); }); await act(async () => { await new Promise((r) => setTimeout(r, 15)); }); };
const held = (n: string) => (db.lists.find((l) => l.name === n)?.symbols ?? []).map((s) => (typeof s === "string" ? s : s.symbol)).join();
const shown = () => ed.items.map((i) => i.symbol).join();
beforeEach(async () => {
  (globalThis as { IS_REACT_ACT_ENVIRONMENT?: boolean }).IS_REACT_ACT_ENVIRONMENT = true;
  Object.assign(db, { lists: [row("A", ["AAPL", "MSFT"]), row("B", ["JPM", "BAC"])], saves: [], slow: false, lose: false, unread: false });
  root = createRoot(document.body.appendChild(document.createElement("div")));
  await doing(() => root.render(<QueryClientProvider client={new QueryClient()}><Editor /></QueryClientProvider>));
});
afterEach(() => { act(() => root.unmount()); });

it("a new or a renamed list never replaces another one of that name", async () => {
  await doing(() => ed.pick(null)); await doing(() => { ed.setName("A"); ed.addSymbol("KO"); });
  await doing(() => ed.saveList());
  expect(db.saves).toEqual([]); expect(held("A")).toBe("AAPL,MSFT"); expect(ed.save).toEqual({ kind: "error", text: nameTaken("A") });
  await doing(() => ed.setName("C")); await doing(() => ed.saveList());
  expect(held("C")).toBe("KO"); expect(ed.save.kind).toBe("saved");
  await doing(() => ed.setName("B")); await doing(() => ed.saveList());
  expect(held("B")).toBe("JPM,BAC"); expect(ed.save.kind).toBe("error");
});
it("a list made on another device since the page opened counts too", async () => {
  await doing(() => ed.pick(null)); await doing(() => { ed.setName("New"); ed.addSymbol("KO"); });
  db.lists = [...db.lists, row("New", ["XOM"])];
  await doing(() => ed.saveList());
  expect(held("New")).toBe("XOM");
});
it("the answer to a first save was lost: pressing again saves it, it is no other list", async () => {
  await doing(() => ed.pick(null)); await doing(() => { ed.setName("New"); ed.addSymbol("KO"); });
  db.lose = true;
  await doing(() => ed.saveList());
  expect(ed.save.kind).toBe("error");
  await doing(() => ed.addSymbol("PEP")); await doing(() => ed.saveList());
  expect(held("New")).toBe("KO,PEP"); expect(ed.save.kind).toBe("saved");
});
it("a ticker added while the save is on its way stays, and is not called saved", async () => {
  await doing(() => ed.pick(ed.saved[0])); await doing(() => ed.addSymbol("KO"));
  db.slow = true;
  await doing(() => { void ed.saveList(); });
  await doing(() => ed.addSymbol("PEP"));
  expect(ed.save.kind).toBe("saving");
  await doing(() => ed.saveList()); // a second press meanwhile sends nothing
  await doing(() => db.go());
  expect(db.saves).toHaveLength(1); expect(shown()).toBe("AAPL,MSFT,KO,PEP"); expect(ed.save.kind).toBe("idle"); expect(ed.same).toBe(false);
  db.slow = false;
  await doing(() => ed.saveList());
  expect(held("A")).toBe("AAPL,MSFT,KO,PEP"); expect(ed.save.kind).toBe("saved"); expect(ed.same).toBe(true);
});
it("another list opened before the answer keeps its own name and stocks", async () => {
  await doing(() => ed.pick(ed.saved[0])); await doing(() => ed.addSymbol("KO"));
  db.slow = true;
  await doing(() => { void ed.saveList(); });
  const go = db.go;
  await doing(() => ed.pick(ed.saved.find((l) => l.name === "B")!));
  await doing(() => go());
  expect([ed.sel, ed.name, shown(), ed.save.kind]).toEqual(["B", "B", "JPM,BAC", "idle"]);
  expect(held("A")).toBe("AAPL,MSFT,KO"); expect(held("B")).toBe("JPM,BAC");
});
it("the lists can't be read: a new name is not saved at all, the open list still is", async () => {
  await doing(() => ed.pick(null)); await doing(() => { ed.setName("B"); ed.addSymbol("KO"); });
  db.unread = true;
  await doing(() => ed.saveList());
  expect(db.saves).toEqual([]); expect(ed.save.kind).toBe("error");
  db.unread = false; await doing(() => ed.pick(ed.saved[0])); await doing(() => ed.addSymbol("KO"));
  db.unread = true;
  await doing(() => ed.saveList());
  expect(held("A")).toBe("AAPL,MSFT,KO");
});
it("saved, renamed and renamed back: the first list is another one by now", async () => {
  await doing(() => ed.pick(null)); await doing(() => { ed.setName("X"); ed.addSymbol("KO"); }); await doing(() => ed.saveList());
  await doing(() => { ed.setName("Y"); ed.addSymbol("PEP"); }); await doing(() => ed.saveList());
  await doing(() => { ed.setName("X"); ed.addSymbol("MCD"); }); await doing(() => ed.saveList());
  expect(held("X")).toBe("KO"); expect(ed.save).toEqual({ kind: "error", text: nameTaken("X") });
});
it("the answer to a delete leaves the list opened meanwhile alone", async () => {
  await doing(() => ed.pick(ed.saved[0]));
  db.slow = true;
  await doing(() => { void ed.deleteList(); });
  await doing(() => ed.pick(ed.saved.find((l) => l.name === "B")!)); await doing(() => ed.addSymbol("KO"));
  await doing(() => db.go());
  expect([ed.sel, shown(), ed.del.kind]).toEqual(["B", "JPM,BAC,KO", "idle"]);
});
it("the answer to a delete does not touch the question asked for another list, nor does its refusal", async () => {
  await doing(() => ed.pick(ed.saved[0]));
  db.slow = true;
  await doing(() => { void ed.deleteList(); });
  await doing(() => ed.pick(ed.saved.find((l) => l.name === "B")!)); await doing(() => ed.askDelete());
  await doing(() => db.go());
  expect(ed.del.kind).toBe("confirm");
  await doing(() => { void ed.deleteList(); });
  await doing(() => ed.pick(null)); db.lose = true;
  await doing(() => db.go());
  expect([ed.sel, ed.del.kind]).toEqual([NEW_LIST, "idle"]);
});
it("left() forgets the name of the last save, not the list", async () => {
  await doing(() => ed.pick(ed.saved[0])); await doing(() => ed.setName("A2")); await doing(() => ed.saveList());
  expect([ed.sel, ed.landed]).toEqual(["A2", "A2"]);
  await doing(() => ed.left());
  expect([ed.sel, ed.landed, ed.save.kind]).toEqual(["A2", null, "saved"]);
});
it("a save that ends while its page rests under another tab is there when the page is back", async () => {
  const qc = new QueryClient(), page = (mode: "visible" | "hidden") => root.render(<QueryClientProvider client={qc}><Activity mode={mode}><Editor /></Activity></QueryClientProvider>);
  await doing(() => page("visible"));
  await doing(() => ed.pick(ed.saved[0])); await doing(() => ed.addSymbol("KO"));
  db.slow = true;
  await doing(() => { void ed.saveList(); });
  expect(ed.save.kind).toBe("saving");
  await doing(() => page("hidden")); await doing(() => db.go()); await doing(() => page("visible"));
  expect([ed.save.kind, ed.landed, ed.same]).toEqual(["saved", "A", true]);
});
it("themes are not saved while the names in use can't be read", async () => {
  let pick!: ReturnType<typeof hooks.useThemePick>;
  const Pick = () => { pick = hooks.useThemePick({ t: { label: "Drinks", symbols: ["KO", "PEP"] } } as never, () => {}); return null; };
  await doing(() => root.render(<QueryClientProvider client={new QueryClient()}><Pick /></QueryClientProvider>));
  await doing(() => pick.toggle("t"));
  db.unread = true;
  await doing(() => pick.saveIt());
  expect(db.saves).toEqual([]); expect(pick.save.kind).toBe("error");
  db.unread = false; await doing(() => pick.saveIt());
  expect(db.saves).toHaveLength(1);
});
