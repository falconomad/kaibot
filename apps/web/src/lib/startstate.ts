// What Home says about a new paper run between "Start paper run" and the run's first session. Pure: unit-tested in
// startstate.test.ts. Sources: the overview's unapplied commands (kb_overview lists only commands with
// applied_at null), the run's status, and the engine heartbeat (`ts`, `detail.state`, `detail.next_open`).
// Only a stale heartbeat makes it say the run waits for the engine.
import { NAME } from "../brand/brand";
import type { Level, Overview, Run } from "./api";
import { dateEt, money, timeBoth } from "./fmt";
import { LEVELS } from "./model";
import { serverNow } from "./serverclock";
import { commandSeen, engineOnline } from "./enginebeat";

export type StartState =
  | { kind: "none" }
  | { kind: "queued_waiting"; amount: number | null; level: string | null; /** this page hears nothing now: the last check-in it has says nothing about the engine */ unseen?: true }   // command not applied, engine stale
  | { kind: "queued_online"; amount: number | null; level: string | null }    // command not applied, engine fresh
  | { kind: "queued_selling"; amount: number | null; level: string | null }   // seen by the engine: the old run is being sold
  | { kind: "scheduled"; online: boolean; nextOpen: string | null; marketOpen: boolean; unseen?: true }; // applied: run scheduled

/** `unseen`: the connection is lost, or only stored figures are on screen (the header chip's `lost` and `checking`). */
export function startState(run: Run, o: Overview | undefined, now = serverNow(), unseen = false): StartState {
  if (run.kind !== "paper" || !o) return { kind: "none" };
  const online = engineOnline(o, now), blind = unseen && !online ? { unseen: true as const } : {};
  const cmd = o.pending_commands.find((p) => p.kind === "new_run");
  if (cmd) {
    const amount = Number(cmd.payload?.amount_usd);
    const level = typeof cmd.payload?.level === "string" ? cmd.payload.level : null;
    const seen = { amount: Number.isFinite(amount) ? amount : null, level };
    return commandSeen(o, cmd.ts, now) ? { kind: "queued_selling", ...seen } : online ? { kind: "queued_online", ...seen } : { kind: "queued_waiting", ...seen, ...blind };
  }
  if (run.status !== "scheduled") return { kind: "none" };
  const d = o.heartbeat.find((h) => h.process === "engine")?.detail;
  const next = typeof d?.next_open === "string" && Number.isFinite(Date.parse(d.next_open)) ? d.next_open : null;
  const marketOpen = online && ["trading", "managing", "sending"].includes(String(d?.state));
  return { kind: "scheduled", online, nextOpen: online ? next : null, marketOpen, ...blind };
}

/** A new run between "Start paper run" and its first session, in words; null when there is none. */
export function startWords(s: StartState): { lead?: string; text: string; /** the amount and the level in the text, for a page that sets them bold */ bold?: string[]; warn: boolean } | null {
  if (s.kind === "none") return null;
  if (s.kind === "scheduled") {
    if (s.unseen) return { lead: "The engine has accepted it.", warn: false, text: `Scheduled when this page last heard from ${NAME}: it starts once the market is open and the engine is running. This page can't see that right now.` };
    const when = s.marketOpen ? "the market is open, so it starts within a minute or two"
      : s.nextOpen ? `starts at the next open, ${dateEt(s.nextOpen)}, ${timeBoth(s.nextOpen)}` : "starts at the next open";
    return { lead: "The engine has accepted it.", warn: false, text: s.online ? `Scheduled: ${when}.`
      : "Scheduled: it starts at the next open, if the engine is running then (its last heartbeat is more than 90 seconds old)." };
  }
  const bold = s.amount !== null ? [money(s.amount), ...(s.level && LEVELS[s.level as Level] ? [LEVELS[s.level as Level].name] : [])] : [];
  const run = `A new run${s.amount !== null ? ` of ${money(s.amount)}${s.level && LEVELS[s.level as Level] ? ` at ${LEVELS[s.level as Level].name}` : ""}` : ""}`;
  if (s.kind === "queued_waiting" && s.unseen) return { warn: false, bold, text: `${run} was queued when this page last heard from ${NAME}. This page can't see right now whether the engine is running or has picked it up.` };
  if (s.kind === "queued_waiting") return { warn: true, bold, text: `${run} is queued. It waits for the engine: its last heartbeat is more than 90 seconds old.` };
  if (s.kind === "queued_selling") return { warn: false, bold, text: `${run} is waiting: the old run's sale is not complete yet, buys are blocked.` };
  return { warn: false, bold, text: `${run} is queued. The engine is online and picks it up within about 10 seconds.` };
}
