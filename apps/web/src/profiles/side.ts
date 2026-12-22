// Side runs (#1910, contract "Side runs"): the words the app always shows with a side run's figures. The server's
// `label` says "not sent to Alpaca"; "simulated, not tested" is the app's own and is shown on every side-run result
// (switcher, side-run page), because those figures are never evidence that a rule passed.
import { useQuery } from "@tanstack/react-query";
import { PK, profilesRpc } from "./rpc";
import type { Capabilities, SideRun } from "./types";

export const SIDE_LABEL = "Side run: simulated, not sent to Alpaca";
export const SIDE_NOT_TESTED = "simulated, not tested";

/** The two phrases, together, as every side-run result shows them. */
export const sideWords = (r: Pick<SideRun, "label">) => `${r.label?.trim() || SIDE_LABEL} · ${SIDE_NOT_TESTED}`;

export const sideLive = (caps: Capabilities | null | undefined) => caps?.side_runs === true;

/** The side runs that run now (active), oldest first; none while side runs are not live. */
export function useSideRuns(caps: Capabilities | null | undefined) {
  return useQuery({ queryKey: PK.sides, queryFn: profilesRpc.sideList, enabled: sideLive(caps), retry: false, staleTime: 60_000 });
}

export const pctWords = (v: number | null) => (v === null ? null : `${v >= 0 ? "+" : "−"}${Math.abs(v).toFixed(1)}%`);
