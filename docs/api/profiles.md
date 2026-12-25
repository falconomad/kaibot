# Profiles API (decision 31, M38): the contract the dashboard builds on

Story #1905 (B1), migration `0103_run_profiles.sql`. Paper only. Every RPC below is `public.*`, `security definer`,
`search_path = ''`, callable by `authenticated` and **owner only** (anyone else gets `42501 not authorised`), unless
marked *service*. Call them with `supabase.rpc(name, args)`; argument names are exact.

Tables (owner never reads them directly; RLS on, no policy, no privilege for `anon`/`authenticated`):
`kaibot.run_profile` (one row per profile), `kaibot.run_profile_version` (append-only, one row per saved settings),
`kaibot.run_profile_kind`, `kaibot.run_profile_field` (the registry: which setting exists, its type and range, which
kinds may change it, whether the engine reads it now), `kaibot.run_profile_event` (append-only log).
`kaibot.run` gains `profile_id`, `profile_version` (null for runs started before profiles: show them as
"Kaibo default").

(`kaibot.profile` is the invited members' table of 0045 and is unrelated; hence the `run_profile` names.)

## Error codes

`error.code` (SQLSTATE) and `error.hint` from PostgREST:

| code | when | hint |
|---|---|---|
| `42501` | not the owner (or no second factor when one is enrolled) | - |
| `P0002` | no such profile / run (or it is archived) | - |
| `22023` | a setting is unknown, locked for this kind, of the wrong type, out of range, or a cross-field rule fails; bad kind or name | the setting's key (`"max_name_pct"`), or `kind`, `name`, `settings`, `level` |
| `KB428` | saving settings with a safety net off without `p_confirm = 'turn off'` | the nets that are off, comma-separated keys |
| `KB409` | `p_base_version` is not the latest version (someone saved in between) | the latest version number |
| `55000` | changing a profile's kind; deleting a profile a run uses or a queued new run will use | - |
| `23505` | another profile already has this name | `name` |
| `54000` | more than 20 profiles | - |

Values are **refused, never clamped**.

## TypeScript shapes

```ts
export type ProfileKind = "default" | "guided" | "flexible" | "custom";
export type Level = "conservative" | "balanced" | "aggressive";
export type FieldType = "enum" | "bool" | "number" | "int" | "symbols" | "sectors" | "list_id";
export type FieldGroup = "level" | "stocks" | "algorithm" | "market_filter" | "sell" | "limits" | "nets";
type Json = string | number | boolean | null | Json[] | { [k: string]: Json };

export interface ProfileField {
  key: string;               // e.g. "max_name_pct"
  group: FieldGroup;
  label: string;             // dashboard words, e.g. "Most in one stock"
  help: string;              // one line: what it does
  warning: string | null;    // one line shown when it is switched off (nets and off-able limits)
  type: FieldType;
  options: string[] | null;  // enum values; sector ETF codes for "sectors"
  min: number | null;        // number/int: the range; symbols/sectors: item count
  max: number | null;
  step: number | null;       // UI step only (the server checks the range, not the step)
  unit: "%" | "names" | null;
  off_ok: boolean;           // number: null means "off"; bool: false means "off"
  is_net: boolean;           // switching it off counts as a safety net off ("Safety nets off" badge)
  default: Json;             // Kaibo default's value; when by_level, an object {conservative, balanced, aggressive}
  by_level: boolean;
  kinds: ProfileKind[];      // the kinds that may change it (all others show it locked)
  live: boolean;             // the running engine reads it now; false: show it greyed "coming soon", the engine
                             //   ignores it (a saved value is kept and becomes live when its story lands)
  main_run_only: boolean;    // dead-man and backup guard: they act for the main run only
}

export interface ProfileKindInfo {
  kind: ProfileKind;
  order: number;             // 1..4, left to right
  title: string;             // working names: "Kaibo default", "Guided", "Flexible", "Custom"
  blurb: string;
  editable: string[];        // EXACTLY the keys this kind exposes, in field order
                             //   default: []  guided: ["level"]  flexible: ["level","market_filter"]  custom: all
}

export interface Capabilities {
  version: 1;
  kinds: ProfileKindInfo[];
  fields: ProfileField[];    // in display order
  always_on: { key: string; label: string; help: string }[]; // never switchable, any kind, incl. Custom
}

export type Settings = { [key: string]: Json };   // sparse: only the keys the user set; absent = Kaibo default

export interface Profile {
  id: number;
  kind: ProfileKind;
  name: string;
  version: number;           // latest saved version (1 on create)
  settings: Settings;        // as saved (sparse)
  effective: Settings;       // every key, defaults filled in, by_level resolved for the effective level
  nets_off: string[];        // keys of nets/limits that are off while Kaibo default has them on
  market_filter_off: boolean;
  active_run_id: number | null; // the scheduled/running/paused run started from this profile
  created_at: string;
  updated_at: string;
}

export interface ProfileDetail extends Profile {
  versions: { version: number; created_at: string; settings: Settings; nets_off: string[] }[]; // newest first
}

export interface SaveResult extends Profile {
  saved: boolean;            // false: nothing changed (same settings and name) or the same p_idem was seen
  level_change_queued: boolean; // a set_level command is on its way for the profile's active or waiting run (applies next
                             // session): queued by this save or, since 0121, waiting already; false: no run, or it is at the level
  level_command?: string;    // 0111, only when a level change was queued: ask kb_command_result(level_command)
}

export interface RunProfile {
  run_id: number;
  profile: null | {          // null: a run started before profiles (show "Kaibo default")
    id: number; kind: ProfileKind; name: string; archived: boolean;
    started_version: number;  // the version the run was started with
    current_version: number;  // the latest saved version
    pending: boolean;         // current_version > started_version: the newer settings apply from the next session
    current: { settings: Settings; effective: Settings; nets_off: string[]; market_filter_off: boolean };
  };
}

export interface ProfileEvent {
  id: number; at: string; profile_id: number; version: number | null;
  type: "profile_saved" | "profile_started" | "profile_deleted" | "safety_net_off" | "safety_net_on";
  detail: { [k: string]: Json };  // profile_saved: {before, after, name}; safety_net_*: {key, before, after};
                                  // profile_started: {amount_usd, level, idem}
}
```

## RPCs

| RPC | args | returns |
|---|---|---|
| `kb_profile_capabilities` | - | `Capabilities` |
| `kb_profile_list` | - | `Profile[]` (not archived, oldest first) |
| `kb_profile_get` | `p_id: number` | `ProfileDetail` |
| `kb_profile_save` | `p_id: number \| null` (null = create), `p_kind`, `p_name: string` (1-40 chars, trimmed), `p_settings: Settings`, `p_idem: string` (>= 8 chars, one per click), `p_base_version?: number \| null`, `p_confirm?: string \| null` | `SaveResult` |
| `kb_profile_delete` | `p_id: number` | `{ deleted: true, id }` (archived; history kept) |
| `kb_profile_events` | `p_id: number`, `p_limit?: number` (1-200, default 50) | `ProfileEvent[]`, newest first |
| `kb_new_run` | `p_amount: number`, `p_level: Level \| null`, `p_idem: string`, `p_profile: number` | `{ queued: true, profile_id, profile_version, level }` |
| `kb_run_profile` | `p_run_id: number` | `RunProfile` |
| `kb_engine_run_profile` *service* | `p_run: number`, `p_as_of: string` (ISO) | the version in force at `p_as_of`, never older than the version the run was started from: `{run_id, profile_id, kind, version, settings, effective, nets_off, market_filter_off}` or `null` |

Notes:
- **Save** keeps every version (`version` +1 per settings change; a rename alone changes no version). `p_kind` must
  equal the stored kind on update. A setting a kind does not expose is refused (`22023`, hint = key), also on
  `default` (which accepts only `{}`). With any net off, `p_confirm` must be `"turn off"` (any case, trimmed).
  A limit at its widest number is a net off too (audit 8, E8-5): `max_name_pct`, `max_sector_pct`, `max_gap_loss_pct` and
  `run_end_pct` at 100, `daily_loss_pct` at 20, `min_cash_pct` at 0. In general: a net of type number at the registry's
  `max` (`min_cash_pct`: at its `min`). One step inside it (99.9 %, 0.1 %) counts as a limit you set: no typed words and
  no badge (Product, 23 Dec 2026); the engine still lists a value past the hard ceiling as relaxed.
- **Level for a run** always comes from the profile: `default` -> balanced; others -> `settings.level` or balanced.
  `p_level` may be null; if given it must equal the profile's level (`22023`, hint `level`). The 3-argument
  `kb_new_run(p_amount, p_level, p_idem)` stays for runs without a profile. Since 0111 `kb_new_run` and
  `kb_side_run_promote` also take `p_replaces`, the main run on the page: `docs/api/commands.md`.
- **Flexible without the market filter waits for its test** (audit 8, E8-4): until the trial `trend_momentum~nofilter` is
  in the registry, `kb_new_run` and `kb_side_run_promote` answer `55000` with hint `market_filter`, and so does
  `kb_profile_save` when it would switch the filter off under a run of that profile, or one waiting to start. Saving it
  for later works. Custom never waits.
- **Changing a running profile**: the new version applies from the next session open (point-in-time). A level change
  on a profile with an active run also queues the existing `set_level` command, so Guided works end to end today.
- **Several runs**: a profile may be saved and started any time, but the engine runs one run on the Alpaca paper
  account (`kb_new_run` replaces the current run, as today). Side runs (#1910) will be simulated with SimBroker.
- **live flags today** (0103): only `level` is live. #1906 makes `market_filter` live, #1907 the Custom limits,
  #1908 the nets, #1909 stocks and rule settings; each story flips its flags in its own migration
  (`update kaibot.run_profile_field set live = true where key in (...)`).

## The settings (0103)

| key | group | type | range / options | default | kinds | off |
|---|---|---|---|---|---|---|
| level | level | enum | conservative, balanced, aggressive | balanced | guided, flexible, custom | - |
| universe | stocks | enum | sp500, sectors, list, picked | sp500 | custom | - |
| universe_sectors | stocks | sectors | 1-11 of XLB XLC XLE XLF XLI XLK XLP XLRE XLU XLV XLY | [] | custom | - |
| universe_list_id | stocks | list_id | one of the owner's ticker lists, at least 5 S&P 500 stocks (0119) | null | custom | - |
| universe_symbols | stocks | symbols | 5-50 S&P 500 tickers when `picked` (0119) | [] | custom | - |
| universe_exclude | stocks | symbols | 0-100 tickers | [] | custom | - |
| rule | algorithm | enum | trend_momentum, mom_12_1_band, own_rule (0113) | trend_momentum | custom | - |
| own_signal | algorithm | enum | trend_90, mom_12_1, mom_6_1, near_high, above_avg_100, calm (0113); beats_market, dip_in_trend, low_beta, busy (0115) | trend_90 | custom | - |
| own_signal_2, own_signal_3 | algorithm | enum | none, or one of the same (0113; the third 0115) | none | custom | - |
| own_weight, own_weight_2, own_weight_3 | algorithm | number | 1-100 (0115) | 50 | custom | - |
| own_score | algorithm | enum | place, distance (0115) | place | custom | - |
| check_price_min | algorithm | number | 5-1000 $ (0115) | null | custom | null (not a net) |
| check_traded_min | algorithm | number | 50-5000 $m a day (0115) | null | custom | null (not a net) |
| check_jump_max | algorithm | number | 3-50 % (0115) | null | custom | null (not a net) |
| check_average | algorithm | enum | none, 50, 100, 200 as text (0115) | none | custom | - |
| check_near_high | algorithm | number | 1-80 % (0115) | null | custom | null (not a net) |
| check_rsi_max | algorithm | number | 50-95 (0115) | null | custom | null (not a net) |
| check_rise_6m | algorithm | bool | (0115) | false | custom | - |
| checks_needed | algorithm | enum | all, all_but_one, any_3 (0115) | all | custom | - |
| trade_day | algorithm | enum | mon, tue, wed, thu, fri (0115) | wed | custom | - |
| new_names_max | algorithm | int | 1-50 (0115) | null | custom | null (not a net) |
| max_names | algorithm | int | 1-50 | 30 | custom | - |
| enter_top_pct | algorithm | number | 5-50 | 20 | custom | - |
| exit_top_pct | algorithm | number | 5-100, >= enter_top_pct | 20 | custom | - |
| atr_risk_pct | algorithm | number | 0.05-1 | 0.1 | custom | - |
| size_by | limits | enum | same, swings, score (0119) | swings | custom | - |
| resize_off_pct | limits | number | 1-100 % (0119) | null | custom | null (not a net) |
| max_traded_pct | limits | number | 0.1-10 % (0119) | null | custom | null (not a net) |
| schedule | algorithm | enum | weekly, monthly; two_weeks, quarterly (0115) | weekly | custom | - |
| market_filter | market_filter | bool | | true | flexible, custom | false |
| market_avg_days | market_filter | enum | 100, 150, 200 as text (0117) | 200 | custom | - |
| market_fall_pct | market_filter | number | 3-50 (0117) | null | custom | null (not a net) |
| market_wait_days | market_filter | int | 1-20 (0117) | 1 | custom | - |
| market_action | market_filter | enum | stop_buying, hold_half, sell_all (0117) | stop_buying | custom | - |
| market_come_back | market_filter | bool | (0117) | false | custom | - |
| test_years | algorithm | enum | 2, 5, all as text (0120) | all | custom | - |
| test_costs | algorithm | enum | low, normal, high (0120) | normal | custom | - |
| test_pot | algorithm | number | 1000-1000000, step 1000 (0120) | 100000 | custom | - |
| test_nearby | algorithm | bool | (0120) | false | custom | - |
| notify_trades | nets | bool | (0120); not a net | false | custom | - |
| trend_exit | sell | bool (net) | | true | custom | false |
| stop_loss_pct | sell | number | 1-50 (0114) | null | custom | null (not a net) |
| take_profit_pct | sell | number | 2-500 (0114) | null | custom | null (not a net) |
| stop_swings | sell | number | 0.5-20 normal days' moves (0116) | null | custom | null (not a net) |
| break_even_pct | sell | number | 1-200 (0116) | null | custom | null (not a net) |
| trailing_stop_pct | sell | number | 1-50 (0116) | null | custom | null (not a net) |
| max_hold_days | sell | int | 2-750 (0116) | null | custom | null (not a net) |
| min_hold_days | sell | int | 2-250, <= max_hold_days (0116) | null | custom | null (not a net) |
| trend_exit_days | sell | enum | 50, 100, 200 as text (0116) | 100 | custom | - |
| rebuy_wait_days | algorithm | int | 1-250 (0118) | null | custom | left out (not a net) |
| stop_sell_part | sell | enum | all, half (0118) | all | custom | - |
| profit_sell_part | sell | enum | all, half, third (0118) | all | custom | - |
| week_loss_pct | limits | number | 1-40 (0118) | null | custom | null (not a net) |
| month_loss_pct | limits | number | 1-60 (0118) | null | custom | null (not a net) |
| losing_sales_max | limits | int | 2-20 (0118) | null | custom | left out (not a net) |
| orders_max | limits | int | 1-120 (0118) | 120 | custom | - |
| run_end_pct | sell | number (net) | 2-100 | by level 13/21/27 | custom | null |
| max_name_pct | limits | number (net) | 1-100 | by level 10/15/20 | custom | null |
| max_exposure_pct | limits | number | 0-100 | by level 30/60/100 | custom | - |
| max_sector_pct | limits | number (net) | 5-100 | 40 | custom | null |
| min_cash_pct | limits | number (net) | 0-50 | 1 | custom | null |
| max_gap_loss_pct | limits | number (net) | 1-100 | 15 | custom | null |
| daily_loss_pct | limits | number (net) | 0.5-20 | by level 0.75/1.5/3 | custom | null |
| pass_cap | limits | bool (net) | | true | custom | false |
| net_failsafe_stops | nets | bool (net) | | true | custom | false |
| net_watchdog | nets | bool (net, main run only) | | true | custom | false |
| net_deadman | nets | bool (net, main run only) | | true | custom | false |
| net_auto_halts | nets | bool (net) | | true | custom | false |
| preopen_review | nets | bool | | false | custom | - |
| test_on_past_prices | algorithm | bool | | true | custom | false (not a net) |

Cross-field: `exit_top_pct >= enter_top_pct`; `universe = 'sectors'` needs `universe_sectors`; `'list'` needs
`universe_list_id`; `'picked'` needs `universe_symbols`. Tickers match `^[A-Z]{1,5}([.][A-Z])?$`, no duplicates.

Always on (every kind, Custom included; owner ruling read by Product, 21 Dec): paper only; one engine at a time;
the ledger and its reconciliation; the clock-skew hold; point-in-time data; no LLM sets price, size, stop or exit;
long only, no leverage; every change logged; the owner's Stop and sell button.

## Custom's stocks, rule and replays (0107, #1909)

- Live since 0107: `universe` (`sp500` or `sectors`), `universe_sectors`, `universe_exclude`, `rule`, `enter_top_pct`,
  `exit_top_pct`, `atr_risk_pct`, `schedule`, `trend_exit`, `daily_loss_pct`. `list` and `picked` came with 0119.
- `daily_loss_pct` (Product, 22 Dec): starts **on** at the level's own daily stop (0.75, 1.5 or 3 %), as every run has
  today. It stops new buys for the rest of the day and sells nothing; three such days in 14 pause the run. null is off,
  a net like the others (`nets_off`, typed confirmation), and then really off, on paper.
- A run keeps its rule while it holds that rule's stocks: with another `rule` saved the next session buys nothing and
  says so (`halt` kind `config`, "start a new run to change the rule"). Say this next to the control. The stops, exits,
  stocks and limits of the last version that was in force go on, for the main run and a side run (`session_start`:
  `profile_kept`, its version); only the buys stop.
- The owner's own rule (0113, one builder): with `rule = own_rule` the stocks are ranked by `own_signal`, or by the mean
  of the two ranks when `own_signal_2` is not `none`. With another rule both are kept and not used. The same signal
  twice is `22023` (hint `own_signal_2`). It may start without a passed test, as everything in Custom: label it
  "not tested" or "did not pass". Before 0113 the settings are not in the registry, so the screens hide them.
- Stop loss and take profit (0114): off (null) by default, for every rule. Checked on each day's close against the average
  price paid; the whole holding is sold near the next close, so the loss can be larger than the level: say so next to
  the control. Not nets: off needs no typed confirmation. Before 0114 they are not in the registry.
- The own rule's further settings (0115): the shares are divided by their sum, so show them as shares of 100. The checks
  stop buys only; a stock already held is never sold for one. Signals, shares and checks are read only with
  `rule = own_rule`; `schedule`, `trade_day` and `new_names_max` count for every rule. `trade_day` is the day the orders go
  out and counts only with `weekly` and `two_weeks`. A check that is on with another rule is `22023`
  (hint: that check), because it would do nothing. The same signal twice is `22023` (hint `own_signal_2` or `_3`).
- More exits (0116), for every rule, judged like the stop loss. `min_hold_days` holds back the ranking only: every stop
  still sells. `trend_exit_days` has no effect with `mom_12_1_band`. A shortest time above the longest is `22023` (hint
  `min_hold_days`).
- A weak market (0117), for every rule. `market_avg_days` counts only while `market_filter` is on; `market_fall_pct` counts
  also with it off. `sell_all` is checked every evening, `hold_half` at the rule's own decision days: say so.
- Part sales and limits on new buys (0118), for every rule. After a stop sold half, the stops start again from that day's
  close and the next one sells the rest; take profit sells its part once. What a part sale left is not resized. The
  three pauses (`week_loss_pct`, `month_loss_pct`, `losing_sales_max`) and `orders_max` hold back buys, never a sale; `losing_sales_max` counts a
  holding once, when its last share is sold.
- The owner's stocks (0119): with `universe = 'list'` the save copies the list's stocks into `settings.universe_symbols`
  as it is then; stocks sent along stay only when they are the copy the version before has of the same list (a level
  change). The engine reads only that copy. A later change or deletion of the list changes no
  run; "Save again to take over the changes" is the truth to show. Saving when the list has changed makes a new version;
  when it has not, nothing changes. `22023` with a sentence to show as it is (hint `universe_list_id` or
  `universe_symbols`): a stock outside the S&P 500 (Kaibo has no daily prices for it), or fewer than 5 after
  `universe_exclude`. A list that was deleted must be chosen anew at the next save. The bands count within the list.
- Sizes (0119), for every rule. `same`: what may be invested divided by `max_names`. `score`: 1.5 to 0.5 of that part, by
  place. With both, `atr_risk_pct` is not used: hide it or say so. Every limit still cuts. `resize_off_pct` null: the
  rule's own way (even weeks, 10%). `max_traded_pct` cuts no buy below $50,000 (0.1% of the $50m every stock trades).
- How the test is run (0120): `test_*` change the test on past prices only, never a run. They are part of the version, so
  another option is a new version and another look; each run and each nearby setting is one trial row. "2 years" are the
  last two of the test's window (it ends with 2024), not the two just past.
- `notify_trades` (0120): one push per session of a run that bought or sold something, naming the stocks (up to 20 a side);
  side runs too, called simulated. The version in force at the session's open decides. For the main run it goes only to
  phones with "Each order" switched off (the others get each order already). Without a subscribed phone nothing is sent.
- `kb_profile_trials(p_id: number)` -> `ProfileTrial[]`, newest version first; Custom only (others: `[]`).
- `kb_profile_test_now(p_id: number, p_version: number)` -> `{version, state: "waiting"}`: "Test it" for a version
  that is `not_tested`, once. It is queued, not started: the Mac takes the queue once each weekday, up to 3 a day. `55000`: already sent to its test; `P0002`: no such Custom version.
- `test_on_past_prices` (bool, Custom, default true, live, not a net, group `algorithm`): off saves the version as
  `not_tested`; no typed confirmation. **The test never blocks**: start, keep running, side run and "make it the main
  run" answer the same in every state, so no button may be disabled or wait because of it.

```ts
export interface ProfileTrial {
  version: number;
  state: "not_tested" | "waiting" | "running" | "passed" | "did_not_pass" | "could_not_run";
  queued_at: string; finished_at: string | null; trial_id: string | null;
  result: null | {
    // passed: earned more after costs than the same amount held in SPY with dividends, on past prices. Not the rule
    // tests' "passed": no allowance for luck. Say so next to it
    outcome?: "passed" | "did_not_pass"; // absent when it could not run
    label: "Custom paper run: not tested";
    tested_on: string; not_simulated: string[]; missing?: string; // missing: why it could not run
    window?: { from: string; to: string }; cagr_pct?: number | null; spy_same_amount_cagr_pct?: number | null;
    spy_cagr_pct?: number | null; max_drawdown_pct?: number | null; daily_sharpe_ann?: number | null;
    exposure_pct?: number | null; trades?: number; stocks_without_a_sector_left_out?: number;
    hand_picked?: number; exploratory?: string; // a list or picked stocks: how many, and the sentence to show with it
    // trades: purchases of a new stock. All below since 0120; an older result has none of them
    options?: { years: "2" | "5" | "all"; costs: "low" | "normal" | "high"; pot: number };
    spy_same_amount_max_drawdown_pct?: number | null; // like max_drawdown_pct: percent, 0 or above
    curve?: { date: string; rule: number; spy_same_amount: number }[]; // both 100 at the first point, then month ends
    nearby?: { // only with test_nearby. A range, never which setting did best: do not offer one
      tried: { setting: "max_names" | "enter_top_pct"; value: number }[]; ran: number; beat_spy: number;
      cagr_pct: { lowest: number; highest: number } | null; max_drawdown_pct: { lowest: number; highest: number } | null;
      missing?: string; // why fewer ran than are named in `tried`
    };
  };
  looks?: number | null; // 0120: configurations of this profile tried when this test ended, nearby ones too; null before
}
```

## Side runs (0108, #1910)

A side run is a profile played each evening with SimBroker, next to the main run: **simulated, not sent to Alpaca**. It is
not a row of `kaibot.run`, so no existing run RPC lists it. `Capabilities` gains `side_runs: boolean`: `true` once the
evening job has asked for work in the last 7 days; while `false`, `kb_side_run_start` refuses (`55000`, hint `side_runs`).

```ts
export interface SideRun {
  id: number; role: "side"; simulated: true;
  label: "Side run: simulated, not sent to Alpaca";
  status: "active" | "stopped" | "ended" | "promoted";
  end_reason: string | null;        // "run_end": the fall from the peak reached the profile's line
  amount_usd: number; created_at: string; finished_at: string | null;
  profile: { id: number; kind: ProfileKind; name: string; started_version: number; current_version: number };
  level: Level; nets_off: string[]; market_filter_off: boolean;
  not_tested: boolean;              // Custom: show "not tested"
  last_session: string | null;      // null: "First numbers after tonight's run"
  equity: number | null; day_change_pct: number | null; total_change_pct: number | null;
  positions: number;                // how many stocks it holds
  note: string | null; note_at: string | null; // why it waits, or what stopped its buys in the last session
}
export interface SideRunResults {
  label: string; run: SideRun;
  days: { session: string; profile_version: number; start_equity: number; close_equity: number; cash: number;
          exposure: number /* 0-1 */; costs: number; positions: number }[]; // oldest first
  positions: { symbol: string; qty: number; avg_cost: number; mark: number; value: number; since: string }[];
  ledger: { session: string; seq: number; kind: "fill" | "dividend" | "split" | "symbol_change"; symbol: string;
            side: "buy" | "sell" | null; qty: number | null /* split: the ratio */; price: number | null;
            fees: number | null; amount_usd: number | null /* cash in (+) or out (-) */; pnl_usd: number | null;
            reason: string | null }[];
}
```

| RPC (owner only) | args | returns |
|---|---|---|
| `kb_side_run_start` | `p_profile: number`, `p_amount: number` (1,000-100,000), `p_idem: string` | `SideRun`. `55000` with hint `side_runs`, `market_filter` (Flexible only: waits for the `trend_momentum~nofilter` trial) or `profile` (it already has one); `54000`: more than 5 |
| `kb_side_run_stop` | `p_id: number` | `SideRun` |
| `kb_side_run_list` | - | `SideRun[]`, oldest first |
| `kb_side_run_results` | `p_id: number`, `p_days?: number` (1-1000, default 400) | `SideRunResults` |
| `kb_side_run_promote` | `p_id: number`, `p_idem: string`, `p_confirm: string` = `"replace main run"` (else `KB428`) | `{ new_run: <kb_new_run's answer>, side_run: SideRun }`: `kb_new_run` from its profile with its pot (sells the main book, as today); the side run stops. With `p_replaces` (0111) it comes back when the engine refuses the promotion: `docs/api/commands.md` |

Every side run's figures, whatever its profile, are shown as **"simulated, not tested"** next to `label`: they are never
evidence that a rule passed (the condition of the hold-out opening `side_runs.forward`).

The first session is the first one that opens after the start; a saved profile version applies from the next open, as on
the main run. A session is recorded once and never revised. Known differences from the main run: orders fill at the
closing print (the replay the tracking page uses), and the run end is judged on the close and sold at the next close.
Custom's rule, its settings and its stocks are simulated as the main run applies them. A side run waits, with the reason
in `note`, when its profile names another rule while stocks are held. A Flexible run without the market filter waits for
the `trend_momentum~nofilter` trial. A Custom run never waits for any test on past prices, missing, skipped or failed.

**Known gap, show it with every side run's results:** the daily loss cap. The main run checks it every minute; a side run
knows opening and closing prices only. When the book opens past the cap it buys nothing that day (`note` says so). When
the cap was passed only later in the day, the day's buys stand and their ledger `reason` reads "buy (the daily loss cap
was passed by the close: the main run may not have bought)". A cap passed and won back within the day is not seen.
