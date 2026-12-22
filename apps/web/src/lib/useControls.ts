// The run's two controls as state (pages/Controls.tsx on the web, SafetyControls on the phone app): which command is sent,
// with which key, what the page says between the tap and the engine's answer. No DOM and no component, so both apps run
// this one hook: Pause buying and Sell everything cannot differ between them (decision 29).
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useEffect, useRef, useState } from "react";
import { NAME } from "../brand/brand";
import { api, type CommandKind, type Overview, type Run } from "./api";
import { flattenWords, pauseControl, pauseLine } from "./controlwords";
import { levelPlan } from "./derive";
import { commandText } from "./explain";
import { day } from "./fmt";
import { intentKeys } from "./intentkey";
import { LEVELS } from "./model";
import { serverNow } from "./serverclock";
import { flattenState } from "./startstate";
import { holding, tradedSince } from "./startover";
import { said } from "./writes";
import { RUN_WORDS, resultWords, runRefusal, sendForRun } from "./runcommand";

/** "Flatten and stop" between the click and the run's end (M9 1.2, #525): the engine keeps the command unapplied
 *  until every position is sold, so "waiting for the engine" would be wrong while the engine is online. */
// #1323: "Sell everything and end the run" in the owner's words (docs/design/content_guide.md); the command is the same
export const FLATTEN_TEXT = {
  sent: `Sell everything is sent. ${NAME} picks it up within about 10 seconds.`,
  waiting: "Sell everything is waiting: the sale is not complete yet, buys are blocked.",
  engine_off: `Sell everything waits for ${NAME}: it has not checked in for more than 90 seconds.`,
} as const;
export const FLATTEN_MORE = `${NAME} sends the sales while the market is open and tries again about every 10 seconds. With the market closed they go out at the next open. The run ends when everything is sold.`;

/** The card's fixed words. */
export const CONTROL_WORDS = {
  sell: "Sell everything and end the run…",
  keep: "Keep running",
  loading: "Loading what the run holds…",
  sending: "Sending…",
} as const;
/** "Sell everything" was asked for a run that is no longer the one on the screen. */
export const movedText = (run: Run) => `Another run is on the screen now (${run.label ?? `Run ${run.id}`}), so the question was closed. Nothing was sent. Open it again if you mean this run.`;
export const endedText = (run: Run) => `This run has ${run.status}${run.end_reason ? `: ${run.end_reason}` : ""}. Start a new paper run under Settings › Runs and profiles.`;

