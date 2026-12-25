// Safety's status card and rows: which case wins, that "still sells" is said only when it is true, and that nothing
// missing, old or switched off is green.
import { describe, expect, it } from "vitest";
import type { Health, Heartbeat, Run } from "./api";
import { readDeadmanState, type DeadmanState } from "./deadman";
import { haltFeedFrom } from "./haltfeed";
import { checkRows, checkTally, heroFacts, heroView, lostSight, pauseCaption, type Link } from "./safetycards";
import { safetyView } from "./safetyview";
import { UNKNOWN_STOPS } from "./stopfacts";
import { tradingState } from "./tradingstate";

const ago = (s: number) => new Date(Date.now() - s * 1000).toISOString();
const RUN = { id: 7, kind: "paper", status: "running", started_on: "2026-12-11", level: "aggressive" } as unknown as Run;
const GOOD = { state: "managing", lease: "held", trading_state: "active", entry_block: null, account_clean: true, reconcile: { ok: true, ts: ago(20), diffs: [] },
  halts: { state: "ok", known: true, last_read: ago(40), halted: 2, skipped: 0 }, multi_day: { book: "open", rules: { trend_momentum: { standing: { state: "sent", fill_session: "2026-12-16" } } } } };
const READY = { ready: true, problems: [], keys: { verdict: "ok" }, jobs: [], active_jobs: 2, expected_jobs: 2, runs: [{ status: "succeeded", message: "", start: ago(50) }] } as DeadmanState;
const chipOf = (o: Partial<{ live: boolean; asleep: boolean; journal: boolean; checking: boolean; text: string; sub: string }> = {}) => ({ live: true, asleep: false, text: "Running", sub: "mac", note: "", ...o });
interface Case { unsure?: boolean; detail?: Record<string, unknown>; run?: Partial<Run>; chip?: Parameters<typeof chipOf>[0]; age?: number; link?: Link; red?: string[]; warn?: string[]; halts?: unknown[]; guard?: { age: number; state?: string } | null; dm?: DeadmanState | null; noDm?: boolean; dmFailed?: boolean; netsOff?: string[] | null; netsFailed?: boolean }
function page(c: Case = {}) {
  const run = { ...RUN, ...c.run } as Run, chip = chipOf(c.chip), beat = { process: "engine", ts: ago(c.age ?? 4), detail: { ...GOOD, ...c.detail } } as unknown as Heartbeat;
  const guard = c.guard === null ? [] : [{ process: "watchdog", ts: ago(c.guard?.age ?? 12), detail: { state: c.guard?.state ?? "watching" } } as unknown as Heartbeat];
  const h = { now: ago(0), heartbeat: [beat, ...guard], halts: [], events: [], pending_commands: [], deadman: { armed: true, jobs: [], runs: [] } } as unknown as Health;
  const lost = lostSight(c.link, beat), ts = tradingState(run, { heartbeat: h.heartbeat, pending_commands: [], halts_today: (c.halts ?? []) as never }, []);
  const hero = heroView({ unsure: c.unsure, run, chip, ts, beat, lost, red: c.red ?? [], warn: c.warn ?? [] });
  const dm = c.noDm ? undefined : c.dm === undefined ? readDeadmanState(READY) : c.dm;
  const v = safetyView({ h, dm, run, stops: UNKNOWN_STOPS, chip: chip as never });
  const rows = checkRows({ checks: v.checks, dead: v.dead, dm, dmFailed: !!c.dmFailed, engine: beat, guard: guard[0], recon: v.recon, lastRead: haltFeedFrom(beat.detail)?.lastRead ?? null, chip, lost,
    netsOff: c.netsOff === undefined ? [] : c.netsOff, netsFailed: !!c.netsFailed });
  return { view: v, hero, rows, facts: heroFacts({ unsure: c.unsure, run, chip, beat, lost, tone: hero.tone }), row: (k: string) => rows.find((r) => r.key === k)! };
}

