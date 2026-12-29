// R41-PHONE-4: a picked theme is saved, the answer is lost, "Save as a list" again: two lists of the same stocks.
import { act, fireEvent, screen } from "@testing-library/react-native";
import * as router_ from "expo-router";
import { forgetDrafts } from "@kaibot/shared/profiles/builder/drafts";
import { ListsScreen } from "../rules/ListsScreen";
import { draw, makeFrame } from "../testkit/render";
import * as webapi from "../webapi";

type Answer = unknown | ((a: Record<string, unknown>) => unknown);
const server = webapi as unknown as { __answers: Record<string, Answer>; __calls: [string, Record<string, unknown>][] };
jest.mock("../webapi", () => {
  const core = jest.requireActual("../../../web/src/lib/apiCore");
  const answers: Record<string, unknown> = {}, calls: unknown[] = [];
  const call = async (fn: string, args: Record<string, unknown> = {}) => {
    calls.push([fn, args]);
    if (!(fn in answers)) return { data: null, error: { code: "PGRST202", message: "Could not find the function" } };
    try { const a = answers[fn]; return { data: typeof a === "function" ? await a(args) : a, error: null }; } catch (e) { return { data: null, error: e }; }
  };
  const rpc = core.rpcOn(call);
  return { __esModule: true, __answers: answers, __calls: calls, api: { ...core.makeApi(call), runTickerCheck: async () => null, stockSummary: async () => null },
    optionalRpc: (fn: string, a?: Record<string, unknown>) => core.optional(() => rpc(fn, a)), supa: { functions: { invoke: async () => ({ data: answers["rule-draft"] ?? null, error: null }) } } };
});
const route = (router_ as unknown as { __route: { path: string; params: Record<string, string> } }).__route;

beforeEach(() => { localStorage.clear(); forgetDrafts(); route.params = { themes: "1" }; });
test("R41-PHONE-4: a theme saved again after a lost answer is one list", async () => {
  let lists: { name: string; updated_at: null; symbols: string[] }[] = [], n = 0;
  Object.assign(server.__answers, { kb_rules: () => ({ rules: [], budget: null, menu: null, lists: [], max_rules: 50 }), kb_ticker_lists: () => ({ max_tickers: 40, max_lists: 20, min_only: 5, lists }),
    kb_check_ticker: (a: { p_symbol: string }) => ({ symbol: a.p_symbol, status: "accepted", reason: null, etf: null, in_catalogue: true, name: null }),
    // kb_save_ticker_list saves by name; the first answer never reaches the phone
    kb_save_ticker_list: (a: { p_name: string; p_symbols: string[] }) => { lists = [...lists.filter((l) => l.name !== a.p_name), { name: a.p_name, updated_at: null, symbols: a.p_symbols }]; if (!n++) throw new TypeError("Network request failed"); return { ok: true }; } });
  await draw(<ListsScreen />, { frame: makeFrame() });
  await fireEvent.press(await screen.findByRole("button", { name: /^Hyperscalers/ })); await fireEvent.press(screen.getByRole("button", { name: "Add to my pick" })); await fireEvent.press(screen.getByRole("button", { name: "Done" }));
  await fireEvent.press(await screen.findByRole("button", { name: "Save as a list" })); await act(async () => { await new Promise((r) => setTimeout(r, 50)); });
  await fireEvent.press(await screen.findByRole("button", { name: "Save as a list" })); await act(async () => { await new Promise((r) => setTimeout(r, 50)); });
  expect(lists).toHaveLength(1);
});
