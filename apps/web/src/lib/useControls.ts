// The run's two controls as state (pages/Controls.tsx on the web, SafetyControls on the phone app): which command is sent,
// with which key, what the page says between the tap and the engine's answer. No DOM and no component, so both apps run
// this one hook: Pause buying and Sell everything cannot differ between them (decision 29).
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useCallback, useEffect, useRef, useState } from "react";
import { NAME } from "../brand/brand";
import { api, type Health, type Overview, type Run } from "./api";
import { heldBook } from "./book";
import { type Kind } from "./commandstate";
import { useOutcome } from "./commandresult";
import { offlineNow } from "./keptsession";
import { useCommands } from "./commandstore";
import { flattenWords, pauseLine, runName } from "./controlwords";
import { levelPlan } from "./derive";
import { lastPauseCommand } from "./pausewords";
import { couldNot } from "./errorwords";
import { commandText } from "./explain";
import { day } from "./fmt";
import { LEVELS } from "./model";
import { runRefused } from "./runname";
import { isBefore, refusedWords } from "./runrefusal";
import { noteRefused, noteRunGone } from "./rungone";
import { serverNow } from "./serverclock";
import { holding, tradedSince } from "./startover";
import { tradingState } from "./tradingstate";
import { NOT_SENT, refusedBy, said } from "./writes";

export const FLATTEN_MORE = `${NAME} sends the sales while the market is open and tries again about every 10 seconds. With the market closed they go out at the next open. The run ends when everything is sold.`;

/** The card's fixed words. */
export const CONTROL_WORDS = {
  sell: "Sell everything and end the run…",
  again: "Send it again: sell everything and end the run…",
  keep: "Keep running",
  loading: "Loading what the run holds…",
  sending: "Sending…",
} as const;
/** "Sell everything" was asked for a run that is no longer the one on the screen. */
export const movedText = (run: Run) => `Another run is on the screen now (${runName(run)}), so the question was closed. Nothing was sent. Open it again if you mean this run.`;
export const endedText = (run: Run) => `This run has ${run.status}${run.end_reason ? `: ${run.end_reason}` : ""}. Start a new paper run under Settings › Runs and profiles.`;

/** W10-7: only an answer of the server says that a command was not taken; a lost connection says nothing about it. */
export const commandFailed = (e: unknown, /** it named an older run than the one shown now */ before = false) => refusedWords(e, before) ?? (refusedBy(e) ? `${couldNot("The command was refused", e)} Nothing was sent to the engine.`
  : "No answer to the command: it may have arrived. Check the state shown here. You can try again: a second try of the same command is queued once.");

/** What the controls work with before the overview has answered, or when it did not (#1974). */
const blank = (run: Run): Overview => ({ run, daily: [], heartbeat: [], pending_commands: [], ledger: null, today: null });
/** How long an overview can say that kaibo is not running: as long as a check-in is fresh (lib/tradingstate FRESH_S). */
const GOOD_MS = 90_000;

