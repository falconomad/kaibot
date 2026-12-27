// Audit loop, round 31 on the phones: the same tables as the web's (apps/web/src/auditloop31.dom.test.tsx).
import type { ReactElement } from "react";
import { fireEvent, screen } from "@testing-library/react-native";
import { setYearClock } from "@kaibot/shared/fmt";
import { CLOSE, TO_CLOSED, WHY, evening } from "../../../web/src/testkit.auditloop31";
import { ActivityScreen } from "../activity/ActivityScreen";
import { PortfolioScreen } from "../portfolio/PortfolioScreen";
import { RUN, overview } from "../testkit/fixtures";
import { draw, makeFrame } from "../testkit/render";

const { __route } = jest.requireMock("expo-router");
jest.mock("../webapi", () => ({ optionalRpc: jest.fn(async () => null), api: new Proxy({}, { get: () => () => new Promise(() => {}) }) }));
beforeEach(() => { localStorage.clear(); __route.params = {}; __route.path = "/"; });
afterEach(() => { jest.useRealTimers(); });
type Node = string | null | { children: Node[] | null } | Node[];
const words = (n: Node): string => (n === null ? "" : typeof n === "string" ? n : Array.isArray(n) ? n.map(words).join(" ") : (n.children ?? []).map(words).join(" "));
const said = () => words(screen.toJSON() as Node).replace(/\s+/g, " ");
async function open(el: ReactElement, w: ReturnType<typeof evening>) {
  jest.useFakeTimers({ now: new Date(w.now), doNotFake: ["setTimeout", "clearTimeout", "setInterval", "clearInterval", "setImmediate", "clearImmediate", "queueMicrotask", "nextTick", "performance", "requestAnimationFrame", "cancelAnimationFrame"] as never });
  setYearClock(() => new Date());
  const run = { ...RUN, id: 7, level: "balanced", amount_usd: 95_000 } as typeof RUN, o = { ...overview(), run, heartbeat: [{ process: "engine", ts: w.now, detail: { state: "managing", trading_state: "active", entry_block: null } }] } as never;
  return draw(el, { frame: makeFrame(o, run), seeds: w.seeds });
}

test.each(WHY.map((c) => [`${c.slice(0, 4).join(", ")}, under Closed: ${c[4]}`, c] as const))("R31-APP-2: %s", async (_n, [at, symbol, sold, why, closed, change]) => {
  const w = evening(at, change), days = [...new Set(w.tape.filter((x) => x.symbol === symbol && x.side === "sell").map((x) => String(x.ts).slice(0, 10)))].sort().reverse();
  await open(<ActivityScreen />, w); const list = said();
  expect(list).toContain(`· ${why}`); expect(list).not.toContain("· sold");
  await fireEvent.press(screen.getAllByText(`Sold ${symbol}`)[days.indexOf(sold)]);
  const sheet = said().slice(said().indexOf("Why it sold"));
  expect(sheet).toContain(`Why it sold ${why}`); expect(sheet.includes(TO_CLOSED)).toBe(closed);
});
test("R31-APP-2: Closed says why each holding was sold", async () => {
  __route.params = { show: "closed" }; await open(<PortfolioScreen />, evening("exits.end")); const page = said();
  expect(page.match(/longest time held · held/g)).toHaveLength(3); expect(page).toContain("stop loss · held"); expect(page).not.toMatch(/sold · held/);
});
test.each(CLOSE.map((c) => [`${c[0]}, ${c[2].length} orders`, c] as const))("R31-APP-1: %s say what was sold and what was not", async (_n, [at, on, orders, change]) => {
  await open(<PortfolioScreen />, evening(at, change)); const page = said(), list = page.slice(page.indexOf(`At the close of ${on}`));
  for (const [symbol, line, tag] of orders) expect(list).toContain(`${symbol} ${line} ${tag}`);
});
