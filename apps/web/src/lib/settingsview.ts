// Settings' words, for both apps: the sections, what a run's state says, the levels. Pure.
import type { Heartbeat, Level, Run } from "./api";
import { NO_END, pct1 } from "./rule";
import { experimentsFrom } from "./experiment";
import { NAME } from "../brand/brand";
import { day, money } from "./fmt";
import { etToday } from "./derive";
import { BOOK_LEVELS, LEVELS } from "./model";
import { bookLine } from "./multiday";
import { MAYBE_PAUSED, PAUSED_OR_ON } from "./pausewords";

export const STATUS: Record<string, string> = {
  scheduled: "starts at the next open", running: "running", paused: "paused (no new entries)", stopped: "stopped by you",
  ended: "ended", halted: "halted",
};

export const LIVE = ["scheduled", "running", "paused"];

/** "This run started on Mon 16 Nov with $95,000 at Hunter." (page_map_v5.md section 7). R8-APP-5: with the run's level
 *  segments, at the level it started at, and when it moved to the one it is at ("... at Balanced and moved to Hunter on ...").
 *  R9-APP-2: the start is the segment of the first session; the engine sets `run.level` to the new level when a change applies,
 *  so it says the start only where the segments lack it. Two changes for one session: the later one applied. */
export function runSentence(run: Run, level: Level | null | undefined, segments?: { level: Level; from_session: string }[]): string {
  const today = etToday(), until = run.ended_on && run.ended_on < today ? run.ended_on : today;
  const past = [...(segments ?? [])].sort((a, b) => a.from_session.localeCompare(b.from_session)).filter((s, i, all) => s.from_session <= until && all[i + 1]?.from_session !== s.from_session);
  const before = past.filter((s) => s.from_session <= (run.started_on ?? until)).at(-1)?.level ?? (past.length && !past.some((s) => s.level === run.level) ? run.level : null);
  const later = past.filter((s) => s.from_session > (run.started_on ?? until)), move = later.filter((s, i) => s.level !== (later[i - 1]?.level ?? before)).at(-1);
  const first = before ?? (past.length ? null : level);
  const at = first ? ` at ${LEVELS[first].name}` : "";
  if (run.kind === "replay") return `A replay of past data, with ${money(run.amount_usd)}${at}.`;
  if (!run.started_on) return `This run starts at the next open with ${money(run.amount_usd)}${at}.`;
  const moved = move ? `moved ${move.level === first ? "back " : ""}to ${LEVELS[move.level].name} on ${day(move.from_session)}` : "";
  const ended = !LIVE.includes(run.status) && run.ended_on ? `ended on ${day(run.ended_on)}` : "";
  return `This run started on ${day(run.started_on)} with ${money(run.amount_usd)}${at}${moved && ended ? `, ${moved}` : ""}${moved || ended ? ` and ${ended || moved}` : ""}.`;
}

/** #1335 a: the run's state and its scheduled level change in one sentence ("It is running; no level change is
 *  scheduled.", "It is paused: no new buys; it moves to Balanced from Mon 21 Dec."). */
export function runStateSentence(run: Run, next: { level: Level; from: string } | null): string {
  const change = next ? `it moves to ${LEVELS[next.level].name} from ${day(next.from)}` : "no level change is scheduled";
  if (run.kind === "replay") return "Replays are read-only: nothing in them can change.";
  if (run.status === "scheduled" || (run.status === "running" && !run.started_on)) return `It waits for the next open; ${change}.`;
  if (run.status === "running") return `It is running; ${change}.`;
  if (run.status === "paused") return `${run.unsure ? PAUSED_OR_ON : "It is paused: no new buys"}; ${change}.`;
  return `It is ${STATUS[run.status] ?? run.status}${run.end_reason ? ` (${run.end_reason})` : ""}, and its record is read-only.`;
}

export const SECTIONS = [
  { id: "appearance", label: "Appearance" },
  { id: "device", label: "Devices and notifications" },
  { id: "runs", label: "Runs and profiles" },
  { id: "levels", label: "Levels" },
  { id: "people", label: "People" },
  { id: "signin", label: "Sign-in" },
] as const;
export type SectionId = (typeof SECTIONS)[number]["id"];

