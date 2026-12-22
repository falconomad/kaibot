// F5 (#1915): what the dashboard knows about a run's profile: kb_run_profile (contract #1905). A run from before
// profiles, or an older server, is kaibo default with every net on. Side runs (#1910) are marked by the run's
// `role: "side"` once that story sends it; until then every paper run is the main run.
import { useQuery } from "@tanstack/react-query";
import { NAME } from "../brand/brand";
import type { Run } from "../lib/api";
import { PK, profilesRpc } from "./rpc";
import type { ProfileKind, RunProfile } from "./types";

export const KIND_TITLE: Record<ProfileKind, string> = { default: `${NAME} default`, guided: "Guided", flexible: "Flexible", custom: "Custom" };

export interface RunFacts { kind: ProfileKind; chip: string; netsOff: string[]; filterOff: boolean; profileId: number | null; side: boolean }

export const isSideRun = (run: Pick<Run, "kind"> & { role?: unknown }) => run.role === "side";

/** The chip and the badges of a run, from its kb_run_profile answer (null or missing: kaibo default, nets on). */
export function runFacts(run: Run, rp: RunProfile | null | undefined): RunFacts {
  const p = rp?.profile ?? null;
  const kind: ProfileKind = p?.kind ?? "default";
  const level = typeof p?.current.settings.level === "string" ? p.current.settings.level : null;
  const lvl = level === "conservative" ? "Steady" : level === "aggressive" ? "Hunter" : level === "balanced" ? "Balanced" : null;
  return { kind, chip: kind === "guided" && lvl ? `Guided · ${lvl}` : KIND_TITLE[kind],
    netsOff: p ? p.current.nets_off : [], filterOff: p ? p.current.market_filter_off : false, profileId: p?.id ?? null,
    side: isSideRun(run as Run & { role?: unknown }) };
}

export function useRunProfile(runId: number | null | undefined, enabled = true) {
  return useQuery({ queryKey: PK.run(runId ?? 0), queryFn: () => profilesRpc.runProfile(runId!), enabled: enabled && !!runId,
    retry: false, staleTime: 60_000 });
}
