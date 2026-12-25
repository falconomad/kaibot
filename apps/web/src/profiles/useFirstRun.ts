// The first run between "Start" and the run (audit loop 3, R3-APP-6; the web's Onboarding and the phones' StartScreen). With
// no run yet every address leads to /start, so this page says that the run is queued, asks again, and goes Home once it is there.
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { useEffect, useState } from "react";
import { api } from "../lib/api";
import { commandSeen, engineOnline } from "../lib/enginebeat";
import { dateEt, timeBoth } from "../lib/fmt";
import { poll } from "../lib/poll";
import { useSideRuns } from "./side";
import { type ProfileStart, SENT_KEY, type SentRun } from "./useStart";

/** The runs are asked at least this long after the answer without the request: one asked at the same moment may be older. */
const SETTLED_MS = 5_000;

export function useFirstRun(s: ProfileStart, goHome: () => void) {
  const qc = useQueryClient(), none = s.runs.data?.length === 0, at = s.health.dataUpdatedAt;
  // sent from here, until the list of requests was read after it
  const mine = qc.getQueryData<SentRun>(SENT_KEY), fresh = mine && at <= mine.at ? mine.ts : null;
  const [asked, setAsked] = useState<{ ts: string; gone: number | null } | null>(none && mine ? { ts: mine.ts, gone: null } : null);
  const ts = none ? s.waiting?.ts ?? fresh : null;
  if (ts && (asked?.ts !== ts || asked.gone !== null)) setAsked({ ts, gone: null });
  else if (none && !ts && mine && asked?.ts !== mine.ts) setAsked({ ts: mine.ts, gone: null });
  else if (none && !ts && asked && asked.gone === null) setAsked({ ...asked, gone: at });
  const lost = none && !!asked && asked.gone !== null && s.runs.dataUpdatedAt >= asked.gone + SETTLED_MS, queued = none && !!asked && !lost;
  const every = queued ? 10_000 : none ? 60_000 : false;
  useQuery({ queryKey: ["runs"], queryFn: api.runs, retry: false, ...poll(every) });
  useQuery({ queryKey: ["health"], queryFn: api.health, retry: false, staleTime: 60_000, ...poll(every) });
  const there = !!asked && !!s.runs.data?.length, listed = !!s.waiting;
  useEffect(() => { if (there || lost || listed) qc.removeQueries({ queryKey: SENT_KEY }); if (there) goHome(); }, [there, lost, listed]); // eslint-disable-line react-hooks/exhaustive-deps
  const sides = useSideRuns(none ? s.caps.data : null).data?.filter((r) => r.status === "active") ?? [];
  const when = (t: string) => `${dateEt(t)}, ${timeBoth(t)}`;
  return {
    /** nothing to draw yet: whether a start is waiting is not read, or Home opens now */
    unread: there || (none && !asked && s.health.isPending),
    queued: queued ? { title: "Your first run is queued", sent: `You sent it at ${when(asked.ts)}.`, text: engineText(s, asked.ts), then: "Home opens by itself once the run is there." } : null,
    /** above the cards */
    note: lost ? `The run you sent at ${when(asked.ts)} is no longer waiting, and there is no run. You can start it again.`
      : none && sides.length ? `Your side run${sides.length > 1 ? "s" : ""} ${sides.map((r) => r.profile.name).join(", ")} ${sides.length > 1 ? "are" : "is"} started. You can open ${sides.length > 1 ? "them" : "it"} once you have a main run.` : null,
  };
}

const THEN = "If the market is open then, the run starts within a few minutes; if not, at the next open.";
function engineText(s: ProfileStart, ts: string): string {
  const h = s.health.data;
  if (!h || s.health.isError) return `This page can't see right now whether the engine is running. The engine picks the run up when it is. ${THEN}`;
  if (!engineOnline(h)) return `The engine is not running now. It picks the run up when it is back. ${THEN}`;
  return `${commandSeen(h, ts) ? "The engine is running, but has not picked it up yet." : "The engine is running and picks it up in a moment."} ${THEN}`;
}
