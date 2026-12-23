// The run's two controls as state (pages/Controls.tsx on the web, SafetyControls on the phone app): which command is sent,
// with which key, what the page says between the tap and the engine's answer. No DOM and no component, so both apps run
// this one hook: Pause buying and Sell everything cannot differ between them (decision 29).
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useEffect, useRef, useState } from "react";
import { NAME } from "../brand/brand";
import { api, type CommandKind, type Health, type Overview, type Run } from "./api";
import { SENT_LABEL, flattenWords, pauseControl, pauseLine } from "./controlwords";
import { levelPlan } from "./derive";
import { commandText } from "./explain";
import { clock, day } from "./fmt";
import { intentKeys } from "./intentkey";
import { LEVELS } from "./model";
import { readFrom } from "./readfrom";
import { AGAIN_MS, isOver, isStale, newWish, pauseFor, saleAgain, saleFor, saleOver, sendPause, sendSale, usePause, useSale } from "./salereceipt";
import { serverNow } from "./serverclock";
import { flattenState } from "./startstate";
import { holding, tradedSince } from "./startover";
import { tradingState } from "./tradingstate";
import { said } from "./writes";

/** "Flatten and stop" between the click and the run's end (M9 1.2, #525): the engine keeps the command unapplied
 *  until every position is sold, so "waiting for the engine" would be wrong while the engine is online. */
// #1323: "Sell everything and end the run" in the owner's words (docs/design/content_guide.md); the command is the same
export const FLATTEN_TEXT = {
  sent: `Sell everything is sent. ${NAME} picks it up within about 10 seconds.`,
  waiting: "Sell everything is waiting: the sale is not complete yet, buys are blocked.",
  engine_off: `Sell everything waits for ${NAME}: it has not checked in for more than 90 seconds.`,
} as const;
export const FLATTEN_MORE = `${NAME} sends the sales while the market is open and tries again about every 10 seconds. With the market closed they go out at the next open. The run ends when everything is sold.`;

/** The receipt of a sale the page cannot follow: whether it is waiting, done or refused could not be read (W8-7). */
export const saleUnknown = (at: number) => `Sell everything was sent at ${clock(new Date(at).toISOString())}. What became of it could not be read yet.`;
/** The first moments after the answer, until the server's list is read again. */
const JUST_SENT_MS = 15_000;
/** After the button's words changed, a tap meant for the old ones may still be on its way (W8-2). */
export const QUIET_MS = 1_000;
const LIVE = ["scheduled", "running", "paused"];

