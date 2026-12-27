// R41-PHONE-3: the owner books a fill the broker never reported; the gap that is left can't be accepted, the open sheet says "Sent" about it.
import { useState } from "react";
import { act, fireEvent, screen } from "@testing-library/react-native";
import { reconcileFrom } from "@kaibot/shared/reconcile";
import { Reconcile } from "../safety/Reconcile";
import { draw } from "../testkit/render";
import { api } from "../webapi";
jest.mock("../webapi", () => ({ api: { command: jest.fn(async () => ({ queued: true })), health: jest.fn(() => new Promise(() => {})) }, optionalRpc: jest.fn(async () => null) }));
const command = api.command as jest.Mock; beforeEach(() => command.mockClear());
const fill = { kind: "unbooked", symbol: "XOM", coid: "md-XOM-1", venue: 10, booked: 6, aged: true }, gap = { kind: "quantity", symbol: "NVDA", ledger: 20, broker: 18, offset: -2 };
const at = (ts: string, diffs: object[]) => reconcileFrom({ reconcile: { ok: !diffs.length, ts, diffs } })!;
let put = (_: { state: ReturnType<typeof at>; waiting: boolean }) => {};
const box = (C: typeof Reconcile) => function Box() { const [x, set] = useState({ state: at("2026-12-16T15:00:00Z", [fill, gap]), waiting: false }); put = set; return <C {...x} engineLive />; };
const words = (n: any): string => (n == null ? "" : typeof n === "string" ? n : Array.isArray(n) ? n.map(words).join(" ") : words(n.children)), said = () => words(screen.toJSON()).replace(/\s+/g, " ");
const accept = async (label: RegExp) => { await fireEvent.changeText(screen.getByPlaceholderText(/^for example/), "checked it"); await fireEvent.press(screen.getByText(/^I compared/)); await fireEvent.press(screen.getByText(label)); await act(async () => {}); };
test("R41-PHONE-3: a fill is booked, then the difference that is left can be accepted", async () => {
  const B = box(Reconcile); await draw(<B />);
  await accept(/^Send my decision/); expect(command).toHaveBeenCalledTimes(1); expect(said()).toContain("Sent. The engine reads");
  await act(async () => { put({ state: at("2026-12-16T15:00:00Z", [fill, gap]), waiting: true }); }); expect(said()).toContain("Sent. The engine reads"); // the command waits
  await act(async () => { put({ state: at("2026-12-16T15:00:20Z", [gap]), waiting: false }); }); // booked; NVDA is left
  expect(said()).not.toContain("Sent. The engine reads");
  await accept(/^Accept the difference and/);
  expect(command).toHaveBeenCalledTimes(2);
  expect(command.mock.calls[1][1].shown).toEqual([{ kind: "quantity", symbol: "NVDA", offset: -2 }]);
});
