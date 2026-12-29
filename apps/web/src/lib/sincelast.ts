// N10 (docs/design/ui_after_engine_v3.md, #724): "Since you last looked", up to five lines of what kaibo did by itself
// since the owner's last visit: alerts (halts, cleared halts, adopted orders, refused answers and the other warnings),
// buys and sells, and decisions (buys decided, setups passed on, unfilled buys carried). Computed from kaibo's own
// records (kb_health's events, kb_tape's items), never generated. Each line opens its Activity row, or the Engine log
// for an event Activity does not list. Pure: unit-tested in sincelast.test.ts. Loaded with the card's chunk only.
//
// The last visit lives in localStorage (`kb.lastLook.<run>`), read and written inside try/catch: private browsing,
// a full store or a blocked one only means no card. A visit lasts VISIT_MS: opening Home again within it keeps the same
// "since", so a reload or a tab change does not wipe the digest the owner is reading.
import type { Halt, TapeItem } from "./api";
import { clock } from "./fmt";
import { haltText } from "./derive";
import { holdsNothing } from "./experiment";
import { EVENT_LABELS, EVENT_SEVERITY } from "./eventNames";
import { type Before, causeText } from "./eventcause";
import { plainWords } from "./plain";
import { NAME } from "../brand/brand";

export const KEY = "kb.lastLook";
export const VISIT_MS = 15 * 60_000;
export const MAX_LINES = 5;

export interface Look { at: number; prev: number | null }
type Store = Pick<Storage, "getItem" | "setItem">;

const finite = (v: unknown): v is number => typeof v === "number" && Number.isFinite(v);

/** The stored look -> the time to digest from (null: no earlier visit) and what to store now. */
export function nextLook(stored: unknown, now: number): { since: number | null; store: Look } {
  const s = stored && typeof stored === "object" ? stored as Record<string, unknown> : null;
  const at = s && finite(s.at) && s.at <= now ? s.at : null;
  if (at === null) return { since: null, store: { at: now, prev: null } };
  const prev = finite(s!.prev) && s!.prev <= at ? s!.prev : null;
  if (now - at < VISIT_MS) return { since: prev, store: { at, prev } }; // the same visit: keep its "since"
  return { since: at, store: { at: now, prev: at } };
}

/** Read this run's last look and record this one. Never throws: no storage means no earlier visit. */
export function takeLook(run: number, now = Date.now(), store: Store | null = safeStorage()): number | null {
  let stored: unknown = null;
  try { stored = JSON.parse(store?.getItem(`${KEY}.${run}`) ?? "null"); } catch { stored = null; }
  const n = nextLook(stored, now);
  try { store?.setItem(`${KEY}.${run}`, JSON.stringify(n.store)); } catch { /* full or blocked: the next visit has no card */ }
  return n.since;
}

function safeStorage(): Store | null {
  try { return localStorage; } catch { return null; }
}

/** "Fri 25 Dec, 14:00 (08:00 ET)": the viewer's own day with the viewer's clock (R40-PHONE-1). `zone` for tests. */
export function lookWords(at: number, zone?: string): string {
  const day = new Intl.DateTimeFormat("en-GB", { timeZone: zone, weekday: "short", day: "numeric", month: "short" }).format(at).replace(",", "");
  return `${day}, ${clock(new Date(at), zone)}`;
}

export type LineTone = "red" | "warn" | "calm";
export interface SinceLine { key: string; text: string; to: string; tone: LineTone; ts: string }
type Ev = { type: string; ts: string; run_id?: number | null; payload?: Record<string, unknown> | null };

// Events that are the owner's to know even though they are routine or good news.
const ALSO = new Set(["halt_cleared", "order_adopted", "multi_day_exit_recovered", "watchdog_recovered"]);
// Events that repeat while one cause lasts, and the ones another line already says (a fill, the daily note, carries).
const SKIP = new Set(["engine_error", "shadow_error", "multi_day_carry", "multi_day_fill", "daily_note", "replica_backlog"]);
const t = (iso: string) => Date.parse(iso);
const list = (syms: string[]) => {
  const u = [...new Set(syms)];
  return u.length <= 3 ? u.join(", ") : `${u.slice(0, 3).join(", ")} and ${u.length - 3} more`;
};
const n = (k: number, one: string, many = `${one}s`) => `${k} ${k === 1 ? one : many}`;
const q = (show: string, ts: string) => `/activity?show=${show}&at=${encodeURIComponent(ts)}`;

/** The daily stop and kaibo's own pause after three of them: the engine writes a row of `halt` for each and no `halt` event
 *  (R16-APP-4; migration 0127 reads the same rows for the notification), so kb_health's `halts` say them here. */
const STOP_ROWS: Record<string, string> = {
  daily_stop: "Daily stop reached: no new buys for the rest of that day",
  three_stops: `${NAME} paused buying after three daily stops: no new buys until you resume`,
};
const NEAR_MS = 2 * 60_000; // an event of the same moment says the same thing

/** The digest since `since` (ms): at most MAX_LINES lines, reds first, then warnings, buys and sells, decisions, each
 *  newest first; `more` counts the lines left out. Only rows of this run (or of no run). `halts`: kb_health's halt rows. */
