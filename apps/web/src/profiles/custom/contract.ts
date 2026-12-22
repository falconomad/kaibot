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

/** A refusal from the server: PostgREST's SQLSTATE and hint (contract "Error codes"). */
export interface RpcRefusal { code?: string; message?: string; hint?: string }