/** The card's fixed words. */
export const CONTROL_WORDS = {
  sell: "Sell everything and end the run…",
  again: "Send it again: sell everything and end the run…",
  keep: "Keep running",
  loading: "Loading what the run holds…",
  sending: "Sending…",
} as const;
/** "Sell everything" was asked for a run that is no longer the one on the screen. */
export const movedText = (run: Run) => `Another run is on the screen now (${run.label ?? `Run ${run.id}`}), so the question was closed. Nothing was sent. Open it again if you mean this run.`;
export const endedText = (run: Run) => `This run has ${run.status}${run.end_reason ? `: ${run.end_reason}` : ""}. Start a new paper run under Settings › Runs and profiles.`;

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
  // one set of keys per run: a command for this run is never answered as the repeat of one for another
  const keys = useRef(new Map<number, ReturnType<typeof intentKeys>>());
  const keysOf = (id: number) => { const k = keys.current.get(id) ?? intentKeys(); keys.current.set(id, k); return k; };
  // #1323: the pause's receipt: when it was sent, and when the page saw the engine apply it
  const [appliedAt, setAppliedAt] = useState<string | null>(null);
  // S7-25 (#1658): the pause or resume that was sent and answered, here or by what stood in for this page
  const sentPause = pauseFor(usePause(), run.id), sentAt = sentPause && new Date(sentPause.at + (serverNow() - Date.now())).toISOString();
  const [, again] = useState(0);
  const lastStatus = useRef(run.status), lastRun = useRef(run.id);
  useEffect(() => {
    if (lastRun.current !== run.id) { lastRun.current = run.id; lastStatus.current = run.status; setAppliedAt(null); newWish(); return; } // a receipt belongs to its run
    if (lastStatus.current !== run.status && (run.status === "paused" || lastStatus.current === "paused")) setAppliedAt(new Date(serverNow()).toISOString());
    if (lastStatus.current !== run.status) newWish();
    lastStatus.current = run.status;
  }, [run.id, run.status]);
  // the book's count and value for the confirmation (the shell's kb_book query, cached)
  const book = useQuery({ queryKey: ["book", run.id], queryFn: () => api.book(run.id), enabled: run.kind === "paper" && confirm, retry: false });
  const held = book.data ? holding(book.data) : null;
  // isPending is true only from the next draw on: a second tap in that moment must not send it again
  const out = useRef(false);
  const cmd = useMutation({
    // released here and not in a callback of mutate(): that one is not called while the page rests, and both controls
    // would then stay dead when it is back
    mutationFn: async ({ kind, payload, id }: { kind: CommandKind; payload?: Record<string, unknown>; id: number }) => {
      try {
        if (kind === "flatten_and_stop") return await sendSale(id, (key) => api.command(kind, payload, key));
        if (kind === "pause" || kind === "resume") return await sendPause(id, kind, (key) => api.command(kind, payload, key));
        return await api.command(kind, payload, keysOf(id).key(kind, payload));
      } finally { out.current = false; }
    },
    onSuccess: (_r, v) => { keysOf(v.id).done(v.kind, v.payload); if (v.id === lastRun.current && (v.kind === "pause" || v.kind === "resume")) setAppliedAt(null);
      setConfirm(false); qc.invalidateQueries({ queryKey: ["overview"] }); qc.invalidateQueries({ queryKey: ["runs"] }); },
  });
  const send = (kind: CommandKind, payload?: Record<string, unknown>) => {
    if (cmd.isPending || out.current) return;
    out.current = true;
    cmd.mutate({ kind, payload, id: run.id });
  };
  const listed = flattenState(overview), mine = saleFor(useSale(), run.id);
  // the server's own answers: when this run's overview was last read and asked for, and whether the run still goes on in it.
  // What it lists counts for AGAIN_MS: an overview that cannot be read any more must not hold a control back.
  const readAt = qc.getQueryState(["overview", run.id])?.dataUpdatedAt ?? 0, asked0 = readFrom(run.id, readAt), old = readAt > 0 && Date.now() - readAt >= AGAIN_MS, goesOn = LIVE.includes(overview.run?.status ?? run.status);
  const over = !!mine && goesOn && isOver(mine, asked0, listed !== "none");
  useEffect(() => { if (over) saleOver(); }, [over]);
  // the overview is read more often than the list of runs: a pause from another device, or the run's end, is asked for at
  // once instead of within a minute (W8-12)
  const behind = !goesOn && LIVE.includes(run.status), told = overview.run?.status;
  useEffect(() => { if (told && told !== run.status) void qc.invalidateQueries({ queryKey: ["runs"] }); }, [told, run.status, qc]);
  const soldAt = mine?.at ?? (listed !== "none" && old ? Date.parse(overview.pending_commands.find((p) => p.kind === "flatten_and_stop")!.ts) : null);
  const flat = listed !== "none" && !old ? listed : !soldAt || over ? "none" as const : behind || Date.now() - soldAt < JUST_SENT_MS ? "sent" as const : "unknown" as const;
  // after AGAIN_MS without a word of it the sale may be sent again, behind its question
  const resend = flat === "unknown" && (mine ? isStale(mine) : true), offered = flat === "none" || resend;
  // the flatten has its own line below; the others are listed as before
  const pending = overview.pending_commands.filter((p) => p.kind !== "flatten_and_stop");
  const plan = levelPlan(run, overview.segments);
  const paused = run.status === "paused";
  // S7-25 (#1658): the command's own answer stands for it until the overview lists it, so the tap shows at once: the
  // line says "Pause sent HH:MM · waiting…" and the button already offers to take it back. The run's status is asked
  // again every 5 s until the engine has applied it.
  // it ends when an overview asked for after it has no such command any more (taken back on another device, or the engine
  // could not apply it), and after AGAIN_MS whatever is known: a pause may always be asked for again
  const sentKind = sentPause?.kind, listedNow = old ? [] : overview.pending_commands;
  const queued = listedNow.some((p) => p.kind === "pause" || p.kind === "resume");
  const waiting = !!sentPause && !appliedAt && (sentKind === "pause") !== paused && Date.now() - sentPause.at < AGAIN_MS && !(asked0 > sentPause.at && !queued && told === run.status);
  const pendingNow: Overview["pending_commands"] = waiting && !queued
    ? [...listedNow, { kind: sentKind!, ts: sentAt!, payload: {} } as Overview["pending_commands"][number]] : listedNow;
  useEffect(() => {
    if (!waiting) return;
    const id = setInterval(() => { void qc.invalidateQueries({ queryKey: ["runs"] }); }, 5_000);
    return () => clearInterval(id);
  }, [waiting, qc]);
  // the two minutes pass also while nothing new is read
  const clockRuns = waiting || flat !== "none" || queued;
  useEffect(() => {
    if (!clockRuns) return;
    const id = setInterval(() => again((n) => n + 1), 5_000);
    return () => clearInterval(id);
  }, [clockRuns]);
  // W6-1 (#1575): the button follows the newest waiting pause or resume, so a queued resume can be taken back
  const pc = pauseControl({ paused, pending: pendingNow });
  // W8-2: what a tap does is what the words said when the finger went down. While a pause or resume waits, the main
  // button is only its receipt and taking it back has a button of its own, somewhere else; and right after the words
  // changed a tap is not taken.
  const main = pc.takesBack ? { label: SENT_LABEL[pc.kind === "resume" ? "pause" : "resume"], kind: pc.kind === "resume" ? "pause" as const : "resume" as const, off: true }
    : { label: pc.label, kind: pc.kind, off: false };
  const shown = useRef({ label: main.label, at: 0 }), down = useRef<{ kind: "pause" | "resume"; ok: boolean } | null>(null);
  useEffect(() => { if (shown.current.label !== main.label) shown.current = { label: main.label, at: Date.now() }; }, [main.label]);
  const calm = () => shown.current.label === main.label && Date.now() - shown.current.at >= QUIET_MS;
  // S7-25: from the tap until the answer the button says "Sending…"
  const toggling = cmd.isPending && (cmd.variables?.kind === "pause" || cmd.variables?.kind === "resume");
  const ended = !["scheduled", "running", "paused"].includes(run.status);
  const line = ended ? null : pauseLine({ paused, pending: pendingNow, sentAt, appliedAt });
  const others = pending.filter((p) => p.kind !== "pause" && p.kind !== "resume");
  const unread = !held && !book.isPending;
  return {
    ended, flat, paused, main, toggling,
    /** what is said about a sale that was sent; null: none was */
    flatText: flat === "none" ? null : flat === "unknown" ? saleUnknown(soldAt!) : FLATTEN_TEXT[flat],
    /** the sale's row; null: it is on its way and must not be asked for twice */
    sellRow: offered && !ended ? (resend ? CONTROL_WORDS.again : CONTROL_WORDS.sell) : null,
    /** in the question: it was sent before */
    againNote: resend ? saleAgain(soldAt!) : null,
    /** takes back a pause or resume that waits, from its own place */
    takeBack: pc.takesBack ? { label: pc.label, press: () => send(pc.kind) } : null,
    busy: cmd.isPending, line,
    /** the confirmation: open only while the sale can still be asked for */
    confirm: confirm && offered && !ended,
    /** a new question starts without the last one's failure */
    /** the question closed because another run came on the screen */
    moved: moved && !cmd.isPending && !cmd.isError ? movedText(run) : null,
    setConfirm: (open: boolean) => { if (open && cmd.isError) cmd.reset(); setConfirm(open); },
    /** "Loading what the run holds…": never a reason to hold the button back (#1971) */
    holdsLoading: (held?.stocks ?? null) === null && !unread,
    words: () => flattenWords({ stocks: held?.stocks ?? null, value: held?.invested ?? null, unread, since: !!held && tradedSince(book.data?.session, new Date(serverNow())),
      started: run.started_on, newRun: overview.pending_commands.some((p) => p.kind === "new_run"), now: new Date(serverNow()), beat: overview.heartbeat.find((h) => h.process === "engine"),
      state: tradingState(run, overview, qc.getQueryData<Health>(["health"])?.events, serverNow(), globalThis.navigator?.onLine !== false, blind() ? NaN : null) }),
    /** the finger went down on the main button; on a button that is only a receipt it means nothing */
    touchPause: () => { down.current = { kind: main.kind, ok: !main.off && calm() }; },
    /** a key press has no finger */
    keyPause: () => { down.current = null; },
    togglePause: () => { const d = down.current; down.current = null; if (!main.off && (d ? d.ok : calm())) send(d?.kind ?? main.kind); },
    sellEverything: () => send("flatten_and_stop"),
    levelLine: plan.next ? `${LEVELS[plan.current ?? "balanced"].name} today; ${LEVELS[plan.next.level].name} from ${day(plan.next.from_session)}.` : null,
    error: cmd.isError ? said(cmd.error, `The command was not sent: ${cmd.error instanceof Error ? cmd.error.message : String(cmd.error)}. Try again; a second try of the same command is queued once.`) : null,
    waitingFor: others.length ? `Waiting for the engine: ${others.map((p) => commandText(p.kind)).join(", ")}` : null,
  };
}
export type ControlsState = ReturnType<typeof useControls>;
