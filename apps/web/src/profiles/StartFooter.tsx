// Profiles v1 section 3.2 footer (F1, #1911): the pot, then "Side run" or "Main run" when a run is in progress, the
// start-over warning for a main run, and the start button. Side runs are simulated next to the main run (#1910);
// until the server offers them the choice is shown and greyed with its reason. Never a second engine or account.
import { NAME } from "../brand/brand";
import { useState } from "react";
import { money, timeBoth } from "../lib/fmt";
import { startLabel, stocksWord, tradedSince } from "../lib/startover";
import { VIEW_ICON } from "../lib/rulesview";
import { serverNow } from "../lib/serverclock";
import "../components/cards.css";
import type { ProfileStart, RunRole, StartIntent } from "./useStart";
import { said } from "../lib/writes";

const clamp = (v: number) => Math.min(100000, Math.max(1000, Math.round(v / 500) * 500));

export function PotField({ amount, setAmount, id = "pf-pot" }: { amount: number | null; setAmount: (n: number | null) => void; id?: string }) {
  return (
    <div className="pf-pot">
      <div className="lc-head"><label htmlFor={id}><b>Pot</b></label><span id={`${id}-range`}>paper dollars, $1,000 to $100,000</span></div>
      <div className="pf-pot-row">
        <button type="button" aria-label="Less" onClick={() => setAmount(clamp((amount ?? 0) - 500))}>−</button>
        <input id={id} type="text" inputMode="numeric" className="num" value={amount === null ? "" : money(amount).replace(".00", "")}
          onChange={(e) => { const v = Number(e.target.value.replace(/[^0-9]/g, "")); setAmount(v ? Math.min(100000, v) : null); }}
          onBlur={() => { if (amount !== null) setAmount(clamp(amount)); }} aria-describedby={`${id}-range`} />
        <button type="button" aria-label="More" onClick={() => setAmount(clamp((amount ?? 0) + 500))}>+</button>
      </div>
    </div>
  );
}

export function StartFooter({ s, label, intent, disabled = false, note }: {
  s: ProfileStart;
  /** "Start with kaibo default", "Start with Guided · Balanced" */
  label: string;
  intent: Omit<StartIntent, "amount" | "role">;
  disabled?: boolean;
  /** why the start is not possible, in words, shown beside the disabled button */
  note?: string | null;
}) {
  const [role, setRole] = useState<RunRole>(s.sideLive ? "side" : "main");
  // the side run is the first choice. Whether the server offers it can arrive after the page: then the choice moves to it, once,
  // unless the owner chose; it never moves by itself to the main run, which sells
  const [picked, setPicked] = useState(false);
  if (!picked && role === "main" && s.current && s.sideLive) { setPicked(true); setRole("side"); }
  const replacing = !!s.current && role === "main";
  const held = s.held;
  const since = !!held && tradedSince(s.book.data?.session, new Date(serverNow()));
  const blocked = disabled || s.start.isPending || (replacing && !held && !s.unread) || s.amount === null || !!s.waiting || (role === "side" && !s.sideLive);
  const text = s.start.isPending ? "Queuing…" : replacing ? startLabel(held, true, since) : role === "side" && s.current ? `Start as a side run${intent.settings.market_filter === false ? " · filter off" : ""}` : label;
  return (
    <div className="pf-foot">
      <PotField amount={s.amount} setAmount={s.setAmount} />
      {s.current && (
        <div className="seg pf-role" role="radiogroup" aria-label="Where it runs">
          <button type="button" role="radio" aria-checked={role === "side"} disabled={!s.sideLive} onClick={() => { setPicked(true); setRole("side"); }}>Side run</button>
          <button type="button" role="radio" aria-checked={role === "main"} onClick={() => { setPicked(true); setRole("main"); }}>Main run</button>
        </div>
      )}
      {s.current && !s.sideLive && <p className="pf-cap">Side runs, simulated each evening next to your main run: coming soon.</p>}
      {s.current && role === "side" && s.sideLive && <p className="pf-cap">Simulated, not sent to Alpaca, not tested. Your main run stays as it is.</p>}
      {replacing && (
        <div className="startover-warn pf-notice" role="note">
          <svg className="lc-ic" width="18" height="18" viewBox="0 0 24 24" aria-hidden="true"><path d={VIEW_ICON.warn} /></svg>
          <p style={{ margin: 0 }}><b>{held && held.stocks && since
            ? `This sells everything your current run holds as soon as the market is open, and ends that run for good. At the last close it held ${stocksWord(held.stocks)} (about ${money(held.invested)}).`
            : held && held.stocks
            ? `This sells all ${stocksWord(held.stocks)} of your current run (about ${money(held.invested)}) as soon as the market is open, and ends that run for good.`
            : held ? "This ends your current run for good. At the last close it held no stocks. Anything bought since is sold too."
            : s.unread ? `${NAME} can't read what your current run holds right now. Starting sells everything it holds and ends that run for good.`
            : "Loading what your current run holds…"}</b>{held || s.unread ? " Its record stays readable; it cannot be resumed." : ""}</p>
        </div>
      )}
      {s.waiting && <p className="banner warn" role="status" style={{ marginBottom: 0 }}><b>A new run is already waiting for {NAME}</b> (sent {timeBoth(s.waiting.ts)}).
        It starts when {NAME} picks it up; a second one is not sent.</p>}
      {s.start.isError && <p className="loss" role="alert">{said(s.start.error, `The new run was not confirmed: ${s.start.error instanceof Error ? s.start.error.message : String(s.start.error)}. Press again to retry; the same request is queued only once.`)}</p>}
      <button type="button" className={replacing ? "destructive" : "primary"} disabled={blocked}
        onClick={() => { if (s.amount !== null) s.start.mutate({ ...intent, amount: s.amount, role }); }}>{text}</button>
      {s.amount === null && !(s.current && s.book.isPending) && <p className="pf-cap">Type the pot to start with: $1,000 to $100,000.</p>}
      {note && <p className="pf-cap">{note}</p>}
      {!s.current && <p className="pf-cap">{NAME} starts it at the next open. If the market is open now, it starts within a few minutes.</p>}
    </div>
  );
}
