// The capability list of migration 0103 (#1905, PR #1920) as the Custom tests read it. Not a test file itself.
// `live` is chosen per test: production today has only `level` live; each engine story flips its own keys.
import type { Capabilities, ProfileDetail, ProfileField, Settings } from "./contract";

type Row = [string, ProfileField["group"], ProfileField["type"], (string[] | null), number | null, number | null, number | null,
  ProfileField["unit"], boolean, boolean, ProfileField["default"], boolean, boolean];
const SECT = ["XLB", "XLC", "XLE", "XLF", "XLI", "XLK", "XLP", "XLRE", "XLU", "XLV", "XLY"];
const LV = (c: number, b: number, a: number) => ({ conservative: c, balanced: b, aggressive: a });
//  key, group, type, options, min, max, step, unit, off_ok, is_net, default, by_level, main_run_only
const ROWS: Row[] = [
  ["level", "level", "enum", ["conservative", "balanced", "aggressive"], null, null, null, null, false, false, "balanced", false, false],
  ["universe", "stocks", "enum", ["sp500", "sectors", "list", "picked"], null, null, null, null, false, false, "sp500", false, false],
  ["universe_sectors", "stocks", "sectors", SECT, 1, 11, null, null, false, false, [], false, false],
  ["universe_list_id", "stocks", "list_id", null, null, null, null, null, false, false, null, false, false],
  ["universe_symbols", "stocks", "symbols", null, 1, 50, null, null, false, false, [], false, false],
  ["universe_exclude", "stocks", "symbols", null, 0, 100, null, null, false, false, [], false, false],
  ["rule", "algorithm", "enum", ["trend_momentum", "mom_12_1_band"], null, null, null, null, false, false, "trend_momentum", false, false],
  ["max_names", "algorithm", "int", null, 1, 50, 1, "names", false, false, 30, false, false],
  ["enter_top_pct", "algorithm", "number", null, 5, 50, 1, "%", false, false, 20, false, false],
  ["exit_top_pct", "algorithm", "number", null, 5, 100, 1, "%", false, false, 20, false, false],
  ["atr_risk_pct", "algorithm", "number", null, 0.05, 1, 0.05, "%", false, false, 0.1, false, false],
  ["schedule", "algorithm", "enum", ["weekly", "monthly"], null, null, null, null, false, false, "weekly", false, false],
  ["market_filter", "market_filter", "bool", null, null, null, null, null, true, false, true, false, false],
  ["trend_exit", "sell", "bool", null, null, null, null, null, true, true, true, false, false],
  ["run_end_pct", "sell", "number", null, 2, 100, 1, "%", true, true, LV(13, 21, 27), true, false],
  ["max_name_pct", "limits", "number", null, 1, 100, 1, "%", true, true, LV(10, 15, 20), true, false],
  ["max_exposure_pct", "limits", "number", null, 0, 100, 1, "%", false, false, LV(30, 60, 100), true, false],
  ["max_sector_pct", "limits", "number", null, 5, 100, 1, "%", true, true, 40, false, false],
  ["min_cash_pct", "limits", "number", null, 0, 50, 1, "%", true, true, 1, false, false],
  ["max_gap_loss_pct", "limits", "number", null, 1, 100, 1, "%", true, true, 15, false, false],
  ["daily_loss_pct", "limits", "number", null, 0.5, 20, 0.5, "%", true, true, LV(0.75, 1.5, 3), true, false],
  ["pass_cap", "limits", "bool", null, null, null, null, null, true, true, true, false, false],
  ["net_failsafe_stops", "nets", "bool", null, null, null, null, null, true, true, true, false, false],
  ["net_watchdog", "nets", "bool", null, null, null, null, null, true, true, true, false, true],
  ["net_deadman", "nets", "bool", null, null, null, null, null, true, true, true, false, true],
  ["net_auto_halts", "nets", "bool", null, null, null, null, null, true, true, true, false, false],
  ["test_on_past_prices", "algorithm", "bool", null, null, null, null, null, true, false, true, false, false],
  ["preopen_review", "nets", "bool", null, null, null, null, null, false, false, false, false, false],
];

/** The capability list with `live` true for the given keys ("all" for every one). */
export function capsWith(live: string[] | "all" = ["level"]): Capabilities {
  const fields: ProfileField[] = ROWS.map(([key, group, type, options, min, max, step, unit, off_ok, is_net, def, by_level, main]) => ({
    key, group, label: `server ${key}`, help: `help ${key}`, warning: off_ok ? `server warning ${key}` : null, type, options, min, max, step, unit,
    off_ok, is_net, default: def, by_level, kinds: key === "level" ? ["guided", "flexible", "custom"] : key === "market_filter" ? ["flexible", "custom"] : ["custom"],
    live: live === "all" || live.includes(key), main_run_only: main,
  }));
  return {
    version: 1,
    kinds: [
      { kind: "default", order: 1, title: "Kaibo default", blurb: "", editable: [] },
      { kind: "guided", order: 2, title: "Guided", blurb: "", editable: ["level"] },
      { kind: "flexible", order: 3, title: "Flexible", blurb: "", editable: ["level", "market_filter"] },
      { kind: "custom", order: 4, title: "Custom", blurb: "", editable: fields.map((f) => f.key) },
    ],
    fields,
    always_on: [
      { key: "paper_only", label: "Paper only", help: "Every run trades on the Alpaca paper account." },
      { key: "ledger", label: "The ledger and its check with Alpaca", help: "Every order and fill is booked and compared with the broker." },
      { key: "stop_and_sell", label: "Stop and sell", help: "Your own button works on every run, whatever its settings." },
    ],
  };
}

export function profileWith(settings: Settings = {}, over: Partial<ProfileDetail> = {}): ProfileDetail {
  return { id: 3, kind: "custom", name: "Custom test", version: 3, settings, effective: {}, nets_off: [], market_filter_off: false, active_run_id: null,
    created_at: "2026-12-20T20:00:00Z", updated_at: "2026-12-21T21:04:00Z", versions: [], ...over };
}
