// A side run's answers and its two actions (stop it, make it the main run), without DOM: the web's SideRunPage and the
// phone app's run this one hook. "Make it the main run" sells the main book, so it needs the typed words.
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useRef, useState } from "react";
import { NAME } from "../brand/brand";
import { api } from "../lib/api";
import { dateWord, money } from "../lib/fmt";
import { intentKeys } from "../lib/intentkey";
import { runRefused, unreadableRun } from "../lib/runname";
import { replacesOf } from "../lib/startover";
import { couldNot, mayHaveArrived, refusal, writeFailed } from "../lib/errorwords";
import { profileRefusal } from "./errors";
import { PK, profilesRpc } from "./rpc";
import { pctWords, sideWords } from "./side";
import type { SideRun } from "./types";
import { useWhileOpen } from "./useStart";

export const PROMOTE_WORDS = "replace main run";

export function useSideRun(id: number, whenPromoted: () => void) {
  const onPromoted = useWhileOpen(whenPromoted);
  const qc = useQueryClient();
  const res = useQuery({ queryKey: PK.side(id), queryFn: () => profilesRpc.sideResults(id), enabled: Number.isFinite(id), retry: false });
  // the main run it would replace, as the app shows it: named in the command (0111)
  const runs = useQuery({ queryKey: ["runs"], queryFn: api.runs, retry: false }), replaces = replacesOf(runs.data, runs.isError);
  const keys = useRef(intentKeys()).current;
  const [asking, setAsking] = useState(false);
  const [stopping, setStopping] = useState(false);
  const [typed, setTyped] = useState("");
  const refresh = () => { void qc.invalidateQueries({ queryKey: PK.sides }); void qc.invalidateQueries({ queryKey: PK.side(id) }); };
  const stop = useMutation({
    mutationFn: async () => { const r = await profilesRpc.sideStop(id).catch((e: unknown) => { throw profileRefusal(e); }); if (!r) throw refusal("side runs are not in the database yet"); return r; },
    onSuccess: () => { setStopping(false); refresh(); },
    onError: (e) => { if (mayHaveArrived(e)) refresh(); }, // it may be stopped already: show what is true now
  });
  const stopOut = useRef(false);
  const promote = useMutation({
    /** the typed words: what the web's field holds, or what the phone's confirmation passes along */
    mutationFn: async (said: string | void) => {
      if (replaces === null) throw profileRefusal(unreadableRun()); // not known is not "none"
      const [idem, was] = keys.named("side_promote", { id }, replaces);
      const r = await profilesRpc.sidePromote(id, idem, (said || typed).trim().toLowerCase(), was)
        .catch((e: unknown) => { if (runRefused(e)) { keys.done("side_promote", { id }); void qc.invalidateQueries({ queryKey: ["runs"] }); } throw profileRefusal(e); });
      if (!r) throw refusal("side runs are not in the database yet");
      return r;
    },
    onSuccess: () => { keys.done("side_promote", { id }); void qc.invalidateQueries(); setAsking(false); onPromoted(); },
    onError: (e) => { if (mayHaveArrived(e)) refresh(); },
  });

  const data = res.data ?? null;
  return { res, data, none: replaces === "none", words: data ? sideWords({ label: data.label || data.run.label }) : "", asking, typed, setTyped, ok: typed.trim().toLowerCase() === PROMOTE_WORDS, stop, promote,
    ask: () => { promote.reset(); setTyped(""); setAsking(true); }, keep: () => { if (!promote.isPending) setAsking(false); }, // sent: it cannot be kept any more, and its answer is shown here
    /** stopping asks first: it cannot be undone (Product, 22 Dec 2026) */
    asksStop: stopping, askStop: () => { stop.reset(); setStopping(true); }, keepRunning: () => { if (!stop.isPending) setStopping(false); },
    /** one command per press: the mutation is busy only from its next draw on */
    stopNow: () => { if (stopOut.current) return; stopOut.current = true; stop.mutate(undefined, { onSettled: () => { stopOut.current = false; } }); },
    stopError: stop.isError ? writeFailed(stop.error, couldNot("Not stopped", stop.error)) : null,
    promoteError: promote.isError ? writeFailed(promote.error, couldNot("Not done", promote.error)) : null };
}

/** The pot card's lines. */
export const sidePot = (r: SideRun) => ({
  pot: r.last_session === null ? money(r.amount_usd) : r.equity !== null ? money(r.equity) : "—",
  first: r.last_session === null ? "First numbers after tonight's run" : null,
  day: r.last_session !== null && pctWords(r.day_change_pct) ? { t: `${pctWords(r.day_change_pct)} on ${dateWord(r.last_session)}`, up: (r.day_change_pct ?? 0) >= 0 } : null,
  total: r.last_session !== null && pctWords(r.total_change_pct) ? { t: `${pctWords(r.total_change_pct)} since the start`, up: (r.total_change_pct ?? 0) >= 0 } : null,
});
export const SIDE_WORDS = {
  notTested: "Custom paper run: not tested.",
  /** the one line on the page; the whole of it is in its sheet */
  short: "Not sent to Alpaca. Played each evening at the closing price, so some buys may differ from the main run.",
  about: "How a side run works", tag: "Simulated, not tested", first: "You confirm first",
  how: (r: SideRun) => `Played each evening with ${NAME}'s paper fill model at the closing price; never sent to Alpaca.${SIDE_WORDS.over(r) ? ` ${SIDE_WORDS.over(r)}` : ""}`,
  over: (r: SideRun) => (r.status === "active" ? null : `This side run has ${r.status === "promoted" ? "become the main run" : r.status}.`),
  make: "Make it the main run…", stop: "Stop this side run…", stopping: "Stopping…",
  stopTitle: "Stop this side run?", stopAsk: "It plays no more evenings, and this cannot be undone.", stopKeep: "Keep it running", stopGo: "Stop the side run",
  title: "Make this side run the main run?",
  /** `none`: no main run is in progress, so none is sold or ended */
  ask: (r: SideRun, none: boolean) => none ? [`This starts ${r.profile.name} as your main run.`, ` It trades on the Alpaca paper account with ${money(r.amount_usd)}. The side run stops.`] as const
    : ["This replaces your main run.", ` It sells everything the main run holds as soon as the market is open, ends it for good, and starts ${r.profile.name} on the Alpaca paper account with ${money(r.amount_usd)}. The side run stops.`] as const,
  type: "Type replace main run to confirm", wrong: "Type the three words replace main run", keep: (none: boolean) => (none ? "Keep it a side run" : "Keep my main run"), go: (none: boolean) => (none ? "Make it the main run" : "Replace the main run"), sending: "Sending…",
} as const;