/** A run's row: "running", "ended · read-only", then its dates and its pot. */
export const runTile = (r: Run) => { const live = LIVE.includes(r.status); return {
  live, name: r.label ?? `Run ${r.id}`, state: `${r.kind === "paper" ? "" : "replay · "}${r.unsure ? MAYBE_PAUSED : STATUS[r.status] ?? r.status}${live ? "" : " · read-only"}`,
  dates: `${r.started_on ? day(r.started_on) : "not started"}${r.ended_on ? ` to ${day(r.ended_on)}` : ""} · ${money(r.amount_usd)}` }; };
export const RUNS_WORDS = {
  /** only of a run that goes on */
  change: "A level change never applies mid-session: it applies from the next open, and the results since your last change are shown on their own. Pause buying or sell everything on",
  old: (n: number) => `${n > 1 ? "Tap a run to look at it. " : ""}Every old run stays read-only, so its record can't change.`,
  start: "Start a new paper run",
  startSub: (inProgress: boolean) => (inProgress ? "Pick a profile. As your main run it sells every stock of the run in progress and ends it" : `Pick a profile: ${NAME} default, Guided, Flexible or Custom`),
} as const;

/** W4-05 (#1188): the limits that govern the book that trades now, from config/profiles.yaml and, for this run, the
 *  engine's own figures from its heartbeat: one block per level, its figures as rows. */
export function levelsView(run: Run, current: Level | null | undefined, beats: Heartbeat[] | undefined) {
  const on = LIVE.includes(run.status), detail = beats?.find((b) => b.process === "engine")?.detail ?? null;
  const line = run.kind === "paper" ? bookLine((detail as { multi_day?: unknown } | null)?.multi_day, run.id) : null;
  const rule = run.kind === "paper" ? experimentsFrom(detail).find((e) => e.level === current && (e.capPct !== null || e.retirePct !== null)) ?? null : null;
  return {
    // R4-APP-9: a run that is over has no level now, and is at no distance from its end
    levels: (Object.keys(LEVELS) as Level[]).map((k) => {
      const b = BOOK_LEVELS[k], cur = k === current;
      const cap = cur && rule?.capPct != null ? rule.capPct : b.capPct, end = cur && rule?.retirePct ? rule.retirePct : b.endPct; // R5-APP-3: the level's own, never the end line a Custom run sets itself
      return { key: k, name: LEVELS[k].name, current: cur && on, rows: [["Most invested", `${cap}%`], ["Most in one stock", `${b.namePct}%`], ["Stocks", String(b.names)], ["One sector", `${b.sectorPct}%`], ["Ends at", `${end}% below peak`]] as [string, string][] };
    }),
    now: line && on ? `This run now: ${line.drawdownPct < 0.05 ? "at its peak" : `${pct1(line.drawdownPct)} below its peak`}${line.ended ? `; it passed its end line of ${pct1(line.endPct)}` : line.endPct >= 100 ? `. ${NO_END.slice(0, -1)}` : `, ends at ${pct1(line.endPct)} below its peak`} (${NAME}'s own figure).` : null,
    lead: "What each level allows the standard rule: it buys the strongest stocks of the S&P 500 and holds them overnight, for weeks. A rule of your own can have its own limits. The level of a run in progress is changed on the",
    foot: `${NAME} enforces these itself; the dashboard only shows them. The standard rule holds stocks overnight and for weeks. No level sells short or borrows: at most the whole pot is invested, and at least ${BOOK_LEVELS.aggressive.cashPct}% stays in cash. At its end line, that far below the pot's peak, ${NAME} sells everything and the run buys nothing more.`,
  };
}
export const THEME_WORDS = { title: "Theme", text: "System follows your device. Kept on this device.", label: { system: "System", dark: "Dark", light: "Light" } } as const;
export const MOTION_WORDS = { title: "Reduce motion", text: "Stops the logo's repeating motion. Also follows your system's setting." } as const;
export const ACCOUNT_LINE = "Signed in as the owner · paper money only, never real money. Also turns off notifications on this device.";
export const DEVICE_ICON = "M5 5 H19 V15 H5 Z M2.5 19 H21.5";
