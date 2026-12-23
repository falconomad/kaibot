// Audit 8, round 2, on the phones: an amber "Heads up" while the daily prices are held (W9-2); a re-read that fails with any
// error is "not known", in the header and on Safety (W9-5, W9-3); no coloured fill behind rows, cards or groups (W9-4).
import { readFileSync, readdirSync } from "node:fs";
import { join } from "node:path";
import { act, fireEvent, screen, waitFor } from "@testing-library/react-native";
import { RunProvider, useFrame } from "../run";
import { SafetyScreen } from "../safety/SafetyScreen";
import { overview } from "../testkit/fixtures";
import { draw, makeFrame } from "../testkit/render";
import { AppHeader } from "../ui/AppHeader";
import { api } from "../webapi";

jest.mock("../webapi", () => { const never = jest.fn(() => new Promise(() => {})); return { api: { command: jest.fn(), book: jest.fn(async () => null), health: jest.fn(), overview: jest.fn(), runs: jest.fn(), deadmanState: never, llmBudget: never, summarySpend: never, multidayPlan: never }, optionalRpc: jest.fn(async () => null) }; });
const health = api.health as jest.Mock;
const NOW = Date.parse("2026-12-23T17:40:00Z"); // Wed, 12:40 in New York
beforeEach(() => { jest.useFakeTimers({ now: NOW, doNotFake: ["setTimeout", "clearTimeout", "setInterval", "clearInterval", "setImmediate", "clearImmediate", "queueMicrotask", "nextTick", "performance", "requestAnimationFrame", "cancelAnimationFrame"] }); localStorage.clear(); });
afterEach(() => { jest.useRealTimers(); });
const HELD = [{ session: "2026-12-22", rules: ["trend_momentum"], held: true, why: "the daily prices are held for a person's check" }];
const beats = (age: number, md: object = {}) => [{ process: "engine", ts: new Date(NOW - age * 1000).toISOString(), detail: { state: "managing", lease: "held", trading_state: "active", entry_block: null, account_clean: true,
  multi_day: { book: "open", rules: { trend_momentum: { last_decision: "2026-12-22", standing: { state: "due", decided: "2026-12-22", fill_session: "2026-12-23" } } }, ...md } } },
  { process: "watchdog", ts: new Date(NOW - age * 1000).toISOString(), detail: { state: "watching" } }] as never[];
const H = (age: number, md?: object) => ({ now: new Date(NOW).toISOString(), heartbeat: beats(age, md), halts: [], events: [], pending_commands: [], deadman: { armed: false, jobs: [], runs: [] } });
/** Every word on the screen, and what a screen reader says. */
type Node = { props?: { accessibilityLabel?: string }; children?: unknown[] | null } | string | null;
const words = (n: Node | Node[]): string => (typeof n === "string" ? n : Array.isArray(n) ? n.map(words).join("") : n ? ` ${n.props?.accessibilityLabel ?? ""} ${words((n.children ?? []) as Node[])}` : "");
const all = () => words(screen.toJSON() as unknown as Node);

test("held prices: Safety's card and the header are amber, and today's orders are said first", async () => {
  health.mockResolvedValue(H(5, { data_late: HELD }));
  const o = overview({ heartbeat: beats(5, { data_late: HELD }) });
  await draw(<SafetyScreen />, { frame: makeFrame(o) });
  expect(await screen.findByRole("button", { name: /^Heads up\. The next decision waits for your check of the daily prices\./ })).toBeTruthy();
  expect(screen.getByLabelText(/^Trading: Heads up — the next decision waits for your check of the daily prices/)).toBeTruthy();
  expect(all()).toContain("Next: orders go out today at 15:50 ET");
  expect(all()).toContain("takes its next decision once you have checked them");
  expect(all()).not.toMatch(/All good|nothing blocks/);
});

