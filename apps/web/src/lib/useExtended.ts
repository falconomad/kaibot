// The extended-hours prices as a hook, with no markup (rules and maths: lib/extended.ts).
import { useQuery } from "@tanstack/react-query";
import { useEffect, useState } from "react";
import { api, type Run } from "./api";
import type { Book } from "./book";
import { EXT_POLL_MS, type ExtView, extNow, extendedView } from "./extended";
import { poll } from "./poll";
import { serverNow } from "./serverclock";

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
  return !on ? { state: "hidden" } : q.isPending ? { state: "hidden", waiting: true } : extendedView(book, q.data ?? null, now);
}