export function useControls(run: Run, overview: Overview) {
  const qc = useQueryClient();
  // the run the question was asked for: with another run on the screen it closes, and the page says so
  const [asked, setAsked] = useState<number | null>(null);
  const confirm = asked === run.id, moved = asked !== null && !confirm;
  const setConfirm = (open: boolean) => setAsked(open ? run.id : null);
  // one set of keys per run: a command for this run is never answered as the repeat of one for another
  const keys = useRef(new Map<number, ReturnType<typeof intentKeys>>());
  const keysOf = (id: number) => { const k = keys.current.get(id) ?? intentKeys(); keys.current.set(id, k); return k; };
  // #1323: the pause's receipt: when it was sent, and when the page saw the engine apply it
  const [sentAt, setSentAt] = useState<string | null>(null);
  const [appliedAt, setAppliedAt] = useState<string | null>(null);
  // S7-25 (#1658): the pause or resume this page sent and got an answer for, until the run shows it applied
  const [sentKind, setSentKind] = useState<"pause" | "resume" | null>(null);
  const lastStatus = useRef(run.status), lastRun = useRef(run.id);
  useEffect(() => {
    if (lastRun.current !== run.id) { lastRun.current = run.id; lastStatus.current = run.status; setSentAt(null); setSentKind(null); setAppliedAt(null); setWatch(null); return; } // a receipt belongs to its run
    if (lastStatus.current !== run.status && (run.status === "paused" || lastStatus.current === "paused")) setAppliedAt(new Date(serverNow()).toISOString());
    lastStatus.current = run.status;
  }, [run.id, run.status]);
  // the book's count and value for the confirmation (the shell's kb_book query, cached)
  const book = useQuery({ queryKey: ["book", run.id], queryFn: () => api.book(run.id), enabled: run.kind === "paper" && confirm, retry: false });
  const held = book.data ? holding(book.data) : null;
  // what became of the last command (0110): asked until the engine has answered, and only while this run is on the screen
  const [watch, setWatch] = useState<{ idem: string; kind: CommandKind } | null>(null);
  const late = useQuery({ queryKey: ["command", watch?.idem], queryFn: () => api.commandResult(watch!.idem), enabled: !!watch, retry: false,
    refetchInterval: (q) => (q.state.data?.state === "waiting" ? 5_000 : false) });
  const cmd = useMutation({
    mutationFn: ({ kind, payload, id }: { kind: CommandKind; payload?: Record<string, unknown>; id: number }) => {
      const k = keysOf(id);
      return sendForRun(api.command, { kind, payload, run: id, key: (renew) => { if (renew) k.done(kind, payload); return k.key(kind, payload); } });
    },
    onSuccess: (r, v) => { keysOf(v.id).done(v.kind, v.payload); if (v.id === lastRun.current && r.run_checked !== undefined) setWatch({ idem: r.idem, kind: v.kind }); if (v.id === lastRun.current && (v.kind === "pause" || v.kind === "resume")) { setSentAt(new Date(serverNow()).toISOString()); setSentKind(v.kind); setAppliedAt(null); }
      setConfirm(false); qc.invalidateQueries({ queryKey: ["overview"] }); qc.invalidateQueries({ queryKey: ["runs"] }); },
  });
  // isPending is true only from the next draw on: a second tap in that moment must not send it again
  const out = useRef(false);
  const send = (kind: CommandKind, payload?: Record<string, unknown>) => {
    if (cmd.isPending || out.current) return;
    out.current = true;
    cmd.mutate({ kind, payload, id: run.id }, { onSettled: () => { out.current = false; } });
  };
  const flat = flattenState(overview);
  // the flatten has its own line below; the others are listed as before
  const pending = overview.pending_commands.filter((p) => p.kind !== "flatten_and_stop");
  const plan = levelPlan(run, overview.segments);
  const paused = run.status === "paused";
  // S7-25 (#1658): the command's own answer stands for it until the overview lists it, so the tap shows at once: the
  // line says "Pause sent HH:MM · waiting…" and the button already offers to take it back. The run's status is asked
  // again every 5 s until the engine has applied it.
  const waiting = !!sentKind && !!sentAt && !appliedAt && (sentKind === "pause") !== paused;
  const listed = overview.pending_commands.some((p) => p.kind === "pause" || p.kind === "resume");
  const pendingNow: Overview["pending_commands"] = waiting && !listed
    ? [...overview.pending_commands, { kind: sentKind!, ts: sentAt!, payload: {} } as Overview["pending_commands"][number]] : overview.pending_commands;
  useEffect(() => {
    if (!waiting) return;
    const id = setInterval(() => { void qc.invalidateQueries({ queryKey: ["runs"] }); }, 5_000);
    return () => clearInterval(id);
  }, [waiting, qc]);
  // W6-1 (#1575): the button follows the newest waiting pause or resume, so a queued resume can be taken back
  const pc = pauseControl({ paused, pending: pendingNow });
  // S7-25: from the tap until the answer the button says "Sending…"
  const toggling = cmd.isPending && (cmd.variables?.kind === "pause" || cmd.variables?.kind === "resume");
  const ended = !["scheduled", "running", "paused"].includes(run.status);
  const line = ended ? null : pauseLine({ paused, pending: pendingNow, sentAt, appliedAt });
  const others = pending.filter((p) => p.kind !== "pause" && p.kind !== "resume");
  const unread = !held && !book.isPending;
  return {
    ended, flat, paused, pc, toggling, busy: cmd.isPending, line,
    /** the confirmation: open only while the sale can still be asked for */
    confirm: confirm && flat === "none" && !ended,
    /** a new question starts without the last one's failure */
    /** the question closed because another run came on the screen */
    moved: moved && !cmd.isPending && !cmd.isError ? movedText(run) : null,
    setConfirm: (open: boolean) => { if (open && cmd.isError) cmd.reset(); setConfirm(open); },
    /** "Loading what the run holds…": never a reason to hold the button back (#1971) */
    holdsLoading: (held?.stocks ?? null) === null && !unread,
    words: () => flattenWords({ stocks: held?.stocks ?? null, value: held?.invested ?? null, unread, since: !!held && tradedSince(book.data?.session, new Date(serverNow())),
      started: run.started_on, newRun: overview.pending_commands.some((p) => p.kind === "new_run"), now: new Date(serverNow()), beat: overview.heartbeat.find((h) => h.process === "engine") }),
    togglePause: () => send(pc.kind), sellEverything: () => send("flatten_and_stop"),
    levelLine: plan.next ? `${LEVELS[plan.current ?? "balanced"].name} today; ${LEVELS[plan.next.level].name} from ${day(plan.next.from_session)}.` : null,
    /** it was queued, but something else happened than what was pressed */
    outcome: resultWords(watch?.kind ?? null, late.data) ?? (cmd.isSuccess && cmd.variables?.kind === "pause" && cmd.data.run_changed ? RUN_WORDS.pausedOther : null),
    error: cmd.isError ? runRefusal(cmd.error) ?? said(cmd.error, `The command was not sent: ${cmd.error instanceof Error ? cmd.error.message : String(cmd.error)}. Try again; a second try of the same command is queued once.`) : null,
    waitingFor: others.length ? `Waiting for the engine: ${others.map((p) => commandText(p.kind)).join(", ")}` : null,
  };
}
export type ControlsState = ReturnType<typeof useControls>;
