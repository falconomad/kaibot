// The profiles API (#1905, decision 31, M38): the shapes the Custom wizard and dashboard read. Source:
// docs/api/profiles.md on PR #1920 (migration 0103). Owner-only RPCs; values are refused by the server, never clamped.
export type ProfileKind = "default" | "guided" | "flexible" | "custom";
export type Level = "conservative" | "balanced" | "aggressive";
export type FieldType = "enum" | "bool" | "number" | "int" | "symbols" | "sectors" | "list_id";
export type FieldGroup = "level" | "stocks" | "algorithm" | "market_filter" | "sell" | "limits" | "nets";
export type Json = string | number | boolean | null | Json[] | { [k: string]: Json };

export interface ProfileField {
  key: string;
  group: FieldGroup;
  label: string;
  help: string;
  warning: string | null;
  type: FieldType;
  options: string[] | null;
  min: number | null;
  max: number | null;
  step: number | null;
  unit: "%" | "names" | null;
  off_ok: boolean;
  is_net: boolean;
  default: Json;
  by_level: boolean;
  kinds: ProfileKind[];
  live: boolean;
  /** the engine reads it although this page keeps its row closed (model.ts withDailyStop): what is stored is said and saved */
  read?: boolean;
  main_run_only: boolean;
}

export interface ProfileKindInfo { kind: ProfileKind; order: number; title: string; blurb: string; editable: string[] }
export interface AlwaysOn { key: string; label: string; help: string }

export interface Capabilities { version: number; kinds: ProfileKindInfo[]; fields: ProfileField[]; always_on: AlwaysOn[] }

export type Settings = { [key: string]: Json };

export interface Profile {
  id: number;
  kind: ProfileKind;
  name: string;
  version: number;
  settings: Settings;
  effective: Settings;
  nets_off: string[];
  market_filter_off: boolean;
  active_run_id: number | null;
  created_at: string;
  updated_at: string;
}

export interface ProfileDetail extends Profile {
  versions: { version: number; created_at: string; settings: Settings; nets_off: string[] }[];
}

export interface SaveResult extends Profile { saved: boolean; level_change_queued: boolean }

export interface SaveArgs {
  p_id: number | null;
  p_kind: ProfileKind;
  p_name: string;
  p_settings: Settings;
  p_idem: string;
  p_base_version: number | null;
  p_confirm: string | null;
}

/** One version's test on past prices (kb_profile_trials). `passed` means only: earned more after costs than the same
 *  amount in SPY with dividends, no allowance for luck. */
export interface ProfileTrial {
  version: number;
  state: "not_tested" | "waiting" | "running" | "passed" | "did_not_pass" | "could_not_run";
  queued_at: string; finished_at: string | null; trial_id: string | null;
  result: null | { outcome?: "passed" | "did_not_pass"; label: string; tested_on: string; not_simulated: string[]; missing?: string;
    window?: { from: string; to: string }; cagr_pct?: number | null; spy_same_amount_cagr_pct?: number | null;
    max_drawdown_pct?: number | null; trades?: number;
    stocks_without_a_sector_left_out?: number; // only with chosen sectors
    // since 0120; an older result has none of these
    options?: { years: "2" | "5" | "all"; costs: "low" | "normal" | "high"; pot: number }; spy_same_amount_max_drawdown_pct?: number | null;
    curve?: { date: string; rule: number; spy_same_amount: number }[]; // both 100 at the first point, then month ends
    nearby?: { tried: { setting: string; value: number }[]; ran: number; beat_spy: number; cagr_pct: TrialRange | null; max_drawdown_pct: TrialRange | null; missing?: string } };
  looks?: number | null; // how many configurations of this profile had been tried when this test ended
}
export interface TrialRange { lowest: number; highest: number }
