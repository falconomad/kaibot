// The engine's state for a screen, as the web's header chip works it out (apps/web/src/components/Shell.tsx
// `engineChip`), without the CSS: `tone` names the colour, each app maps it to its tokens. Ported because the web keeps
// it in a component file; the web's chip moves onto this module when its lanes settle (M33 "move the pure modules").
// Keep the two in step until then: tests/engine.test.ts in apps/mobile pins the cases.
import type { Heartbeat, Overview, Run } from "./types";
import { engineClock } from "./engineclock";
import { type HealthEvent, JOURNAL_REASON, journalDamaged } from "./journalstop";
import { EVERY, type Freshness, freshness } from "./freshness";
import { hostOf, lastSeenText } from "./ownernotes";
import { AHEAD_S, serverNow } from "./serverclock";
import { NAME } from "./brand";

export type EngineTone = "ai" | "stale" | "fail" | "warn" | "quiet" | "live";
export interface EngineState {
  tone: EngineTone; text: string; sub: string; live: boolean; asleep: boolean; note: string;
  lost?: boolean; journal?: boolean; late?: boolean; fresh?: Freshness; host?: string;
}
/** This screen's own link: the device is offline, or the last read of the database failed at the connection. */
export interface Link { offline: boolean; dbDown: boolean; since: number | null }

const STATE_TEXT: Record<string, string> = {
  trading: "Running", managing: "Running", market_closed: "Market closed", idle: "Idle",
  starting: "Starting", error: "Error, retrying", preparing: "Loading price history",
};
const hm = (ms: number) => new Intl.DateTimeFormat(undefined, { hour: "2-digit", minute: "2-digit" }).format(ms);

export function engineState(o: Pick<Overview, "heartbeat"> | undefined, run: Pick<Run, "kind">, events?: HealthEvent[],
  nowMs = serverNow(), link?: Link): EngineState {
  const beat: Heartbeat | undefined = o?.heartbeat.find((h) => h.process === "engine");
  if (run.kind === "replay") return { tone: "ai", text: "Replay", sub: "past data", live: false, asleep: false, note: "" };
  if (link && (link.offline || link.dbDown) && (!beat || (nowMs - new Date(beat.ts).getTime()) / 1000 > 90)) {
    const since = link.since !== null ? ` since ${hm(link.since)}` : "";
    const what = link.offline ? "this device is offline" : `no answer from ${NAME}'s database`;
    return { tone: "stale", text: "Connection lost", sub: `${what}${since}`, live: false, asleep: false, lost: true,
      note: `Connection lost: ${what}${since}. The engine's state is unknown here, not off; it does not depend on this device.` };
  }
  if (journalDamaged(events, beat))
    return { tone: "fail", text: "Stopped — journal damaged", sub: "needs you at the Mac", live: false, asleep: false,
      note: `Stopped — ${JOURNAL_REASON}`, journal: true };
  const offline = "Engine offline · no new trades until it is back";
  if (!beat) {
    const c = engineClock(new Date(nowMs), null);
    if (c.kind === "late") return { tone: "stale", text: "Engine late", sub: `expected since ${c.wake}`, live: false, asleep: false, note: c.text, late: true };
    return { tone: "stale", text: "Engine offline", sub: "never connected", live: false, asleep: false, note: offline };
  }
  const now = new Date(nowMs);
  const age = (now.getTime() - new Date(beat.ts).getTime()) / 1000;
  const state = beat.detail?.state ?? "unknown";
  if (state !== "stopped" && age < -AHEAD_S)
    return { tone: "warn", text: "Engine clock ahead", sub: "its heartbeat is dated in the future", live: false, asleep: false,
      note: "The engine's clock is ahead of the database's, so this page cannot tell whether it is running" };
  if (state === "stopped" || age > 90) {
    const c = engineClock(now, beat);
    if (c.kind === "late") return { tone: "stale", text: "Engine late", sub: `expected since ${c.wake}`, live: false, asleep: false, note: c.text, late: true };
    if (c.kind !== "offline")
      return { tone: "quiet", text: c.kind === "asleep" ? "Engine asleep" : "Engine off", sub: c.wake ? `starts ${c.wake}` : "market closed",
        live: false, asleep: true, note: c.text };
    const fresh = freshness(Date.parse(beat.ts), EVERY.heartbeat, now.getTime());
    const host = hostOf(beat.detail) ?? undefined;
    return { tone: "stale", text: "Engine offline", sub: fresh.text ?? "", live: false, asleep: false,
      note: host ? `${c.text} · ${lastSeenText(host)}` : c.text, fresh, host };
  }
  return { tone: state === "error" ? "warn" : "live", text: STATE_TEXT[state] ?? state, sub: beat.detail?.host ?? "", live: true, asleep: false, note: "" };
}

/** The engine heartbeat's `detail` (apps/web/src/components/Experiment.tsx `engineDetail`). */
export const engineDetail = (beats: Heartbeat[] | undefined) => beats?.find((b) => b.process === "engine")?.detail ?? null;
