// #130 / v4: the multi-day book's shared pieces (the Holdings page is folded into Positions): the book's safety strip
// (stops in place, books against the broker) and the sector of a stock.
import "./book.css";
import { type Book, bookChecks } from "../lib/book";
import { dateEt, money, timeBoth, shares } from "../lib/fmt";
import sectors from "../data/symbols.json";
export { useBook } from "./useBook";

export const sectorOf = (symbol: string) => (sectors as Record<string, { industry?: string | null }>)[symbol]?.industry ?? null;

// ---------------------------------------------------------------- status strip (board 11 top, board 15 problems)

/** `exits`: the heartbeat's rule -> exit kind (lib/engineevents.exitKinds), when the engine sends it. */
export function BookChecks({ b, exits }: { b: Book; exits?: Record<string, string> }) {
  const c = bookChecks(b, exits);
  // Stakeholder, 18 Nov 2026: a rule that sells by its target list has no per-stock stop by design (lib/exits.exitOf).
  const design = c.byDesign.length ? ` · ${c.byDesign.length} sold by the rule's list instead` : "";
  const stops = c.n === 0 ? { ok: true, text: "None needed yet" }
    : c.needed === 0 ? { ok: true, text: "None by design: the rule sells by its list at a close; the book has its stop line" }
    : c.missing.length ? { ok: false, text: `${c.resting} of ${c.needed} in place · ${c.missing.join(", ")} missing${design}` }
    : c.rearming.length ? { ok: true, text: `${c.resting} of ${c.needed} in place · ${c.rearming.join(", ")} being placed again${design}` }
    : { ok: true, text: `${c.resting} of ${c.needed} in place${design}` };
  const rec = c.reconciled;
  const books = !rec ? { ok: true, text: "Checked at the first close" }
    : rec.ok ? { ok: true, text: "Match the broker" }
    : { ok: false, text: rec.diffs.length ? rec.diffs.slice(0, 2).map((x) => `${x.symbol}: ${fmtQty(x.ledger)} here, ${fmtQty(x.broker)} at the broker`).join(" · ")
      : `Cash differs by ${money(Math.abs(rec.cashDiff ?? 0))}` };
  const bad = !stops.ok || !books.ok;
  return (
    <div className={`book-strip ${bad ? "bad" : ""}`} role={bad ? "alert" : "status"}>
      <Check ok={stops.ok} label="Safety stops" text={stops.text} />
      <Check ok={books.ok} label="Books" text={books.text} title={rec?.ts ? `checked ${dateEt(rec.ts)} ${timeBoth(rec.ts)}` : undefined} />
    </div>
  );
}
const fmtQty = (v: number | null) => (v === null ? "none" : shares(v));
function Check({ ok, label, text, title }: { ok: boolean; label: string; text: string; title?: string }) {
  return (
    <span className="book-check" title={title}>
      <svg width="14" height="14" viewBox="0 0 24 24" aria-hidden="true" fill="none" stroke={ok ? "var(--pass)" : "var(--fail)"} strokeWidth="2.4" strokeLinecap="round">
        <circle cx="12" cy="12" r="9" />{ok ? <path d="M8 12.4 l2.7 2.7 L16 9.6" /> : <path d="M9 9 l6 6 M15 9 l-6 6" />}
      </svg>
      <span><span className="cap">{label}</span><span className="book-check-v">{ok ? "" : <span className="sr-only">Problem: </span>}{text}</span></span>
    </span>
  );
}

