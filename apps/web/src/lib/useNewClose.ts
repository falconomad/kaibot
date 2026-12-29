// R7-APP-1: one moment for the figures of a page that stays open. The book is asked for every five minutes, the overview more
// often; the pot by day, the sales, the orders and the statement are read once. So when a close is booked (or corrected) they
// are all asked again together, once: the web's and the phone's frames call this, and it draws nothing.
import { useQueryClient } from "@tanstack/react-query";
import { useEffect, useRef } from "react";
import type { Overview, Run } from "./api";
import type { Book } from "./book";

/** What a new close changes. Only what is on the screen is asked now; the rest is asked when its page opens. */
const OF_A_CLOSE = ["overview", "equity_series", "md-sold", "results-orders", "tracking", "statement", "chapters", "trades"];

/** `book`: kb_book's answer as read (undefined: not yet). `overview`: a live one, whose daily rows can be a close ahead of it. */
export function useNewClose(run: Pick<Run, "id" | "kind"> | undefined, book: Book | null | undefined, overview: Pick<Overview, "daily"> | undefined): void {
  const qc = useQueryClient(), id = run?.kind === "paper" && book !== undefined ? run.id : null;
  const session = book?.session ?? "", close = `${session} ${book?.equityReported ?? book?.equity ?? ""}`;
  const day = overview?.daily.reduce((a, d) => (d.session > a ? d.session : a), "") ?? "";
  const seen = useRef({ id: 0, close: "", asked: "" });
  useEffect(() => {
    if (id === null) return;
    if (seen.current.id !== id) seen.current = { id, close, asked: "" };
    const was = seen.current;
    if (was.close !== close) {
      was.close = close;
      for (const k of OF_A_CLOSE) void qc.invalidateQueries({ queryKey: [k, id] });
    }
    // the overview has a close that this book has not: asked once for it, then the book's own five minutes go on
    if (day > session && was.asked !== day) { was.asked = day; void qc.invalidateQueries({ queryKey: ["book", id], exact: true }); }
  }, [qc, id, close, session, day]);
  // the last visit's figures give way to live ones: what failed meanwhile (a dead spot) is asked once more, not at its next poll in minutes (R45-PHONE-2)
  const live = !!overview;
  useEffect(() => { if (live) void qc.refetchQueries({ type: "active", predicate: (q) => q.state.status === "error" }); }, [qc, live]);
}

/** The hook as a part of the page, for the web's frame, which loads it after the first screen. */
export function NewClose(p: { run: Parameters<typeof useNewClose>[0]; book: Parameters<typeof useNewClose>[1]; overview: Parameters<typeof useNewClose>[2] }) {
  useNewClose(p.run, p.book, p.overview);
  return null;
}
