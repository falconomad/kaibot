// N1 / N2 (docs/design/ui_after_engine_v3.md): the trading-state line and the damaged-journal steps. A lazy chunk:
// the shell loads it after the first screen (components/Shell.tsx, useTradingState), Engine imports it directly.
import "./tradingstate.css";
import { engineWords } from "../lib/enginewords";
import { NAME } from "../brand/brand";
import { type StopFacts, UNKNOWN_STOPS, holdingsLine } from "../lib/stopfacts";
import { LABEL_TINY, MARKET_SHORT, MARKET_TINY, marketWords, type MarketSession, type TradingState } from "../lib/tradingstate";

export { nextDecision } from "../lib/nextdecision";
export { marketSession, shortLine, tradingLine, tradingState } from "../lib/tradingstate";

const TONE_DOT: Record<TradingState["tone"], string> = { ok: "var(--live)", calm: "var(--text-3)", warn: "var(--warn)", red: "var(--fail)" };

/** N1: the one trading-state line ("Selling only — paused by you"). The label is the words, so colour is never the
 *  only cue; the dot only repeats it. Used in the top bar and on the Engine screen.
 *  `market`: the market's session, for the top bar's compact form on phones (app.css, at 760 px and under: "Holding ·
 *  Closed" instead of the reason; at 420 px the state's short word, at 380 px the session's). The compact pieces are
 *  hidden from screen readers: the chip's aria-label carries the full line. */
export function TradingLine({ s, className = "", market, next }: { s: TradingState; className?: string; market?: MarketSession; next?: string | null }) {
  return (
    <span className={`trading-line ${s.tone} ${className}`} data-kind={s.kind}>
      <i className="trading-dot" aria-hidden="true" style={{ background: TONE_DOT[s.kind === "running" ? "ok" : s.tone] }} />
      <b>{s.label}</b>
      {market && <span className="trading-short trading-tl" aria-hidden="true">{LABEL_TINY[s.kind]}</span>}
      <span className="trading-reason"> — {engineWords(s.reason)}</span>
      {market && <span className="trading-short trading-mk" aria-hidden="true">{marketWords(market)}</span>}
      {market && <>
        <span className="trading-short trading-ss" aria-hidden="true"> · {MARKET_SHORT[market]}</span>
        {MARKET_TINY[market] && <span className="trading-short trading-st" aria-hidden="true"> · {MARKET_TINY[market]}</span>}
      </>}
      {next && <span className="strip-next"> · next decision {next}</span>}
      {s.needsYou && <span className="sr-only"> (needs you)</span>}
    </span>
  );
}

/** N2: what the owner does at the Mac after a damaged-journal stop (docs/ops/ledger.md, "The journal").
 *  `stops`: what the holdings have at the broker, from the book (lib/stopfacts.ts); nothing is said when unknown. */
export function JournalSteps({ stops = UNKNOWN_STOPS }: { stops?: StopFacts }) {
  return (
    <>
      <p>An entry in {NAME}'s local journal failed its check, so the engine stopped and will refuse every start until the
        file is dealt with. This is not the engine's night: it will not start by itself.</p>
      <p>At the Mac: move the damaged journal file aside, then restore last night's backup, or start a fresh journal from
        Supabase ("Taking over" in docs/ops/ledger.md). Do not edit the file.</p>
      {stops.known && <p className="muted">{holdingsLine(stops, NAME)}</p>}
    </>
  );
}