describe("the status card", () => {
  it("all well: Running, green", () => {
    expect(page().hero).toEqual({ tone: "green", icon: "shieldTick", title: "Running", line: "All good. New buys allowed.", sells: true });
  });
  it("not running stands before a halt, and never says that kaibo still sells", () => {
    for (const c of [{ red: ["Daily stop reached (-4%)"] }, { detail: { halted: true } }, { run: { status: "paused" as const } }, { detail: { trading_state: "reducing_only", entry_block: "daily_stop" } }]) {
      const { hero } = page({ ...c, age: 400, chip: { live: false } });
      expect(hero.title).toBe("Not running");
      expect(hero.line).toBe("It cannot send orders until it is back.");
      expect(hero.sells).toBe(false);
    }
  });
  it("a halt says why, and that it still sells; a lost lease says that it does not", () => {
    expect(page({ detail: { trading_state: "reducing_only", entry_block: "daily_stop" } }).hero).toMatchObject({ tone: "red", title: "Halted", line: "Daily stop reached: no new buys. kaibo still sells." });
    const gone = page({ detail: { trading_state: "halted", entry_block: "halted" } }).hero;
    expect(gone).toMatchObject({ tone: "red", title: "Halted", line: "kaibo may send no order, not even a sale.", sells: false });
    expect(pauseCaption(gone.sells, true)).not.toContain("still sells");
  });
  it("a failed price check is an amber 'No new buys', not a halt", () => {
    expect(page({ detail: { trading_state: "reducing_only", entry_block: "data_check" } }).hero).toMatchObject({ tone: "amber", title: "No new buys", line: "Daily prices failed a check. kaibo still sells." });
  });
  it("paused, journal, ended, checking, heads up, off at night", () => {
    // #2119: a resume that may still apply takes the certainty away, never a red state
    const doubt = page({ unsure: true, run: { status: "paused" }, warn: ["Buying paused"] });
    expect(doubt.hero).toMatchObject({ tone: "amber", title: "Not known yet", line: "A resume was asked for: buying may be paused or on. kaibo still sells." });
    expect(doubt.facts.find((x) => x.label === "Next decision")?.value).toBe("Not known");
    expect(page({ unsure: true, run: { status: "paused" }, red: ["Daily stop reached"] }).hero).toMatchObject({ tone: "red", title: "Halted" });
    expect(page({ run: { status: "paused" }, warn: ["Buying paused"] }).hero).toMatchObject({ tone: "amber", icon: "pause", title: "Buying paused", line: "kaibo still sells." });
    expect(page({ chip: { live: false, journal: true } }).hero).toMatchObject({ tone: "red", title: "Stopped", sells: false });
    expect(page({ run: { status: "stopped" } as never }).hero).toMatchObject({ tone: "grey", title: "Run ended" });
    expect(page({ chip: { live: false, asleep: true, checking: true } }).hero).toMatchObject({ tone: "grey", title: "Checking" });
    expect(page({ warn: ["Close to the daily stop"] }).hero).toMatchObject({ tone: "amber", title: "Heads up", line: "Close to the daily stop." });
    const night = page({ age: 9000, chip: { live: false, asleep: true, sub: "market closed" } }).hero;
    expect(night).toMatchObject({ tone: "green", title: "Not running", line: "The market is closed; kaibo must run before the next open.", sells: false });
    expect(page({ age: 9000, run: { status: "paused" }, chip: { live: false, asleep: true } }).hero).toMatchObject({ tone: "amber", title: "Buying paused", line: "kaibo is not running. The market is closed; it must run before the next open." });
  });
  it("off at night, the backup guard too: grey, true words, and nothing is called expected", () => {
    const p = page({ age: 9000, guard: { age: 9000 }, chip: { live: false, asleep: true, text: "Not running", sub: "market closed" } });
    expect(p.view.checks.find((c) => c.key === "guard")!.text[1].t).toBe("It runs on the same Mac as kaibo and is not running either. The market is closed, so nothing trades now. Both must run before the next open.");
    expect(p.rows.find((r) => r.key === "guard")).toMatchObject({ sub: "kaibo is not running either", state: { tone: "grey", word: "Not running" } });
    expect(checkTally(p.rows).text).toContain("1 not running");
    expect(p.view.checks.find((c) => c.key === "engine")!.line).toBe("Not running · market closed");
  });
  it("a block that is not reported is grey, never 'all good'", () => {
    const detail = { trading_state: undefined, entry_block: undefined }; const d = { ...GOOD, ...detail } as Record<string, unknown>; delete d.entry_block; delete d.trading_state;
    const beat = { ts: ago(4), detail: d }, run = RUN;
    const ts = tradingState(run, { heartbeat: [{ process: "engine", ...beat } as never], pending_commands: [], halts_today: [] }, []);
    expect(heroView({ run, chip: chipOf(), ts, beat, lost: false, red: [], warn: [] })).toMatchObject({ tone: "grey", title: "Running", line: "Whether new buys are allowed is not reported." });
  });
  it("without a connection nothing is claimed: grey card, grey rows, no green", () => {
    for (const link of [{ offline: true, dbDown: false }, { offline: false, dbDown: true }]) {
      const p = page({ link, age: 100, guard: { age: 100 } });
      expect(p.hero).toMatchObject({ tone: "grey", title: "Not known", sells: false });
      expect(p.rows.map((r) => r.state.tone)).toEqual(p.rows.map(() => "grey"));
      expect(checkTally(p.rows).text).toBe("5 not known now");
    }
  });
  it("the facts: unknown is said, an old check-in is amber, a paused run has no next decision", () => {
    expect(page({ run: { started_on: null } as never }).facts[0].value).toBe("Not known");
    expect(page({ age: 700, chip: { live: false } }).facts.slice(1)).toMatchObject([{ value: "Not known" }, { value: "12 min ago", valueTone: "amber" }]);
    expect(page({ run: { status: "paused" } }).facts[1].value).toBe("Paused");
    expect(heroFacts({ run: RUN, chip: chipOf(), beat: undefined, lost: false, tone: "amber" })[2].value).toBe("Never");
  });
});

