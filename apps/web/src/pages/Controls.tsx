// The run's controls (Settings): pause or resume entries, flatten and stop. The level moved to the Rule page (#1340).
// Its own file so that only Settings loads it: pages/Home.tsx is part of the first load (#297).
import { useMutation, useQueryClient } from "@tanstack/react-query";
import { useEffect, useRef, useState } from "react";
import { useQuery } from "@tanstack/react-query";
import { Sheet } from "../components/Sheet";
import { flattenWords, pauseControl, pauseLine } from "../lib/controlwords";
import { serverNow } from "../lib/serverclock";
import { api, type CommandKind, type Overview, type Run } from "../lib/api";
import { levelPlan } from "../lib/derive";
import { holding, tradedSince } from "../lib/startover";
import { commandText } from "../lib/explain";
import { day } from "../lib/fmt";
import { LEVELS } from "../lib/model";
import { flattenState } from "../lib/startstate";
import { intentKeys } from "../lib/intentkey";
import { Link } from "react-router-dom";
import { NAME } from "../brand/brand";
import { CardHead, IconChip, TILE_ICON } from "../components/Tiles";
import { said } from "../lib/writes";

/** "Flatten and stop" between the click and the run's end (M9 1.2, #525): the engine keeps the command unapplied
 *  until every position is sold, so "waiting for the engine" would be wrong while the engine is online. */
// #1323: "Sell everything and end the run" in the owner's words (docs/design/content_guide.md); the command is the same
const FLATTEN_TEXT = {
  sent: `Sell everything is sent. ${NAME} picks it up within about 10 seconds.`,
  waiting: "Sell everything is waiting: the sale is not complete yet, buys are blocked.",
  engine_off: `Sell everything waits for ${NAME}: it has not checked in for more than 90 seconds.`,
} as const;
const FLATTEN_MORE = `${NAME} sends the sales while the market is open and tries again about every 10 seconds. With the market closed they go out at the next open. The run ends when everything is sold.`;

