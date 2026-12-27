// #130 / v4: the multi-day book's shared pieces (the Holdings page is folded into Positions): the book's warning strip
// (a stop that is missing, books that differ from the broker) and the sector of a stock.
import "./book.css";
import type { Book } from "../lib/book";
import { dateEt, timeBoth } from "../lib/fmt";
import { bookCheckWords } from "../lib/portfolioview";
export { useBook } from "./useBook";

// ---------------------------------------------------------------- status strip (board 11 top, board 15 problems)

/** Only what is wrong (owner, 23 Dec 2026): Safety's rows "Stop orders" and "Records and broker" say both facts at all
 *  times, so nothing stands here while they are well. `exits`: the heartbeat's rule -> exit kind (lib/engineevents.exitKinds), when the engine sends it. */
export function BookChecks({ b, exits, agree }: { b: Book; exits?: Record<string, string>; /** lib/usePortfolio booksAgree */ agree?: boolean }) {
  const { stops, books, checkedAt } = bookCheckWords(b, exits, false, agree);
  if (stops.ok && books.ok) return null;
  return (
    <div className="book-strip" role="alert">
      {!stops.ok && <Check label="Safety stops" text={stops.text} />}
      {!books.ok && <Check label="Books" text={books.text} title={checkedAt ? `checked ${dateEt(checkedAt)} ${timeBoth(checkedAt)}` : undefined} />}
    </div>
  );
}
function Check({ label, text, title }: { label: string; text: string; title?: string }) {
  return (
    <span className="book-check" title={title}>
      <svg width="14" height="14" viewBox="0 0 24 24" aria-hidden="true" fill="none" stroke="var(--fail)" strokeWidth="2.4" strokeLinecap="round">
        <circle cx="12" cy="12" r="9" /><path d="M9 9 l6 6 M15 9 l-6 6" />
      </svg>
      <span><span className="cap">{label}</span><span className="book-check-v"><span className="sr-only">Problem: </span>{text}</span></span>
    </span>
  );
}

