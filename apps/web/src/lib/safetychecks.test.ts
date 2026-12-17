// W6-7 (#1581): unknown is shown as unknown; the backup guard sleeps with the engine.
import { describe, expect, it } from "vitest";
import { accountCheck, guardCheck } from "./safetychecks";

const beat = (detail: Record<string, unknown>) => ({ ts: "2026-12-17T15:00:00Z", detail });
const word = (v: unknown) => String(v);

describe("W6-7 (a): Paper account", () => {
  it("clean only with a fresh heartbeat that says so", () => {
    expect(accountCheck({ beat: beat({ account_clean: true }), ageS: 5, asleep: false })).toEqual({ state: "ok", line: "Clean" });
  });
  it("never connected, or the field not sent: not known, never Clean", () => {
    expect(accountCheck({ beat: undefined, ageS: null, asleep: false }).state).toBe("unknown");
    const r = accountCheck({ beat: beat({}), ageS: 5, asleep: false });
    expect(r.state).toBe("unknown");
    expect(r.line).not.toContain("Clean");
  });
  it("an old heartbeat: not known now, with the time it was last clean", () => {
    expect(accountCheck({ beat: beat({ account_clean: true }), ageS: 6 * 3600, asleep: false, at: "10:00 (04:00 ET)" }))
      .toEqual({ state: "unknown", line: "Not known now: clean at kaibo's last check-in, 10:00 (04:00 ET)" });
    expect(accountCheck({ beat: beat({ account_clean: true }), ageS: 6 * 3600, asleep: true }).state).toBe("asleep");
  });
  it("not clean is a problem, fresh or old", () => {
    expect(accountCheck({ beat: beat({ account_clean: false }), ageS: 9999, asleep: true }).state).toBe("problem");
  });
});

describe("W6-7 (b): Backup guard", () => {
  it("fresh and watching: ok", () => {
    expect(guardCheck({ beat: beat({ state: "watching" }), ageS: 20, asleep: false, ageText: "20 s ago", stateWord: word }))
      .toEqual({ state: "ok", line: "watching · 20 s ago" });
  });
  it("quiet at night while the engine is asleep by design: asleep (grey), not a red problem", () => {
    expect(guardCheck({ beat: beat({ state: "watching" }), ageS: 8 * 3600, asleep: true, ageText: "8 h ago", stateWord: word }))
      .toEqual({ state: "asleep", line: "asleep with kaibo · 8 h ago" });
    expect(guardCheck({ beat: undefined, ageS: null, asleep: true, ageText: null, stateWord: word }).state).toBe("asleep");
  });
  it("quiet while the engine should run: a problem", () => {
    expect(guardCheck({ beat: beat({ state: "watching" }), ageS: 300, asleep: false, ageText: "5 min ago", stateWord: word }).state).toBe("problem");
    expect(guardCheck({ beat: undefined, ageS: null, asleep: false, ageText: null, stateWord: word }).state).toBe("problem");
  });
  it("a fresh heartbeat with state error is a problem, not green", () => {
    expect(guardCheck({ beat: beat({ state: "error" }), ageS: 5, asleep: false, ageText: "5 s ago", stateWord: word }))
      .toEqual({ state: "problem", line: "error · 5 s ago" });
  });
});
