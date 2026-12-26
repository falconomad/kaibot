// The trade-halt feed's health and the news check's failures on the Safety page, in plain words (#1525 / D6-4 and A6-4,
// engine side in PR #1726). Pure: unit-tested in haltfeed.test.ts. Every field is untrusted jsonb and read defensively.
//
// Sources:
// - the engine heartbeat's `halts` block (engine/__main__.py halt_feed_step, ingest/trade_halts.py HaltFeed.status):
//   {state: "ok" | "unknown" | "alarm" | "idle", known, why, as_of (the feed's own time), unknown_since, unknown_minutes,
//   last_known (the last good read), last_read, skipped, skipped_symbols (the first 10), halted, alarm_after_minutes}.
//   "unknown": the last read inside the feed's hours could not be used; the engine then sends its orders as it always
//   did, without the halt check. "alarm": unknown for alarm_after_minutes or longer. "idle": outside the feed's hours.
//   An engine without the block (before #1726) shows no row at all.
// - the `preopen_shadow_failing` event (agents/preopen_shadow.alarm_event): {strategy, session, failures_in_a_row, error,
//   alarm, mode: "shadow", acted: false}. The news check only watches: a failure changes no order.
import { NAME } from "../brand/brand";
import { clock, day } from "./fmt";

type Obj = Record<string, unknown>;
const obj = (v: unknown): Obj | null => (v && typeof v === "object" && !Array.isArray(v) ? (v as Obj) : null);
const str = (v: unknown, max = 40) => (typeof v === "string" && v.trim() ? v.trim().slice(0, max) : null);
const num = (v: unknown): number | null => (typeof v === "number" && Number.isFinite(v) ? v : null);
const iso = (v: unknown) => { const s = str(v, 40); return s && Number.isFinite(Date.parse(s)) ? s : null; };

export type FeedState = "ok" | "unknown" | "alarm" | "idle";
export interface HaltFeed {
  state: FeedState; why: string | null; asOf: string | null; lastKnown: string | null; lastRead: string | null;
  unknownSince: string | null; unknownMinutes: number | null; skipped: number; skippedSymbols: string[]; halted: number | null;
  alarmAfter: number | null;
}

const STATES: FeedState[] = ["ok", "unknown", "alarm", "idle"];

/** The heartbeat detail's `halts` block, or null when the engine does not send one (or sends something else). */
export function haltFeedFrom(detail: unknown): HaltFeed | null {
  const h = obj(obj(detail)?.halts);
  const state = STATES.find((s) => s === h?.state);
  if (!h || !state) return null;
  const syms = Array.isArray(h.skipped_symbols) ? h.skipped_symbols.flatMap((s) => (str(s, 12) ? [str(s, 12)!] : [])).slice(0, 10) : [];
  return { state, why: str(h.why, 200), asOf: iso(h.as_of), lastKnown: iso(h.last_known), lastRead: iso(h.last_read),
    unknownSince: iso(h.unknown_since), unknownMinutes: num(h.unknown_minutes), skipped: Math.max(0, Math.round(num(h.skipped) ?? syms.length)),
    skippedSymbols: syms, halted: num(h.halted), alarmAfter: num(h.alarm_after_minutes) };
}

/** The row's state: the dot's colour. "unknown" here is "we cannot say now" (the engine is not running, or the feed
 *  could not be read for a short while); "asleep" is outside the feed's hours; "problem" is the alarm. */
export type RowState = "ok" | "problem" | "unknown" | "asleep";
export interface HaltFeedView { state: RowState; line: string; body: string[] }

const goodRead = (f: HaltFeed) => (f.lastKnown ? `last good read ${clock(f.lastKnown)}` : "no good read yet");

/** The Safety row for the halt feed. `engineLive`: the engine's heartbeat is fresh; otherwise the block is as old as
 *  the heartbeat and says nothing about now. */
