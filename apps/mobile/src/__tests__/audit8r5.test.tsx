// Audit 8, round 5, on the phones: Safety's notes about the Mac, the web's own words (lib/macreport.ts, Safety.dom.test.tsx).
import { fireEvent, screen } from "@testing-library/react-native";
import { macNotes } from "@kaibot/shared/macreport";
import { SafetyScreen } from "../safety/SafetyScreen";
import { overview } from "../testkit/fixtures";
import { draw, makeFrame } from "../testkit/render";
import { api } from "../webapi";

jest.mock("../webapi", () => { const never = jest.fn(() => new Promise(() => {})); return { api: new Proxy({ health: jest.fn() } as Record<string, unknown>, { get: (t, k: string) => t[k] ?? never }), optionalRpc: jest.fn(async () => null) }; });

const show = async (mac: unknown) => {
  const heartbeat = [{ process: "engine", ts: new Date(Date.now() - 5_000).toISOString(), detail: { state: "managing", lease: "held", trading_state: "active", entry_block: null, account_clean: true, reconcile: { ok: true }, mac } }] as never;
  (api.health as jest.Mock).mockResolvedValue({ now: new Date().toISOString(), heartbeat, halts: [], events: [], deadman: { armed: true, jobs: [], runs: [] }, pending_commands: [] });
  const v = await draw(<SafetyScreen />, { frame: makeFrame(overview({ heartbeat })) });
  await screen.findByTestId("technical"); // the health answer is drawn
  return v;
};
const BAD = { alarms_off: ["engine", "daily", "release"], daily: { at: "2026-12-22T02:20:00Z", failed: ["backup", "fetch_daily"], why: ["offbox_permission"] } };

test.each([[0, "The Mac's alarms are off"], [1, "The Mac's nightly job failed"]])("Safety says it and what to do, in the web's words (note %i: %s)", async (i, title) => {
  await show(BAD);
  const n = macNotes({ mac: BAD })[i];
  expect(n.title).toBe(title);
  expect(screen.getByText(n.sub)).toBeTruthy();
  await fireEvent.press(screen.getByRole("button", { name: new RegExp(title) }));
  expect(await screen.findByText(n.head)).toBeTruthy();
  for (const x of n.text) expect(screen.getByText(x)).toBeTruthy();
  expect(screen.getByRole("header", { name: "What to do" })).toBeTruthy();
  n.steps.forEach((x, k) => expect(screen.getByText(`${k + 1}. ${x}`)).toBeTruthy());
});
test("a failure with nothing for the owner to do has no steps", async () => {
  await show({ daily: { ...BAD.daily, why: ["database"] } });
  await fireEvent.press(screen.getByRole("button", { name: /nightly job/ }));
  expect(await screen.findByText("The copy of the database was not made.")).toBeTruthy();
  expect(screen.queryByText("What to do")).toBeNull();
});
test("every step in Terminal says that it is done on the Mac", () => {
  const steps = macNotes({ mac: { ...BAD, daily: { ...BAD.daily, why: ["offbox_permission", "offbox", "runner"] } } }).flatMap((n) => n.steps).filter((x) => x.includes("Terminal"));
  expect(steps).toHaveLength(2);
  for (const x of steps) expect(x).toContain("Terminal on the Mac");
});
test.each([[undefined], [{ alarms_off: [], daily: { at: "2026-12-22T02:20:00Z", failed: [], why: [] } }], ["x"], [{ alarms_off: 3, daily: { at: "never", failed: ["backup"] } }]])("nothing about the Mac when all is well, it is not told or it is odd: %j", async (mac) => {
  await show(mac);
  expect(screen.queryByText(/Mac's/)).toBeNull();
});