export function digest(since: number, events: Ev[] | undefined, tape: TapeItem[] | undefined, run: number, halts?: Halt[], /** the engine's check-in */ detail?: unknown, told?: Before["told"]): { lines: SinceLine[]; more: number } {
  const mine = (e: { run_id?: number | null }) => e.run_id === null || e.run_id === undefined || e.run_id === run;
  const ev = (events ?? []).filter((e) => mine(e) && t(e.ts) > since);
  const items = (tape ?? []).filter((i) => t(i.ts) > since);
  const out: SinceLine[] = [];
  // a stop row without a `halt` event of its kind at that moment (an engine that writes the event too says it once, as a halt)
  const stops = (halts ?? []).filter((h) => h.kind in STOP_ROWS && mine(h) && t(h.ts) > since
    && !ev.some((e) => e.type === "halt" && e.payload?.kind === h.kind && Math.abs(t(e.ts) - t(h.ts)) <= NEAR_MS));
  for (const kind of Object.keys(STOP_ROWS)) {
    const hs = stops.filter((h) => h.kind === kind);
    if (!hs.length) continue;
    const last = hs.reduce((a, b) => (t(b.ts) > t(a.ts) ? b : a));
    out.push({ key: `stop-${kind}`, text: `${STOP_ROWS[kind]}${hs.length > 1 ? ` (${hs.length} times)` : ""}`, to: "/safety", tone: "warn", ts: last.ts });
  }
  const paused = stops.filter((h) => h.kind === "three_stops");

  // alerts: one line per kind (one per cause), with how many times
  const byType = new Map<string, Ev[]>();
  for (const e of ev) {
    const sev = EVENT_SEVERITY[e.type];
    if (SKIP.has(e.type) || !(ALSO.has(e.type) || sev === "critical" || sev === "warn")) continue;
    if (e.type === "clock_skew" && e.payload?.state === "ok") continue;
    if (e.type === "run_paused" && paused.some((h) => Math.abs(t(e.ts) - t(h.ts)) <= NEAR_MS)) continue; // the pause after three stops: its row's line says it
    // R16-APP-2: an event that says another cause than its type's label is a line of its own
    const cause = causeText(e, { events, detail, told });
    const key = e.type === "halt" && holdsNothing(String(e.payload?.kind)) ? "note" : cause ? `cause:${cause.text}` : e.type;
    byType.set(key, [...(byType.get(key) ?? []), e]);
  }
  for (const [type, es] of byType) {
    const last = es.reduce((a, b) => (t(b.ts) > t(a.ts) ? b : a));
    const times = es.length > 1 ? ` (${es.length} times)` : "";
    if (["halt", "note"].includes(type)) {  // ("note" is this list's own key, not an event type: tests/test_kb_health_events_sql.py)
      const h: Halt = { kind: String(last.payload?.kind ?? "halt"), reason: String(last.payload?.reason ?? ""), ts: last.ts };
      out.push({ key: type, text: `${type === "halt" ? "Halt: " : ""}${haltText(h)}${times}`, to: q("alerts", last.ts), tone: type === "halt" ? "red" : "warn", ts: last.ts });
    } else {
      const cause = causeText(last, { events, detail, told }), label = cause?.text ?? plainWords(EVENT_LABELS[type] ?? type.replace(/_/g, " "));
      out.push({ key: type, text: `${label}${times}`, to: "/safety", tone: EVENT_SEVERITY[last.type] === "critical" && cause?.found !== false ? "red" : ALSO.has(type) ? "calm" : "warn", ts: last.ts });
    }
  }

  // buys and sells, one line each side
  const fills = items.filter((i): i is Extract<TapeItem, { kind: "fill" }> => i.kind === "fill");
  for (const side of ["sell", "buy"] as const) {
    const f = fills.filter((x) => x.side === side);
    if (!f.length) continue;
    const newest = f.reduce((a, b) => (t(b.ts) > t(a.ts) ? b : a));
    out.push({ key: `fill-${side}`, text: `${side === "sell" ? "Sold" : "Bought"} ${list([...new Set(f.map((x) => x.symbol))])}${f.length > 1 ? ` (${n(f.length, "fill")})` : ""}`,
      to: q("orders", newest.ts), tone: "calm", ts: newest.ts });
  }

  // decisions: live buys decided, setups passed on, unfilled buys carried
  const live = items.filter((i): i is Extract<TapeItem, { kind: "signal" }> => i.kind === "signal" && i.mode === "live");
  const took = live.filter((s) => s.approved === true), passed = live.filter((s) => s.approved !== true);
  if (took.length) {
    const newest = took.reduce((a, b) => (t(b.ts) > t(a.ts) ? b : a));
    out.push({ key: "took", text: `Decided to buy ${list(took.map((s) => s.symbol))}`, to: q("all", newest.ts), tone: "calm", ts: newest.ts });
  }
  if (passed.length) {
    const newest = passed.reduce((a, b) => (t(b.ts) > t(a.ts) ? b : a));
    out.push({ key: "passed", text: `Passed on ${n(passed.length, "setup")} (${list(passed.map((s) => s.symbol))})`, to: q("decisions", newest.ts), tone: "calm", ts: newest.ts });
  }
  const carries = ev.filter((e) => e.type === "multi_day_carry" && !e.payload?.late_of); // R67-PHONE-1: a late send is no second try
  if (carries.length) {
    const last = carries.reduce((a, b) => (t(b.ts) > t(a.ts) ? b : a));
    const c = last.payload?.carried, k = Array.isArray(c) ? c.length : 0;
    out.push({ key: "carry", text: k ? `${NAME} carried ${n(k, "unfilled buy")} to the next session` : `${NAME} checked its unfilled buys for the next session`,
      to: "/safety", tone: "calm", ts: last.ts });
  }

  const rank: Record<LineTone, number> = { red: 0, warn: 1, calm: 2 };
  const order = (l: SinceLine) => (l.tone === "calm" ? (l.key.startsWith("fill") ? 2 : l.key === "took" || l.key === "passed" || l.key === "carry" ? 3 : 1.5) : rank[l.tone]);
  out.sort((a, b) => order(a) - order(b) || t(b.ts) - t(a.ts));
  return { lines: out.slice(0, MAX_LINES), more: Math.max(0, out.length - MAX_LINES) };
}
