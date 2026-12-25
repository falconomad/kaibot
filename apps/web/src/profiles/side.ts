// Side runs (#1910, contract "Side runs"): the words the app always shows with a side run's figures. The server's
// `label` says "not sent to Alpaca"; "simulated, not tested" is the app's own and is shown on every side-run result
// (switcher, side-run page), because those figures are never evidence that a rule passed.
import { useQuery } from "@tanstack/react-query";
import { dateWord } from "../lib/fmt";
import { etAt } from "../lib/nextaction";
import { OPEN_MIN, addDays, tradingDayFrom } from "../lib/nyse";
import { serverNow } from "../lib/serverclock";
import { PK, profilesRpc } from "./rpc";
import type { Capabilities, SideRun } from "./types";

export const SIDE_LABEL = "Side run: simulated, not sent to Alpaca";
export const SIDE_NOT_TESTED = "simulated, not tested";

/** The two phrases, together, as every side-run result shows them. */
export const sideWords = (r: Pick<SideRun, "label">) => `${r.label?.trim() || SIDE_LABEL} · ${SIDE_NOT_TESTED}`;

/** Said once over the side runs, not on each row (cleanup.md 15). */
export const SIDE_HEAD = "simulated each evening, not tested";

export const sideLive = (caps: Capabilities | null | undefined) => caps?.side_runs === true;

/** This server knows side runs (0108). `side_runs` itself turns false again after seven days without the evening job (the
 *  Mac off over a holiday): then nothing new can start, but the side runs there are must still be shown. */
export const sideKnown = (caps: Capabilities | null | undefined) => typeof caps?.side_runs === "boolean";

/** Every side run, oldest first; none asked for on a server without them. */
export function useSideRuns(caps: Capabilities | null | undefined) {
  return useQuery({ queryKey: PK.sides, queryFn: profilesRpc.sideList, enabled: sideKnown(caps), retry: false, staleTime: 60_000 });
}

export const pctWords = (v: number | null) => (v === null ? null : `${v >= 0 ? "+" : "−"}${Math.abs(v).toFixed(1)}%`);

/** The known gap (docs/api/profiles.md, side runs): shown once with every side run's results. */
export const SIDE_CAP_GAP = "Daily loss cap: a side run sees opening and closing prices only, so some buys may differ from the main run (marked in its orders).";

/** What stands in for the figures of a side run that has none. It plays only sessions that open after it was made
 *  (evaluation/side_runs.py, 0108), so the evening it was started on may not count: the first one that does is named (R3-APP-7).
 *  Null once it has figures. */
export function firstNumbers(r: Pick<SideRun, "last_session" | "status" | "created_at">, now = serverNow()): string | null {
  if (r.last_session !== null) return null;
  const made = etAt(Date.parse(r.created_at)), day = tradingDayFrom(made.min < OPEN_MIN ? made.day : addDays(made.day, 1));
  return r.status !== "active" ? "No numbers: it ended before its first evening" : etAt(now).day > day ? "No numbers yet" : `First numbers after ${dateWord(day)}`;
}
