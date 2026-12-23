// The capability list the Custom screens are drawn from, its keys, and the words around a save. No DOM.
import { useQuery } from "@tanstack/react-query";
import { NAME } from "../../brand/brand";
import type { Capabilities } from "./contract";
import { withDailyStop } from "./model";
import { profilesRpc } from "./profilesRpc";
import type { SaveState } from "./useCustom";

export const universeLive = (caps: Capabilities) => !!caps.fields.find((f) => f.key === "universe")?.live;

export const CAPS_KEY = ["profiles", "capabilities"] as const;
export const profileKey = (id: number) => ["profiles", "profile", id] as const;
export const MISSING = `Custom arrives with the next ${NAME} release: the server cannot list its settings yet. Nothing was changed.`;
const LABELLED = "Results of this run are labelled Custom paper run: not tested.";
export const testedWords = (on: boolean) => (on ? `The test counts as an idea tested in Custom's own family. ${LABELLED}` : LABELLED);

export function useCaps() {
  return useQuery({ queryKey: CAPS_KEY, queryFn: async () => { const c = await profilesRpc.capabilities(); return c && withDailyStop(c); }, staleTime: 5 * 60_000 });
}

/** The line after a save: what was saved and whether it goes to its test, or why it was refused. `tests` undefined: this
 *  server has no test on past prices. */
export function saveText(state: SaveState, tests?: boolean): { text: string; bad: boolean } | null {
  if (state.kind === "saved") return { bad: false, text: state.changed ? `Version ${state.version} saved${tests === undefined ? "." : tests ? ". Your Mac tests it on the next weekday." : ", not tested on past prices."}` : "Nothing changed, so nothing was saved." };
  return state.kind === "refused" ? { bad: true, text: state.text } : null;
}
