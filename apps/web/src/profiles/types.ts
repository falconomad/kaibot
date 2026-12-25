// Decision 31 (M38), the profiles API of #1905 (migration 0103): the shapes the dashboard reads. Shared by every
// profile screen (picker, Guided, Flexible, Custom, run switcher); see /docs/api/profiles.md for the contract.
import type { Level } from "../lib/api";

export type ProfileKind = "default" | "guided" | "flexible" | "custom";
export type FieldType = "enum" | "bool" | "number" | "int" | "symbols" | "sectors" | "list_id";
export type FieldGroup = "level" | "stocks" | "algorithm" | "market_filter" | "sell" | "limits" | "nets";
export type Json = string | number | boolean | null | Json[] | { [k: string]: Json };

export interface ProfileField {
  key: string; group: FieldGroup; label: string; help: string; warning: string | null; type: FieldType;
  options: string[] | null; min: number | null; max: number | null; step: number | null; unit: "%" | "names" | null;
  off_ok: boolean; is_net: boolean; default: Json; by_level: boolean; kinds: ProfileKind[];
  /** the running engine reads it now; false: greyed "arrives with the next kaibo release" */
  live: boolean; main_run_only: boolean;
}

export interface ProfileKindInfo { kind: ProfileKind; order: number; title: string; blurb: string; editable: string[] }

export interface Capabilities {
  version: 1; kinds: ProfileKindInfo[]; fields: ProfileField[];
  always_on: { key: string; label: string; help: string }[];
  /** #1910 (side runs simulated each evening): absent until that story lands; only `true` turns side runs on */
  side_runs?: boolean;
}

export type Settings = { [key: string]: Json };

export interface Profile {
  id: number; kind: ProfileKind; name: string; version: number; settings: Settings; effective: Settings;
  nets_off: string[]; market_filter_off: boolean; active_run_id: number | null; created_at: string; updated_at: string;
}

export interface SaveResult extends Profile { saved: boolean; level_change_queued: boolean; /** 0111: the queued level change's key, for kb_command_result */ level_command?: string }

export interface RunProfile {
  run_id: number;
  profile: null | {
    id: number; kind: ProfileKind; name: string; archived: boolean; started_version: number; current_version: number;
    pending: boolean; current: { settings: Settings; effective: Settings; nets_off: string[]; market_filter_off: boolean };
  };
}

export interface NewRunResult { queued: true; profile_id?: number; profile_version?: number; level?: Level }

/** A refusal of the server: PostgREST's SQLSTATE and hint (contract "Error codes"). */
export interface ProfileError { code?: string; hint?: string; message: string }

export const KINDS: ProfileKind[] = ["default", "guided", "flexible", "custom"];

/** #1910 (migration 0108): a profile played each evening with SimBroker next to the main run. Not a kaibot.run row. */
export interface SideRun {
  id: number; role: "side"; simulated: true; label: string;
  status: "active" | "stopped" | "ended" | "promoted"; end_reason: string | null;
  amount_usd: number; created_at: string; finished_at: string | null;
  profile: { id: number; kind: ProfileKind; name: string; started_version: number; current_version: number };
  level: Level; nets_off: string[]; market_filter_off: boolean; not_tested: boolean;
  last_session: string | null; equity: number | null; day_change_pct: number | null; total_change_pct: number | null;
  positions: number; note: string | null; note_at: string | null;
}
export interface SideRunResults {
  label: string; run: SideRun;
  days: { session: string; profile_version: number; start_equity: number; close_equity: number; cash: number; exposure: number; costs: number; positions: number }[];
  positions: { symbol: string; qty: number; avg_cost: number; mark: number; value: number; since: string }[];
  ledger: { session: string; seq: number; kind: "fill" | "dividend" | "split" | "symbol_change"; symbol: string; side: "buy" | "sell" | null;
    qty: number | null; price: number | null; fees: number | null; amount_usd: number | null; pnl_usd: number | null; reason: string | null }[];
}
