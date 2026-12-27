// The first run between "Start" and the run (audit loop 3, R3-APP-6; the web's Onboarding and the phones' StartScreen). With
// no run yet every address leads to /start, so this page says that the run is queued, asks again, and goes Home once it is there.
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { useEffect, useState } from "react";
import { NAME } from "../brand/brand";
import { api } from "../lib/api";
import { commandSeen, engineOnline } from "../lib/enginebeat";
import { dateEt, timeBoth } from "../lib/fmt";
import { poll } from "../lib/poll";
import { whyRefused } from "../lib/runrefusal";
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
  // R5-APP-4: the engine's own word that it refused the start; it stands in its log, so a reload and another device say it too
  const no = none ? (s.health.data?.events ?? []).filter((e) => e.type === "command_rejected" && e.payload?.kind === "new_run").reduce<{ ts: string; payload: Record<string, unknown> } | null>((a, e) => (a && Date.parse(a.ts) >= Date.parse(e.ts) ? a : e), null) : null;
  const refused = no && !queued && !(asked && Date.parse(no.ts) < Date.parse(asked.ts)) ? no : null;
  const when = (t: string) => `${dateEt(t)}, ${timeBoth(t)}`;
  return {
    /** nothing to draw yet: whether a start is waiting is not read, or Home opens now */
    unread: there || (none && !asked && s.health.isPending),
    queued: queued ? { title: "Your first run is queued", sent: `You sent it on ${when(asked.ts)}.`, text: engineText(s, asked.ts), then: "Home opens by itself once the run is there." } : null,
    /** above the cards */
    note: refused ? refusedText(refused.payload, when(refused.ts))
      : lost ? `The run you sent on ${when(asked.ts)} is no longer waiting, and there is no run. You can start it again.`
      : none && sides.length ? `Your side run${sides.length > 1 ? "s" : ""} ${sides.map((r) => r.profile.name).join(", ")} ${sides.length > 1 ? "are" : "is"} started. You can open ${sides.length > 1 ? "them" : "it"} once you have a main run.` : null,
  };
}

/** The engine's code has words here; without one its own reason is given as it is (a pot or a level outside its limits). */
function refusedText(p: Record<string, unknown>, when: string): string {
  if (p.failed === true) return `Your run was not started: ${NAME} had a problem with it on ${when}. You can start it again.`;
  const own = typeof p.code !== "string" && typeof p.reason === "string" ? p.reason.trim().slice(0, 200) : "";
  return `Your run was not started. ${NAME} refused it on ${when}: ${own || whyRefused(p.code)}.`;
}

const THEN = "Once it is picked up, the run starts within a few minutes if the market is open, else at the next open.";
function engineText(s: ProfileStart, ts: string): string {
  const h = s.health.data;
  // R13-APP-1: an answer older than a check-in may be only says that this page hears nothing
  if (!h || s.health.isError || Date.now() - s.health.dataUpdatedAt > 9e4) return `This page can't see right now whether the engine is running. ${THEN}`;
  if (!engineOnline(h)) return `The engine is not running now. It picks the run up when it is back. ${THEN}`;
  return `${commandSeen(h, ts) ? "The engine is running, but has not picked it up yet." : "The engine is running and picks it up in a moment."} ${THEN}`;
}
