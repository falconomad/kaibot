// #2119 on the phones (web pausedoubt.dom.test.tsx): while a resume may still apply, no screen calls the run paused for
// certain: the header's strip, the note under it, Home, Settings and Safety follow the one flag of the two controls.
import { fireEvent, screen, waitFor } from "@testing-library/react-native";
import type { ReactElement } from "react";
import type { Overview, Run } from "@kaibot/shared/types";
import { Held } from "../Held";
import { HomeScreen } from "../home/HomeScreen";
import { RunProvider } from "../run";
import { SafetyScreen } from "../safety/SafetyScreen";
import { SettingsScreen } from "../settings/SettingsScreen";
import { RUN, overview } from "../testkit/fixtures";
import { draw } from "../testkit/render";
import { api } from "../webapi";

const { __route } = jest.requireMock("expo-router");
jest.mock("../webapi", () => {
  const never = () => new Promise(() => {}), own: Record<string, jest.Mock> = { command: jest.fn(), overview: jest.fn(), runs: jest.fn(), health: jest.fn() };
  return { optionalRpc: jest.fn(async () => null), api: new Proxy(own, { get: (t, k: string) => t[k] ?? never }) };
});
const PAUSED: Run = { ...RUN, status: "paused" }, NOON = Date.parse("2026-12-23T17:00:00Z");
const beat = () => ({ process: "engine", ts: new Date().toISOString(), detail: { state: "managing", lease: "held", trading_state: "active", entry_block: null, account_clean: true,
  multi_day: { book: "open", rules: { trend_momentum: { standing: { state: "met", decided: "2026-12-15", fill_session: "2026-12-16", sent_on: "2026-12-16" }, last_decision: "2026-12-15" } } } } as never });
const ov = (): Overview => overview({ run: PAUSED, heartbeat: [beat()] });
/** Every line that says it for certain. */
const CERTAIN = /Buying paused|paused by you|run is paused|run paused|It is paused|paused \(no new entries\)|Paused ·|will not buy/;
beforeEach(() => {
  jest.useFakeTimers({ now: NOON, doNotFake: ["nextTick", "setImmediate", "queueMicrotask", "setTimeout", "clearTimeout", "setInterval", "clearInterval"] });
  localStorage.clear(); (api.command as jest.Mock).mockReset().mockResolvedValue({ queued: true });
  (api.runs as jest.Mock).mockImplementation(async () => [PAUSED]); (api.overview as jest.Mock).mockImplementation(() => new Promise(() => {}));
  (api.health as jest.Mock).mockImplementation(async () => ({ now: new Date().toISOString(), heartbeat: [beat()], halts: [], events: [], pending_commands: [], deadman: { armed: false, jobs: [], runs: [] } }));
});
afterEach(() => { __route.path = "/"; __route.params = {}; jest.useRealTimers(); });
const open = (path: string, ui: ReactElement) => { __route.path = path; __route.params = path === "/settings" ? { s: "runs" } : {}; return draw(<RunProvider><Held>{ui}</Held></RunProvider>, { seeds: [{ key: ["runs"], data: [PAUSED] }, { key: ["overview", RUN.id], data: ov() }] }); };
/** All words on the screen, those for a screen reader too. */
const words = () => { const out: string[] = [], walk = (n: unknown): void => { if (typeof n === "string") out.push(n); else if (Array.isArray(n)) { n.forEach(walk); } else if (n && typeof n === "object") { const x = n as { props?: { accessibilityLabel?: string }; children?: unknown }; if (x.props?.accessibilityLabel) out.push(x.props.accessibilityLabel); walk(x.children); } }; walk(screen.toJSON()); return out.join(" "); };
const resume = async () => {
  const p = await open("/safety", <SafetyScreen />); await screen.findByTestId("status");
  jest.setSystemTime(Date.now() + 2_000); await fireEvent.press(screen.getByTestId("pause"));
  await waitFor(() => expect(api.command).toHaveBeenCalledWith("resume", { expected_run: RUN.id }, expect.any(String)));
  await waitFor(() => expect(words()).toContain("Resume sent")); await p.unmount();
};
const SCREENS: [string, string, () => ReactElement, RegExp[]][] = [
  ["Home", "/", () => <HomeScreen />, [/Next: buying may be paused or on/, /A resume was asked for: buying may be paused or on/]],
  ["Settings", "/settings", () => <SettingsScreen />, [/Heads up:.*A resume was asked for: buying may be paused or on/, /buying may be paused or on; no level change is scheduled/, /· buying may be paused or on\. Mon 16 Nov/]],
  ["Safety", "/safety", () => <SafetyScreen />, [/Weekly decision.*Next: buying may be paused or on; sales still go out/, /Not known yet.*A resume was asked for: buying may be paused or on/]],
];
test.each(SCREENS)("%s: paused for certain before it, not known after it, also three minutes on", async (name, path, ui, said) => {
  const ready = async () => { if (name === "Safety") await screen.findByTestId("status");
    // a run's profile is named once it is read (R1-WEBSITE-5), and the line under test has it
    if (name === "Settings") await waitFor(() => expect(words()).toContain("kaibo default ·"));
    // Home draws its first figures together, and the book never answers here: it waits its 2.5 s, no longer
    if (name === "Home") await waitFor(() => expect(words()).not.toContain("Loading Home"), { timeout: 4_000 }); };
  const before = await open(path, ui()); await ready();
  expect(words()).toMatch(/Trading: Selling only — paused by you/); await before.unmount();
  await resume();
  for (const ms of [1_000, 180_000]) {
    jest.setSystemTime(Date.now() + ms);
    const p = await open(path, ui()); await ready();
    expect(words()).not.toMatch(CERTAIN);
    expect(words()).toMatch(/Trading: Not known yet — buying may be paused or on/);
    for (const x of said) expect(words()).toMatch(x);
    await p.unmount();
  }
}, 20_000);
test("Safety with a frame that says paused: the flag of its own controls goes into the status card, the notes and the weekly decision", async () => {
  await resume(); jest.setSystemTime(Date.now() + 180_000);
  const { makeFrame } = jest.requireActual("../testkit/render"); __route.path = "/safety";
  await draw(<SafetyScreen />, { frame: makeFrame(ov(), PAUSED) }); await screen.findByTestId("status");
  // the header is the frame's own, handed over by the test as it was
  expect(words().replace("Trading: Selling only — paused by you", "")).not.toMatch(CERTAIN); expect(words()).toContain("Next: buying may be paused or on; sales still go out");
});
