// R10-APP-1 on the phones: the same table as the web's (apps/web/src/carriedweek.dom.test.tsx), with the engine's own rows, on Portfolio and
// Activity. Every state of the week at the four moments where the words change, and what a page of the evening after says.
import { screen } from "@testing-library/react-native";
import { MOMENTS, SAID, type When, momentOf, seedsOf } from "../../../web/src/lib/carried.week.testkit";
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
const said = () => words(screen.toJSON() as Node).replace(/\s+/g, " ").replace(/ ([,·])(?=\S)/g, "$1");

const WHEN: When[] = ["Thu 15:52", "Thu 20:30", "Fri 10:31", "Fri 15:52"];
test.each(Object.keys(SAID))("R10-APP-1: %s", async (v) => {
  expect(MOMENTS).toEqual(expect.arrayContaining(WHEN));
  for (const w of WHEN) {
    const m = momentOf(v, w), run = { ...RUN, id: 3, status: m.status } as typeof RUN, [xom, nee, plan] = SAID[v][w];
    jest.useFakeTimers({ now: new Date(m.now), doNotFake: ["setTimeout", "clearTimeout", "setInterval", "clearInterval", "setImmediate", "clearImmediate", "queueMicrotask", "nextTick", "performance", "requestAnimationFrame", "cancelAnimationFrame"] });
    const o = { ...overview(), run, ledger: m.ledger, heartbeat: [{ process: "engine", ts: m.now, detail: { state: "idle", trading_state: m.block ? "reducing_only" : "active", entry_block: m.block } }] } as never;
    const p = await draw(<PortfolioScreen />, { frame: makeFrame(o, run), seeds: seedsOf(m) }), list = said(), i = list.indexOf("At the close of"); await p.unmount();
    for (const [s, row] of [["XOM", xom], ["NEE", nee]]) if (row) for (const part of [s, ...row.split(/ (?=filled$|carried$|\d of \d bought$|not filled$|not filled so far$|not sent)/)]) expect(list.slice(i)).toContain(part);
    if (!xom && !nee) expect(i).toBe(-1);
    if (/not sent/.test(xom)) expect(list).not.toContain("sent again");
    const a = await draw(<ActivityScreen />, { frame: makeFrame(o, run), seeds: seedsOf(m) });
    expect(screen.getByText(`Last plan (Wed 16 Dec): ${plan}`)).toBeTruthy(); await a.unmount();
  }
});