export function Controls({ run, overview }: { run: Run; overview: Overview }) {
  const qc = useQueryClient();
  const [confirm, setConfirm] = useState(false);
  const keys = useRef(intentKeys()).current;
  // #1323: the pause's receipt: when it was sent, and when the page saw the engine apply it
  const [sentAt, setSentAt] = useState<string | null>(null);
  const [appliedAt, setAppliedAt] = useState<string | null>(null);
  // S7-25 (#1658): the pause or resume this page sent and got an answer for, until the run shows it applied
  const [sentKind, setSentKind] = useState<"pause" | "resume" | null>(null);
  const lastStatus = useRef(run.status);
  useEffect(() => {
    if (lastStatus.current !== run.status && (run.status === "paused" || lastStatus.current === "paused")) setAppliedAt(new Date(serverNow()).toISOString());
    lastStatus.current = run.status;
  }, [run.status]);
  // the book's count and value for the confirmation (the shell's kb_book query, cached)
  const book = useQuery({ queryKey: ["book", run.id], queryFn: () => api.book(run.id), enabled: run.kind === "paper" && confirm, retry: false });
  const held = book.data ? holding(book.data) : null;
  const cmd = useMutation({
    mutationFn: ({ kind, payload }: { kind: CommandKind; payload?: Record<string, unknown> }) => api.command(kind, payload, keys.key(kind, payload)),
    onSuccess: (_r, v) => { keys.done(v.kind, v.payload); if (v.kind === "pause" || v.kind === "resume") { setSentAt(new Date(serverNow()).toISOString()); setSentKind(v.kind); setAppliedAt(null); }
      setConfirm(false); qc.invalidateQueries({ queryKey: ["overview"] }); qc.invalidateQueries({ queryKey: ["runs"] }); },
  });
  const send = (kind: CommandKind, payload?: Record<string, unknown>) => { if (!cmd.isPending) cmd.mutate({ kind, payload }); };
  const failed = cmd.isError ? said(cmd.error, `The command was not sent: ${cmd.error instanceof Error ? cmd.error.message : String(cmd.error)}. Try again; a second try of the same command is queued once.`) : null;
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
  return (
    <section className="card ti-card tn-blue" aria-labelledby="ctl-h">
      <CardHead icon="sliders" id="ctl-h">Controls</CardHead>
      <p className="muted" style={{ marginTop: 0, fontSize: "var(--t-sm)" }}>No trade-by-trade control. You can pause buying, or sell everything and end the run.{" "}
        {NAME} applies a command within about 10 seconds; nothing here changes until it does.</p>
      {ended ? <p>This run has {run.status}{run.end_reason ? `: ${run.end_reason}` : ""}. Start a new paper run under Settings › Runs and profiles.</p> : (
        <div style={{ display: "flex", gap: "var(--sp-3)", flexWrap: "wrap", alignItems: "center" }}>
          <button className="full-sm" disabled={cmd.isPending} aria-busy={toggling || undefined} onClick={() => send(pc.kind)}>{!toggling && <svg className="ctl-ic" width="18" height="18" viewBox="0 0 24 24" aria-hidden="true"><path d={TILE_ICON[pc.kind === "pause" ? "pause" : "play"]} /></svg>}{toggling ? "Sending…" : pc.label}</button>
          {flat !== "none" ? null : <button className="danger full-sm" aria-haspopup="dialog" onClick={() => { if (cmd.isError) cmd.reset(); setConfirm(true); }}>Sell everything and end the run…</button>}
          {/* #1340: the level is changed on the Rule page, in a sheet with a confirmation and a receipt */}
          <Link to="/rule" className="full-sm" style={{ fontSize: "var(--t-sm)", display: "inline-flex", alignItems: "center", minHeight: 44 }}>Change level on the Rule page ›</Link>
        </div>
      )}
      {(() => { const l = pauseLine({ paused, pending: pendingNow, sentAt, appliedAt });
        return l && !ended ? <p className={`muted pause-line ${l.tone === "warn" ? "warn-text" : ""}`} role="status" style={{ fontSize: "var(--t-sm)", margin: "var(--sp-2) 0 0" }}>{l.text}</p> : null; })()}
      <FlattenSheet open={confirm && flat === "none" && !ended} onClose={() => setConfirm(false)} run={run} overview={overview}
        stocks={held?.stocks ?? null} value={held?.invested ?? null} unread={!held && !book.isPending} since={!!held && tradedSince(book.data?.session, new Date(serverNow()))}
        busy={cmd.isPending} failed={cmd.variables?.kind === "flatten_and_stop" ? failed : null} onConfirm={() => send("flatten_and_stop")} />
      {plan.next && <p className="muted" style={{ fontSize: "var(--t-cap)" }}>{LEVELS[plan.current ?? "balanced"].name} today; {LEVELS[plan.next.level].name} from {day(plan.next.from_session)}.</p>}
      {flat !== "none" && !ended && (
        <p className={flat === "sent" ? "banner" : "banner warn"} role="status" style={{ marginBottom: 0 }}>
          <b>{FLATTEN_TEXT[flat]}</b>{flat === "waiting" ? <> {FLATTEN_MORE}</> : null}</p>
      )}
      {failed && !confirm && <p className="loss" role="alert">{failed}</p>}
      {pending.filter((p) => p.kind !== "pause" && p.kind !== "resume").length > 0 && <p className="muted" style={{ fontSize: "var(--t-cap)", marginBottom: 0 }}>Waiting for the engine: {pending.filter((p) => p.kind !== "pause" && p.kind !== "resume").map((p) => commandText(p.kind)).join(", ")}</p>}
    </section>
  );
}

/** #1323 (UI-05): the confirmation as a sheet: the count and value from the book, the real time the sales go out, that
 *  the run cannot be resumed. The button never waits for the book (#1971): it is the
 *  emergency sale, and the engine sells from its own books. Focus starts on "Keep running"; Escape and the scrim close it (components/Sheet). */
function FlattenSheet({ open, onClose, run, overview, stocks, value, unread, since, busy, failed, onConfirm }: { open: boolean; onClose: () => void; run: Run; overview: Overview;
  stocks: number | null; value: number | null; unread: boolean; since: boolean; busy: boolean; failed: string | null; onConfirm: () => void }) {
  const w = flattenWords({ stocks, value, unread, since, started: run.started_on, now: new Date(serverNow()), beat: overview.heartbeat.find((h) => h.process === "engine") });
  return (
    <Sheet open={open} onClose={onClose} title={<span className="ti-head mt-0" style={{ marginBottom: 0 }}><IconChip icon="warn" tone="red" size="l" /><span>{w.title}</span></span>}>
      <p>{w.what}{stocks === null && !unread && <span className="muted" role="status"> Loading what the run holds…</span>}</p>
      {w.when && <p>{w.when}</p>}
      <p><b>{w.ends}</b></p>
      {failed && <p className="loss" role="alert">{failed}</p>}
      <div className="sheet-actions">
        <button type="button" className="primary" data-autofocus onClick={onClose}>Keep running</button>
        <button type="button" className="danger" disabled={busy} onClick={onConfirm}>{busy ? "Sending…" : w.confirm}</button>
      </div>
    </Sheet>
  );
}
