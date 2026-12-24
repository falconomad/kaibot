// What Home says about a new paper run between "Start paper run" and the run's first session. Pure: unit-tested in
// startstate.test.ts. Sources: the overview's unapplied commands (kb_overview lists only commands with
// applied_at null), the run's status, and the engine heartbeat (`ts`, `detail.state`, `detail.next_open`).
// Only a stale heartbeat makes it say the run waits for the engine.
import type { Level, Overview, Run } from "./api";
import { dateEt, money, timeBoth } from "./fmt";
import { LEVELS } from "./model";
import { serverNow } from "./serverclock";
import { commandSeen, engineOnline } from "./enginebeat";

export { engineOnline, commandSeen, flattenState, SEEN_AFTER_S } from "./enginebeat";

export type StartState =
  | { kind: "none" }
  | { kind: "queued_waiting"; amount: number | null; level: string | null }   // command not applied, engine stale
  | { kind: "queued_online"; amount: number | null; level: string | null }    // command not applied, engine fresh
  | { kind: "queued_selling"; amount: number | null; level: string | null }   // seen by the engine: the old run is being sold
  | { kind: "scheduled"; online: boolean; nextOpen: string | null; marketOpen: boolean }; // applied: run scheduled

export function startState(run: Run, o: Overview | undefined, now = serverNow()): StartState {
  if (run.kind !== "paper" || !o) return { kind: "none" };
  const online = engineOnline(o, now);
  const cmd = o.pending_commands.find((p) => p.kind === "new_run");
  if (cmd) {
    const amount = Number(cmd.payload?.amount_usd);
    const level = typeof cmd.payload?.level === "string" ? cmd.payload.level : null;
    return { kind: commandSeen(o, cmd.ts, now) ? "queued_selling" : online ? "queued_online" : "queued_waiting", amount: Number.isFinite(amount) ? amount : null, level };
  }
  if (run.status !== "scheduled") return { kind: "none" };
  const d = o.heartbeat.find((h) => h.process === "engine")?.detail;
  const next = typeof d?.next_open === "string" && Number.isFinite(Date.parse(d.next_open)) ? d.next_open : null;
  const marketOpen = online && (d?.state === "trading" || d?.state === "managing");
  return { kind: "scheduled", online, nextOpen: online ? next : null, marketOpen };
}

/** A new run between "Start paper run" and its first session, in words; null when there is none. */
export function startWords(s: StartState): { lead?: string; text: string; /** the amount and the level in the text, for a page that sets them bold */ bold?: string[]; warn: boolean } | null {
  if (s.kind === "none") return null;
  if (s.kind === "scheduled") {
    const when = s.marketOpen ? "the market is open, so it starts within a minute or two"
      : s.nextOpen ? `starts at the next open, ${dateEt(s.nextOpen)}, ${timeBoth(s.nextOpen)}` : "starts at the next open";
    return { lead: "The engine has accepted it.", warn: false, text: s.online ? `Scheduled: ${when}.`
      : "Scheduled: it starts at the next open, if the engine is running then (its last heartbeat is more than 90 seconds old)." };
  }
  const bold = s.amount !== null ? [money(s.amount), ...(s.level && LEVELS[s.level as Level] ? [LEVELS[s.level as Level].name] : [])] : [];
  const run = `A new run${s.amount !== null ? ` of ${money(s.amount)}${s.level && LEVELS[s.level as Level] ? ` at ${LEVELS[s.level as Level].name}` : ""}` : ""}`;
  if (s.kind === "queued_waiting") return { warn: true, bold, text: `${run} is queued. It waits for the engine: its last heartbeat is more than 90 seconds old.` };
  if (s.kind === "queued_selling") return { warn: false, bold, text: `${run} is waiting: the old run's sale is not complete yet, buys are blocked.` };
  return { warn: false, bold, text: `${run} is queued. The engine is online and picks it up within about 10 seconds.` };
}
