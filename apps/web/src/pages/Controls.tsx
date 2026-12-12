// The run's controls (Settings): pause or resume entries, flatten and stop, the level from the next session.
// Its own file so that only Settings loads it: pages/Live.tsx is part of the first load (#297).
import { useMutation, useQueryClient } from "@tanstack/react-query";
import { useEffect, useRef, useState } from "react";
import { useQuery } from "@tanstack/react-query";
import { Sheet } from "../components/Sheet";
import { bookTotals } from "../lib/book";
import { flattenWords, pauseLine } from "../lib/controlwords";
import { serverNow } from "../lib/serverclock";
import { api, type CommandKind, type Level, type Overview, type Run } from "../lib/api";
import { levelPlan } from "../lib/derive";
import { commandText } from "../lib/explain";
import { day } from "../lib/fmt";
import { LEVELS } from "../lib/model";
import { flattenState } from "../lib/startstate";
import { intentKeys } from "../lib/intentkey";
import { BOOK_LEVELS } from "../lib/model";

/** "Flatten and stop" between the click and the run's end (M9 1.2, #525): the engine keeps the command unapplied
 *  until every position is sold, so "waiting for the engine" would be wrong while the engine is online. */
// #1323: "Sell everything and end the run" in the owner's words (docs/design/content_guide.md); the command is the same
const FLATTEN_TEXT = {
  sent: "Sell everything is sent. The engine picks it up within about 10 seconds.",
  waiting: "Sell everything is waiting: the sale is not complete yet, buys are blocked.",
  engine_off: "Sell everything waits for the engine: its last heartbeat is more than 90 seconds old.",
} as const;
const FLATTEN_MORE = "The engine sends the sales while the market is open and tries again about every 10 seconds. With the market closed they go out at the next open. The run ends when everything is sold.";