/** `read`: undefined while there is no overview. `dbDown`: the page knows that the database does not answer. */
export function useControls(run: Run, read: Overview | undefined, dbDown = false) {
  const qc = useQueryClient(), overview = read ?? blank(run);
  // the engine's state is not known: no overview, or one that is no longer good (its last read failed, or it is old). A
  // check-in in it that is still fresh counts all the same (lib/tradingstate, rule 0b)
  const blind = () => { const s = qc.getQueryState(["overview", run.id]); return !read || dbDown || s?.status === "error" || (!!s?.dataUpdatedAt && Date.now() - s.dataUpdatedAt > GOOD_MS); };
  // the run the question was asked for: with another run on the screen it closes, and the page says so
  const [asked, setAsked] = useState<number | null>(null);
  const confirm = asked === run.id, moved = asked !== null && !confirm;
  const setConfirm = (open: boolean) => setAsked(open ? run.id : null);
  // which button works, what it says, what a tap sends and with which key: lib/commandstate.ts, for both controls
  const c = useCommands(run, read ?? null, qc.getQueryState(["overview", run.id])?.dataUpdatedAt ?? 0), { view } = c, sale = view.sale;
  // the book's count and value for the confirmation (the shell's kb_book query, cached)
  const book = useQuery({ queryKey: ["book", run.id], queryFn: () => api.book(run.id), enabled: run.kind === "paper" && confirm, retry: false });
  const held = book.data ? holding(heldBook(book.data, overview.ledger)) : null;
  // a read of the list that is under way is waited for, never started over: asked for every 5 s, a slow one would otherwise
  // never get to fail, and Safety would never learn that the list can't be read (lib/rungone.ts)
  const askRuns = useCallback(() => { void qc.invalidateQueries({ queryKey: ["runs"] }, { cancelRefetch: false }); }, [qc]);
  const reload = () => { void qc.invalidateQueries({ queryKey: ["overview"] }); void qc.invalidateQueries({ queryKey: ["runs"] }); };
  const cmd = useMutation({
    mutationFn: ({ kind }: { kind: Kind; /** the run it was asked for */ run: number }) => c.send(kind, (key, payload) => api.command(kind, payload, key)),
    onSuccess: (sent) => { if (!sent) return; setConfirm(false); reload(); },
    onError: (e, x) => { noteRefused(qc, e, x.run); if (runRefused(e)) { void qc.invalidateQueries({ queryKey: ["overview"] }); askRuns(); } },
  });
  // the engine looks at the run again when it takes the command: its no is said here too, and the button is free again
  const { went, engineSaidNo, heard } = c, later = useOutcome(went, run.id), final = later.no !== null || later.other !== null;
  useEffect(() => {
    if (!went || !final) return;
    if (later.no !== null) engineSaidNo(went.key);
    if (later.changed) noteRunGone(qc, run.id);
    void qc.invalidateQueries({ queryKey: ["overview"] }); askRuns();
    return () => heard(went.key); // said until the next command, or until the page is left
  }, [went, final]); // eslint-disable-line react-hooks/exhaustive-deps -- once for each command
  const busy = cmd.isPending || c.sending !== null;
  // isPending is true only from the next draw on: a second tap in that moment must not send it again. Released with the
  // promise, which also ends when the page rests, and when the command was refused before anything ran (offline)
  const out = useRef(false);
  const send = (kind: Kind | null) => {
    if (!kind || busy || out.current) return;
    out.current = true;
    cmd.mutateAsync({ kind, run: run.id }).catch(() => { /* said from cmd.error */ }).finally(() => { out.current = false; });
  };
  // the overview is read more often than the list of runs: a pause from another device, or the run's end, is asked for at
  // once instead of within a minute (W8-12)
  const told = overview.run?.status;
  useEffect(() => { if (told && told !== run.status) void qc.invalidateQueries({ queryKey: ["runs"] }); }, [told, run.status, qc]);
  // the flatten has its own line below; the others are listed as before
  const pending = overview.pending_commands.filter((p) => p.kind !== "flatten_and_stop");
  const plan = levelPlan(run, overview.segments);
  const paused = run.status === "paused";
  // S7-25 (#1658): the run's status is asked again every 5 s until the engine has applied a pause or resume
  const waiting = !!view.back;
  useEffect(() => {
    if (!waiting) return;
    const id = setInterval(askRuns, 5_000);
    return () => clearInterval(id);
  }, [waiting, askRuns]);
  // S7-25: from the tap until the answer the button says "Sending…"
  const toggling = c.sending === "pause" || c.sending === "resume", iso = (ms: number | null) => (ms === null ? null : new Date(ms + serverNow() - Date.now()).toISOString());
  const ended = !["scheduled", "running", "paused"].includes(run.status);
  // the confirmation is open only while the sale can still be asked for; once it closed it stays closed (#2097, 2)
  const open = confirm && (sale.on || c.sending !== null) && !ended;
  if (confirm && !open) setAsked(null);
  // the sale names the run on the screen, and the server refuses it for another one. While the question is open the list is asked again: a run that starts meanwhile closes it (W10-1)
  useEffect(() => {
    if (!open) return;
    const id = setInterval(askRuns, 5_000);
    askRuns();
    return () => clearInterval(id);
  }, [open, askRuns]);
  const line = ended ? null : pauseLine({ paused, pending: view.pending, sentAt: iso(view.sentAt), appliedAt: iso(c.changed) });
  const others = pending.filter((p) => p.kind !== "pause" && p.kind !== "resume");
  const unread = !held && !book.isPending;
  // W10-6: a command whose answer was lost, and that an overview asked for after it shows: it arrived, so its error is over. An
  // older overview proves nothing (it may say "paused" while a resume is queued), and a refusal is never over by itself.
  // Read from the cache, where the answer and the time it landed always belong together
  const lost = cmd.isError && !refusedBy(cmd.error) && (cmd.error as { message?: unknown } | null)?.message !== NOT_SENT ? cmd.variables.kind : null;
  const after = lost && c.reread ? qc.getQueryData<Overview>(["overview", run.id]) : undefined, queued = after && lastPauseCommand(after.pending_commands)?.kind;
  const arrived = !!after && (lost === "flatten_and_stop" ? after.pending_commands.some((p) => p.kind === lost)
    : queued ? queued === lost : after.run?.status === run.status && (lost === "pause") === paused);
  const { reset } = cmd;
  useEffect(() => { if (arrived) reset(); }, [arrived, reset]);
  return {
    ended, paused, toggling, main: view.main, back: view.back,
    /** the finger on the two buttons: down, up, a key instead; and the tap */
    onMain: { ...c.main, tap: () => send(c.main.tap()) }, onBack: { ...c.back, tap: () => send(c.back.tap()) },
    /** what is said about a sale that was sent; null: none was */
    flat: sale.state, flatText: sale.text,
    /** the sale's row; null: one was sent within two minutes, or a command is on its way */
    sellRow: !ended && (sale.on || open) ? (sale.again ? CONTROL_WORDS.again : CONTROL_WORDS.sell) : null,
    /** in the question: what was sent before */
    againNote: sale.note,
    busy, line,
    confirm: open,
    /** a new question starts without the last one's failure */
    /** the question closed because another run came on the screen */
    moved: later.other ?? (moved && !cmd.isPending && !cmd.isError ? movedText(run) : null),
    setConfirm: (open: boolean) => { if (open && cmd.isError) cmd.reset(); if (open && final && went) heard(went.key); setConfirm(open); },
    /** "Loading what the run holds…": never a reason to hold the button back (#1971) */
    holdsLoading: (held?.stocks ?? null) === null && !unread,
    words: () => flattenWords({ name: runName(run), stocks: held?.stocks ?? null, value: held?.invested ?? null, unread, since: !!held && tradedSince(book.data?.session, new Date(serverNow())),
      started: run.started_on, newRun: overview.pending_commands.some((p) => p.kind === "new_run"), now: new Date(serverNow()), beat: overview.heartbeat.find((h) => h.process === "engine"),
      state: tradingState(run, overview, qc.getQueryData<Health>(["health"])?.events, serverNow(), !offlineNow(), blind() ? NaN : null) }),
    sellEverything: () => send("flatten_and_stop"),
    levelLine: plan.next ? `${LEVELS[plan.current ?? "balanced"].name} today; ${LEVELS[plan.next.level].name} from ${day(plan.next.from_session)}.` : null,
    error: cmd.isError && !arrived ? said(cmd.error, commandFailed(cmd.error, isBefore(cmd.variables.run, run.id))) : later.no,
    waitingFor: others.length ? `Waiting for the engine: ${others.map((p) => commandText(p.kind)).join(", ")}` : null,
  };
}
export type ControlsState = ReturnType<typeof useControls>;
