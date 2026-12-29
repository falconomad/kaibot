// Side runs (#1910, contract "Side runs"): the words the app always shows with a side run's figures. The server's
// `label` says "not sent to Alpaca"; "simulated, not tested" is the app's own and is shown on every side-run result
// (switcher, side-run page), because those figures are never evidence that a rule passed.
import { useQuery } from "@tanstack/react-query";
import { dateWord } from "../lib/fmt";
import { etAt } from "../lib/nextaction";
import { OPEN_MIN, addDays, tradingDayFrom } from "../lib/nyse";
import { serverNow } from "../lib/serverclock";
import { PK, profilesRpc } from "./rpc";
import type { Capabilities, SideRun, SideRunResults } from "./types";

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

/** Every side run that is over, the newest end first (R8-APP-4): it stays in the lists, with why it ended. */
export const sidesOver = (all: readonly SideRun[] | null | undefined) => (all ?? []).filter((r) => r.status !== "active").sort((a, b) => (b.finished_at ?? "").localeCompare(a.finished_at ?? "") || b.id - a.id);
/** "Ended at its end line on Wed 16 Dec", "Stopped by you on ...", "Became the main run on ..."; null while it plays. */
export function sideEnd(r: Pick<SideRun, "status" | "end_reason" | "last_session" | "finished_at">): string | null {
  if (r.status === "active") return null;
  const line = r.end_reason === "run_end", d = line && r.last_session ? r.last_session : r.finished_at ? etAt(Date.parse(r.finished_at)).day : null;
  return `${line ? "Ended at its end line" : r.status === "stopped" ? "Stopped by you" : r.status === "promoted" ? "Became the main run" : "Ended"}${d ? ` on ${dateWord(d)}` : ""}`;
}
/** The same with how far below its peak it closed, where every evening is known: the page's sentence. */
export function sideEndWhole({ run: r, days }: Pick<SideRunResults, "run" | "days">): string | null {
  const said = sideEnd(r), last = days.at(-1)?.close_equity;
  if (!said || r.end_reason !== "run_end" || last === undefined || days[0].start_equity !== r.amount_usd) return said && `${said}.`;
  const down = 100 * (1 - last / Math.max(r.amount_usd, ...days.map((d) => d.close_equity)));
  return `${said}${down > 0 ? `, ${down.toFixed(1)}% below its peak` : ""}.`;
}
/** What the lists say while the evening job is not heard. */
export const sideQuiet = (active: number, over: number) => (active ? "The evening simulation has not run for a week. These side runs keep their last figures until it runs again."
  : over ? "The evening simulation has not run for a week. A new side run can start once it runs again." : "Side runs, simulated each evening next to your main run: coming soon.");
export const SIDE_OVER = "Side runs that ended";
/** The switcher lists the newest that ended by themselves; Settings has them all, also those the owner stopped. */
export const sidesEnded = (all: readonly SideRun[] | null | undefined) => sidesOver(all).filter((r) => r.status === "ended").slice(0, 3);

type Read = { isError: boolean; data: unknown };
/** The list could not be read, now or before: whether a side run plays is not known (R43-PHONE-2). */
export const sidesUnread = (caps: Read, sides: Read) => (caps.isError && !caps.data) || (sides.isError && !sides.data);
export const SIDES_UNREAD = "Your side runs could not be read just now.";
/** Settings, Runs: the ones that play first, then the ones that are over. */
export function useSideList(): SideRun[] & { unread?: boolean } {
  const caps = useQuery({ queryKey: PK.caps, queryFn: profilesRpc.capabilities, retry: false, staleTime: 300_000 }), sides = useSideRuns(caps.data), all = sides.data;
  return Object.assign([...(all ?? []).filter((r) => r.status === "active"), ...sidesOver(all)], { unread: sidesUnread(caps, sides) });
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
