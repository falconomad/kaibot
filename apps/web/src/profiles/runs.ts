// F5 (#1915): what the dashboard knows about a run's profile: kb_run_profile (contract #1905). A run from before
// profiles, or an older server, is kaibo default with every net on. Every kaibot run is a main run: side runs (#1910)
// are not runs of the database's run table; they come from kb_side_run_list (profiles/side.ts).
import { useQuery } from "@tanstack/react-query";
import { NAME } from "../brand/brand";
import type { Run } from "../lib/api";
import { PK, profilesRpc } from "./rpc";
import type { ProfileKind, RunProfile } from "./types";

export const KIND_TITLE: Record<ProfileKind, string> = { default: `${NAME} default`, guided: "Guided", flexible: "Flexible", custom: "Custom" };

export interface RunFacts { kind: ProfileKind; chip: string; netsOff: string[]; filterOff: boolean; profileId: number | null }

/** The chip and the badges of a run, from its kb_run_profile answer (null or missing: kaibo default, nets on). */
export const levelName = (l: unknown) => (l === "conservative" ? "Steady" : l === "aggressive" ? "Hunter" : l === "balanced" ? "Balanced" : null);
export const kindChip = (kind: ProfileKind, level: unknown) => (kind === "guided" && levelName(level) ? `Guided · ${levelName(level)}` : KIND_TITLE[kind]);

export function runFacts(_run: Run, rp: RunProfile | null | undefined): RunFacts {
  const p = rp?.profile ?? null;
  const kind: ProfileKind = p?.kind ?? "default";
  const level = p?.current.settings.level ?? p?.current.effective?.level ?? null; // settings are sparse: a level never set is in `effective`
  return { kind, chip: kindChip(kind, level),
    netsOff: p ? p.current.nets_off : [], filterOff: p ? p.current.market_filter_off : false, profileId: p?.id ?? null };
}

export function useRunProfile(runId: number | null | undefined, enabled = true) {
  return useQuery({ queryKey: PK.run(runId ?? 0), queryFn: () => profilesRpc.runProfile(runId!), enabled: enabled && !!runId,
    retry: false, staleTime: 60_000 });
}