test("health fails with an error answer after a while: not known, never 'not running'", async () => {
  health.mockResolvedValueOnce(H(100)).mockRejectedValue(Object.assign(new Error("sorry, too many clients already"), { code: "53300" }));
  const { qc } = await draw(<SafetyScreen />, { frame: makeFrame(overview({ heartbeat: beats(5) })) });
  await screen.findByText("Safety checks", { includeHiddenElements: true });
  await act(async () => { await qc.refetchQueries({ queryKey: ["health"] }).catch(() => {}); });
  expect(await screen.findByRole("button", { name: /^Not known\. kaibo's database answered with an error\./ })).toBeTruthy();
  expect(all()).not.toMatch(/Not running|Not reporting|until the engine runs again|It cannot send orders/);
  await fireEvent.press(screen.getByTestId("status"));
  expect(await screen.findByText(/^State unknown — kaibo's database answered with an error/)).toBeTruthy();
});

test("offline: the weekly row says its last decision, not 'until the engine runs again'", async () => {
  health.mockResolvedValue(H(200));
  const f = makeFrame(overview({ heartbeat: beats(200) }));
  await draw(<SafetyScreen />, { frame: { ...f, ctx: { ...f.ctx, link: { offline: true, dbDown: false, since: NOW } } } });
  expect(await screen.findByRole("button", { name: /^Not known\. Connection lost\./ })).toBeTruthy();
  expect(all()).not.toContain("until the engine runs again");
  expect(all()).toContain("Last: after the close of");
});

function Probe() { const f = useFrame(); return f ? <AppHeader /> : null; }
test("the header: the overview's re-read fails with an error answer", async () => {
  const run = makeFrame().ctx.run;
  (api.runs as jest.Mock).mockResolvedValue([run]); health.mockResolvedValue(H(100));
  (api.overview as jest.Mock).mockResolvedValueOnce(overview({ heartbeat: beats(100) })).mockRejectedValue(Object.assign(new Error("JWT expired"), { code: "PGRST301" }));
  const { qc } = await draw(<RunProvider on><Probe /></RunProvider>);
  await waitFor(() => expect(screen.queryByLabelText(/^Trading: /)).toBeTruthy());
  await act(async () => { await qc.refetchQueries({ queryKey: ["overview"] }).catch(() => {}); });
  await waitFor(() => expect(screen.getByLabelText(/^Trading: State unknown — kaibo's database answered with an error/)).toBeTruthy());
  expect(all()).toContain("kaibo's database answered with an error:");
  expect(all()).not.toMatch(/needs you|Not running/);
});

/** What may carry a tint: small marks and drawn things, by the file and the words of its line. */
const MAY = [/radius\.pill|borderRadius: \d+|MARK \/ 2|width: (MARK|size|box|32|36|28|26|30)\b|height: 6,|StyleSheet\.absoluteFill|position: "absolute"|<LinearGradient id=/,
  /src\/ui\/AppHeader\.tsx.*lossTint/, /src\/ui\/States\.tsx.*borderBottomWidth/, // the two notice strips under the header
  /<(IconChip|StepPath)\b/, /src\/(theme|ui\/Pill|trade\/Ladder)\.tsx/, /style=\{\[\{ width: 64/, /src\/rules\/pics\.tsx/, /src\/rules\/BuilderPin\.tsx/, /src\/rules\/DescribeIdea\.tsx/, /src\/rules\/ExperimentScreen\.tsx.*MAX/]; // the builder's pictures and phrases
test("no tint or gradient behind a row, a card or a group", () => {
  const root = join(__dirname, ".."), files = (readdirSync(root, { recursive: true }) as string[]).filter((f) => f.endsWith(".tsx") && !f.includes("__tests__"));
  const left = files.flatMap((f) => readFileSync(join(root, f), "utf8").split("\n").map((l, i) => [`src/${f}:${i + 1}`, l] as const))
    .filter(([, l]) => /[a-z]Tint\b|\.ht\b|\.tint\b|backgroundColor:[^,}]*\b[a-z]\.t\b|<LinearGradient\b/.test(l)).filter(([at, l]) => !MAY.some((m) => m.test(`${at} ${l}`))).map(([at, l]) => `${at} ${l.trim().slice(0, 90)}`);
  expect(left).toEqual([]);
});
