// #130 / v4: the multi-day book's shared pieces (the Holdings page is folded into Positions): the book's safety strip
// (stops in place, books against the broker) and the sector of a stock.
import "./book.css";
import type { Book } from "../lib/book";
import { dateEt, timeBoth } from "../lib/fmt";
import { bookCheckWords } from "../lib/portfolioview";
export { useBook } from "./useBook";

// ---------------------------------------------------------------- status strip (board 11 top, board 15 problems)

/** `exits`: the heartbeat's rule -> exit kind (lib/engineevents.exitKinds), when the engine sends it. */
export function BookChecks({ b, exits }: { b: Book; exits?: Record<string, string> }) {
  const { stops, books, checkedAt } = bookCheckWords(b, exits);
  const bad = !stops.ok || !books.ok;
  return (
    <div className={`book-strip ${bad ? "bad" : ""}`} role={bad ? "alert" : "status"}>
      <Check ok={stops.ok} label="Safety stops" text={stops.text} />
      <Check ok={books.ok} label="Books" text={books.text} title={checkedAt ? `checked ${dateEt(checkedAt)} ${timeBoth(checkedAt)}` : undefined} />
    </div>
  );
}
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

