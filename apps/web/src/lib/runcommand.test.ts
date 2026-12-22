// The run a command is for: named only with a real id, refusals in words, one new key when the old one is taken.
import { describe, expect, it, vi } from "vitest";
import { RUN_WORDS, forRun, resultWords, runRefusal, sendForRun } from "./runcommand";

const refused = (hint: string) => Object.assign(new Error("x"), { code: "KB412", hint });
describe("a command names its run", () => {
  it("only with a positive whole number; without one the key is left out, never null", () => {
    expect(forRun(undefined, 7)).toEqual({ expected_run: 7 });
    expect(forRun({ level: "balanced" }, 7)).toEqual({ level: "balanced", expected_run: 7 });
    for (const id of [null, undefined, 0, -1, 1.5, NaN, "7"]) { expect(forRun(undefined, id)).toBeUndefined(); expect(forRun({ level: "x" }, id)).toEqual({ level: "x" }); }
  });
  it("Sell everything without a run id is sent as today", async () => {
    const send = vi.fn(async () => ({ queued: true }));
    await sendForRun(send, { kind: "flatten_and_stop", run: undefined, key: () => "k" });
    expect(send).toHaveBeenCalledWith("flatten_and_stop", undefined, "k");
  });
  it("a key that is taken: the same press again with a new key, once; another refusal is not repeated", async () => {
    const send = vi.fn(async () => ({ queued: true })).mockRejectedValueOnce(refused("key_used"));
    await expect(sendForRun(send, { kind: "resume", run: 7, key: (n) => (n ? "new" : "old") })).resolves.toMatchObject({ queued: true, idem: "new" });
    expect(send.mock.calls.map((c) => (c as unknown[])[2])).toEqual(["old", "new"]);
    const no = vi.fn(async () => { throw refused("run_changed"); });
    await expect(sendForRun(no, { kind: "resume", run: 7, key: () => "k" })).rejects.toThrow();
    expect(no).toHaveBeenCalledTimes(1);
  });
  it("refusals and late answers in words; nothing is said when it went as pressed", () => {
    expect(runRefusal(refused("run_changed"))).toBe(RUN_WORDS.changed);
    expect(runRefusal(refused("run_unreadable"))).toBe(RUN_WORDS.unreadable);
    expect(runRefusal(new Error("boom"))).toBeNull();
    expect(resultWords("pause", { state: "done", run_changed: true })).toBe(RUN_WORDS.pausedOther);
    expect(resultWords("resume", { state: "refused", reason: "run_changed" })).toBe(RUN_WORDS.lateChanged);
    for (const r of [null, { state: "waiting" }, { state: "unknown" }, { state: "done" }] as const) expect(resultWords("pause", r)).toBeNull();
  });
});
