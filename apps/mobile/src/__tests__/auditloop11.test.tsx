// Audit loop, round 11 on the phones: the same tables as the web's (apps/web/src/auditloop11.dom.test.tsx).
import { fireEvent, screen } from "@testing-library/react-native";
import { parseBook } from "@kaibot/shared/book";
import { PART_SAID, partWeek } from "../../../web/src/auditloop11.testkit";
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
const at = (iso: string) => jest.useFakeTimers({ now: new Date(iso), doNotFake: ["setTimeout", "clearTimeout", "setInterval", "clearInterval", "setImmediate", "clearImmediate", "queueMicrotask", "nextTick", "performance", "requestAnimationFrame", "cancelAnimationFrame"] });

test.each(PART_SAID)("R11-APP-1: an order filled in part is never called filled: %s, older database: %s", async (step, older, rows) => {
  const w = partWeek(step, older), run = { ...RUN, id: 7 } as typeof RUN; at(w.now);
  const o = { ...overview(), run, heartbeat: [{ process: "engine", ts: w.now, detail: { state: "managing", trading_state: "active", entry_block: null } }] } as never;
  const seeds = [{ key: ["health"], data: { now: w.now, events: w.events, heartbeat: [], halts: [], pending_commands: [], deadman: { armed: true, jobs: [], runs: [] } } }, { key: ["md-plan", 7], data: w.plan }, { key: ["book", 7], data: parseBook(w.book, 7) },
    { key: ["trades", 7, 0], data: { total: 0, rows: [] } }, { key: ["tape", 7], data: { pages: [w.tape], pageParams: [undefined] } }, { key: ["md-sold", 7, 50], data: [] }];
  const p = await draw(<PortfolioScreen />, { frame: makeFrame(o, run), seeds }), all = said(), list = all.slice(all.indexOf("At the close of Wed 16 Dec")); await p.unmount();
  for (const [symbol, line, tag] of rows) { const i = list.indexOf(line, list.indexOf(symbol)); expect(i).toBeGreaterThan(0); expect(list.slice(i + line.length).trim().startsWith(tag)).toBe(true); }
  await draw(<ActivityScreen />, { frame: makeFrame(o, run), seeds }); expect(said()).not.toContain("all filled");
  if (step === "closed") expect(said()).toContain("1 sold, 2 bought · 2 filled in part");
  await fireEvent.press(screen.getByText(/^Decided:/)); for (const [, , tag] of rows) expect(said()).toContain(tag);
});