describe("the checks", () => {
  it("all well: five green rows with their time", () => {
    const p = page();
    expect(p.rows.map((r) => `${r.name}: ${r.state.word}`)).toEqual(["Backup guard: Watching", "Last-resort stop: Ready", "Paper account: Clean", "Records and broker: They match", "Trade-halt list: Working"]);
    expect(p.rows.every((r) => r.state.tone === "green" && r.state.time)).toBe(true);
    expect(checkTally(p.rows)).toEqual({ text: "5 working" });
  });
  it("a net that a Custom profile switched off is amber, whatever its process says", () => {
    const p = page({ netsOff: ["net_watchdog", "net_deadman"] });
    for (const k of ["guard", "deadman"]) expect(p.row(k)).toMatchObject({ sub: "Off in your Custom profile", state: { tone: "amber", word: "Switched off" } });
    expect(checkTally(p.rows)).toEqual({ text: "2 switched off · 3 working", tone: "amber" });
  });
  it("while it is not known whether a net is on, it is not green", () => {
    expect(page({ netsOff: null }).row("guard").state).toMatchObject({ tone: "grey", word: "Checking" });
    expect(page({ netsOff: null, netsFailed: true }).row("deadman").state).toMatchObject({ tone: "amber", word: "Not known" });
  });
  it("missing or old answers are never green", () => {
    expect(page({ guard: null }).row("guard").state).toMatchObject({ tone: "red", word: "Not reporting" });
    expect(page({ guard: { age: 90 } }).row("guard").state.tone).toBe("red");
    expect(page({ noDm: true }).row("deadman").state).toMatchObject({ tone: "grey", word: "Checking" });
    expect(page({ noDm: true, dmFailed: true }).row("deadman").state).toMatchObject({ tone: "amber" });
    expect(page({ dm: { ...READY, runs: [{ status: "succeeded", message: "", start: ago(1200) }] } }).row("deadman").state).toMatchObject({ tone: "red", word: "Not ready" });
    expect(page({ detail: { reconcile: undefined } }).row("books").state).toMatchObject({ tone: "amber", word: "Not checked yet" });
    expect(page({ age: 200, chip: { live: false } }).row("books").state).toMatchObject({ tone: "grey", word: "Matched" });
    expect(page({ age: 200, chip: { live: false } }).row("account").state.tone).toBe("amber");
    expect(page({ age: 200, chip: { live: false } }).row("feed").state.tone).toBe("grey");
    expect(page({ detail: { account_clean: false } }).row("account")).toMatchObject({ state: { tone: "red", word: "Not clean" }, sub: "Has positions or orders kaibo didn't place" });
  });
  it("one that needs a look is counted first", () => {
    expect(checkTally(page({ detail: { account_clean: false } }).rows)).toEqual({ text: "1 needs a look · 4 working", tone: "red" });
  });
});