export function Controls({ run, overview }: { run: Run; overview: Overview }) {
  const qc = useQueryClient();
  const [confirm, setConfirm] = useState(false);
  // W4-09 (#1189): a level change waits for a confirmation; every intent has one key, reused by a second click or a retry
  const [levelDraft, setLevelDraft] = useState<Level | null>(null);
  const keys = useRef(intentKeys()).current;
  // #1323: the pause's receipt: when it was sent, and when the page saw the engine apply it
  const [sentAt, setSentAt] = useState<string | null>(null);
  const [appliedAt, setAppliedAt] = useState<string | null>(null);
  const lastStatus = useRef(run.status);
  useEffect(() => {
    if (lastStatus.current !== run.status && (run.status === "paused" || lastStatus.current === "paused")) setAppliedAt(new Date(serverNow()).toISOString());
    lastStatus.current = run.status;
  }, [run.status]);
  // the book's count and value for the confirmation (the shell's kb_book query, cached)
  const book = useQuery({ queryKey: ["book", run.id], queryFn: () => api.book(run.id), enabled: run.kind === "paper" && confirm, retry: false });
  const cmd = useMutation({
    mutationFn: ({ kind, payload }: { kind: CommandKind; payload?: Record<string, unknown> }) => api.command(kind, payload, keys.key(kind, payload)),
    onSuccess: (_r, v) => { keys.done(v.kind, v.payload); if (v.kind === "pause" || v.kind === "resume") { setSentAt(new Date(serverNow()).toISOString()); setAppliedAt(null); }
      setConfirm(false); setLevelDraft(null); qc.invalidateQueries({ queryKey: ["overview"] }); },
  });
  const send = (kind: CommandKind, payload?: Record<string, unknown>) => { if (!cmd.isPending) cmd.mutate({ kind, payload }); };
  const flat = flattenState(overview);
  // the flatten has its own line below; the others are listed as before
  const pending = overview.pending_commands.filter((p) => p.kind !== "flatten_and_stop");
  const plan = levelPlan(run, overview.segments);
  const paused = run.status === "paused";
  const ended = !["scheduled", "running", "paused"].includes(run.status);
  return (
    <section className="card" aria-labelledby="ctl-h">
      <h2 id="ctl-h">Controls</h2>
      <p className="muted" style={{ marginTop: 0, fontSize: 14 }}>No trade-by-trade control. You can pause buying, or sell everything and end the run.
        The engine applies a command within about 10 seconds; nothing here changes until it does.</p>
      {ended ? <p>This run has {run.status}{run.end_reason ? `: ${run.end_reason}` : ""}. Start a new run from the menu.</p> : (
        <div style={{ display: "flex", gap: 12, flexWrap: "wrap", alignItems: "center" }}>
          <button className="full-sm" disabled={cmd.isPending} onClick={() => send(paused ? "resume" : "pause")}>{paused ? "Resume buying" : "Pause buying"}</button>
          {flat !== "none" ? null : <button className="danger full-sm" aria-haspopup="dialog" onClick={() => setConfirm(true)}>Sell everything and end the run…</button>}
          <label style={{ display: "flex", gap: 8, alignItems: "center", fontSize: 14 }}>Level from next session
            <select value={levelDraft ?? plan.next?.level ?? plan.current ?? "balanced"} disabled={cmd.isPending || levelDraft !== null}
              onChange={(e) => { const lv = e.target.value as Level; if (lv !== (plan.next?.level ?? plan.current)) { keys.key("set_level", { level: lv }); setLevelDraft(lv); } }}>
              {(Object.keys(LEVELS) as Level[]).map((k) => <option key={k} value={k}>{LEVELS[k].name}</option>)}
            </select>
          </label>
          {levelDraft && (
            <span className="banner swap full-sm" role="alertdialog" aria-label="Confirm the level change" style={{ display: "flex", flexWrap: "wrap", gap: 10, alignItems: "center" }}>
              Switch to {LEVELS[levelDraft].name} from the next session? The book may then hold up to {BOOK_LEVELS[levelDraft].capPct}% of the pot,
              at most {BOOK_LEVELS[levelDraft].namePct}% in one stock, and ends at a fall of {BOOK_LEVELS[levelDraft].endPct}% from its peak.
              <button onClick={() => { keys.done("set_level", { level: levelDraft }); setLevelDraft(null); cmd.reset(); }}>Cancel</button>
              <button className="primary" disabled={cmd.isPending} onClick={() => send("set_level", { level: levelDraft })}>Switch level</button>
            </span>
          )}
        </div>
      )}
      {(() => { const l = pauseLine({ paused, pending: overview.pending_commands, sentAt, appliedAt });
        return l && !ended ? <p className={`muted pause-line ${l.tone === "warn" ? "warn-text" : ""}`} role="status" style={{ fontSize: 14, margin: "8px 0 0" }}>{l.text}</p> : null; })()}
      <FlattenSheet open={confirm && flat === "none" && !ended} onClose={() => setConfirm(false)} run={run} overview={overview}
        stocks={book.data ? book.data.positions.filter((p) => p.qty > 0).length : null}
        value={book.data ? book.data.invested ?? bookTotals(book.data).invested : null}
        busy={cmd.isPending} onConfirm={() => send("flatten_and_stop")} />
      {plan.next && <p className="muted" style={{ fontSize: 13 }}>{LEVELS[plan.current ?? "balanced"].name} today; {LEVELS[plan.next.level].name} from {day(plan.next.from_session)}.</p>}
      {flat !== "none" && !ended && (
        <p className={flat === "sent" ? "banner" : "banner warn"} role="status" style={{ marginBottom: 0 }}>
          <b>{FLATTEN_TEXT[flat]}</b>{flat === "waiting" ? <> {FLATTEN_MORE}</> : null}</p>
      )}
      {cmd.isError && <p className="loss" role="alert">The command was not sent: {cmd.error instanceof Error ? cmd.error.message : String(cmd.error)}. Try again; a second try of the same command is queued once.</p>}
      {pending.filter((p) => p.kind !== "pause" && p.kind !== "resume").length > 0 && <p className="muted" style={{ fontSize: 13, marginBottom: 0 }}>Waiting for the engine: {pending.filter((p) => p.kind !== "pause" && p.kind !== "resume").map((p) => commandText(p.kind)).join(", ")}</p>}
    </section>
  );
}

/** #1323 (UI-05): the confirmation as a sheet: the count and value from the book, the real time the sales go out, that
 *  the run cannot be resumed. Focus starts on "Keep running"; Escape and the scrim close it (components/Sheet). */
function FlattenSheet({ open, onClose, run, overview, stocks, value, busy, onConfirm }: { open: boolean; onClose: () => void; run: Run; overview: Overview;
  stocks: number | null; value: number | null; busy: boolean; onConfirm: () => void }) {
  const w = flattenWords({ stocks, value, started: run.started_on, now: new Date(serverNow()), beat: overview.heartbeat.find((h) => h.process === "engine") });
  return (
    <Sheet open={open} onClose={onClose} title={w.title}>
      <p>{w.what}{stocks === null && <span className="muted" role="status"> Loading what the run holds…</span>}</p>
      {w.when && <p>{w.when}</p>}
      <p><b>{w.ends}</b></p>
      <div className="sheet-actions">
        <button type="button" className="primary" data-autofocus onClick={onClose}>Keep running</button>
        <button type="button" className="danger" disabled={busy || stocks === null} onClick={onConfirm}>{busy ? "Sending…" : w.confirm}</button>
      </div>
    </Sheet>
  );
}
