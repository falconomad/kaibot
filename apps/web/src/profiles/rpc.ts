// The profiles RPCs of #1905 (migration 0103), owner-only. Each answer is null while its function is not in the
// database yet (an older server): the screens then show the picker read-only and say the profiles arrive with the next
// release. Kept out of lib/api.ts so only the pages that use profiles load it (size budget, #297).
import { optionalRpc as call } from "../lib/api";
import type { Level } from "../lib/api";
import type { Replaces } from "../lib/runname";
import type { Capabilities, NewRunResult, Profile, ProfileKind, RunProfile, SaveResult, Settings, SideRun, SideRunResults } from "./types";

const isObj = (v: unknown): v is Record<string, unknown> => !!v && typeof v === "object" && !Array.isArray(v);

/** The capability list, or null when the server has none (or an answer this dashboard does not know). */
export function parseCapabilities(v: unknown): Capabilities | null {
  if (!isObj(v) || Number(v.version) !== 1 || !Array.isArray(v.kinds) || !Array.isArray(v.fields)) return null;
  return { ...(v as unknown as Capabilities), always_on: Array.isArray(v.always_on) ? v.always_on as Capabilities["always_on"] : [] };
}

/** The profile list; anything that is not a list of objects with an id and a kind is dropped. */
export function parseProfiles(v: unknown): Profile[] | null {
  if (v === null || v === undefined) return null;
  if (!Array.isArray(v)) return [];
  return v.filter((p): p is Profile => isObj(p) && Number.isFinite(Number(p.id)) && typeof p.kind === "string")
    .map((p) => ({ ...p, id: Number(p.id), version: Number(p.version) || 1, nets_off: Array.isArray(p.nets_off) ? p.nets_off : [],
      settings: isObj(p.settings) ? p.settings : {}, effective: isObj(p.effective) ? p.effective : {},
      market_filter_off: p.market_filter_off === true, active_run_id: p.active_run_id === null || p.active_run_id === undefined ? null : Number(p.active_run_id) }));
}

export interface SaveArgs {
  id: number | null; kind: ProfileKind; name: string; settings: Settings; idem: string;
  baseVersion?: number | null; confirm?: string | null;
}

export const profilesRpc = {
  capabilities: async () => parseCapabilities(await call("kb_profile_capabilities")),
  list: async () => parseProfiles(await call("kb_profile_list")),
  save: async (a: SaveArgs) => (await call("kb_profile_save", {
    p_id: a.id, p_kind: a.kind, p_name: a.name, p_settings: a.settings, p_idem: a.idem,
    p_base_version: a.baseVersion ?? null, p_confirm: a.confirm ?? null,
  })) as SaveResult | null,
  /** Archives it: gone from every list, its runs and their results stay. 55000 while a run uses it. */
  remove: async (id: number) => (await call("kb_profile_delete", { p_id: id })) as { deleted: true; id: number } | null,
  /** kb_new_run with a profile: the level comes from the profile (p_level may be null). Replaces the main run,
   *  which it names (0111): `replaces`, the run the page shows as current, or "none". */
  newRun: async (amount: number, level: Level | null, idem: string, profile: number, replaces: Replaces) =>
    (await call("kb_new_run", { p_amount: amount, p_level: level, p_idem: idem, p_profile: profile, p_replaces: replaces })) as NewRunResult | null,
  events: async (id: number, limit = 50) => (await call("kb_profile_events", { p_id: id, p_limit: limit })) as
    { id: number; at: string; type: string; detail: { key?: string } }[] | null,
  /** Side runs (#1910, contract "Side runs"): null while the functions are not in the database. */
  sideStart: async (profile: number, amount: number, idem: string) =>
    (await call("kb_side_run_start", { p_profile: profile, p_amount: amount, p_idem: idem })) as SideRun | null,
  sideStop: async (id: number) => (await call("kb_side_run_stop", { p_id: id })) as SideRun | null,
  sideList: async () => { const v = await call("kb_side_run_list"); return v === null ? null : Array.isArray(v) ? v as SideRun[] : []; },
  sideResults: async (id: number, days = 400) => (await call("kb_side_run_results", { p_id: id, p_days: days })) as SideRunResults | null,
  sidePromote: async (id: number, idem: string, confirm: string, replaces: Replaces) =>
    (await call("kb_side_run_promote", { p_id: id, p_idem: idem, p_confirm: confirm, p_replaces: replaces })) as { new_run: NewRunResult; side_run: SideRun } | null,
  runProfile: async (runId: number) => (await call("kb_run_profile", { p_run_id: runId })) as RunProfile | null,
};

/** Query keys, one place so every screen invalidates the same answers. */
export const PK = { caps: ["profileCaps"] as const, list: ["profiles"] as const, run: (id: number) => ["runProfile", id] as const,
  sides: ["sideRuns"] as const, side: (id: number) => ["sideRun", id] as const };
