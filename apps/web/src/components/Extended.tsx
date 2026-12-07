// #1070: the extended-hours price on Home and Positions (rules and maths: lib/extended.ts). Its own muted line, apart
// from the pot and the booked rows: it never replaces a figure on screen and is never drawn on a chart.
import { useQuery } from "@tanstack/react-query";
import { useEffect, useState } from "react";
import { api, type Run } from "../lib/api";
import type { Book } from "../lib/book";
import { EXT_POLL_MS, type ExtView, NONE_TEXT, THIN_NOTE, extNow, extendedView, potLineText } from "../lib/extended";
import { poll } from "../lib/poll";
import { serverNow } from "../lib/serverclock";

/** The view for this page: asks /api/extended once a minute, only for an active paper run with holdings, and only in an
 *  extended window (never during the regular session or the weekend). */
export function useExtended(run: Pick<Run, "kind" | "status">, book: Book | null | undefined): ExtView {
  const [, again] = useState(0);
  // the windows open and close while the page is up: look at the clock again every half minute (no request)
  useEffect(() => {
    const id = setInterval(() => again((n) => n + 1), 30_000);
    return () => clearInterval(id);
  }, []);
  const now = serverNow();
  const on = run.kind === "paper" && ["running", "paused"].includes(run.status) && !!book?.positions.length && extNow(now) !== null;
  const q = useQuery({ queryKey: ["extended"], queryFn: () => api.extended(), enabled: on, retry: false, staleTime: EXT_POLL_MS / 2, ...poll(on ? EXT_POLL_MS : false) });
  return on ? extendedView(book, q.data ?? null, now) : { state: "hidden" };
}

/** Home: one line under the pot, e.g. "Overnight · 03:12 ET: pot ≈ $95,840.12 (+0.30% vs last close)", and the thin
 *  trading hint. Nothing at all when hidden. */
export function ExtendedPot({ v }: { v: ExtView }) {
  if (v.state === "hidden") return null;
  return (
    <div className="ext-pot muted" data-testid="ext-pot">
      {v.state === "none" ? <p className="ext-line">{NONE_TEXT}</p> : (
        <p className="ext-line num">{potLineText(v)}{v.traded < v.held ? <span> · {v.traded} of {v.held} stocks traded</span> : null}</p>
      )}
      <p className="ext-hint" title={THIN_NOTE}>Thin trading, estimate only{v.delayed ? " · 15 min delayed" : ""}. The pot stays at the last close.</p>
    </div>
  );
}
