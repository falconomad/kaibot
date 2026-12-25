// #1984, #1999: a command names the run on the screen (migrations 0110, 0111). What is sent as the name, what each refusal
// says, and what becomes of a refused command's key.
import { describe, expect, it, vi } from "vitest";
import { makeApi } from "./lib/apiCore";
import { FAILED, PAUSED_OTHER, outcomeOf } from "./lib/commandresult";
import { type Facts, NOTHING, answered, ask, look, over, refused } from "./lib/commandstate";
import { intentKeys } from "./lib/intentkey";
import { forRun } from "./lib/runname";
import { refusedWords, whyRefused } from "./lib/runrefusal";
import { replacesOf } from "./lib/startover";
import { commandFailed } from "./lib/useControls";
import { profileErrorWords } from "./profiles/errors";
import { paperRun } from "./pages/testkit";

vi.mock("./lib/api", () => import("./pages/testkit-api"));

const no = (hint: string) => Object.assign(new Error("server words"), { code: "KB412", hint });
const WORDS: [string, string][] = [
  ["run_changed", "Not done: the run on this screen is no longer the one in progress. Check the run shown now, then press again if you still want this."],
  ["run_unreadable", "Not done: kaibo could not tell which run this is for. Check the run shown now, then press again."],
  ["run_waiting", "Not done: another new run is already waiting to start. Wait until it has started, then decide again."],
  ["key_used", "Not done: this press was mixed up with an earlier one. Check what is shown now, then press again if it is still needed."],
  ["too_old", "Not done: it waited too long before kaibo could take it. Press again if you still want this."],
  ["other", "Not done: kaibo refused it. Check what is shown now, then press again if you still want this."],
  ["toString", "Not done: kaibo refused it. Check what is shown now, then press again if you still want this."],
];
describe("the refusals", () => {
  it.each(WORDS)("%s is one plain sentence, the same from the server and from the engine, never its code", (hint, words) => {
    expect(commandFailed(no(hint))).toBe(words);
    expect(outcomeOf({ state: "refused", reason: hint })).toEqual({ settled: true, no: words, other: null, ...(hint === "run_changed" ? { changed: true } : {}) });
    expect(profileErrorWords(no(hint))).toBe(whyRefused(hint));
    expect(words).not.toMatch(/KB412|_|server words/);
  });
  it("another run is in progress and the screen shows it by now: the words are for the run the command named", () => {
    const BEFORE = "Not done: this was for the run before the one shown now, and that run is over. Press again if you want it for this run.", r = { state: "refused", reason: "run_changed", expected_run: 5 } as const;
    expect(outcomeOf(r, 6).no).toBe(BEFORE); expect(commandFailed(no("run_changed"), true)).toBe(BEFORE);
    // the run on the screen is still the one it named, or an older one (an old list): not that sentence
    for (const shown of [5, 4, undefined]) expect(outcomeOf(r, shown).no).toBe(WORDS[0][1]);
    expect(outcomeOf({ ...r, reason: "too_old" }, 6).no).toBe(WORDS[4][1]);
  });
  it("anything else keeps its own words", () => {
    expect(refusedWords(new Error("boom"))).toBeNull();
    expect(commandFailed({ code: "42501", message: "x" })).toMatch(/^The command was refused/);
  });
  it("still waiting, not known, or no such function: nothing is said", () => {
    for (const r of [null, undefined, { state: "waiting" }, { state: "unknown" }] as never[]) expect(outcomeOf(r)).toEqual({ settled: false, no: null, other: null });
    expect(outcomeOf({ state: "done", kind: "pause", run_changed: false })).toEqual({ settled: true, no: null, other: null });
  });
  it("a pause that was done on another run, and a command that failed", () => {
    expect(outcomeOf({ state: "done", kind: "pause", run_changed: true }).other).toBe(PAUSED_OTHER);
    expect(outcomeOf({ state: "failed", kind: "resume" }).no).toBe(FAILED);
  });
});

