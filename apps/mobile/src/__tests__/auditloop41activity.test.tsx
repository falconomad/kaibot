// R41-PHONE-2: a decision's sheet that stays open over the close keeps the order states of the moment it was tapped.
import { act, fireEvent, screen } from "@testing-library/react-native";
import { ActivityScreen } from "../activity/ActivityScreen";
import { RUN, overview } from "../testkit/fixtures";
import { draw, makeFrame } from "../testkit/render";
jest.mock("../webapi", () => ({ optionalRpc: jest.fn(async () => null), api: new Proxy({}, { get: () => () => new Promise(() => {}) }) }));
afterEach(() => { jest.useRealTimers(); });
type Node = any; const words = (n: Node): string => (n == null ? "" : typeof n === "string" ? n : Array.isArray(n) ? n.map(words).join(" ") : words(n.children));
const said = () => words(screen.toJSON()).replace(/\s+/g, " ");
const plan = (state: string) => ({ rules: [{ rule: "trend_momentum", decided_after_close_of: "2026-12-15", fills_at_close_of: "2026-12-16", decided_at: "2026-12-15T22:10:00Z", decides: true, sell: [], buy_candidates: [], note: null,
  orders: [{ symbol: "NVDA", action: "buy", shares_now: 0, shares_target: 5, why: "entry", state, filled_qty: state === "filled" ? 5 : 0 }, { symbol: "XOM", action: "sell", shares_now: 4, shares_target: 0, why: "target_list", state: state === "filled" ? "refused" : state, filled_qty: 0 }] }] });
  test("R41-PHONE-2: an open decision sheet says what became of its orders", async () => {
    jest.useFakeTimers({ now: new Date("2026-12-16T20:52:00Z"), doNotFake: ["setTimeout", "setInterval", "setImmediate", "clearTimeout", "clearInterval", "clearImmediate", "queueMicrotask", "nextTick", "requestAnimationFrame", "cancelAnimationFrame", "performance"] });
    const run = { ...RUN, id: 7, status: "running" } as typeof RUN;
    const d = await draw(<ActivityScreen />, { frame: makeFrame({ ...overview(), run } as never, run), seeds: [{ key: ["md-plan", 7], data: plan("planned") }, { key: ["tape", 7], data: { pages: [[]], pageParams: [undefined] } }] });
    await fireEvent.press(screen.getByText(/^Decided:/)); const before = said();
    jest.setSystemTime(new Date("2026-12-16T21:20:00Z"));
    await act(async () => { d.qc.setQueryData(["md-plan", 7], plan("filled")); await new Promise((r) => setTimeout(r, 50)); });
    const after = said(); const cut = (s: string) => s.slice(s.indexOf("decided after") - 30);
    expect([cut(before).includes("refused by the broker"), cut(after).includes("refused by the broker")]).toEqual([false, true]);
  });