export function haltFeedView(f: HaltFeed, engineLive: boolean, lost = false): HaltFeedView {
  const what = `Before each order ${NAME} reads the exchanges' list of halted stocks, so it never sends an order for a stock whose trading is halted.`;
  const skipped = f.skipped > 0
    ? [`${f.skipped} item${f.skipped === 1 ? "" : "s"} in the list ${f.skipped === 1 ? "was" : "were"} skipped: ${f.skipped === 1 ? "its symbol is" : "their symbols are"} not a stock ${NAME} can hold${f.skippedSymbols.length ? ` (${f.skippedSymbols.join(", ")}${f.skipped > f.skippedSymbols.length ? ", …" : ""})` : ""}. The rest of the list was used.`]
    : [];
  const last = f.lastKnown ? ` The last good read was at ${clock(f.lastKnown)} on ${day(f.lastKnown.slice(0, 10))}.` : "";
  if (!engineLive && lost) return { state: "asleep", line: `Not known now · ${goodRead(f)}`, body: [what, `This page gets no news of ${NAME} now, so whether the list is being read is not known here.${last}`, ...skipped] };
  if (!engineLive) return { state: "asleep", line: `Not known now: ${NAME} is not running · ${goodRead(f)}`,
    body: [what, `${NAME} is not running, so the list is not being read.${last}`, ...skipped] };
  if (f.state === "idle") return { state: "asleep", line: `Not in use now (outside its hours) · ${goodRead(f)}`,
    body: [what, "The list is read only around the trading day. Outside those hours nothing is read, and that is expected.", ...skipped] };
  if (f.state === "ok") return { state: "ok", line: `Working · read ${f.lastRead ? clock(f.lastRead) : "now"}${f.halted !== null ? ` · ${f.halted} stock${f.halted === 1 ? "" : "s"} halted market-wide` : ""}`,
    body: [what, `The last read worked${f.asOf ? `; the list itself is from ${clock(f.asOf)}` : ""}.${f.halted !== null ? ` It names ${f.halted} halted stock${f.halted === 1 ? "" : "s"} in the whole market, not only ${NAME}'s.` : ""}`, ...skipped] };
  const since = f.unknownSince ? ` since ${clock(f.unknownSince)}` : "";
  const mins = f.unknownMinutes !== null && f.unknownMinutes >= 1 ? ` (${Math.floor(f.unknownMinutes)} min)` : "";
  const why = f.why ? `Why: ${f.why}.` : "";
  return { state: f.state === "alarm" ? "problem" : "unknown",
    line: `Cannot be read${since}${mins} · orders go ahead without this check`,
    body: [what, `The list has not been readable${since}${mins}. Until it is, ${NAME} sends its orders as it always did, without checking for halts first.`,
      ...(f.state === "alarm" ? [`This has lasted ${f.alarmAfter !== null ? `${f.alarmAfter} minutes or more` : "a while"}: worth a look at the Mac's log.`] : []),
      why, `${goodRead(f)[0].toUpperCase()}${goodRead(f).slice(1)}.`, ...skipped].filter(Boolean) };
}

// ---------------------------------------------------------------- the news check failing (A6-4)

export interface ShadowFailing { rule: string; session: string | null; inARow: number | null; error: string | null; ts: string }
type Ev = { type: string; ts: string; payload: Obj | null };

/** `preopen_shadow_failing` in words, for the operations log. */
export function shadowFailingText(p: Obj | null | undefined): string {
  const n = num(p?.failures_in_a_row);
  return `News check failed${n !== null && n > 1 ? ` ${n} sessions in a row` : ""} (watching only: no effect on trades)`;
}

/** The newest `preopen_shadow_failing` per rule that no later review of that rule has answered (a review of a later
 *  session, `multi_day_review_shadow` with status "done"): the news check is failing now. Newest first. */
export function shadowFailing(events: Ev[] | undefined): ShadowFailing[] {
  const evs = events ?? [];
  const okAfter = (rule: string, ts: string, session: string | null) => evs.some((e) => e.type === "multi_day_review_shadow"
    && str(e.payload?.strategy, 80) === rule && str(e.payload?.status, 30) === "done"
    && (session ? (str(e.payload?.session, 10) ?? "") > session : e.ts > ts));
  const by = new Map<string, ShadowFailing>();
  for (const e of evs.filter((x) => x.type === "preopen_shadow_failing")) {
    const rule = str(e.payload?.strategy, 80) ?? "the rule";
    const had = by.get(rule);
    if (had && had.ts >= e.ts) continue;
    by.set(rule, { rule, session: str(e.payload?.session, 10), inARow: num(e.payload?.failures_in_a_row), error: str(e.payload?.error, 160), ts: e.ts });
  }
  return [...by.values()].filter((f) => !okAfter(f.rule, f.ts, f.session)).sort((a, b) => b.ts.localeCompare(a.ts));
}