describe("the name that is sent", () => {
  it("only a run id is a name: never null, never a guess", () => {
    expect(forRun(5)).toEqual({ expected_run: 5 });
    for (const x of [null, undefined, NaN, 0, -1, 1.5, "5"] as never[]) expect(forRun(x)).toEqual({});
  });
  const calls: [string, unknown][] = [], api = makeApi(async (fn, args) => { calls.push([fn, args]); return { data: { queued: true }, error: null }; });
  it("resume and the level change are never sent without one; pause and the sale are", async () => {
    calls.length = 0;
    for (const [kind, p] of [["resume", {}], ["set_level", { level: "balanced" }], ["resume", { expected_run: null }]] as const)
      await expect(api.command(kind, p, "a-key-of-8").catch((e) => commandFailed(e))).resolves.toBe(WORDS[1][1]);
    expect(calls).toEqual([]);
    await api.command("pause", {}, "a-key-of-8"); await api.command("flatten_and_stop", {}, "b-key-of-8");
    expect(calls).toEqual([["kb_command", { p_kind: "pause", p_idem: "a-key-of-8", p_payload: {} }], ["kb_command", { p_kind: "flatten_and_stop", p_idem: "b-key-of-8", p_payload: {} }]]);
  });
  it("a new run: the run in progress, \"none\" only when the list says so, and null while that is not known", () => {
    const live = paperRun({ id: 7 }), ended = paperRun({ id: 6, status: "ended" });
    expect(replacesOf([live, ended], false)).toBe(7);
    expect(replacesOf([live, ended], true)).toBe(7);
    expect(replacesOf([ended], false)).toBe("none");
    expect(replacesOf([], false)).toBe("none");
    expect(replacesOf([ended], true)).toBeNull();
    expect(replacesOf(undefined, false)).toBeNull();
    expect(replacesOf(undefined, true)).toBeNull();
  });
  it("a retry sends the name its key first went out with; after `done` both are new", () => {
    let n = 0; const keys = intentKeys(() => `k${++n}`);
    expect(keys.named("new_run", { a: 1 }, 5)).toEqual(["k1", 5]);
    expect(keys.named("new_run", { a: 1 }, 6)).toEqual(["k1", 5]);
    keys.done("new_run", { a: 1 });
    expect(keys.named("new_run", { a: 1 }, 6)).toEqual(["k2", 6]);
  });
});

describe("the key of a control's command", () => {
  const facts = (run: number | null, now: number): Facts => ({ now, mark: { page: "p", n: 1 }, skew: 0, run: run === null ? null : { id: run, status: "running" }, overview: null, sending: null });
  const T = 1_000_000;
  it.each(["pause", "flatten_and_stop"] as const)("%s sent without a name, then from a screen that has a run: a new key, or the server would refuse it", (kind) => {
    const a = ask(NOTHING, facts(null, T), kind, "k1"), b = ask(a.memory, facts(5, T + 5_000), kind, "k2");
    expect([a.key, a.run, b.key, b.run]).toEqual(["k1", null, "k2", 5]);
  });
  it.each(["pause", "flatten_and_stop"] as const)("%s named, then from a screen that has no run: the same key with its own name", (kind) => {
    const a = ask(NOTHING, facts(5, T), kind, "k1"), b = ask(a.memory, facts(null, T + 5_000), kind, "k2");
    expect([b.key, b.run]).toEqual(["k1", 5]);
  });
  it.each(["pause", "resume", "flatten_and_stop"] as const)("%s refused at the second try of one key: the next press has a new one", (kind) => {
    const a = ask(NOTHING, facts(5, T), kind, "k1"), b = ask(a.memory, facts(5, T + 5_000), kind, "k2");
    expect(b.key).toBe("k1");
    for (const unsure of [false, true]) {
      const m = over(refused(b.memory, a.memory, "k1"), "k1", unsure);
      expect(ask(m, facts(5, T + 6_000), kind, "k3").key).toBe("k3");
      if (kind === "flatten_and_stop") expect(look(m, facts(5, T + 6_000)).sale.on).toBe(true);
    }
  });
  it("the engine refused the sale: it is not said to be under way, and can be asked for at once", () => {
    const a = ask(NOTHING, facts(5, T), "flatten_and_stop", "k1"), m = answered(a.memory, "k1", T + 500, { page: "p", n: 2 });
    expect(look(m, facts(5, T + 1_000)).sale).toMatchObject({ on: false, state: "sent" });
    expect(look(over(m, "k1"), facts(5, T + 1_000)).sale).toMatchObject({ on: true, state: null, text: null, note: null });
  });
});
