// The engine state the native Home reads: the web's header chip (components/Shell.tsx engineChip) case by case.
import { engineState } from "@kaibot/shared/engine";

const run = { kind: "paper" as const };
// Tue 8 Dec 2026, 15:00 UTC = 10:00 ET: market hours
const now = Date.parse("2026-12-08T15:00:00Z");
const beat = (ageS: number, state = "trading") => ({ heartbeat: [{ process: "engine", ts: new Date(now - ageS * 1000).toISOString(), detail: { state } }] });

test("a fresh heartbeat is live", () => {
  expect(engineState(beat(10), run, undefined, now)).toMatchObject({ live: true, text: "Running", tone: "live" });
});
test("an old heartbeat in market hours is offline, never asleep", () => {
  expect(engineState(beat(600), run, undefined, now)).toMatchObject({ live: false, asleep: false, text: "Engine offline" });
});
test("a replay is a replay", () => {
  expect(engineState(beat(10), { kind: "replay" }, undefined, now).text).toBe("Replay");
});
test("no connection: the state is unknown, not off", () => {
  const s = engineState(beat(600), run, undefined, now, { offline: true, dbDown: false, since: null });
  expect(s).toMatchObject({ lost: true, text: "Connection lost" });
});
test("a damaged journal is red and needs the owner", () => {
  const ev = [{ type: "engine_error", ts: new Date(now - 60_000).toISOString(), payload: { error: "JournalCorrupt: bad line 12" } }];
  const s = engineState(beat(600, "stopped"), run, ev, now);
  expect(s).toMatchObject({ tone: "fail", journal: true, live: false, asleep: false });
});
